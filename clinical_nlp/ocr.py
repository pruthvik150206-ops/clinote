"""Read the text of a photographed clinical note (handwritten or printed) with Claude vision.

Optional: enabled only when an Anthropic credential is configured (ANTHROPIC_API_KEY on Vercel).
Claude is used *only to transcribe* the image. All clinical interpretation and every plain-language
explanation still come from the deterministic engine, so the model never invents medical advice.
Without a credential, the web page falls back to in-browser OCR (Tesseract.js) for printed notes.
"""

from __future__ import annotations

import base64
import binascii
import os
import re
from typing import Any

MODEL = os.environ.get("CLINICAL_NLP_OCR_MODEL", "claude-opus-5-5")
MAX_IMAGE_BYTES = 5 * 1024 * 1024          # Claude's per-image limit
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
NO_TEXT = "NO_TEXT_FOUND"
_DATA_URL_RE = re.compile(r"^data:(?P<mt>image/[a-z+.-]+);base64,(?P<b64>.+)$", re.S | re.I)

SYSTEM = (
    "You transcribe photographs of clinical notes, prescriptions and discharge papers, "
    "handwritten or printed, so that software can analyse them.\n"
    "Output only the text that is written in the image, in reading order, keeping the line breaks.\n"
    "Copy medicine names, doses, numbers, units and abbreviations exactly as written; do not expand, "
    "explain, translate, summarise or correct the medicine.\n"
    "If a word cannot be read, write [illegible] in its place rather than guessing.\n"
    "Ignore printed letterheads, logos, addresses, phone numbers, registration numbers and signatures "
    "unless they are part of the clinical content.\n"
    f"If the image contains no clinical text at all, output exactly {NO_TEXT}."
)


class OcrError(Exception):
    """A problem worth showing to the user (bad image, not configured, model declined)."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def available() -> bool:
    """True when the server can read handwriting (SDK installed and a credential configured)."""
    if os.environ.get("CLINICAL_NLP_OCR", "1") == "0":
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def decode_image(data_url: Any) -> tuple[str, bytes]:
    """Validate a data: URL from the browser and return (media_type, raw bytes)."""
    if not isinstance(data_url, str):
        raise OcrError("'image' must be a data URL string")
    m = _DATA_URL_RE.match(data_url.strip())
    if not m:
        raise OcrError("'image' must be a base64 data URL (data:image/...;base64,...)")
    media_type = m.group("mt").lower().replace("image/jpg", "image/jpeg")
    if media_type not in ALLOWED_TYPES:
        raise OcrError("unsupported image type; use JPEG, PNG, WebP or GIF", 415)
    try:
        raw = base64.b64decode(m.group("b64"), validate=False)
    except (binascii.Error, ValueError):
        raise OcrError("image data is not valid base64")
    if not raw:
        raise OcrError("image is empty")
    if len(raw) > MAX_IMAGE_BYTES:
        raise OcrError("image is too large (max 5 MB)", 413)
    return media_type, raw


def transcribe(media_type: str, raw: bytes, client: Any = None) -> str:
    """Return the text in the image. Raises OcrError for user-facing problems."""
    import anthropic

    client = client or anthropic.Anthropic(max_retries=2, timeout=90.0)
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "medium"},
            # Server-side fallback: if a safety classifier declines, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                                 "data": base64.standard_b64encode(raw).decode("ascii")}},
                    {"type": "text", "text": "Transcribe this clinical note."},
                ],
            }],
        )
    except anthropic.BadRequestError as exc:
        raise OcrError(f"the image could not be read ({exc.message})", 422)
    except anthropic.AuthenticationError:
        raise OcrError("handwriting reader is misconfigured (invalid API key)", 503)
    except anthropic.RateLimitError:
        raise OcrError("handwriting reader is busy, please try again in a minute", 429)
    except anthropic.APIStatusError as exc:
        raise OcrError(f"handwriting reader failed (HTTP {exc.status_code}), please try again", 502)
    except anthropic.APIConnectionError:
        raise OcrError("could not reach the handwriting reader, please try again", 502)

    if response.stop_reason == "refusal":
        raise OcrError("this image could not be processed", 422)
    text = "\n".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
    if not text or text == NO_TEXT:
        raise OcrError("no clinical text was found in this image - try a sharper, well-lit photo", 422)
    return text
