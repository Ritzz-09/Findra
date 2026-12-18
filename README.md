# Findra
**Search what you remember, not file names.**

Find files in messy folders (`IMG_2043.jpg`, `final_v3_REAL.pdf`) by **meaning**, **exact quotes**, **half-remembered paraphrases**, or **OCR-damaged / misspelled text** — completely locally in English and Tamil.

## Problem Statement
People frequently remember what a file is about or what it contains—such as a receipt, a screenshot, or a scanned notice—but forget its exact filename (`IMG_2043.jpg`, `final_v3_REAL.pdf`). Traditional OS search tools rely heavily on filenames and exact keyword matches, failing on paraphrased queries, OCR-damaged text, and bilingual documents, while cloud-based AI search tools raise privacy concerns.

## Proposed Solution
**Findra** is a 100% local, offline-capable AI file search engine for English and Tamil. It extracts text from documents and images using Tesseract OCR, indexes content with both **SQLite FTS5** (`unicode61` + `trigram` for typo/OCR tolerance) and **FAISS** (`intfloat/multilingual-e5-small` embeddings), and fuses results using **Reciprocal Rank Fusion (RRF)**—delivering accurate, meaning-based search through a Web UI and CLI without ever sending user data off the device.

## Features
- **Hybrid retrieval**: SQLite FTS5 (phrase + word `unicode61` + `trigram` for typos/OCR errors) + FAISS `IndexFlatIP` (`intfloat/multilingual-e5-small`), fused with Reciprocal Rank Fusion (RRF).
- **Supported files**: PDF (text + automatic per-page OCR fallback), DOCX, TXT, MD, and images (`PNG`, `JPG`, `JPEG`) via Tesseract OCR (`tam+eng`).
- **Privacy by design**:
  - You explicitly pick folders to index (whole-drive scanning is blocked).
  - Skips hidden files/folders, `.env`, key/password files, and password-protected PDFs (`skipped: protected`).
  - Telemetry disabled (`HF_HUB_DISABLE_TELEMETRY=1`, `.streamlit/config.toml` `gatherUsageStats = false`).
  - Works offline after the one-time model download (`HF_HUB_OFFLINE=1` automatically enabled once cached).
  - One-click **Delete index** button.

## Step-by-Step User Guide (From `git clone` to Searching)

### Step 1: Clone the repository
```bash
git clone https://github.com/Ritzz-09/Findra.git
cd Findra
```

### Step 2: Install Tesseract OCR + Tamil (`tam`) language data
- **Arch Linux**:
  ```bash
  sudo pacman -S tesseract tesseract-data-eng tesseract-data-tam
  ```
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
  2. Include `tam.traineddata` (Tamil) in `C:\Program Files\Tesseract-OCR\tessdata\`.
  3. Add `C:\Program Files\Tesseract-OCR` to your system `PATH`.

*(Optional fallback)*: If Tesseract struggles with blurry scans, `easyocr` (Apache-2.0) can be installed with `pip install easyocr`.

### Step 3: Install Findra & download the local AI model (one-time)
Requires Python 3.10+.

- **Linux / macOS**:
  ```bash
  ./install.sh
  ```
- **Windows**: Double-click `install.bat` (or run `install.bat` in Command Prompt).

This sets up `.venv`, installs Findra, runs `findra setup` to download `intfloat/multilingual-e5-small` (~470 MB) once, and creates a clickable **Findra** icon on your Desktop / App Menu.

*(Manual install if preferred:)*
```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
findra setup
findra shortcut
```

### Step 4A: Search using the Web App
1. **Open Findra**: Click the **Findra** icon in your App Menu / Desktop (or run `source .venv/bin/activate && findra-web`).
2. **Pick a folder**: In the left sidebar, click **Home**, **Docs**, or type any folder path (or check **Include all system folders & files** for a full-system scan).
3. **Ignore subfolders** *(optional)*: Type subfolder names to skip (or add a `.searchignore` file inside your folder).
4. **Click `Index / Re-index`**: Wait for the progress bar to finish (unchanged files are skipped in seconds on future runs).
5. **Search**: Type what you remember—meaning, exact quote (`"..."`), typo, English, Tamil, or Tanglish—and click **Open file**, **Open folder**, or **Preview extracted content**. Use the **Duplicates** tab to find exact or near-duplicate files.

### Step 4B: Search using the CLI (`findra`)
Activate the environment (`source .venv/bin/activate`, or `.venv\Scripts\activate` on Windows) and run:
```bash
findra
```
1. At startup, choose **`[1]` Indexed Search** (specific folders) or **`[2]` Whole System Search** (`/`).
2. Choose **`1`** to index a folder — pick from **Quick folders** (including inner subfolders), type a path with **`Tab`** autocomplete, or press `Ctrl+C` anytime to return to the menu.
3. Choose **`2`** to search your indexed files — then enter a result number (`1`–`N`) to **open the file**, `f <N>` to **open its folder**, or `s` to **search again**.
4. Use **`3`** (Re-index All), **`4`** (Find Duplicates), **`5`** (View Stats), **`6`** (Launch Web UI), or **`7`** (Clear Index) anytime.

Or run direct one-line CLI commands:
```bash
findra index ~/Documents --ignore "node_modules, .venv"
findra search "laptop repair receipt"
findra search "மின்தடை அறிவிப்பு அண்ணா நகர்"
findra reindex-all
findra duplicates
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
- **First-time indexing**: The initial index of a large folder (especially with many images or scanned PDFs) takes time for local OCR and embedding; subsequent re-indexes skip unchanged files and complete in seconds.
