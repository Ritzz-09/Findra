"""Unit tests for CSV, HTML, EML extractors and Tanglish query expansion."""

from pathlib import Path

from core.extractors import extract
from core.tanglish import expand_tanglish_query, tanglish_word_to_tamil


def test_extract_csv_html_eml(tmp_path: Path):
    csv_f = tmp_path / "data.csv"
    csv_f.write_text("item,price\nLaptop Panel,145\n", encoding="utf-8")
    csv_chunks = extract(csv_f)
    assert len(csv_chunks) == 1
    assert "Laptop Panel | 145" in csv_chunks[0].text

    html_f = tmp_path / "page.html"
    html_f.write_text(
        "<html><head><style>body{}</style><script>var x=1;</script></head>"
        "<body><h1>Deadlock Notes</h1><p>Circular wait condition.</p></body></html>",
        encoding="utf-8",
    )
    html_chunks = extract(html_f)
    assert len(html_chunks) == 1
    assert "Deadlock Notes" in html_chunks[0].text
    assert "var x=1" not in html_chunks[0].text

    eml_f = tmp_path / "mail.eml"
    eml_f.write_text(
        "From: care@example.com\nTo: user@example.com\nSubject: Display Replacement\n\n"
        "Your ThinkBook screen is ready for pickup.\n",
        encoding="utf-8",
    )
    eml_chunks = extract(eml_f)
    assert len(eml_chunks) == 1
    assert "Subject: Display Replacement" in eml_chunks[0].text
    assert "ThinkBook screen" in eml_chunks[0].text


def test_tanglish_expansion():
    terms = expand_tanglish_query("min thadai anna nagar")
    assert "மின்தடை" in terms
    assert "அண்ணா நகர்" in terms
    assert tanglish_word_to_tamil("madurai") == "மதுரை"
    assert expand_tanglish_query("laptop repair receipt") == []
    assert expand_tanglish_query("Circular Wait") == []
