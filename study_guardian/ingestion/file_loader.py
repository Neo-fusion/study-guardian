"""Load and extract text from local study files (PDF, DOCX, TXT, MD, HTML, Images)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup
from PIL import Image

from study_guardian.ai.ollama_client import OllamaClient
from study_guardian.monitor.screen_capture import encode_image_for_vlm


class IngestionError(RuntimeError):
    """Raised when a file or URL cannot be ingested."""


@dataclass
class LoadedMaterial:
    title: str
    content: str
    source_type: str  # file | web | youtube | manual
    source_ref: str


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".py", ".log"}
HTML_EXTENSIONS = {".html", ".htm"}


def load_local_file(
    file_path: str | Path,
    ollama_client: Optional[OllamaClient] = None,
    vision_model: str = "qwen2.5vl:7b",
) -> LoadedMaterial:
    """Extract clean text from a local file."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise IngestionError(f"File not found: {path}")

    ext = path.suffix.lower()
    title = path.stem.replace("_", " ").replace("-", " ").strip() or path.name

    if ext in TEXT_EXTENSIONS:
        content = path.read_text(encoding="utf-8", errors="replace").strip()
    elif ext in HTML_EXTENSIONS:
        raw_html = path.read_text(encoding="utf-8", errors="replace")
        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        content = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    elif ext == ".pdf":
        content = _extract_pdf_bytes(path.read_bytes())
    elif ext == ".docx":
        content = _extract_docx(path)
    elif ext in IMAGE_EXTENSIONS:
        if ollama_client is None:
            raise IngestionError("An OllamaClient with a vision model is required to read image files.")
        with Image.open(path) as img:
            b64 = encode_image_for_vlm(img, max_width=1600, jpeg_quality=85)
        content = ollama_client.ocr_image(b64, vision_model=vision_model).strip()
    else:
        raise IngestionError(
            f"Unsupported file type '{ext}'. Supported: PDF, DOCX, TXT, MD, HTML, PNG/JPG."
        )

    if not content:
        raise IngestionError(f"No readable text could be extracted from '{path.name}'.")

    return LoadedMaterial(
        title=title,
        content=content,
        source_type="file",
        source_ref=str(path.resolve()),
    )


def _extract_pdf_bytes(raw_bytes: bytes) -> str:
    import io
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw_bytes))
    pages: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"[Page {idx}]\n{text}")
    return "\n\n".join(pages).strip()


def _extract_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []
    for para in doc.paragraphs:
        txt = para.text.strip()
        if txt:
            parts.append(txt)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n\n".join(parts).strip()
