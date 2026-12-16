# Third-Party Licenses

This project uses only permissive open-source dependencies and models (no AGPL/GPL Python libraries):

| Component | Purpose | License |
| --- | --- | --- |
| `intfloat/multilingual-e5-small` | Multilingual text embeddings (EN + TA) | MIT |
| `sentence-transformers` | Local embedding inference | Apache-2.0 |
| `faiss-cpu` | Vector similarity search (`IndexFlatIP`) | MIT |
| `numpy` | Array math & vector fallback | BSD-3-Clause |
| `pdfplumber` / `pdfminer.six` | PDF text extraction & page rendering | MIT |
| `python-docx` | DOCX text extraction | MIT |
| `python-pptx` | PowerPoint (`.pptx`) extraction | MIT |
| `openpyxl` | Excel (`.xlsx`) extraction | MIT |
| `watchdog` | Background folder change watcher | Apache-2.0 |
| `pytesseract` | Python wrapper for Tesseract OCR | Apache-2.0 |
| `easyocr` *(optional fallback)* | Alternative OCR engine | Apache-2.0 |
| Tesseract OCR (`tesseract-ocr`, `tam` data) | External OCR engine | Apache-2.0 |
| `Pillow` | Image loading, preprocessing, thumbnails | HPND (MIT-like) |
| `streamlit` | Local web UI | Apache-2.0 |
| `fpdf2` | Synthetic demo PDF generation | LGPL-3.0 (dev/demo script only) |
| `pytest` | Unit test runner (dev only) | MIT |
