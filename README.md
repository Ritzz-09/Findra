# Findra
**Search what you remember, not file names.**

Find files in messy folders (`IMG_2043.jpg`, `final_v3_REAL.pdf`) by **meaning**, **exact quotes**, **half-remembered paraphrases**, or **OCR-damaged / misspelled text** — completely locally in English and Tamil.

## Features
- **Hybrid retrieval**: SQLite FTS5 (phrase + word `unicode61` + `trigram` for typos/OCR errors) + FAISS `IndexFlatIP` (`intfloat/multilingual-e5-small`), fused with Reciprocal Rank Fusion (RRF).
- **Supported files**: PDF (text + automatic per-page OCR fallback), DOCX, TXT, MD, and images (`PNG`, `JPG`, `JPEG`) via Tesseract OCR (`tam+eng`).
- **Privacy by design**:
  - You explicitly pick folders to index (whole-drive scanning is blocked).
  - Skips hidden files/folders, `.env`, key/password files, and password-protected PDFs (`skipped: protected`).
  - Telemetry disabled (`HF_HUB_DISABLE_TELEMETRY=1`, `.streamlit/config.toml` `gatherUsageStats = false`).
  - Works offline after the one-time model download (`HF_HUB_OFFLINE=1` automatically enabled once cached).
  - One-click **Delete index** button.

## Per-OS Installation

### 1. Install Tesseract OCR + Tamil (`tam`) language data
- **Ubuntu / Debian**:
  ```bash
  sudo apt update && sudo apt install -y tesseract-ocr tesseract-ocr-tam
  ```
- **macOS (Homebrew)**:
  ```bash
  brew install tesseract tesseract-lang
  ```
- **Windows**:
  1. Download and install Tesseract OCR from UB-Mannheim (`tesseract-ocr-w64-setup-*.exe`).
  2. During installation (or afterwards), include `tam.traineddata` (Tamil) in `C:\Program Files\Tesseract-OCR\tessdata\`.
  3. Add `C:\Program Files\Tesseract-OCR` to your system `PATH`.

*(Optional fallback)*: If Tesseract is unavailable or struggles with noisy scans, `easyocr` (Apache-2.0) can be installed as a documented fallback.

### 2. One-step install & Desktop/App-Menu icon (Recommended)
Requires Python 3.10+.

- **Linux / macOS**:
  ```bash
  ./install.sh
  ```
- **Windows**: Double-click `install.bat` (or run `install.bat` in Command Prompt).

This installs Findra, downloads the local AI model once (~470 MB), and creates a clickable **Findra** app icon on your Desktop / App Menu so you don't need the terminal to open the Web UI.

*(Or manual install:)*
```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
findra setup                # Mandatory one-time step: downloads the local AI model (~470 MB)
findra shortcut             # Optional: creates clickable Desktop / App-Menu icon
```

## One-Command Run

Launch the Web UI or interactive CLI directly:
```bash
findra-web    # Opens the Web UI in your browser
findra        # Opens the interactive CLI menu
```

Or run direct CLI commands (`findra`):
```bash
findra index ~/Documents
findra search "laptop repair receipt"
findra search "மின்தடை அறிவிப்பு அண்ணா நகர்"
findra stats
findra clear
```

## Offline Setup
1. Run `findra setup` (while online, one time) so `intfloat/multilingual-e5-small` caches locally in `./models`.
2. Once cached, `core/config.py` automatically sets `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` on startup. You can also export `HF_HUB_OFFLINE=1` explicitly and disable Wi-Fi — indexing and searching will continue to work offline.

## Why not Windows Search or macOS Spotlight?
- **Meaning search**: OS built-in search relies on exact keywords and file metadata; searching `"laptop repair receipt"` will miss an image whose OCR text says `"Service Invoice - Display Replacement"`.
- **OCR & Tamil + typo tolerance**: Built-in indexers rarely index text inside arbitrary photos/screenshots in both English and Tamil, or match OCR-damaged words like `"lnvoice"` via trigram indexing.
- **Transparency & control**: You see exactly which folders and files are indexed, which protected files were skipped, and can wipe the entire index in one click.

## Honest Limitations
- **Handwriting**: Tesseract is designed for printed text; handwritten notes will have low OCR accuracy.
- **OCR errors on low-res images**: Very blurry or skewed photos may miss words (trigram search helps for minor character errors, not severe distortion).
- **Occasional wrong top result**: Semantic embeddings can rank a topically similar file above the intended one when queries are very short or ambiguous; check the top 3–5 cards and use exact quotes (`"..."`) or file-type filters when needed.
- **First-run download**: Works offline *after* setup; the initial download of `intfloat/multilingual-e5-small` (~470 MB) requires network access once.
