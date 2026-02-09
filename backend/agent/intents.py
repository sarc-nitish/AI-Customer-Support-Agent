import re
from typing import Optional


CHECK_STATUS = "CHECK_STATUS"
CANCEL_ORDER = "CANCEL_ORDER"
DELIVERY_ETA = "DELIVERY_ETA"
REFUND_POLICY = "REFUND_POLICY"
REFUND_REQUEST = "REFUND_REQUEST"
HUMAN_SUPPORT = "HUMAN_SUPPORT"
GREETING = "GREETING"
WHY_FOLLOWUP = "WHY_FOLLOWUP"
UNKNOWN = "UNKNOWN"


def detect_intent(message: str) -> str:
    text = message.lower().strip()
    if not text:
        return UNKNOWN
    tokens = re.findall(r"[a-zA-Z']+", text)
    token_set = set(tokens)

    greeting_tokens = {"hello", "hi", "hey", "hlo", "namaste", "hola"}
    if tokens and token_set.issubset(greeting_tokens):
        return GREETING

    if len(tokens) <= 4 and token_set.intersection({"why", "kyu", "kyun", "kyo", "kyon"}):
        return WHY_FOLLOWUP

    if any(keyword in text for keyword in ("customer support", "customer care", "human support", "agent support")):
        return HUMAN_SUPPORT
    if "costume supput" in text or "custome support" in text:
        return HUMAN_SUPPORT

    if "cancel" in text or "cancle" in text:
        return CANCEL_ORDER

    if any(keyword in text for keyword in ("order status", "track order", "tracking", "ststus", "stats")):
        return CHECK_STATUS
    if "status" in text and "delivery" not in text:
        return CHECK_STATUS

    if any(keyword in text for keyword in ("delivery", "deliver", "deleverd", "delievery", "eta", "arrive")):
        if any(keyword in text for keyword in ("kab", "when", "by when", "tak", "kahan", "where")):
            return DELIVERY_ETA
        if "status" not in text:
            return DELIVERY_ETA

    if "refund policy" in text or "return policy" in text:
        return REFUND_POLICY
    if "refund" in text:
        if any(keyword in text for keyword in ("request", "initiate", "my order", "for order")):
            return REFUND_REQUEST
        return REFUND_POLICY
    return UNKNOWN


def needs_order_id(intent: str) -> bool:
    return intent in {CHECK_STATUS, CANCEL_ORDER, REFUND_REQUEST, DELIVERY_ETA}


def normalize_order_id(order_id: Optional[str]) -> Optional[str]:
    if order_id is None:
        return None
    cleaned = order_id.strip()
    return cleaned if cleaned else None


def extract_order_id(message: str) -> Optional[str]:
    match = re.search(r"\b\d{4,12}\b", message)
    if not match:
        return None
    return match.group(0)
