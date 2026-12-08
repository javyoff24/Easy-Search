"""Deterministic HTML-to-document extraction for EasySearch."""
from __future__ import annotations
import hashlib
import re
from dataclasses import dataclass
import trafilatura
from selectolax.parser import HTMLParser
from easysearch.crawler.url import normalize_url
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
    content_type: str = "text/html"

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
    """Deterministic script and stopword heuristic; no statistical language model."""
    sample = _plain(text).casefold()[:20000]
    if not sample:
        return "unknown"

    if _UZ_CYRILLIC_MARKERS.search(sample):
        return "uz-Cyrl"
    if _UZ_LATIN_MARKERS.search(sample):
        return "uz-Latn"

    cyrillic = sum(0x0400 <= ord(char) <= 0x04FF for char in sample)
    latin = sum("a" <= char <= "z" for char in sample)
    if cyrillic > max(8, latin // 4):
        # Uzbek Cyrillic markers were checked above; remaining Cyrillic text is
        # treated as Russian for this supported-language corpus.
        return "ru"

    en_words = (" the ", " and ", " is ", " are ", " for ", " with ", " this ", " that ", " from ")
    uz_words = (" va ", " bu ", " bir ", " uchun ", " bilan ", " emas ", " ham ", " qanday ")
    padded = f" {sample} "
    en_score = sum(padded.count(word) for word in en_words)
    uz_score = sum(padded.count(word) for word in uz_words)
    if uz_score > en_score:
        return "uz-Latn"
    if en_score:
        return "en"
    return "unknown"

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
    # Prefer the document <title>; trafilatura may otherwise promote an H1.
    title = fallback_title or _plain(getattr(metadata, "title", None))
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
