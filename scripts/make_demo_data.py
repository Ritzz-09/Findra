"""Generate ~150 synthetic demo files (no copyrighted content) for testing and evaluation."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int = 24):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size=size)
    return ImageFont.load_default()


def _render_text_image(path: Path, lines: list[str], size=(1000, 700), bg="white") -> None:
    img = Image.new("RGB", size, color=bg)
    draw = ImageDraw.Draw(img)
    font = _load_font(26)
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 40
    img.save(path)


def _write_simple_pdf(path: Path, pages: list[str]) -> None:
    try:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        has_ttf = Path(font_path).exists()
        if has_ttf:
            pdf.add_font("DejaVu", "", font_path)
            pdf.set_font("DejaVu", size=12)
        else:
            pdf.set_font("Helvetica", size=12)

        for page_text in pages:
            pdf.add_page()
            for para in page_text.split("\n\n"):
                pdf.multi_cell(0, 8, para)
                pdf.ln(3)
        pdf.output(str(path))
    except ImportError:
        # Fallback: write as .txt if fpdf2 is not installed
        path.with_suffix(".txt").write_text("\n\n".join(pages), encoding="utf-8")


def _write_docx(path: Path, paragraphs: list[str]) -> None:
    import docx

    doc = docx.Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    doc.save(str(path))


def generate_demo_data(out_dir: str | Path = "demo_files", count: int = 150) -> Path:
    """Create ~150 synthetic files in out_dir covering all supported formats."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / "notes").mkdir(exist_ok=True)
    (root / "scans").mkdir(exist_ok=True)
    (root / "tamil").mkdir(exist_ok=True)
    (root / "clutter").mkdir(exist_ok=True)

    # 1. Laptop repair invoice as a photo (no 'laptop', 'repair', 'receipt' keywords!)
    _render_text_image(
        root / "scans" / "IMG_2043.jpg",
        [
            "AUTHORIZED HARDWARE CARE CENTER",
            "Service Invoice #INV-2026-8841",
            "Date: 2026-11-04",
            "Device: ThinkBook 14 Gen 5 (Serial: TB14-99201)",
            "Work Performed: Display Replacement & Hinge Calibration",
            "Parts: 14-inch IPS Matte Panel Assembly - $145.00",
            "Labor & Diagnostics: $45.00",
            "Total Paid (Card): $190.00",
            "Warranty: 90 days on replaced screen module.",
        ],
    )

    # 2. OS Deadlock lecture notes PDF with misleading filename
    _write_simple_pdf(
        root / "notes" / "final_v3_REAL.pdf",
        [
            (
                "CS301 Operating Systems - Lecture 14: Deadlock Handling\n\n"
                "A deadlock occurs when a set of processes are blocked because each process "
                "holds a resource and waits for another resource held by some other process "
                "in the set.\n\n"
                "Coffman's Four Necessary Conditions:\n"
                "1. Mutual Exclusion: At least one resource must be held in a non-shareable mode.\n"
                "2. Hold and Wait: A process holds at least one resource while waiting for others.\n"
                "3. No Preemption: Resources cannot be forcibly taken away from a process.\n"
                "4. Circular Wait: A closed chain of processes exists where each waits for the next."
            ),
            (
                "Deadlock Avoidance and Banker's Algorithm\n\n"
                "Dijkstra's Banker's Algorithm checks whether granting a resource request "
                "leaves the system in a safe state. A safe sequence guarantees all processes "
                "can finish without entering circular wait. Recovery options include process "
                "termination or resource preemption with rollback."
            ),
        ],
    )

    # 3. Rental agreement DOCX
    _write_docx(
        root / "clutter" / "scan_0091.docx",
        [
            "RESIDENTIAL RENTAL AGREEMENT",
            "This Lease Agreement is entered into on October 1, 2026 between Oakwood Properties (Landlord) and Priya Nair (Tenant) for Apartment 4B, 112 Maple Street.",
            "Monthly Rent: $1,450 payable on the 1st of each month. Security Deposit: $2,900 held in escrow and refundable within 21 days of move-out inspection.",
            "Notice Period: Either party must provide 60 days written notice before terminating the tenancy. Pets are permitted with prior written consent.",
        ],
    )

    # 4. Certificate screenshot
    _render_text_image(
        root / "scans" / "Screenshot_20260112.png",
        [
            "CERTIFICATE OF COMPLETION",
            "Awarded to: Arjun Krishnan",
            "Course: Distributed Systems & Raft Consensus",
            "Completed on: January 12, 2026",
            "Grade: Distinction (96%)",
            "Credential ID: DS-2026-4410",
        ],
        bg="#f8fafc",
    )

    # 5. Tamil printed-text documents (MD/TXT + PDF)
    tamil_docs = [
        (
            "tamil_circular_04.txt",
            "தமிழ்நாடு மின்சார வாரியம் - அறிவிப்பு\n\n"
            "வரும் சனிக்கிழமை காலை 9 மணி முதல் மதியம் 2 மணி வரை துணை மின்நிலையத்தில் "
            "மாதாந்திர பராமரிப்பு பணிகள் நடைபெற உள்ளன. இதனால் அண்ணா நகர் மற்றும் "
            "அடையாறு பகுதிகளில் மின்தடை ஏற்படும்.",
        ),
        (
            "tamil_medical_note.md",
            "# மருத்துவ ஆலோசனை குறிப்பு\n\n"
            "நோயாளிக்கு இரத்த அழுத்தம் மற்றும் சர்க்கரை அளவு சோதனை செய்யப்பட்டது. "
            "தினமும் காலை 30 நிமிடங்கள் நடைப்பயிற்சி செய்யவும், உப்பு மற்றும் இனிப்பு "
            "உணவுகளை குறைக்கவும் அறிவுறுத்தப்படுகிறது.",
        ),
        (
            "tamil_library_notice.txt",
            "மாவட்ட மைய நூலகம் - புதிய உறுப்பினர் சேர்க்கை\n\n"
            "தமிழ் இலக்கியம், அறிவியல் மற்றும் கணினி நிரலாக்கம் தொடர்பான புதிய "
            "புத்தகங்கள் நூலகத்தில் சேர்க்கப்பட்டுள்ளன. மாணவர்கள் அடையாள அட்டை "
            "சமர்ப்பித்து இலவசமாக உறுப்பினராகலாம்.",
        ),
        (
            "tamil_travel_plan.txt",
            "சென்னை முதல் மதுரை ரயில் பயண விவரம்\n\n"
            "வைகை எக்ஸ்பிரஸ் காலை 1.50 மணிக்கு எழும்பூர் நிலையத்திலிருந்து புறப்படும். "
            "இருக்கை எண் S4-32. மதுரை சந்திப்பை இரவு 9.15 மணிக்கு அடையும்.",
        ),
        (
            "tamil_recipe_notes.md",
            "# மசாலா தோசை செய்முறை\n\n"
            "பச்சரிசி மற்றும் உளுந்து 4:1 என்ற விகிதத்தில் 5 மணி நேரம் ஊறவைத்து அரைக்கவும். "
            "உருளைக்கிழங்கு மசாலாவுடன் சூடாக பரிமாறவும்.",
        ),
    ]
    for fname, body in tamil_docs:
        (root / "tamil" / fname).write_text(body, encoding="utf-8")

    # Also create a Tamil PDF if DejaVu/Noto Tamil or fpdf2 is available
    _write_simple_pdf(
        root / "tamil" / "tamil_circular_04.pdf",
        [
            "Substation Maintenance Notice - Anna Nagar & Adyar\n\n"
            "Power shutdown on Saturday from 9:00 AM to 2:00 PM for transformer maintenance."
        ],
    )

    # 6. Memes / noise images
    for i in range(1, 15):
        _render_text_image(
            root / "clutter" / f"IMG_{9900 + i}.png",
            [
                f"Random Meme #{i}",
                "When the code compiles on the first try",
                "Nobody expects the Spanish Inquisition",
                f"Noise image batch {i}",
            ],
            bg="#fffbeb",
        )

    # 7. Synthetic filler notes/docs/pdfs up to ~150 files total
    topics = [
        ("grocery_list", "Apples, oat milk, basmati rice, olive oil, coffee beans, spinach, almonds."),
        ("sprint_retro", "Team velocity improved 15%. Action item: automate database backup verification."),
        ("bike_service", "Bicycle brake pad replacement and chain lubrication scheduled for Friday."),
        ("tax_checklist", "Gather W-2 forms, 1099-INT bank interest statements, and charitable receipts."),
        ("python_tips", "Use dataclasses for clean models and context managers for SQLite connections."),
        ("guitar_chords", "Progression: Am - F - C - G. Capo on 2nd fret for acoustic arrangement."),
        ("garden_log", "Planted cherry tomatoes and basil in raised bed B. Water every two days."),
        ("book_summary", "Designing Data-Intensive Applications covers replication, partitioning, and consensus."),
        ("wifi_setup", "Mesh router placement on second floor hallway improved 5GHz signal strength."),
        ("interview_prep", "Review binary search invariants, LRU cache design, and SQLite indexing."),
    ]

    existing_count = sum(1 for p in root.rglob("*") if p.is_file())
    idx = 1
    while existing_count < count:
        t_name, t_body = topics[idx % len(topics)]
        sub = "notes" if idx % 3 == 0 else "clutter"
        if idx % 10 == 0:
            _write_simple_pdf(
                root / sub / f"doc_{idx:03d}_{t_name}.pdf",
                [f"Synthetic Report #{idx}: {t_name}\n\n{t_body}\n\nReference code: REF-{idx:04d}."],
            )
        elif idx % 7 == 0:
            _write_docx(
                root / sub / f"draft_{idx:03d}_{t_name}.docx",
                [f"Draft {idx} - {t_name}", t_body, f"Tracking ID: TRK-{idx:04d}"],
            )
        elif idx % 2 == 0:
            (root / sub / f"note_{idx:03d}_{t_name}.md").write_text(
                f"# {t_name.replace('_', ' ').title()} ({idx})\n\n{t_body}\n",
                encoding="utf-8",
            )
        else:
            (root / sub / f"untitled_{idx:03d}.txt").write_text(
                f"Entry {idx} ({t_name}): {t_body}\n",
                encoding="utf-8",
            )
        idx += 1
        existing_count += 1

    return root


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic demo_files/")
    parser.add_argument("--out", default="demo_files", help="Output directory")
    parser.add_argument("--count", type=int, default=150, help="Approximate file count")
    args = parser.parse_args()
    out = generate_demo_data(args.out, args.count)
    total = sum(1 for p in out.rglob("*") if p.is_file())
    print(f"Generated {total} synthetic files in {out.resolve()}")


if __name__ == "__main__":
    main()
