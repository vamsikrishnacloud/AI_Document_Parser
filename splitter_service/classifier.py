# classifier.py
"""
Step 2 — Classify each page using GPT-4o-mini in batches.
Categories are AUTO-DISCOVERED — no predefined labels needed.
Returns: [{"page": 1, "category": "Payroll"}, ...]
"""

import json
import time
from openai import OpenAI

from config import OPENAI_API_KEY, OPENAI_CLASSIFY_MODEL, BATCH_SIZE

client = OpenAI(api_key=OPENAI_API_KEY)


SYSTEM_PROMPT = """You are an expert document classifier for insurance and business documents.

You will receive text from pages of a multi-document PDF. Your job is to assign each page to a document category.

════════════════════════════════════════════════
CRITICAL RULES — READ CAREFULLY
════════════════════════════════════════════════

1. CONTINUATION PAGES MUST SHARE THE SAME CATEGORY
   - If a page continues the same document as the previous page 
     (same employee, same pay period, same form, same report), 
     give it the EXACT SAME category label.
   - Look for clues: "Page 2 of 3", "Continued", same header/footer,
     same employee name, same form number, same date range.
   - Do NOT create a new category just because a page has no header.

2. USE SPECIFIC, CONSISTENT CATEGORY NAMES
   - Be specific: "Payroll Register", "W-2 Form", "Bank Statement", 
     "Invoice", "Workers Comp Report", "Tax Return 1040" etc.
   - Once you choose a name for a document type, use it EXACTLY the 
     same way for every page of that type — spelling, capitalisation, everything.
   - Do NOT use "Page 2 of Payroll" — just use "Payroll Register".

3. ONE CATEGORY PER PAGE
   - Each page gets exactly one category string.
   - If a page has mixed content, choose the dominant document type.


════════════════════════════════════════════════
OUTPUT FORMAT
════════════════════════════════════════════════
Respond ONLY with a valid JSON array. No explanation, no markdown, no extra text.

[
  {"page": <page_number>, "category": "<document type>"},
  ...
]"""


def build_user_prompt(batch: list[dict]) -> str:
    """Build the user message for a batch of pages."""
    lines = [
        "Classify each of the following pages.\n",
        "Remember: continuation pages of the same document MUST have the same category.\n"
    ]
    for item in batch:
        lines.append(f"--- PAGE {item['page']} ---")
        lines.append(item["text"] if item["text"] else "[No text found on this page]")
        lines.append("")
    return "\n".join(lines)


def classify_batch(batch: list[dict], retries: int = 3) -> list[dict]:
    """Send a batch of pages to GPT-4o-mini and return classifications."""
    user_prompt = build_user_prompt(batch)

    for attempt in range(retries):
        try:
            response = client.chat.completions.create(
                model=OPENAI_CLASSIFY_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": user_prompt},
                ],
                temperature=0,          # Deterministic output
                response_format={"type": "json_object"},  # Force JSON mode
            )

            raw = response.choices[0].message.content.strip()

            # GPT JSON mode wraps in object — handle both array and wrapped formats
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
            # Sometimes GPT wraps: {"pages": [...]} or {"classifications": [...]}
            for key in parsed:
                if isinstance(parsed[key], list):
                    return parsed[key]

        except json.JSONDecodeError as e:
            print(f"[CLASSIFIER] ⚠️  JSON parse error on attempt {attempt+1}: {e}")
            time.sleep(2)
        except Exception as e:
            print(f"[CLASSIFIER] ⚠️  API error on attempt {attempt+1}: {e}")
            time.sleep(5)

    # Fallback: mark all pages in batch as Unknown
    print(f"[CLASSIFIER] ❌ Failed after {retries} attempts. Marking batch as Unknown.")
    return [{"page": item["page"], "category": "Unknown"} for item in batch]


def classify_all_pages(ocr_results: list[dict]) -> list[dict]:
    """
    Classify all pages in batches.
    Uses a larger overlap window so continuation pages are classified correctly.

    Args:
        ocr_results: [{"page": 1, "text": "..."}, ...]

    Returns:
        [{"page": 1, "category": "Payroll Register"}, ...]
    """
    print(f"\n[CLASSIFIER] Classifying {len(ocr_results)} pages "
          f"in batches of {BATCH_SIZE} using {OPENAI_CLASSIFY_MODEL}...")

    all_classifications: list[dict] = []

    # ── Use overlapping batches so continuation pages have context ──────────
    # Each batch includes the last 2 pages of the previous batch as context,
    # but we only keep the new results (not the repeated pages).
    OVERLAP = 2  # pages of context carried forward

    i = 0
    while i < len(ocr_results):
        # Build batch: include up to OVERLAP previous pages for context
        context_start = max(0, i - OVERLAP)
        batch = ocr_results[context_start : i + BATCH_SIZE]

        batch_num    = (i // BATCH_SIZE) + 1
        total_batches = (len(ocr_results) + BATCH_SIZE - 1) // BATCH_SIZE

        print(f"[CLASSIFIER] Batch {batch_num}/{total_batches} "
              f"(classifying pages {ocr_results[i]['page']}–"
              f"{ocr_results[min(i + BATCH_SIZE - 1, len(ocr_results)-1)]['page']})...")

        results = classify_batch(batch)

        # Only keep results for the NEW pages (not the overlap context)
        new_page_numbers = {item["page"] for item in ocr_results[i : i + BATCH_SIZE]}
        new_results = [r for r in results if r["page"] in new_page_numbers]

        all_classifications.extend(new_results)

        i += BATCH_SIZE

        # Small delay to avoid rate limits
        if i < len(ocr_results):
            time.sleep(0.5)

    # Sort by page number to be safe
    all_classifications.sort(key=lambda x: x["page"])

    # ── Post-process: merge near-duplicate category names ───────────────────
    # e.g. "Payroll" vs "Payroll Register" → keep most common variant
    all_classifications = _normalise_categories(all_classifications)

    # Print discovered categories
    categories = sorted(set(c["category"] for c in all_classifications))
    print(f"\n[CLASSIFIER] ✅ Done! Discovered {len(categories)} document types:")
    for cat in categories:
        count = sum(1 for c in all_classifications if c["category"] == cat)
        print(f"             • {cat}: {count} page(s)")

    return all_classifications


def _normalise_categories(classifications: list[dict]) -> list[dict]:
    """
    If GPT used slightly different names for the same document type across
    batches (e.g. 'Payroll' vs 'Payroll Register'), unify them to the most
    common variant so all pages end up in the same output PDF.
    """
    from collections import Counter

    # Count occurrences of each category label
    counts = Counter(c["category"] for c in classifications)

    # Build a simple normalisation map:
    # If one label is a substring of another, redirect the less common one
    # to the more common one.
    labels = list(counts.keys())
    remap: dict[str, str] = {}

    for a in labels:
        for b in labels:
            if a == b:
                continue
            # If 'a' is contained within 'b' (or vice versa), keep the more common
            if a.lower() in b.lower() or b.lower() in a.lower():
                winner = a if counts[a] >= counts[b] else b
                loser  = b if winner == a else a
                if loser not in remap:
                    remap[loser] = winner

    if remap:
        print(f"[CLASSIFIER] 🔀 Normalising category names: {remap}")
        for item in classifications:
            if item["category"] in remap:
                item["category"] = remap[item["category"]]

    return classifications


def save_classifications(classifications: list[dict], out_path: str = "output/classifications.json"):
    """Save classification results for debugging / --skip-classify cache."""
    from pathlib import Path
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(classifications, f, indent=2)
    print(f"[CLASSIFIER] Classifications saved → {out_path}")