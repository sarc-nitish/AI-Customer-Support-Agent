from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from backend.agent.agent_logic import build_order_id_prompt, handle_user_request
from backend.agent.intents import (
    CANCEL_ORDER,
    UNKNOWN,
    WHY_FOLLOWUP,
    detect_intent,
    extract_order_id,
    needs_order_id,
    normalize_order_id,
)
from backend.agent.language import HINGLISH, choose_text, detect_language_style
from backend.database.db import (
    get_latest_chat_log,
    get_order,
    get_refund_policy,
    log_chat_interaction,
)
from backend.rag_engine import try_generate

router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    order_id: Optional[str] = None
    pending_intent: Optional[str] = None


class ChatResponse(BaseModel):
    intent: str
    response: str
    needs_order_id: bool = False
    pending_intent: Optional[str] = None
    language: str = "english"


def build_why_followup_response(language_style: str) -> str:
    last_log = get_latest_chat_log()
    if not last_log:
        return choose_text(
            language_style,
            "Please tell me what you want explained, and I will clarify.",
            "Aap bataye kis cheez ka reason chahiye, main clear kar deta hoon.",
        )

    last_intent = (last_log.get("intent") or "").strip().upper()
    last_response = (last_log.get("agent_response") or "").strip().lower()
    last_order_id = last_log.get("order_id")

    if "order id" in last_response:
        return choose_text(
            language_style,
            "I asked for the order ID because I need it to check or update the correct order.",
            "Maine order ID isliye manga tha kyunki sahi order ko check ya update karne ke liye order ID zaroori hoti hai.",
        )

    if last_intent == CANCEL_ORDER and (
        "not eligible for cancellation" in last_response
        or "cancellation ke liye eligible nahi" in last_response
    ):
        order = get_order(last_order_id) if last_order_id else None
        if order:
            status = (order.get("status") or "").lower()
            if status == "delivered":
                return choose_text(
                    language_style,
                    (
                        f"Order {last_order_id} is already delivered, so it cannot be cancelled now. "
                        "You can raise a return/refund request if eligible."
                    ),
                    (
                        f"Order {last_order_id} already deliver ho chuka hai, isliye ab cancel nahi ho sakta. "
                        "Agar eligible ho to return/refund request raise kar sakte ho."
                    ),
                )
            if status in {"shipped", "out_for_delivery"}:
                return choose_text(
                    language_style,
                    (
                        f"Order {last_order_id} is already in shipping stage ({status}), "
                        "so cancellation is no longer available."
                    ),
                    (
                        f"Order {last_order_id} shipping stage me hai ({status}), "
                        "isliye cancellation ab available nahi hai."
                    ),
                )
            if status == "cancelled":
                return choose_text(
                    language_style,
                    f"Order {last_order_id} is already cancelled.",
                    f"Order {last_order_id} pehle se hi cancel hai.",
                )
        return choose_text(
            language_style,
            "This order is not eligible for cancellation as per current order state and policy.",
            "Current order state aur policy ke hisaab se ye order cancellation ke liye eligible nahi hai.",
        )

    return choose_text(
        language_style,
        "I can explain the last action if you share what exactly you want to know.",
        "Agar aap exact point bata do to main pichle action ka clear reason de dunga.",
    )


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest) -> ChatResponse:
    language_style = detect_language_style(payload.message)
    intent = detect_intent(payload.message)
    order_id = normalize_order_id(payload.order_id) or extract_order_id(payload.message)

    if intent == UNKNOWN and payload.pending_intent and order_id:
        intent = payload.pending_intent

    def build_response(
        response_text: str,
        response_intent: str,
        needs_id: bool = False,
        pending: Optional[str] = None,
    ) -> ChatResponse:
        log_chat_interaction(
            user_message=payload.message,
            agent_response=response_text,
            intent=response_intent,
            order_id=order_id,
            language=language_style,
        )
        return ChatResponse(
            intent=response_intent,
            response=response_text,
            needs_order_id=needs_id,
            pending_intent=pending,
            language=language_style,
        )

    if intent == WHY_FOLLOWUP:
        return build_response(
            response_text=build_why_followup_response(language_style),
            response_intent=intent,
        )

    if needs_order_id(intent) and not order_id:
        return build_response(
            response_text=build_order_id_prompt(intent, language_style),
            response_intent=intent,
            needs_id=True,
            pending=intent,
        )

    if intent == UNKNOWN:
        policy = get_refund_policy() or ""
        response_language = "Hinglish (Roman Hindi + English mix)" if language_style == HINGLISH else "English"
        prompt = (
            "You are a customer support assistant. "
            f"Reply only in {response_language}. "
            "Answer briefly and professionally. "
            "Use this refund policy for refund related queries: "
            f"{policy}\n"
            f"User message: {payload.message}"
        )
        rag_response = try_generate(prompt)
        if rag_response:
            return build_response(response_text=rag_response, response_intent=intent)
        return build_response(
            response_text=choose_text(
                language_style,
                "I'm not sure how to help with that. Try asking about order status, cancellation, delivery timeline, refunds, or customer support.",
                "Main isme sure nahi hoon. Aap order status, cancellation, delivery timeline, refund, ya customer support ke baare me puch sakte ho.",
            ),
            response_intent=intent,
        )

    response = handle_user_request(intent, order_id, language_style)
    return build_response(response_text=response, response_intent=intent)
