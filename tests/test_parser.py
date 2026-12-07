from easysearch.parser.html import detect_language, parse_html

def test_parse_html_extracts_searchable_fields():
    html = """<html><head><title>O‘zbekiston yangiliklari</title>
    <meta name="description" content="So‘nggi xabarlar">
    <link rel="canonical" href="/news/1"></head><body><nav>Menu</nav>
    <main><h1>O‘zbekiston haqida</h1><p>Bu yangi maqola va muhim yangiliklar.</p></main></body></html>"""
    doc = parse_html(html, "https://example.com/news/1?utm_source=test")
    assert doc.title == "O‘zbekiston yangiliklari"
    assert "O‘zbekiston haqida" in doc.headings
    assert "yangi maqola" in doc.body
    assert doc.canonical_url == "https://example.com/news/1"
    assert doc.language == "uz-Latn"
    assert len(doc.content_hash) == 64

def test_language_detection_for_supported_languages():
    assert detect_language("Ўзбекистон ҳақида янги хабарлар ва муҳим маълумотлар") == "uz-Cyrl"
    assert detect_language("Это важная новость для читателей сегодня") == "ru"
    assert detect_language("This is an important news article for readers today") == "en"
