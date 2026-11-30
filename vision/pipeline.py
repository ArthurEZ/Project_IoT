"""Shared vision pipeline: EasyOCR reads the label (rubric 7.1), Gemini captions the photo (rubric 7.2).

Used by vision_service.py (live, over MQTT) and evaluate.py (offline test set).
"""
import base64, json, os, re, time

OWNER_KEYWORDS = [k for k in os.environ.get("OWNER_KEYWORDS", "").split(",") if k.strip()]
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
_reader = None


def normalise(text: str) -> str:
    return re.sub(r"\s+", "", text).upper()


def matches_owner(ocr_text: str, keywords=None) -> bool:
    """True when any owner keyword appears in the OCR text, ignoring case and spacing."""
    text = normalise(ocr_text)
    return any(normalise(k) in text for k in (keywords or OWNER_KEYWORDS) if normalise(k))


def reader():
    global _reader
    if _reader is None:
        import easyocr  # slow import (PyTorch); only load when needed
        _reader = easyocr.Reader(["th", "en"], gpu=False)
    return _reader


def ocr(jpeg: bytes) -> str:
    return " ".join(reader().readtext(jpeg, detail=0))


def gemini(jpeg: bytes) -> dict:
    """Ask Gemini for a caption and whether the photo shows a parcel. Returns {} when unavailable."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return {}
    import requests
    body = {
        "contents": [{"parts": [
            {"text": 'Describe this delivery photo for the box owner. Reply as JSON: {"is_parcel": true|false, "caption": "<one short sentence>"}'},
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}},
        ]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
                          headers={"x-goog-api-key": key}, json=body, timeout=20)
        r.raise_for_status()
        return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    except Exception as e:  # the lock must keep working without the AI service
        print("gemini failed:", e)
        return {}


def analyse(jpeg: bytes, use_ai: bool = True) -> dict:
    t0 = time.perf_counter()
    text = ocr(jpeg)
    t1 = time.perf_counter()
    ai = gemini(jpeg) if use_ai else {}
    t2 = time.perf_counter()
    return {
        "match": int(matches_owner(text)),
        "is_parcel": int(ai["is_parcel"]) if "is_parcel" in ai else -1,
        "ocr_text": text,
        "caption": ai.get("caption", ""),
        "ocr_ms": round((t1 - t0) * 1000),
        "ai_ms": round((t2 - t1) * 1000),
    }
