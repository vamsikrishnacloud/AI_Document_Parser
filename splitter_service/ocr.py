# ocr.py
"""
Step 1 — Extract text from every page of the PDF using Mistral OCR.
Returns a list of dicts: [{"page": 1, "text": "..."}, ...]
"""

import base64
import json
import sys
from pathlib import Path

import requests
from tqdm import tqdm

from config import MISTRAL_API_KEY, MISTRAL_OCR_MODEL, MAX_CHARS_PER_PAGE


def pdf_to_base64(pdf_path: str) -> str:
    """Read PDF file and encode it as base64."""
    with open(pdf_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def extract_text_with_mistral_ocr(pdf_path: str) -> list[dict]:
    """
    Send the full PDF to Mistral OCR and get per-page text back.

    Returns:
        [{"page": 1, "text": "extracted text..."}, ...]
    """
    print(f"\n[OCR] Loading PDF: {pdf_path}")
    pdf_b64 = pdf_to_base64(pdf_path)

    print(f"[OCR] Sending to Mistral OCR ({MISTRAL_OCR_MODEL})...")

    headers = {
        "Authorization": f"Bearer {MISTRAL_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": MISTRAL_OCR_MODEL,
        "document": {
            "type": "document_url",
            "document_url": f"data:application/pdf;base64,{pdf_b64}",
        },
        "include_image_base64": False,  # We only need text
    }

    response = requests.post(
        "https://api.mistral.ai/v1/ocr",
        headers=headers,
        json=payload,
        timeout=300,  # Large PDFs can take time
    )

    if response.status_code != 200:
        print(f"[OCR] ❌ Error {response.status_code}: {response.text}")
        sys.exit(1)

    result = response.json()

    # Mistral OCR returns pages in result["pages"]
    pages_data = result.get("pages", [])

    if not pages_data:
        print("[OCR] ❌ No pages returned from Mistral OCR.")
        sys.exit(1)

    print(f"[OCR] ✅ Got {len(pages_data)} pages from OCR.")

    # Normalize into clean list
    extracted = []
    for page in pages_data:
        page_num  = page.get("index", 0) + 1          # Mistral uses 0-based index
        page_text = page.get("markdown", "").strip()   # Mistral returns markdown text

        # # Truncate to save tokens during classification
        # if len(page_text) > MAX_CHARS_PER_PAGE:
        #     page_text = page_text[:MAX_CHARS_PER_PAGE] + "... [truncated]"

        extracted.append({"page": page_num, "text": page_text})

    return extracted


def save_ocr_results(extracted: list[dict], out_path: str = "output/ocr_results.json"):
    """Save OCR results to JSON (useful for debugging / re-running without re-OCRing)."""
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(extracted, f, indent=2, ensure_ascii=False)
    print(f"[OCR] OCR results saved → {out_path}")


def load_ocr_results(path: str = "output/ocr_results.json") -> list[dict]:
    """Load previously saved OCR results (skip re-OCR)."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)