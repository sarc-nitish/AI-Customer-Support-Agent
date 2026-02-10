import re

ANGRY = "angry"
NEUTRAL = "neutral"
POLITE = "polite"

_ANGRY_MARKERS = {
    "angry",
    "frustrated",
    "frustrating",
    "worst",
    "useless",
    "very bad",
    "so bad",
    "bad service",
    "pathetic",
    "bekaar",
    "bakwas",
    "ghatiya",
    "fed up",
    "not working",
    "nahi ho raha",
    "nhi ho raha",
    "not satisfied",
    "satisfied nhi",
    "satisfied nahi",
}
_ANGRY_EMOJIS = {"😡", "😠", "🤬", "😤", "😾", "💢"}

_POLITE_MARKERS = {
    "thanks",
    "thank you",
    "thx",
    "appreciate",
    "helpful",
    "great",
    "awesome",
    "shukriya",
    "dhanyavad",
}


def detect_sentiment(message: str) -> str:
    text = message.lower().strip()
    if not text:
        return NEUTRAL

    if any(emoji in message for emoji in _ANGRY_EMOJIS):
        return ANGRY

    if "fast service" in text and any(marker in text for marker in ("wah", "abhi tak", "10 din", "late", "delay")):
        return ANGRY

    for marker in _ANGRY_MARKERS:
        if marker in text:
            return ANGRY

    tokens = set(re.findall(r"[a-zA-Z']+", text))
    if tokens.intersection(_POLITE_MARKERS):
        return POLITE
    for marker in _POLITE_MARKERS:
        if marker in text:
            return POLITE
    return NEUTRAL
