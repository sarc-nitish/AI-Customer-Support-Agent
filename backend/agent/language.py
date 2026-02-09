import re

ENGLISH = "english"
HINGLISH = "hinglish"

_HINGLISH_MARKERS = {
    "aap",
    "apko",
    "mera",
    "meri",
    "mujhe",
    "muje",
    "main",
    "mai",
    "kya",
    "kab",
    "tak",
    "kaise",
    "nahi",
    "nhi",
    "chahiye",
    "chaiye",
    "kr",
    "karo",
    "kar",
    "hoga",
    "hogi",
    "hai",
    "ho",
    "se",
    "please",
}


def detect_language_style(message: str) -> str:
    if re.search(r"[\u0900-\u097F]", message):
        return HINGLISH

    tokens = re.findall(r"[a-zA-Z']+", message.lower())
    if not tokens:
        return ENGLISH

    hits = sum(1 for token in tokens if token in _HINGLISH_MARKERS)
    if hits >= 2:
        return HINGLISH
    if hits == 1 and len(tokens) <= 6:
        return HINGLISH
    return ENGLISH


def choose_text(style: str, english_text: str, hinglish_text: str) -> str:
    return hinglish_text if style == HINGLISH else english_text
