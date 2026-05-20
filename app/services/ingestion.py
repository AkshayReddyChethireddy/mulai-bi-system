"""Ingestion service — handles file parsing and Vision LLM OCR.

Supported input types:
  • Plain text  (.txt)
  • PDF         (.pdf) — text-based or scanned
  • Image       (.png, .jpg, .jpeg, .webp, .gif) — screenshot of a report

For image inputs and scanned PDFs, the service pipes the file to a
Vision LLM (gpt-4o / claude-3-5-sonnet) to extract clean text.
"""

from __future__ import annotations

import base64
import io
import logging
import mimetypes
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import get_settings

logger = logging.getLogger(__name__)

_IMAGE_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
}

_VISION_SYSTEM_PROMPT = """You are an advanced OCR and document extraction engine.

The user will provide an image of a sales report, receipt, or financial document.
Your ONLY job is to faithfully extract ALL text, numbers, tables, and figures
from the image and return them as clean, well-structured Markdown.

Formatting rules:
- Preserve tables as Markdown tables.
- Preserve dates, currency amounts, product names exactly as written.
- Do NOT add commentary, analysis, or conversational text.
- Do NOT include phrases like "Here is the extracted text:".
- Output ONLY the raw Markdown representation of the document content.
"""


def _generate_report_id() -> str:
    return uuid.uuid4().hex


async def extract_text_from_upload(file: UploadFile) -> tuple[str, str]:
    """Parse an uploaded file and return (report_id, raw_text).

    Raises HTTPException 400 on unsupported file types.
    """
    report_id = _generate_report_id()
    content = await file.read()
    filename = file.filename or "unknown"
    mime_type = file.content_type or _guess_mime(filename)

    logger.info(
        "Ingesting file '%s' (mime=%s, size=%d bytes) → report_id=%s",
        filename,
        mime_type,
        len(content),
        report_id,
    )

    if mime_type == "text/plain":
        raw_text = content.decode("utf-8", errors="replace")

    elif mime_type == "application/pdf":
        raw_text = _extract_pdf_text(content)
        # If PDF has no selectable text (scanned), fall back to vision OCR
        if not raw_text.strip():
            logger.info("PDF appears scanned — routing to Vision LLM OCR.")
            image_bytes = _render_pdf_first_page_as_image(content)
            raw_text = await _vision_ocr(image_bytes, "image/png")

    elif mime_type in _IMAGE_MIME_TYPES:
        raw_text = await _vision_ocr(content, mime_type)

    else:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file type '{mime_type}'. "
                "Accepted: text/plain, application/pdf, image/png, image/jpeg, "
                "image/webp, image/gif."
            ),
        )

    return report_id, raw_text


# ── PDF helpers ───────────────────────────────────────────────────────────────

def _extract_pdf_text(content: bytes) -> str:
    """Extract selectable text from a PDF using pypdf."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        pages_text = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages_text)
    except Exception as exc:
        logger.warning("pypdf extraction failed: %s", exc)
        return ""


def _render_pdf_first_page_as_image(content: bytes) -> bytes:
    """Render the first page of a PDF to PNG bytes using pdf2image / pillow.

    Falls back to returning the raw PDF bytes if pdf2image is not installed.
    The Vision LLM can sometimes handle raw PDF data via base64.
    """
    try:
        from pdf2image import convert_from_bytes

        images = convert_from_bytes(content, first_page=1, last_page=1, fmt="PNG")
        buf = io.BytesIO()
        images[0].save(buf, format="PNG")
        return buf.getvalue()
    except Exception as exc:
        logger.warning("pdf2image not available (%s) — sending raw PDF.", exc)
        return content


# ── Vision OCR ────────────────────────────────────────────────────────────────

async def _vision_ocr(image_bytes: bytes, mime_type: str) -> str:
    """Send an image to the Vision LLM and return extracted Markdown text."""
    settings = get_settings()

    # Encode image to base64 data URL
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    data_url = f"data:{mime_type};base64,{b64}"

    if settings.provider == "google":
        return await _google_vision_ocr(b64, mime_type, settings)
    elif settings.provider == "openai":
        return await _openai_vision_ocr(data_url, settings)
    elif settings.provider == "anthropic":
        return await _anthropic_vision_ocr(b64, mime_type, settings)
    else:
        raise HTTPException(
            status_code=500,
            detail="No LLM API key configured. Set GOOGLE_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY.",
        )


async def _google_vision_ocr(b64: str, mime_type: str, settings) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_google_genai import ChatGoogleGenerativeAI

    llm = ChatGoogleGenerativeAI(
        model=settings.vision_model,
        google_api_key=settings.google_api_key,
        temperature=0,
        max_output_tokens=4096,
    )

    messages = [
        SystemMessage(content=_VISION_SYSTEM_PROMPT),
        HumanMessage(
            content=[
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                },
                {"type": "text", "text": "Extract all text from this sales document."},
            ]
        ),
    ]

    response = llm.invoke(messages)
    return response.content


async def _openai_vision_ocr(data_url: str, settings) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(
        model=settings.vision_model,
        api_key=settings.openai_api_key,
        temperature=0,
        max_tokens=4096,
    )

    messages = [
        SystemMessage(content=_VISION_SYSTEM_PROMPT),
        HumanMessage(
            content=[
                {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}},
                {"type": "text", "text": "Extract all text from this sales document."},
            ]
        ),
    ]

    response = llm.invoke(messages)
    return response.content


async def _anthropic_vision_ocr(b64: str, mime_type: str, settings) -> str:
    from langchain_anthropic import ChatAnthropic
    from langchain_core.messages import HumanMessage, SystemMessage

    llm = ChatAnthropic(
        model=settings.vision_model,
        api_key=settings.anthropic_api_key,
        temperature=0,
        max_tokens=4096,
    )

    messages = [
        SystemMessage(content=_VISION_SYSTEM_PROMPT),
        HumanMessage(
            content=[
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": mime_type,
                        "data": b64,
                    },
                },
                {"type": "text", "text": "Extract all text from this sales document."},
            ]
        ),
    ]

    response = llm.invoke(messages)
    return response.content


# ── Utilities ─────────────────────────────────────────────────────────────────

def _guess_mime(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"
