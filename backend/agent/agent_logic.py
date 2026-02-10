from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from backend.agent.intents import (
    CANCEL_ORDER,
    CANCEL_REASON,
    CHECK_STATUS,
    DELIVERY_ETA,
    EXCHANGE_REQUEST,
    GREETING,
    HUMAN_SUPPORT,
    LOOKUP_ORDER_BY_NAME,
    LOOKUP_RECENT_ORDERS_BY_NAME,
    RECENT_ORDERS,
    REFUND_POLICY,
    REFUND_REQUEST,
    RETURN_REASON,
    SUPPORT_CONTACT,
    THANKS,
    UNKNOWN,
    WHY_FOLLOWUP,
    is_indirect_order_reference,
    needs_order_id,
)
from backend.agent.language import choose_text
from backend.agent.sentiment import ANGRY, detect_sentiment
from backend.database.db import (
    cancel_order,
    create_return_or_refund_request,
    create_ticket,
    get_latest_open_ticket_without_contact,
    get_order,
    get_orders_for_name_lookup,
    get_recent_chat_logs,
    get_recent_orders,
    get_recent_orders_for_user,
    get_refund_policy,
    update_ticket_contact,
)

_PENDING_SEPARATOR = "::"
_CONTACT_PATTERN = re.compile(r"\+?\d[\d\-\s]{7,16}\d")
_ORDER_SELECTION_LIMIT = 4
_NAME_LOOKUP_LIMIT = 12
_CANCEL_DELIVERED_EXCLUDE_DAYS = 15
_REFUND_SLA_DAYS = 5
_ESCALATION_RESPONSE_HOURS = 2
_FAILURE_MARKERS = (
    "not eligible",
    "cannot be cancelled",
    "cannot be canceled",
    "not possible",
    "no longer available",
    "cancellation available nahi",
    "already in progress",
    "not eligible for return/refund",
    "not found",
)

_ORDER_WORKFLOW_INTENTS = {
    CHECK_STATUS,
    CANCEL_ORDER,
    CANCEL_REASON,
    REFUND_REQUEST,
    RETURN_REASON,
    DELIVERY_ETA,
}
_NON_CONFIRMING_CONTEXT_INTENTS = {
    UNKNOWN,
    WHY_FOLLOWUP,
    GREETING,
    THANKS,
}


def _build_pending_intent(intent: str, order_id: Optional[str] = None) -> str:
    if not order_id:
        return intent
    return f"{intent}{_PENDING_SEPARATOR}{order_id}"


def _result(
    response: str,
    *,
    needs_order_id: bool = False,
    pending_intent: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "response": response,
        "needs_order_id": needs_order_id,
        "pending_intent": pending_intent,
    }


def _format_status(raw_status: Optional[str]) -> str:
    value = (raw_status or "unknown").replace("_", " ").strip()
    return value if value else "unknown"


def _format_payment_status(raw_status: Optional[str]) -> str:
    value = (raw_status or "unknown").replace("_", " ").strip()
    return value if value else "unknown"


def _format_date(value: Optional[str]) -> str:
    if not value:
        return "date unavailable"
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return value


def _days_since(date_value: Optional[str]) -> Optional[int]:
    if not date_value:
        return None
    try:
        parsed = datetime.strptime(date_value, "%Y-%m-%d").date()
    except ValueError:
        return None
    return (date.today() - parsed).days


def _is_reason_too_short(reason: str) -> bool:
    cleaned = reason.strip()
    if len(cleaned) < 5:
        return True
    words = [word for word in cleaned.split() if word]
    return len(words) < 2


def _user_does_not_remember_order_id(message: str) -> bool:
    text = (message or "").lower()
    return any(
        phrase in text
        for phrase in (
            "don't remember",
            "dont remember",
            "do not remember",
            "forgot",
            "not remember",
            "don't know my order id",
            "dont know my order id",
            "do not know my order id",
            "i don't know my order id",
            "i dont know my order id",
            "not sure order id",
            "can't remember",
            "cant remember",
            "i can't remember it",
            "i cant remember it",
            "i can't remember",
            "i cant remember",
            "cannot remember",
            "i forgot my order id",
            "i forgot my id",
            "forgot my id",
            "order id yaad nahi",
            "order id yaad nhi",
            "order id yad nhi",
            "order id yad nahi",
            "id yaad nahi",
            "id yaad nhi",
            "id yad nahi",
            "yad nahi",
            "yad nhi",
            "yaad nahi",
            "yaad nhi",
            "id bhul gaya",
            "id bhool gaya",
            "id bhul gya",
            "id bhool gya",
            "mai id bhul gaya",
            "mai id bhool gaya",
            "mai id bhul gya",
            "mai id bhool gya",
            "main id bhul gaya",
            "main id bhool gaya",
            "mujhe order id yad nhi",
            "mujhe order id yaad nahi",
            "order id nahi pata",
            "order id nhi pata",
            "order id ka pata nahi",
            "id nahi pata",
            "id nhi pata",
            "id yad nhi",
            "id yaad nahi",
        )
    )


def _extract_name_value(message: str) -> Optional[str]:
    if not message:
        return None
    cleaned = message.strip()
    if len(cleaned) < 2:
        return None
    if _user_does_not_remember_order_id(cleaned):
        return None
    # Keep name lookup strict enough to avoid accidental sentence matches.
    if not re.fullmatch(r"[A-Za-z][A-Za-z\s'.-]{1,49}", cleaned):
        return None
    return " ".join(cleaned.split())


def _is_excluded_old_delivered(order: Dict[str, Any]) -> bool:
    status = (order.get("status") or "").lower()
    if status != "delivered":
        return False
    days = _days_since(order.get("ordered_at"))
    if days is None:
        return False
    return days > _CANCEL_DELIVERED_EXCLUDE_DAYS


def _orders_for_cancel_name_lookup(name_value: str) -> List[Dict[str, Any]]:
    rows = get_orders_for_name_lookup(name_value, limit=_NAME_LOOKUP_LIMIT)
    filtered: List[Dict[str, Any]] = []
    for row in rows:
        status = (row.get("status") or "").lower()
        if status in {"cancelled", "returned", "return_requested"}:
            continue
        if _is_excluded_old_delivered(row):
            continue
        filtered.append(row)
    return filtered


def _build_name_lookup_orders_response(
    name_value: str,
    orders: List[Dict[str, Any]],
    language_style: str,
) -> str:
    if not orders:
        return choose_text(
            language_style,
            (
                f"I could not find eligible recent orders for cancellation under the name '{name_value}'. "
                "Delivered orders older than 15 days are excluded."
            ),
            (
                f"'{name_value}' name par cancellation ke liye eligible recent orders nahi mile. "
                "15 din se purane delivered orders list me include nahi kiye jate."
            ),
        )

    heading = choose_text(
        language_style,
        (
            f"I found the following recent orders for '{name_value}'. "
            "Delivered orders older than 15 days are excluded:"
        ),
        (
            f"'{name_value}' ke liye ye recent orders mile hain. "
            "15 din se purane delivered orders list me include nahi kiye gaye:"
        ),
    )
    lines = [heading]
    for idx, item in enumerate(orders[:_ORDER_SELECTION_LIMIT], start=1):
        lines.append(
            choose_text(
                language_style,
                (
                    f"{idx}. Order #{item['order_id']} - {item.get('product_name') or 'Product'} - "
                    f"Status: {_format_status(item.get('status'))} - "
                    f"Ordered on {_format_date(item.get('ordered_at'))}"
                ),
                (
                    f"{idx}. Order #{item['order_id']} - {item.get('product_name') or 'Product'} - "
                    f"Status: {_format_status(item.get('status'))} - "
                    f"Order date {_format_date(item.get('ordered_at'))}"
                ),
            )
        )
    lines.append(
        choose_text(
            language_style,
            "Please enter the order ID you want to cancel.",
            "Please jis order ko cancel karna hai uska order ID enter karein.",
        )
    )
    return "\n".join(lines)


def _extract_contact_number(message: str) -> Optional[str]:
    match = _CONTACT_PATTERN.search(message)
    if not match:
        return None
    candidate = match.group(0).strip()
    digits = re.sub(r"\D", "", candidate)
    if len(digits) < 10 or len(digits) > 15:
        return None
    return candidate


def _frustration_prefix(language_style: str) -> str:
    return choose_text(
        language_style,
        "I understand this is frustrating. ",
        "Main samajh sakta hoon ki ye frustrating hai. ",
    )


def _support_offer(language_style: str) -> str:
    return choose_text(
        language_style,
        "If you are not satisfied, I can connect you with customer support.",
        "Agar aap satisfied nahi hain, to main aapko customer support se connect kar sakta hoon.",
    )


def _with_sentiment_ack(response_text: str, sentiment: str, language_style: str) -> str:
    if sentiment == ANGRY:
        return f"{_frustration_prefix(language_style)}{response_text}"
    return response_text


def _order_not_found_text(order_id: str, language_style: str) -> str:
    return choose_text(
        language_style,
        f"I couldn't find an order with ID {order_id}.",
        f"Mujhe order ID {order_id} ka order nahi mila.",
    )


def _recent_context_order_ids(limit: int = 4) -> List[str]:
    logs = get_recent_chat_logs(limit=limit)
    seen = set()
    order_ids: List[str] = []
    for item in logs:
        order_id = (item.get("order_id") or "").strip()
        if not order_id or order_id in seen:
            continue
        seen.add(order_id)
        order_ids.append(order_id)
    return order_ids


def _message_explicitly_changes_order(message: str) -> bool:
    text = (message or "").lower().strip()
    if any(
        phrase in text
        for phrase in (
            "another order",
            "different order",
            "other order",
            "new order",
            "koi aur order",
            "dusra order",
        )
    ):
        return True

    # Short negative replies like "no"/"nahi" usually mean "not this order".
    tokens = re.findall(r"[a-zA-Z']+", text)
    if 0 < len(tokens) <= 2 and any(token in {"no", "nope", "nah", "nahi", "nhi", "na"} for token in tokens):
        return True
    return False


def _latest_confirmed_order_context(limit: int = 20) -> Dict[str, Optional[str]]:
    logs = get_recent_chat_logs(limit=limit)
    for entry in logs:
        order_id = (entry.get("order_id") or "").strip()
        if not order_id:
            continue
        intent = (entry.get("intent") or "").strip().upper() or None
        if not intent:
            continue
        if intent in _NON_CONFIRMING_CONTEXT_INTENTS:
            continue
        return {"order_id": order_id, "intent": intent}
    return {"order_id": None, "intent": None}


def _orders_from_ids(order_ids: List[str]) -> List[Dict[str, Any]]:
    orders: List[Dict[str, Any]] = []
    for order_id in order_ids:
        order = get_order(order_id)
        if order:
            orders.append(order)
    return orders


def _context_orders_for_selection() -> List[Dict[str, Any]]:
    recent_order_ids = _recent_context_order_ids(limit=4)
    if not recent_order_ids:
        return []

    latest_order = get_order(recent_order_ids[0])
    if latest_order and latest_order.get("user_name"):
        user_orders = get_recent_orders_for_user(latest_order["user_name"], limit=_ORDER_SELECTION_LIMIT)
        if len(user_orders) > 1:
            return user_orders

    if len(recent_order_ids) > 1:
        return _orders_from_ids(recent_order_ids[:_ORDER_SELECTION_LIMIT])
    return []


def _build_order_selection_prompt(intent: str, language_style: str, orders: List[Dict[str, Any]]) -> str:
    if not orders:
        return build_order_id_prompt(intent, language_style)

    heading = choose_text(
        language_style,
        "Please select the order you are referring to:",
        "Please bataye aap kis order ki baat kar rahe hain:",
    )
    lines = [heading]
    for idx, item in enumerate(orders[:_ORDER_SELECTION_LIMIT], start=1):
        lines.append(
            choose_text(
                language_style,
                (
                    f"{idx}. Order #{item['order_id']} - {item.get('product_name') or 'Product'} - "
                    f"Ordered on {_format_date(item.get('ordered_at'))}"
                ),
                (
                    f"{idx}. Order #{item['order_id']} - {item.get('product_name') or 'Product'} - "
                    f"Order date {_format_date(item.get('ordered_at'))}"
                ),
            )
        )
    lines.append(
        choose_text(
            language_style,
            "Please reply with the order ID.",
            "Please order ID share karein.",
        )
    )
    return "\n".join(lines)


def _resolve_order_reference(
    intent: str,
    order_id: Optional[str],
    message: str,
    language_style: str,
) -> Dict[str, Any]:
    if not needs_order_id(intent):
        return {"order_id": order_id, "inferred": False, "prompt": None}
    if order_id:
        return {"order_id": order_id, "inferred": False, "prompt": None}

    recent_order_ids = _recent_context_order_ids(limit=8)
    latest_context = _latest_confirmed_order_context()
    latest_order_id = latest_context["order_id"]
    latest_intent = latest_context["intent"]
    indirect_reference = is_indirect_order_reference(message)
    explicit_order_switch = _message_explicitly_changes_order(message)
    user_forgot_order_id = _user_does_not_remember_order_id(message)
    continuation_flow = bool(
        latest_order_id
        and not explicit_order_switch
        and latest_intent in _ORDER_WORKFLOW_INTENTS
        and intent in _ORDER_WORKFLOW_INTENTS
    )

    if intent == CHECK_STATUS and user_forgot_order_id:
        orders = _context_orders_for_selection()
        if not orders:
            orders = get_recent_orders(limit=_ORDER_SELECTION_LIMIT)
        if len(orders) > 1:
            prompt = "\n".join(
                [
                    choose_text(
                        language_style,
                        "No worries. Here are recent orders. Please choose one to continue status check:",
                        "Koi baat nahi. Ye recent orders hain. Status check continue karne ke liye ek order choose karein:",
                    ),
                    _build_order_selection_prompt(intent, language_style, orders),
                ]
            )
            return {"order_id": None, "inferred": False, "prompt": prompt}
        if len(orders) == 1:
            return {"order_id": orders[0]["order_id"], "inferred": True, "prompt": None}
        return {"order_id": None, "inferred": False, "prompt": None}

    if explicit_order_switch and intent in {CHECK_STATUS, DELIVERY_ETA, REFUND_REQUEST}:
        return {"order_id": None, "inferred": False, "prompt": None}

    if latest_order_id and not explicit_order_switch and (
        indirect_reference or (continuation_flow and intent not in {CANCEL_ORDER, CHECK_STATUS})
    ):
        return {"order_id": latest_order_id, "inferred": True, "prompt": None}

    if intent == CANCEL_ORDER:
        if indirect_reference and len(recent_order_ids) == 1:
            return {"order_id": recent_order_ids[0], "inferred": True, "prompt": None}
        # For cancellation flow, ask order ID first. Do not auto-list unless user asks name lookup.
        return {"order_id": None, "inferred": False, "prompt": None}

    if intent == RECENT_ORDERS:
        if latest_order_id and not explicit_order_switch:
            return {"order_id": latest_order_id, "inferred": True, "prompt": None}
        if len(recent_order_ids) == 1:
            return {"order_id": recent_order_ids[0], "inferred": True, "prompt": None}
        return {"order_id": None, "inferred": False, "prompt": None}

    if indirect_reference:
        if len(recent_order_ids) == 1:
            return {"order_id": recent_order_ids[0], "inferred": True, "prompt": None}
        if latest_order_id and not explicit_order_switch:
            return {"order_id": latest_order_id, "inferred": True, "prompt": None}
        if len(recent_order_ids) > 1:
            orders = _orders_from_ids(recent_order_ids[:_ORDER_SELECTION_LIMIT])
            prompt = _build_order_selection_prompt(intent, language_style, orders)
            return {"order_id": None, "inferred": False, "prompt": prompt}

    if len(recent_order_ids) == 1 and not explicit_order_switch:
        return {"order_id": recent_order_ids[0], "inferred": True, "prompt": None}

    selection_orders = _context_orders_for_selection()
    if len(selection_orders) > 1:
        prompt = _build_order_selection_prompt(intent, language_style, selection_orders)
        return {"order_id": None, "inferred": False, "prompt": prompt}
    return {"order_id": None, "inferred": False, "prompt": None}


def _inferred_prefix(order_id: str, language_style: str) -> str:
    return choose_text(
        language_style,
        f"You are referring to Order #{order_id}. Here is the latest update:",
        f"Aap Order #{order_id} ki baat kar rahe hain. Main latest update share karta hoon:",
    )


def _count_recent_failures(order_id: Optional[str], intents: List[str], limit: int = 25) -> int:
    if not order_id:
        return 0
    failures = 0
    for log in get_recent_chat_logs(limit=limit):
        if (log.get("order_id") or "") != order_id:
            continue
        if (log.get("intent") or "").upper() not in intents:
            continue
        response_text = (log.get("agent_response") or "").lower()
        if any(marker in response_text for marker in _FAILURE_MARKERS):
            failures += 1
    return failures


def _is_refund_sla_breached(order: Dict[str, Any]) -> bool:
    payment_status = (order.get("payment_status") or "").lower()
    if payment_status != "refund_initiated":
        return False
    started_on = order.get("refund_initiated_at")
    if not started_on:
        return False
    try:
        started_date = datetime.strptime(started_on, "%Y-%m-%d").date()
    except ValueError:
        return False
    return (date.today() - started_date).days > _REFUND_SLA_DAYS


def _create_priority_escalation(
    language_style: str,
    order_id: Optional[str],
    reason: str,
    preface: str,
    sentiment: str,
) -> Dict[str, Any]:
    ticket_id = create_ticket(
        order_id,
        f"Priority escalation requested. Reason: {reason}",
        priority="high",
        escalation_reason=reason,
    )
    body = choose_text(
        language_style,
        (
            f"{preface} I am escalating this to our senior support team for faster resolution. "
            f"Priority ticket ID: {ticket_id}. "
            f"Please share a contact number for a callback. Expected response time: within {_ESCALATION_RESPONSE_HOURS} hours."
        ),
        (
            f"{preface} Main is issue ko fast resolution ke liye senior support team ko escalate kar raha hoon. "
            f"Priority ticket ID: {ticket_id}. "
            f"Callback ke liye please contact number share karein. Expected response time: {_ESCALATION_RESPONSE_HOURS} ghante ke andar."
        ),
    )
    return _result(
        _with_sentiment_ack(body, sentiment, language_style),
        pending_intent=_build_pending_intent(SUPPORT_CONTACT, order_id),
    )


def _build_recent_orders_response(order: Dict[str, Any], language_style: str) -> str:
    user_name = order["user_name"]
    recent_orders = get_recent_orders_for_user(user_name, limit=5)
    if not recent_orders:
        recent_orders = get_recent_orders(limit=5)
        if not recent_orders:
            return choose_text(
                language_style,
                "I could not find recent orders right now.",
                "Abhi recent orders nahi mil rahe hain.",
            )
        lead = choose_text(
            language_style,
            "I found these recent orders in our system:",
            "System me ye recent orders mile hain:",
        )
    else:
        lead = choose_text(
            language_style,
            f"Here are your recent orders, {user_name}:",
            f"{user_name}, aapke recent orders ye hain:",
        )

    lines = [lead]
    for item in recent_orders:
        lines.append(
            choose_text(
                language_style,
                (
                    f"- Order #{item['order_id']} ({item.get('product_name') or 'Product'}): "
                    f"{_format_status(item.get('status'))}, "
                    f"payment {_format_payment_status(item.get('payment_status'))}, "
                    f"ordered on {_format_date(item.get('ordered_at'))}."
                ),
                (
                    f"- Order #{item['order_id']} ({item.get('product_name') or 'Product'}): "
                    f"status {_format_status(item.get('status'))}, "
                    f"payment {_format_payment_status(item.get('payment_status'))}, "
                    f"order date {_format_date(item.get('ordered_at'))}."
                ),
            )
        )
    return "\n".join(lines)


def _build_recent_orders_for_name_response(name_value: str, language_style: str) -> str:
    rows = get_orders_for_name_lookup(name_value, limit=5)
    if not rows:
        return choose_text(
            language_style,
            f"I could not find recent orders under the name '{name_value}'.",
            f"'{name_value}' name par recent orders nahi mile.",
        )

    lead = choose_text(
        language_style,
        f"Here are recent orders for '{name_value}':",
        f"'{name_value}' ke recent orders ye hain:",
    )
    lines = [lead]
    for item in rows[:5]:
        lines.append(
            choose_text(
                language_style,
                (
                    f"- Order #{item['order_id']} ({item.get('product_name') or 'Product'}): "
                    f"{_format_status(item.get('status'))}, "
                    f"payment {_format_payment_status(item.get('payment_status'))}, "
                    f"ordered on {_format_date(item.get('ordered_at'))}."
                ),
                (
                    f"- Order #{item['order_id']} ({item.get('product_name') or 'Product'}): "
                    f"status {_format_status(item.get('status'))}, "
                    f"payment {_format_payment_status(item.get('payment_status'))}, "
                    f"order date {_format_date(item.get('ordered_at'))}."
                ),
            )
        )
    return "\n".join(lines)


def build_order_id_prompt(intent: str, language_style: str) -> str:
    if intent == CHECK_STATUS:
        return choose_text(
            language_style,
            (
                "Please share your order ID to check the status. "
                "If you do not remember it, say: 'I don't remember my order ID'."
            ),
            (
                "Status check karne ke liye please apna order ID share karein. "
                "Agar order ID yaad nahi hai to likhein: 'I don't remember my order ID'."
            ),
        )
    if intent == CANCEL_ORDER:
        return choose_text(
            language_style,
            "Please share your order ID so I can proceed with cancellation.",
            "Cancellation continue karne ke liye please apna order ID share karein.",
        )
    if intent == DELIVERY_ETA:
        return choose_text(
            language_style,
            "Please share your order ID to check the expected delivery timeline.",
            "Expected delivery check karne ke liye please apna order ID share karein.",
        )
    if intent == REFUND_REQUEST:
        return choose_text(
            language_style,
            "Please share your order ID to start the return/refund process.",
            "Return/refund process start karne ke liye please apna order ID share karein.",
        )
    if intent == RECENT_ORDERS:
        return choose_text(
            language_style,
            (
                "Please share any one of your order IDs so I can fetch your recent orders. "
                "If you do not remember it, say: 'I don't remember my order ID'."
            ),
            (
                "Aapke recent orders nikalne ke liye please apna koi bhi ek order ID share karein. "
                "Agar order ID yaad nahi hai to likhein: 'I don't remember my order ID'."
            ),
        )
    return choose_text(
        language_style,
        "Please share your order ID.",
        "Please apna order ID share karein.",
    )


def handle_user_request(
    intent: str,
    order_id: Optional[str],
    language_style: str,
    message: str,
) -> Dict[str, Any]:
    sentiment = detect_sentiment(message)
    order_context = _resolve_order_reference(intent, order_id, message, language_style)
    resolved_order_id = order_context["order_id"]
    inferred_from_context = bool(order_context["inferred"])
    disambiguation_prompt = order_context["prompt"]

    if intent == GREETING:
        recent_logs = get_recent_chat_logs(limit=1)
        if recent_logs and (recent_logs[0].get("intent") or "").upper() == GREETING:
            return _result(
                choose_text(
                    language_style,
                    (
                        "Hello again. I can help with order status, cancellation, return/refund, "
                        "exchange, or customer support. How would you like to proceed?"
                    ),
                    (
                        "Hello again. Main order status, cancellation, return/refund, "
                        "exchange, ya customer support me help kar sakta hoon. Aap kis cheez me help chahte hain?"
                    ),
                )
            )
        return _result(
            choose_text(
                language_style,
                "Hello! How may I assist you today?",
                "Hello! Main aaj aapki kaise madad kar sakta hoon?",
            )
        )

    if intent == THANKS:
        return _result(
            choose_text(
                language_style,
                "You're welcome. Happy to help.",
                "Aapka welcome hai. Khushi hui madad karke.",
            )
        )

    if intent == CHECK_STATUS:
        if not resolved_order_id:
            prompt = disambiguation_prompt or build_order_id_prompt(intent, language_style)
            return _result(
                _with_sentiment_ack(prompt, sentiment, language_style),
                needs_order_id=True,
                pending_intent=CHECK_STATUS,
            )
        order = get_order(resolved_order_id)
        if not order:
            return _result(_order_not_found_text(resolved_order_id, language_style))

        status = (order.get("status") or "").lower()
        payment_status = (order.get("payment_status") or "").lower()
        if status == "cancelled" and payment_status == "refund_initiated" and _is_refund_sla_breached(order):
            preface = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} is cancelled and refund is still in progress beyond the expected SLA."
                ),
                (
                    f"Order {resolved_order_id} cancel hai aur refund expected SLA se zyada delay ho raha hai."
                ),
            )
            return _create_priority_escalation(
                language_style,
                resolved_order_id,
                reason="refund_sla_breach",
                preface=preface,
                sentiment=sentiment,
            )

        if status == "cancelled":
            if payment_status == "refund_initiated":
                response_text = choose_text(
                    language_style,
                    (
                        f"Order {resolved_order_id} for {order['user_name']} is cancelled. "
                        "Refund has been initiated and will be processed in 3-5 business days."
                    ),
                    (
                        f"Order {resolved_order_id} ({order['user_name']}) cancel ho chuka hai. "
                        "Refund initiate ho gaya hai aur 3-5 business days me process ho jayega."
                    ),
                )
            else:
                response_text = choose_text(
                    language_style,
                    f"Order {resolved_order_id} for {order['user_name']} is cancelled.",
                    f"Order {resolved_order_id} ({order['user_name']}) cancel ho chuka hai.",
                )
        elif status == "return_requested":
            response_text = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} for {order['user_name']} is currently in return/refund processing. "
                    f"Payment status is {_format_payment_status(order.get('payment_status'))}."
                ),
                (
                    f"Order {resolved_order_id} ({order['user_name']}) return/refund process me hai. "
                    f"Payment status {_format_payment_status(order.get('payment_status'))} hai."
                ),
            )
        else:
            response_text = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} for {order['user_name']} is currently "
                    f"{_format_status(order.get('status'))}. "
                    f"Payment status is {_format_payment_status(order.get('payment_status'))}."
                ),
                (
                    f"Order {resolved_order_id} ({order['user_name']}) ka current status "
                    f"{_format_status(order.get('status'))} hai. "
                    f"Payment status {_format_payment_status(order.get('payment_status'))} hai."
                ),
            )

        if inferred_from_context:
            response_text = f"{_inferred_prefix(resolved_order_id, language_style)}\n{response_text}"
        return _result(_with_sentiment_ack(response_text, sentiment, language_style))

    if intent == RECENT_ORDERS:
        if resolved_order_id:
            order = get_order(resolved_order_id)
            if not order:
                return _result(_order_not_found_text(resolved_order_id, language_style))
            return _result(_with_sentiment_ack(_build_recent_orders_response(order, language_style), sentiment, language_style))

        if _user_does_not_remember_order_id(message):
            question = choose_text(
                language_style,
                "No problem. Please enter your name so I can fetch your order history.",
                "Koi problem nahi. Please apna naam enter karein, main aapki order history nikal deta hoon.",
            )
            return _result(
                _with_sentiment_ack(question, sentiment, language_style),
                pending_intent=LOOKUP_RECENT_ORDERS_BY_NAME,
            )

        recent_order_ids = _recent_context_order_ids(limit=4)
        if recent_order_ids:
            latest_order = get_order(recent_order_ids[0])
            if latest_order:
                return _result(_with_sentiment_ack(_build_recent_orders_response(latest_order, language_style), sentiment, language_style))

        prompt = build_order_id_prompt(intent, language_style)
        return _result(
            _with_sentiment_ack(prompt, sentiment, language_style),
            needs_order_id=True,
            pending_intent=RECENT_ORDERS,
        )

    if intent == LOOKUP_RECENT_ORDERS_BY_NAME:
        name_value = _extract_name_value(message)
        if not name_value:
            question = choose_text(
                language_style,
                "Please enter your name using letters only (for example: Nitish).",
                "Please apna naam letters me enter karein (example: Nitish).",
            )
            return _result(
                _with_sentiment_ack(question, sentiment, language_style),
                pending_intent=LOOKUP_RECENT_ORDERS_BY_NAME,
            )
        response_text = _build_recent_orders_for_name_response(name_value, language_style)
        return _result(_with_sentiment_ack(response_text, sentiment, language_style))

    if intent == CANCEL_ORDER:
        if not resolved_order_id:
            if _user_does_not_remember_order_id(message):
                question = choose_text(
                    language_style,
                    "No problem. Please enter your name so I can find your recent orders.",
                    "Koi problem nahi. Please apna naam enter karein, main aapke recent orders nikal deta hoon.",
                )
                return _result(
                    _with_sentiment_ack(question, sentiment, language_style),
                    pending_intent=LOOKUP_ORDER_BY_NAME,
                )
            prompt = build_order_id_prompt(intent, language_style)
            return _result(
                _with_sentiment_ack(prompt, sentiment, language_style),
                needs_order_id=True,
                pending_intent=CANCEL_ORDER,
            )
        order = get_order(resolved_order_id)
        if not order:
            return _result(_order_not_found_text(resolved_order_id, language_style))

        status = (order.get("status") or "").lower()
        can_cancel = (order.get("can_cancel") or "").lower()
        if status == "delivered":
            reason_text = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} is already delivered, so cancellation is no longer available. "
                    "You may request return/refund if eligible, or apply for exchange."
                ),
                (
                    f"Order {resolved_order_id} already delivered hai, isliye cancellation available nahi hai. "
                    "Aap eligible hone par return/refund request kar sakte hain, ya exchange apply kar sakte hain."
                ),
            )
            retry_failures = _count_recent_failures(resolved_order_id, [CANCEL_ORDER, CANCEL_REASON])
            if retry_failures >= 1 or sentiment == ANGRY:
                return _create_priority_escalation(
                    language_style,
                    resolved_order_id,
                    reason="cancellation_failed_multiple_times",
                    preface=reason_text,
                    sentiment=sentiment,
                )
            response_text = f"{reason_text} {_support_offer(language_style)}"
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        if status == "cancelled":
            response_text = choose_text(
                language_style,
                f"Order {resolved_order_id} is already cancelled.",
                f"Order {resolved_order_id} pehle se cancel hai.",
            )
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        if can_cancel != "yes":
            if status == "return_requested":
                reason_text = choose_text(
                    language_style,
                    (
                        f"Order {resolved_order_id} cannot be cancelled because a return/refund request is already in progress."
                    ),
                    (
                        f"Order {resolved_order_id} cancel nahi ho sakta kyunki return/refund request already process me hai."
                    ),
                )
            else:
                reason_text = choose_text(
                    language_style,
                    (
                        f"Order {resolved_order_id} is currently in {_format_status(status)} stage, "
                        "so cancellation is not available at this point."
                    ),
                    (
                        f"Order {resolved_order_id} abhi {_format_status(status)} stage me hai, "
                        "is stage par cancellation available nahi hai."
                    ),
                )

            retry_failures = _count_recent_failures(resolved_order_id, [CANCEL_ORDER, CANCEL_REASON])
            if retry_failures >= 1 or sentiment == ANGRY:
                return _create_priority_escalation(
                    language_style,
                    resolved_order_id,
                    reason="cancellation_failed_multiple_times",
                    preface=reason_text,
                    sentiment=sentiment,
                )
            response_text = f"{reason_text} {_support_offer(language_style)}"
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        question = choose_text(
            language_style,
            (
                f"Before I cancel order {resolved_order_id}, may I know the reason for cancellation?"
            ),
            (
                f"Order {resolved_order_id} cancel karne se pehle, please cancellation ka reason batayein."
            ),
        )
        return _result(
            _with_sentiment_ack(question, sentiment, language_style),
            pending_intent=_build_pending_intent(CANCEL_REASON, resolved_order_id),
        )

    if intent == LOOKUP_ORDER_BY_NAME:
        name_value = _extract_name_value(message)
        if not name_value:
            question = choose_text(
                language_style,
                "Please enter your name using letters only (for example: Nitish).",
                "Please apna naam letters me enter karein (example: Nitish).",
            )
            return _result(
                _with_sentiment_ack(question, sentiment, language_style),
                pending_intent=LOOKUP_ORDER_BY_NAME,
            )

        orders = _orders_for_cancel_name_lookup(name_value)
        response_text = _build_name_lookup_orders_response(name_value, orders, language_style)
        if not orders:
            return _result(_with_sentiment_ack(f"{response_text} {_support_offer(language_style)}", sentiment, language_style))
        return _result(
            _with_sentiment_ack(response_text, sentiment, language_style),
            needs_order_id=True,
            pending_intent=CANCEL_ORDER,
        )

    if intent == CANCEL_REASON:
        if not resolved_order_id:
            prompt = disambiguation_prompt or build_order_id_prompt(CANCEL_ORDER, language_style)
            return _result(
                _with_sentiment_ack(prompt, sentiment, language_style),
                needs_order_id=True,
                pending_intent=CANCEL_ORDER,
            )
        if _is_reason_too_short(message):
            question = choose_text(
                language_style,
                "Please share a little more detail so I can process your cancellation request.",
                "Please thoda aur detail me reason share karein, taaki cancellation process ho sake.",
            )
            return _result(
                _with_sentiment_ack(question, sentiment, language_style),
                pending_intent=_build_pending_intent(CANCEL_REASON, resolved_order_id),
            )

        outcome = cancel_order(resolved_order_id, message.strip())
        if not outcome.get("success"):
            if outcome.get("error") == "not_found":
                return _result(_order_not_found_text(resolved_order_id, language_style))
            status = (outcome.get("status") or "").lower()
            if status == "return_requested":
                reason_text = choose_text(
                    language_style,
                    (
                        f"Order {resolved_order_id} cannot be cancelled because a return/refund request is already in progress."
                    ),
                    (
                        f"Order {resolved_order_id} cancel nahi ho sakta kyunki return/refund request already process me hai."
                    ),
                )
            elif status == "delivered":
                reason_text = choose_text(
                    language_style,
                    (
                        f"Order {resolved_order_id} is already delivered, so cancellation is no longer available. "
                        "You may request return/refund if eligible, or apply for exchange."
                    ),
                    (
                        f"Order {resolved_order_id} already delivered hai, isliye cancellation available nahi hai. "
                        "Aap eligible hone par return/refund request kar sakte hain, ya exchange apply kar sakte hain."
                    ),
                )
            else:
                reason_text = choose_text(
                    language_style,
                    (
                        f"Order {resolved_order_id} cannot be cancelled in the current stage ({_format_status(status)})."
                    ),
                    (
                        f"Order {resolved_order_id} current stage ({_format_status(status)}) me cancel nahi ho sakta."
                    ),
                )
            retry_failures = _count_recent_failures(resolved_order_id, [CANCEL_ORDER, CANCEL_REASON])
            if retry_failures >= 1 or sentiment == ANGRY:
                return _create_priority_escalation(
                    language_style,
                    resolved_order_id,
                    reason="cancellation_failed_multiple_times",
                    preface=reason_text,
                    sentiment=sentiment,
                )
            response_text = f"{reason_text} {_support_offer(language_style)}"
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        ticket_id = outcome.get("ticket_id")
        if outcome.get("refund_initiated"):
            response_text = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} has been cancelled successfully. "
                    f"Reason recorded and ticket {ticket_id} created. "
                    "Refund has been initiated and will be processed in 3-5 business days."
                ),
                (
                    f"Order {resolved_order_id} successfully cancel ho gaya hai. "
                    f"Reason record ho gaya aur ticket {ticket_id} create ho gaya hai. "
                    "Refund initiate ho gaya hai aur 3-5 business days me process ho jayega."
                ),
            )
        else:
            response_text = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} has been cancelled successfully. "
                    f"Reason recorded and ticket {ticket_id} created."
                ),
                (
                    f"Order {resolved_order_id} successfully cancel ho gaya hai. "
                    f"Reason record ho gaya aur ticket {ticket_id} create ho gaya hai."
                ),
            )
        return _result(_with_sentiment_ack(response_text, sentiment, language_style))

    if intent == DELIVERY_ETA:
        if not resolved_order_id:
            prompt = disambiguation_prompt or build_order_id_prompt(intent, language_style)
            return _result(
                _with_sentiment_ack(prompt, sentiment, language_style),
                needs_order_id=True,
                pending_intent=DELIVERY_ETA,
            )
        order = get_order(resolved_order_id)
        if not order:
            return _result(_order_not_found_text(resolved_order_id, language_style))

        status = (order.get("status") or "").lower()
        eta = order.get("expected_delivery") or "not available"
        if status == "delivered":
            response_text = choose_text(
                language_style,
                f"Order {resolved_order_id} is already delivered on {eta}.",
                f"Order {resolved_order_id} already {eta} ko deliver ho chuka hai.",
            )
        elif status == "cancelled":
            response_text = choose_text(
                language_style,
                f"Order {resolved_order_id} is cancelled, so delivery is not applicable.",
                f"Order {resolved_order_id} cancel ho chuka hai, isliye delivery applicable nahi hai.",
            )
        else:
            response_text = choose_text(
                language_style,
                f"Order {resolved_order_id} is expected to be delivered by {eta}.",
                f"Order {resolved_order_id} ka expected delivery time {eta} tak hai.",
            )

        if inferred_from_context:
            response_text = f"{_inferred_prefix(resolved_order_id, language_style)}\n{response_text}"
        return _result(_with_sentiment_ack(response_text, sentiment, language_style))

    if intent == REFUND_POLICY:
        policy = get_refund_policy()
        if not policy:
            return _result(
                choose_text(
                    language_style,
                    "Refund policy is currently unavailable.",
                    "Refund policy abhi available nahi hai.",
                )
            )
        return _result(policy)

    if intent == REFUND_REQUEST:
        if not resolved_order_id:
            prompt = disambiguation_prompt or build_order_id_prompt(intent, language_style)
            return _result(
                _with_sentiment_ack(prompt, sentiment, language_style),
                needs_order_id=True,
                pending_intent=REFUND_REQUEST,
            )
        order = get_order(resolved_order_id)
        if not order:
            return _result(_order_not_found_text(resolved_order_id, language_style))

        status = (order.get("status") or "").lower()
        can_refund = (order.get("can_refund") or "").lower()
        if status != "delivered":
            reason_text = choose_text(
                language_style,
                (
                    f"Order {resolved_order_id} is currently {_format_status(status)}. "
                    "Return/refund can be requested after delivery."
                ),
                (
                    f"Order {resolved_order_id} abhi {_format_status(status)} stage me hai. "
                    "Return/refund request delivery ke baad ki ja sakti hai."
                ),
            )
            retry_failures = _count_recent_failures(resolved_order_id, [REFUND_REQUEST, RETURN_REASON])
            if retry_failures >= 1 or sentiment == ANGRY:
                return _create_priority_escalation(
                    language_style,
                    resolved_order_id,
                    reason="refund_or_return_failed_multiple_times",
                    preface=reason_text,
                    sentiment=sentiment,
                )
            response_text = f"{reason_text} {_support_offer(language_style)}"
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        if can_refund != "yes":
            reason_text = choose_text(
                language_style,
                f"Order {resolved_order_id} is not eligible for return/refund as per policy.",
                f"Policy ke hisab se order {resolved_order_id} return/refund ke liye eligible nahi hai.",
            )
            retry_failures = _count_recent_failures(resolved_order_id, [REFUND_REQUEST, RETURN_REASON])
            if retry_failures >= 1 or sentiment == ANGRY:
                return _create_priority_escalation(
                    language_style,
                    resolved_order_id,
                    reason="refund_or_return_failed_multiple_times",
                    preface=reason_text,
                    sentiment=sentiment,
                )
            response_text = f"{reason_text} {_support_offer(language_style)}"
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        question = choose_text(
            language_style,
            f"Please share the reason for return/refund of order {resolved_order_id}.",
            f"Order {resolved_order_id} ke return/refund ke liye reason share karein.",
        )
        return _result(
            _with_sentiment_ack(question, sentiment, language_style),
            pending_intent=_build_pending_intent(RETURN_REASON, resolved_order_id),
        )

    if intent == RETURN_REASON:
        if not resolved_order_id:
            prompt = disambiguation_prompt or build_order_id_prompt(REFUND_REQUEST, language_style)
            return _result(
                _with_sentiment_ack(prompt, sentiment, language_style),
                needs_order_id=True,
                pending_intent=REFUND_REQUEST,
            )
        if _is_reason_too_short(message):
            question = choose_text(
                language_style,
                "Please provide a clear reason so I can proceed with your return/refund request.",
                "Return/refund request process karne ke liye please clear reason share karein.",
            )
            return _result(
                _with_sentiment_ack(question, sentiment, language_style),
                pending_intent=_build_pending_intent(RETURN_REASON, resolved_order_id),
            )

        outcome = create_return_or_refund_request(resolved_order_id, message.strip(), request_type="return/refund")
        if not outcome.get("success"):
            if outcome.get("error") == "not_found":
                return _result(_order_not_found_text(resolved_order_id, language_style))
            reason_text = choose_text(
                language_style,
                f"Order {resolved_order_id} is not eligible for return/refund right now.",
                f"Order {resolved_order_id} abhi return/refund ke liye eligible nahi hai.",
            )
            retry_failures = _count_recent_failures(resolved_order_id, [REFUND_REQUEST, RETURN_REASON])
            if retry_failures >= 1 or sentiment == ANGRY:
                return _create_priority_escalation(
                    language_style,
                    resolved_order_id,
                    reason="refund_or_return_failed_multiple_times",
                    preface=reason_text,
                    sentiment=sentiment,
                )
            response_text = f"{reason_text} {_support_offer(language_style)}"
            return _result(_with_sentiment_ack(response_text, sentiment, language_style))

        ticket_id = outcome.get("ticket_id")
        response_text = choose_text(
            language_style,
            (
                f"Return/refund request for order {resolved_order_id} has been submitted successfully. "
                f"Ticket ID: {ticket_id}. Our team will validate the request and update you shortly."
            ),
            (
                f"Order {resolved_order_id} ke liye return/refund request successfully submit ho gayi hai. "
                f"Ticket ID: {ticket_id}. Team request verify karke aapko jaldi update karegi."
            ),
        )
        return _result(_with_sentiment_ack(response_text, sentiment, language_style))

    if intent == EXCHANGE_REQUEST:
        response_text = choose_text(
            language_style,
            (
                "To exchange a product, please open the app, go to Order Details, "
                "select the product or variant you want, and click 'Apply for Exchange'."
            ),
            (
                "Product exchange ke liye app open karein, Order Details me jaayein, "
                "jo product ya variant chahiye wo select karein, aur 'Apply for Exchange' par click karein."
            ),
        )
        return _result(_with_sentiment_ack(response_text, sentiment, language_style))

    if intent == HUMAN_SUPPORT:
        ticket_id = create_ticket(
            resolved_order_id,
            "Priority escalation requested by customer",
            priority="high",
            escalation_reason="explicit_support_request",
        )
        response_text = choose_text(
            language_style,
            (
                f"I have created a priority support ticket (ID: {ticket_id}). "
                f"Please share your contact number for a callback. Expected response time: within {_ESCALATION_RESPONSE_HOURS} hours."
            ),
            (
                f"Priority support ticket create ho gaya hai (ID: {ticket_id}). "
                f"Callback ke liye please apna contact number share karein. Expected response time: {_ESCALATION_RESPONSE_HOURS} ghante ke andar."
            ),
        )
        return _result(
            _with_sentiment_ack(response_text, sentiment, language_style),
            pending_intent=_build_pending_intent(SUPPORT_CONTACT, resolved_order_id),
        )

    if intent == SUPPORT_CONTACT:
        contact_number = _extract_contact_number(message)
        if not contact_number:
            question = choose_text(
                language_style,
                "Please enter a valid contact number with country code if applicable.",
                "Please valid contact number enter karein, zarurat ho to country code ke saath.",
            )
            return _result(
                _with_sentiment_ack(question, sentiment, language_style),
                pending_intent=_build_pending_intent(SUPPORT_CONTACT, resolved_order_id),
            )

        open_ticket = get_latest_open_ticket_without_contact(resolved_order_id)
        if open_ticket:
            update_ticket_contact(int(open_ticket["ticket_id"]), contact_number)
            ticket_id = int(open_ticket["ticket_id"])
        else:
            ticket_id = create_ticket(
                resolved_order_id,
                "Customer requested support callback",
                contact_number=contact_number,
                priority="high",
                escalation_reason="callback_requested",
            )

        response_text = choose_text(
            language_style,
            (
                f"Thank you. Your callback request has been registered under ticket ID {ticket_id}. "
                f"Our customer support team will contact you within {_ESCALATION_RESPONSE_HOURS} hours."
            ),
            (
                f"Thank you. Aapka callback request ticket ID {ticket_id} ke saath register ho gaya hai. "
                f"Customer support team aapse {_ESCALATION_RESPONSE_HOURS} ghante ke andar contact karegi."
            ),
        )
        return _result(response_text)

    fallback = choose_text(
        language_style,
        (
            "I am not fully sure about this request yet. "
            "Please ask about order status, cancellation, return/refund, exchange, or customer support."
        ),
        (
            "Main is request ko abhi fully map nahi kar pa raha hoon. "
            "Aap order status, cancellation, return/refund, exchange, ya customer support ke baare me puch sakte hain."
        ),
    )
    return _result(_with_sentiment_ack(fallback, sentiment, language_style))
