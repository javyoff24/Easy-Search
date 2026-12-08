"""Deterministic text extraction for HTML, PDF, DOCX, and plain-text documents."""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import replace
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from xml.etree import ElementTree

from pypdf import PdfReader

from easysearch.parser.html import ParsedDocument, _plain, detect_language, parse_html

MAX_DOCUMENT_PAGES = 1000
MAX_DOCUMENT_CHARS = 2_000_000
SUPPORTED_CONTENT_TYPES = {
    "text/html",
    "application/xhtml+xml",
    "application/pdf",
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _make_document(url: str, title: str, body: str, content_type: str) -> ParsedDocument:
    title = _plain(title)[:1000] or PurePosixPath(urlsplit(url).path).name or url
    body = _plain(body)[:MAX_DOCUMENT_CHARS]
    clean_text = _plain(f"{title} {body}")
    digest = hashlib.sha256(clean_text.casefold().encode("utf-8")).hexdigest()
    return ParsedDocument(
        url=url, canonical_url=url, title=title, description="",
        headings="", body=body, clean_text=clean_text,
        language=detect_language(clean_text), published_at=None,
        content_hash=digest, content_type=content_type,
    )


def _extract_pdf(data: bytes, url: str) -> ParsedDocument:
    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        try:
            if reader.decrypt("") == 0:
                raise ValueError("Encrypted PDF is not supported")
        except Exception as exc:
            raise ValueError("Encrypted PDF is not supported") from exc
    parts: list[str] = []
    for page in reader.pages[:MAX_DOCUMENT_PAGES]:
        text = page.extract_text(extraction_mode="layout") or page.extract_text() or ""
        if text:
            parts.append(text)
        if sum(map(len, parts)) >= MAX_DOCUMENT_CHARS:
            break
    metadata = reader.metadata
    title = str(metadata.title or "") if metadata else ""
    body = "\n".join(parts)
    if not _plain(body):
        raise ValueError("PDF contains no extractable text (scanned PDFs need OCR)")
    return _make_document(url, title, body, "application/pdf")


def _extract_docx(data: bytes, url: str) -> ParsedDocument:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml")
        try:
            core = archive.read("docProps/core.xml")
            core_root = ElementTree.fromstring(core)
            title = next((node.text or "" for node in core_root.iter()
                          if node.tag.endswith("}title")), "")
        except KeyError:
            title = ""
    root = ElementTree.fromstring(xml)
    paragraphs: list[str] = []
    for paragraph in root.iter():
        if paragraph.tag.endswith("}p"):
            text = "".join(node.text or "" for node in paragraph.iter()
                           if node.tag.endswith("}t"))
            if text.strip():
                paragraphs.append(text)
    body = "\n".join(paragraphs)
    if not _plain(body):
        raise ValueError("DOCX contains no extractable text")
    return _make_document(url, title, body,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def parse_document(data: bytes, content_type: str, url: str) -> ParsedDocument:
    """Extract bounded text from supported web documents without OCR or AI."""
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if media_type not in SUPPORTED_CONTENT_TYPES:
        raise ValueError(f"Unsupported document content type: {media_type or 'unknown'}")
    if media_type in {"text/html", "application/xhtml+xml"}:
        decoded = data.decode("utf-8", errors="replace")
        return replace(parse_html(decoded, url), content_type=media_type)
    if media_type == "application/pdf":
        return _extract_pdf(data, url)
    if media_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return _extract_docx(data, url)
    decoded = data.decode("utf-8-sig", errors="replace")
    return _make_document(url, PurePosixPath(urlsplit(url).path).name, decoded, media_type)
