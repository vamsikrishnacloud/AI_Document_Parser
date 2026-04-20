# pipeline.py
"""
Step 5 — Main pipeline.  Orchestrates the full flow:

  PDF
   │
   ▼
  OCR (Mistral)         →  per-page text
   │
   ▼
  Chunker               →  chunks of N pages
   │
   ▼
  ┌─────────────────────────────────────┐
  │  for each chunk:                    │
  │    Extractor (GPT-4o-mini)          │  ← uses: chunk text
  │              + previous_summary     │           + running state
  │              + running state        │           + prev summary
  │    ↓                                │
  │    Updated running state            │
  │    ↓                                │
  │    Summarizer → carry-forward       │
  │                 summary             │
  └─────────────────────────────────────┘
   │
   ▼
  Final JSON output

Usage:
    python pipeline.py path/to/your.pdf

    # Skip re-OCR if you already have ocr_results.json:
    python pipeline.py path/to/your.pdf --skip-ocr
"""

import json
import sys
from pathlib import Path

from config import FINAL_OUTPUT_PATH, OCR_RESULTS_PATH
from ocr import extract_text_with_mistral_ocr, save_ocr_results, load_ocr_results
from chunker import build_chunks, save_chunks_debug
from extractor import extract_chunk
from summarizer import generate_summary


# ── Helpers ──────────────────────────────────────────────────────────────────

def save_final(state: dict, path: str = FINAL_OUTPUT_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    print(f"\n[Pipeline] 💾 Final output saved → {path}")


def save_checkpoint(state: dict, chunk_index: int):
    """Save a checkpoint after every chunk so you can resume on crash."""
    path = f"output_context_pf/checkpoint_chunk_{chunk_index:03d}.json"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    print(f"[Pipeline] 📌 Checkpoint saved → {path}")


# ── Main pipeline ─────────────────────────────────────────────────────────────

def run_pipeline(pdf_path: str, skip_ocr: bool = False):
    print("=" * 60)
    print("  PDF EXTRACTION PIPELINE")
    print("=" * 60)

    # ── Step 1: OCR ──────────────────────────────────────────────
    if skip_ocr:
        print(f"\n[Pipeline] Skipping OCR — loading from {OCR_RESULTS_PATH}")
        ocr_pages = load_ocr_results(OCR_RESULTS_PATH)
    else:
        ocr_pages = extract_text_with_mistral_ocr(pdf_path)
        save_ocr_results(ocr_pages)

    print(f"[Pipeline] Pages loaded: {len(ocr_pages)}")

    # ── Step 2: Build chunks ──────────────────────────────────────
    chunks = build_chunks(ocr_pages)
    save_chunks_debug(chunks)

    # ── Step 3: Incremental extraction loop ──────────────────────
    running_state    = {"records": {}}   # starts empty
    previous_summary = ""                # no context before chunk 0

    for chunk in chunks:
        idx        = chunk["chunk_index"]
        page_range = chunk["page_range"]
        text       = chunk["text"]

        # Attach the carry-forward summary (built from previous iteration)
        chunk["previous_summary"] = previous_summary

        # ── Extract ──────────────────────────────────────────────
        running_state = extract_chunk(
            chunk_text       = text,
            current_state    = running_state,
            previous_summary = previous_summary,
            chunk_index      = idx,
            page_range       = page_range,
        )

        # ── Save checkpoint ──────────────────────────────────────
        save_checkpoint(running_state, idx)

        # ── Summarise → carry forward into next chunk ─────────────
        previous_summary = generate_summary(
            chunk_text    = text,
            current_state = running_state,
        )

        print(f"[Pipeline] Carry-forward summary preview:")
        print("    " + previous_summary[:200].replace("\n", "\n    "))
        print()

    # ── Step 4: Save final output ─────────────────────────────────
    save_final(running_state)

    total = len(running_state.get("records", {}))
    print(f"\n[Pipeline] ✅ Done! Extracted {total} records from {len(ocr_pages)} pages.")
    print(f"[Pipeline] Output → {FINAL_OUTPUT_PATH}")

    return running_state


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # ✏️  Set your PDF path here
    # PDF_PATH = r"C:\Users\Vamsi\Desktop\mistral\01-12-24 Payroll.pdf"
    PDF_PATH = r"C:\Users\Vamsi\Desktop\mistral\Profit & Loss 2023.pdf"

    # Set to True to skip OCR and reuse output/ocr_results.json from a previous run
    SKIP_OCR = True

    if not SKIP_OCR and not Path(PDF_PATH).exists():
        print(f"❌ PDF not found: {PDF_PATH}")
        sys.exit(1)

    run_pipeline(pdf_path=PDF_PATH, skip_ocr=SKIP_OCR)