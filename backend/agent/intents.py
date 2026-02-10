import re
from typing import Optional


CHECK_STATUS = "CHECK_STATUS"
CANCEL_ORDER = "CANCEL_ORDER"
DELIVERY_ETA = "DELIVERY_ETA"
REFUND_POLICY = "REFUND_POLICY"
REFUND_REQUEST = "REFUND_REQUEST"
RECENT_ORDERS = "RECENT_ORDERS"
EXCHANGE_REQUEST = "EXCHANGE_REQUEST"
HUMAN_SUPPORT = "HUMAN_SUPPORT"
GREETING = "GREETING"
THANKS = "THANKS"
WHY_FOLLOWUP = "WHY_FOLLOWUP"
CANCEL_REASON = "CANCEL_REASON"
LOOKUP_ORDER_BY_NAME = "LOOKUP_ORDER_BY_NAME"
RETURN_REASON = "RETURN_REASON"
SUPPORT_CONTACT = "SUPPORT_CONTACT"
LOOKUP_RECENT_ORDERS_BY_NAME = "LOOKUP_RECENT_ORDERS_BY_NAME"
UNKNOWN = "UNKNOWN"


_THANKS_MARKERS = (
    "thanks",
    "thank",
    "thank you",
    "thankyou",
    "thank u",
    "thanku",
    "thankuu",
    "thx",
    "thanx",
    "thnks",
    "tnx",
    "thaks",
    "thaku",
    "shukriya",
    "dhanyavad",
)
_CANCEL_MARKERS = ("cancel", "cancle", "cncl", "cncel", "cacel")
_STATUS_MARKERS = (
    "order status",
    "track order",
    "tracking",
    "ststus",
    "staus",
    "stats",
    "statsu",
    "sttaus",
    "ordre stats",
    "order stats",
    "order stat",
)
_DELIVERY_MARKERS = (
    "delivery",
    "deliver",
    "deleverd",
    "delievery",
    "eta",
    "arrive",
    "late",
    "delay",
    "delayed",
)
_CANCEL_NEGATION_MARKERS = (
    "do not want to cancel",
    "don't want to cancel",
    "dont want to cancel",
    "not cancel",
    "cancel nahi",
    "cancel nhi",
    "cancel mat",
    "mat cancel",
    "no cancel",
)


def detect_intent(message: str) -> str:
    text = message.lower().strip()
    if not text:
        return UNKNOWN
    tokens = re.findall(r"[a-zA-Z']+", text)
    token_set = set(tokens)

    greeting_tokens = {"hello", "hi", "hey", "hlo", "namaste", "hola"}
    if tokens and token_set.issubset(greeting_tokens):
        return GREETING

    if len(tokens) <= 6 and any(marker in text for marker in _THANKS_MARKERS):
        return THANKS

    why_markers = {"why", "kyu", "kyun", "kyo", "kyon", "ku"}
    if len(tokens) <= 4 and token_set.intersection(why_markers):
        return WHY_FOLLOWUP
    if token_set.intersection(why_markers) and any(
        phrase in text
        for phrase in ("why not", "nahi ho", "nhi ho", "cannot", "can't", "not possible")
    ):
        return WHY_FOLLOWUP

    if any(
        keyword in text
        for keyword in (
            "customer support",
            "customer care",
            "human support",
            "agent support",
            "costumer support",
            "costmer support",
            "costumer se baat",
            "costumer se bat",
            "costmer se baat",
            "costmer se bat",
            "customer se baat",
            "customer se bat",
            "support se baat",
            "support se bat",
            "agent se baat",
            "agent se bat",
            "support se connect",
            "connect to support",
            "call me",
            "callback",
            "call back",
            "talk to human",
            "talk to support",
            "speak to support",
            "talk to agent",
            "connect support",
            "not satisfied",
            "not happy with",
            "customer service",
            "support se baat karna",
            "support se bat krna",
        )
    ):
        return HUMAN_SUPPORT
    if "costume supput" in text or "custome support" in text or "suppu" in text:
        return HUMAN_SUPPORT
    if (
        any(token in token_set for token in ("support", "customer", "costumer", "costmer", "custome"))
        and any(token in token_set for token in ("baat", "bat", "talk", "connect", "krna", "karna"))
    ):
        return HUMAN_SUPPORT

    if any(
        keyword in text
        for keyword in (
            "what did i order",
            "my recent order",
            "my recent orders",
            "recent order",
            "recent orders",
            "order history",
            "my order history",
            "check my order history",
            "purchase history",
            "order list",
            "my orders",
            "latest order",
            "last order",
            "maine kya order",
            "mera last order",
            "pichla order",
            "maine kya mangaya",
        )
    ):
        return RECENT_ORDERS

    if any(keyword in text for keyword in ("exchange", "replacement", "replace my order")):
        return EXCHANGE_REQUEST

    has_cancel_intent = any(keyword in text for keyword in _CANCEL_MARKERS)
    has_status_query = any(keyword in text for keyword in _STATUS_MARKERS) or (
        "status" in text and "delivery" not in text
    )
    has_delivery_query = any(keyword in text for keyword in _DELIVERY_MARKERS)

    if has_cancel_intent and any(marker in text for marker in _CANCEL_NEGATION_MARKERS):
        if has_status_query:
            return CHECK_STATUS
        if has_delivery_query:
            return DELIVERY_ETA
        return UNKNOWN

    if has_cancel_intent and has_delivery_query:
        return DELIVERY_ETA

    if has_cancel_intent:
        return CANCEL_ORDER

    if has_status_query:
        return CHECK_STATUS

    if has_delivery_query:
        if any(keyword in text for keyword in ("kab", "when", "by when", "tak", "kahan", "where")):
            return DELIVERY_ETA
        if "status" not in text:
            return DELIVERY_ETA

    if "refund policy" in text or "return policy" in text:
        return REFUND_POLICY
    if any(
        keyword in text
        for keyword in (
            "refund",
            "return",
            "retuen",
            "retun",
            "rturn",
            "retur",
            "refun",
            "money back",
            "refund chahiye",
            "paisa wapas",
            "wapas",
            "wapis",
            "wapis karna",
            "wapas karna",
            "wapis lena",
            "wapas bhejna",
            "return le lo",
        )
    ):
        return REFUND_REQUEST
    if any(
        phrase in text
        for phrase in (
            "paisa kahan",
            "money where",
            "payment deducted",
            "paise kat",
            "amount deducted",
            "double deduction",
            "charged but no order",
        )
    ):
        return REFUND_REQUEST
    return UNKNOWN


def needs_order_id(intent: str) -> bool:
    return intent in {CHECK_STATUS, CANCEL_ORDER, REFUND_REQUEST, DELIVERY_ETA, RECENT_ORDERS}


def normalize_order_id(order_id: Optional[str]) -> Optional[str]:
    if order_id is None:
        return None
    cleaned = order_id.strip()
    return cleaned if cleaned else None


def extract_order_id(message: str) -> Optional[str]:
    # Typical case: contiguous digits.
    match = re.search(r"\b\d{4,12}\b", message)
    if match:
        return match.group(0)

    # Handle relaxed formats like "123 45", "12-345", "Order No: 123 45".
    relaxed = re.search(r"\b(?:\d[\s-]*){4,12}\b", message)
    if not relaxed:
        return None
    digits = re.sub(r"\D", "", relaxed.group(0))
    if 4 <= len(digits) <= 12:
        return digits
    return None


def is_indirect_order_reference(message: str) -> bool:
    text = message.lower().strip()
    if not text:
        return False
    return any(
        phrase in text
        for phrase in (
            "this order",
            "this one",
            "that order",
            "that one",
            "same order",
            "same one",
            "usi order",
            "us order",
            "jo cancel kar rahe",
            "jo return kar rahe",
            "jo refund kar rahe",
            "wo order",
            "uska status",
            "uska refund",
            "uska cancel",
        )
    )
