"""Deterministic HTML-to-document extraction for EasySearch."""
from __future__ import annotations
import hashlib
import re
from dataclasses import dataclass
import trafilatura
from langdetect import DetectorFactory, LangDetectException, detect
from selectolax.parser import HTMLParser
from easysearch.crawler.url import normalize_url

DetectorFactory.seed = 0
_SPACE = re.compile(r"\s+")
_UZ_LATIN_MARKERS = re.compile(r"\b(va|bu|bir|uchun|bilan|emas|ham|qanday|kerak|bo'ladi|boladi|o'zbekiston|o‘zbekiston|oʻzbekiston|yangiliklar|haqida|bo‘yicha)\b", re.I)
_UZ_CYRILLIC_MARKERS = re.compile(r"[ғқҳўҒҚҲЎ]|\b(ва|бу|бир|учун|билан|эмас|ҳам|қандай|керак|Ўзбекистон|янгиликлар|ҳақида)\b", re.I)

@dataclass(frozen=True, slots=True)
class ParsedDocument:
    url: str
    canonical_url: str
    title: str
    description: str
    headings: str
    body: str
    clean_text: str
    language: str
    published_at: str | None
    content_hash: str

def _plain(value: str | None) -> str:
    return _SPACE.sub(" ", value or "").strip()

def _fallback_text(html: str) -> tuple[str, str, str]:
    tree = HTMLParser(html)
    for node in tree.css("script, style, noscript, svg, nav, footer, header, form"):
        node.decompose()
    title_node = tree.css_first("title")
    title = _plain(title_node.text(separator=" ", strip=True) if title_node else "")
    headings = _plain(" ".join(node.text(separator=" ", strip=True) for node in tree.css("h1, h2, h3, h4, h5, h6")))
    main = tree.css_first("main") or tree.css_first("article") or tree.body or tree.root
    body = _plain(main.text(separator=" ", strip=True) if main else "")
    return title, headings, body

def detect_language(text: str) -> str:
    sample = _plain(text)[:20000]
    if not sample:
        return "unknown"
    if _UZ_CYRILLIC_MARKERS.search(sample):
        return "uz-Cyrl"
    if _UZ_LATIN_MARKERS.search(sample):
        return "uz-Latn"
    cyrillic = sum("\u0400" <= char <= "\u04ff" for char in sample)
    latin = sum("a" <= char.lower() <= "z" for char in sample)
    try:
        code = detect(sample)
    except LangDetectException:
        return "ru" if cyrillic > latin else "unknown"
    if cyrillic > latin:
        return "uz-Cyrl" if code == "uz" else "ru" if code == "ru" else code
    return "uz-Latn" if code == "uz" else "en" if code == "en" else code

def parse_html(html: str, url: str) -> ParsedDocument:
    tree = HTMLParser(html)
    fallback_title, fallback_headings, fallback_body = _fallback_text(html)
    try:
        metadata = trafilatura.extract_metadata(html, default_url=url)
    except Exception:
        metadata = None
    try:
        extracted = trafilatura.extract(html, url=url, output_format="txt",
            include_comments=False, include_tables=True, include_links=False,
            favor_precision=True)
    except Exception:
        extracted = None
    title = _plain(getattr(metadata, "title", None)) or fallback_title
    description = _plain(getattr(metadata, "description", None))
    headings = _plain(" ".join(node.text(separator=" ", strip=True)
        for node in tree.css("h1, h2, h3, h4, h5, h6"))) or fallback_headings
    body = _plain(extracted) or fallback_body
    clean_text = _plain(" ".join(part for part in (title, headings, body) if part))
    canonical_node = tree.css_first('link[rel~="canonical"][href]')
    canonical_raw = canonical_node.attributes.get("href", "") if canonical_node else ""
    canonical_url = normalize_url(canonical_raw, url) or url
    published_at = _plain(getattr(metadata, "date", None)) or None
    language = detect_language(clean_text)
    digest = hashlib.sha256(clean_text.casefold().encode("utf-8")).hexdigest()
    return ParsedDocument(url, canonical_url, title, description, headings, body,
        clean_text, language, published_at, digest)
