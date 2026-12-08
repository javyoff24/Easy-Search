from __future__ import annotations

import io
import zipfile

import pytest
from pypdf import PdfWriter

from easysearch.db.database import get_connection, initialize_database
from easysearch.indexer.pipeline import PageIndexer
from easysearch.parser.document import parse_document


def _docx_bytes() -> bytes:
    document_xml = b'''<?xml version="1.0" encoding="UTF-8"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body><w:p><w:r><w:t>EasySearch DOCX article</w:t></w:r></w:p>
      <w:p><w:r><w:t>Searchable document content in Uzbek va English.</w:t></w:r></w:p>
      </w:body></w:document>'''
    core_xml = b'''<?xml version="1.0" encoding="UTF-8"?>
    <cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties">
      <dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">EasySearch document</dc:title>
    </cp:coreProperties>'''
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
        archive.writestr("docProps/core.xml", core_xml)
    return output.getvalue()


def test_extract_plain_text_document():
    doc = parse_document(b"EasySearch plain text document", "text/plain", "https://example.com/readme.txt")
    assert doc.content_type == "text/plain"
    assert doc.title == "readme.txt"
    assert "plain text document" in doc.body
    assert len(doc.content_hash) == 64


def test_extract_docx_document():
    doc = parse_document(_docx_bytes(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "https://example.com/guide.docx")
    assert doc.title == "EasySearch document"
    assert "Searchable document content" in doc.body
    assert doc.content_type.endswith("wordprocessingml.document")


def test_extract_pdf_text():
    import base64
    pdf = base64.b64decode(
        "JVBERi0xLjQKMSAwIG9iago8PCAvVHlwZSAvQ2F0YWxvZyAvUGFnZXMgMiAwIFIgPj4KZW5kb2JqCjIgMCBvYmoKPDwgL1R5cGUgL1BhZ2VzIC9LaWRzIFszIDAgUl0gL0NvdW50IDEgPj4KZW5kb2JqCjMgMCBvYmoKPDwgL1R5cGUgL1BhZ2UgL1BhcmVudCAyIDAgUiAvTWVkaWFCb3ggWzAgMCAzMDAgMzAwXSAvUmVzb3VyY2VzIDw8IC9Gb250IDw8IC9GMSA0IDAgUiA+PiA+PiAvQ29udGVudHMgNSAwIFIgPj4KZW5kb2JqCjQgMCBvYmoKPDwgL1R5cGUgL0ZvbnQgL1N1YnR5cGUgL1R5cGUxIC9CYXNlRm9udCAvSGVsdmV0aWNhID4+CmVuZG9iago1IDAgb2JqCjw8IC9MZW5ndGggNTEgPj4Kc3RyZWFtCkJUIC9GMSAxOCBUZiA0MCAyMDAgVGQgKEVhc3lTZWFyY2ggUERGIHRleHQpIFRqIEVUCmVuZHN0cmVhbQplbmRvYmoKeHJlZgowIDYKMDAwMDAwMDAwMCA2NTUzNSBmIAowMDAwMDAwMDA5IDAwMDAwIG4gCjAwMDAwMDAwNTggMDAwMDAgbiAKMDAwMDAwMDExNSAwMDAwMCBuIAowMDAwMDAwMjQxIDAwMDAwIG4gCjAwMDAwMDAzMTEgMDAwMDAgbiAKdHJhaWxlcgo8PCAvU2l6ZSA2IC9Sb290IDEgMCBSID4+CnN0YXJ0eHJlZgo0MTEKJSVFT0YK"
    )
    doc = parse_document(pdf, "application/pdf", "https://example.com/report.pdf")
    assert doc.content_type == "application/pdf"
    assert "EasySearch PDF text" in doc.body


def test_pdf_without_text_is_reported_as_scanned_or_empty():
    output = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(output)
    with pytest.raises(ValueError, match="no extractable text"):
        parse_document(output.getvalue(), "application/pdf", "https://example.com/scan.pdf")


def test_indexer_indexes_plain_text_and_docx(tmp_path):
    db = tmp_path / "documents.sqlite3"
    initialize_database(db)
    connection = get_connection(db)
    connection.execute(
        """INSERT INTO pages(url,domain,content_hash,raw_content,content_type)
           VALUES(?,?,?,?,?)""",
        ("https://example.com/a.txt", "example.com", "pending",
         b"EasySearch document indexing works for plain text.", "text/plain"),
    )
    connection.execute(
        """INSERT INTO pages(url,domain,content_hash,raw_content,content_type)
           VALUES(?,?,?,?,?)""",
        ("https://example.com/b.docx", "example.com", "pending",
         _docx_bytes(),
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    )
    connection.commit()
    connection.close()

    stats = PageIndexer(db).index_pending()
    assert stats.processed == 2
    assert stats.indexed == 2
    connection = get_connection(db)
    try:
        count = connection.execute("SELECT COUNT(*) FROM pages_fts").fetchone()[0]
        text_match = connection.execute(
            "SELECT COUNT(*) FROM pages_fts WHERE pages_fts MATCH 'indexing'"
        ).fetchone()[0]
        docx_type = connection.execute(
            "SELECT content_type FROM pages WHERE url LIKE '%.docx'"
        ).fetchone()[0]
        assert count == 2
        assert text_match == 1
        assert docx_type.endswith("wordprocessingml.document")
    finally:
        connection.close()
