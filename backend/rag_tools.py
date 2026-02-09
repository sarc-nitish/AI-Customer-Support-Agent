import base64
from io import BytesIO
from typing import Optional, Tuple


def _read_pdf(data: bytes) -> Tuple[str, str]:
    try:
        from pypdf import PdfReader
    except Exception:
        return "", "PDF parsing requires pypdf."
    try:
        reader = PdfReader(BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(pages).strip()
        return text, "" if text else "No readable text found in PDF."
    except Exception:
        return "", "Failed to read PDF content."


def _read_image(data: bytes) -> Tuple[str, str]:
    try:
        from PIL import Image
        import pytesseract
    except Exception:
        return "", "Image OCR requires pillow and pytesseract."
    try:
        image = Image.open(BytesIO(data))
        text = pytesseract.image_to_string(image).strip()
        return text, "" if text else "No readable text found in image."
    except Exception:
        return "", "Failed to read image content."


def extract_text_from_upload(
    file_base64: Optional[str],
    file_name: Optional[str],
    file_type: Optional[str],
) -> Tuple[str, str]:
    if not file_base64:
        return "", ""
    try:
        data = base64.b64decode(file_base64, validate=True)
    except Exception:
        return "", "Invalid attachment encoding."

    name = (file_name or "").lower()
    ftype = (file_type or "").lower()
    if ftype == "application/pdf" or name.endswith(".pdf"):
        return _read_pdf(data)
    if ftype.startswith("image/") or name.endswith((".png", ".jpg", ".jpeg")):
        return _read_image(data)
    return "", "Unsupported attachment type."
