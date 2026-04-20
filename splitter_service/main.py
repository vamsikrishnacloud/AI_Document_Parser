# main.py

import json
import sys
from pathlib import Path

from config import OUTPUT_DIR
from ocr import extract_text_with_mistral_ocr, save_ocr_results, load_ocr_results
from classifier import classify_all_pages, save_classifications
from splitter import group_consecutive_pages, split_and_save_pdfs, save_report

# ── Configuration ─────────────────────────────────────────────────────────────
# PDF_PATH    = r"splitter_service\Insurance Information.pdf"   # ← paste your path here
PDF_PATH    = r"C:\Users\Vamsi\Downloads\ilovepdf_merged (1).pdf" 
OUTPUT_DIR  = OUTPUT_DIR
SKIP_OCR      = False   # Set True to reuse cached output/ocr_results.json
SKIP_CLASSIFY = False   # Set True to reuse cached output/classifications.json
# ─────────────────────────────────────────────────────────────────────────────


def main():
    pdf_path  = PDF_PATH
    output_dir = OUTPUT_DIR
    ocr_cache  = f"{output_dir}/ocr_results.json"
    cls_cache  = f"{output_dir}/classifications.json"

    # ── Validate PDF ──────────────────────────────────────────────────────────
    if not Path(pdf_path).exists():
        print(f"❌ PDF not found: {pdf_path}")
        sys.exit(1)

    print("=" * 60)
    print("  PDF Auto-Classifier Pipeline")
    print("=" * 60)
    print(f"  Input PDF : {pdf_path}")
    print(f"  Output Dir: {output_dir}")
    print("=" * 60)

    # ── Step 1: OCR ───────────────────────────────────────────────────────────
    if SKIP_OCR:
        print("\n[STEP 1] Skipping OCR — loading from cache...")
        ocr_results = load_ocr_results(ocr_cache)
        print(f"[STEP 1] Loaded {len(ocr_results)} pages from {ocr_cache}")
    else:
        print("\n[STEP 1] Running Mistral OCR...")
        ocr_results = extract_text_with_mistral_ocr(pdf_path)
        save_ocr_results(ocr_results, ocr_cache)

    # ── Step 2: Classify ──────────────────────────────────────────────────────
    if SKIP_CLASSIFY:
        print("\n[STEP 2] Skipping classification — loading from cache...")
        with open(cls_cache) as f:
            classifications = json.load(f)
        print(f"[STEP 2] Loaded {len(classifications)} classifications from {cls_cache}")
    else:
        print("\n[STEP 2] Classifying pages with GPT-4o-mini...")
        classifications = classify_all_pages(ocr_results)
        save_classifications(classifications, cls_cache)

    # ── Step 3: Group consecutive pages ───────────────────────────────────────
    print("\n[STEP 3] Grouping consecutive pages by category...")
    groups = group_consecutive_pages(classifications)

    print(f"\n  Found {len(groups)} consecutive group(s):")
    for g in groups:
        print(f"   → [{g['category']}] Group #{g['group_id']} — "
              f"Pages: {g['pages'][0]}–{g['pages'][-1]} ({len(g['pages'])} pages)")

    # ── Step 4: Split & Save PDFs ─────────────────────────────────────────────
    print("\n[STEP 4] Splitting PDF and saving output files...")
    saved_files = split_and_save_pdfs(pdf_path, groups, output_dir)

    # ── Final Report ──────────────────────────────────────────────────────────
    report = save_report(saved_files, classifications, f"{output_dir}/classification_report.json")

    print("\n" + "=" * 60)
    print("  ✅ Pipeline Complete!")
    print("=" * 60)
    print(f"  Total pages processed : {len(classifications)}")
    print(f"  Output PDFs created   : {len(saved_files)}")
    print(f"  Categories discovered : {', '.join(report['summary']['merged_categories'])}")
    print(f"  Output folder         : {output_dir}/")
    print("=" * 60)


if __name__ == "__main__":
    main()