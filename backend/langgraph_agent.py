from typing import Literal, Optional, TypedDict

from langgraph.graph import END, StateGraph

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


class ChatGraphState(TypedDict, total=False):
    message: str
    provided_order_id: Optional[str]
    pending_intent: Optional[str]
    language_style: str
    intent: str
    order_id: Optional[str]
    response_text: str
    needs_order_id: bool
    pending_intent_out: Optional[str]


RouteName = Literal["why_followup", "needs_order_id", "unknown", "known"]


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


def _detect_context(state: ChatGraphState) -> ChatGraphState:
    message = state["message"]
    language_style = detect_language_style(message)
    intent = detect_intent(message)
    provided_order_id = normalize_order_id(state.get("provided_order_id"))
    order_id = provided_order_id or extract_order_id(message)

    if intent == UNKNOWN and state.get("pending_intent") and order_id:
        intent = state["pending_intent"]

    return {
        "language_style": language_style,
        "intent": intent,
        "order_id": order_id,
    }


def _route_after_context(state: ChatGraphState) -> RouteName:
    intent = state["intent"]
    order_id = state.get("order_id")

    if intent == WHY_FOLLOWUP:
        return "why_followup"
    if needs_order_id(intent) and not order_id:
        return "needs_order_id"
    if intent == UNKNOWN:
        return "unknown"
    return "known"


def _why_followup_node(state: ChatGraphState) -> ChatGraphState:
    return {
        "response_text": build_why_followup_response(state["language_style"]),
        "needs_order_id": False,
        "pending_intent_out": None,
    }


def _needs_order_id_node(state: ChatGraphState) -> ChatGraphState:
    intent = state["intent"]
    language_style = state["language_style"]
    return {
        "response_text": build_order_id_prompt(intent, language_style),
        "needs_order_id": True,
        "pending_intent_out": intent,
    }


def _unknown_intent_node(state: ChatGraphState) -> ChatGraphState:
    language_style = state["language_style"]
    policy = get_refund_policy() or ""
    response_language = (
        "Hinglish (Roman Hindi + English mix)"
        if language_style == HINGLISH
        else "English"
    )
    prompt = (
        "You are a customer support assistant. "
        f"Reply only in {response_language}. "
        "Answer briefly and professionally. "
        "Use this refund policy for refund related queries: "
        f"{policy}\n"
        f"User message: {state['message']}"
    )

    rag_response = try_generate(prompt)
    if rag_response:
        response_text = rag_response
    else:
        response_text = choose_text(
            language_style,
            "I'm not sure how to help with that. Try asking about order status, cancellation, delivery timeline, refunds, or customer support.",
            "Main isme sure nahi hoon. Aap order status, cancellation, delivery timeline, refund, ya customer support ke baare me puch sakte ho.",
        )

    return {
        "response_text": response_text,
        "needs_order_id": False,
        "pending_intent_out": None,
    }


def _known_intent_node(state: ChatGraphState) -> ChatGraphState:
    return {
        "response_text": handle_user_request(
            state["intent"],
            state.get("order_id"),
            state["language_style"],
        ),
        "needs_order_id": False,
        "pending_intent_out": None,
    }


def _finalize_node(state: ChatGraphState) -> ChatGraphState:
    log_chat_interaction(
        user_message=state["message"],
        agent_response=state["response_text"],
        intent=state["intent"],
        order_id=state.get("order_id"),
        language=state["language_style"],
    )
    return {}


def _build_graph():
    graph = StateGraph(ChatGraphState)
    graph.add_node("detect_context", _detect_context)
    graph.add_node("why_followup", _why_followup_node)
    graph.add_node("needs_order_id", _needs_order_id_node)
    graph.add_node("unknown_intent", _unknown_intent_node)
    graph.add_node("known_intent", _known_intent_node)
    graph.add_node("finalize", _finalize_node)

    graph.set_entry_point("detect_context")
    graph.add_conditional_edges(
        "detect_context",
        _route_after_context,
        {
            "why_followup": "why_followup",
            "needs_order_id": "needs_order_id",
            "unknown": "unknown_intent",
            "known": "known_intent",
        },
    )
    graph.add_edge("why_followup", "finalize")
    graph.add_edge("needs_order_id", "finalize")
    graph.add_edge("unknown_intent", "finalize")
    graph.add_edge("known_intent", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()


CHAT_GRAPH = _build_graph()


def run_customer_support_graph(
    message: str,
    order_id: Optional[str] = None,
    pending_intent: Optional[str] = None,
) -> dict:
    result = CHAT_GRAPH.invoke(
        {
            "message": message,
            "provided_order_id": order_id,
            "pending_intent": pending_intent,
        }
    )

    return {
        "intent": result["intent"],
        "response": result["response_text"],
        "needs_order_id": bool(result.get("needs_order_id", False)),
        "pending_intent": result.get("pending_intent_out"),
        "language": result["language_style"],
    }
