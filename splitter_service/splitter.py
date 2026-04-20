# splitter.py
"""
Step 3 & 4 — Auto-merge similar category labels using GPT, then group
             CONSECUTIVE RUNS of the same category into separate PDFs.

Non-consecutive runs of the same type stay separate:
  b,b,b,a,c,a  →  b_1.pdf  a_1.pdf  c_1.pdf  a_2.pdf
  b,b,b,a,c,a,b,b,c,c → b_1.pdf  a_1.pdf  c_1.pdf  a_2.pdf  b_2.pdf  c_2.pdf
"""

import json
import re
from pathlib import Path
from collections import defaultdict

import fitz  # PyMuPDF
from openai import OpenAI

from config import OPENAI_API_KEY, OPENAI_CLASSIFY_MODEL

client = OpenAI(api_key=OPENAI_API_KEY)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1: Ask GPT to merge similar labels into canonical group names
# ─────────────────────────────────────────────────────────────────────────────

def auto_merge_categories(raw_labels: list[str]) -> dict[str, str]:
    """
    Call GPT ONCE with all unique labels and get back a label→canonical mapping.
    This is the only GPT call in splitter.py — keeps API usage minimal.
    """
    if not raw_labels:
        return {}

    unique_labels = sorted(set(raw_labels))

    if len(unique_labels) == 1:
        return {unique_labels[0]: unique_labels[0]}

    prompt = f"""You are a document classification expert.

Below is a list of document category labels that were automatically assigned to pages of a multi-document PDF.
Some labels refer to the SAME type of document but use slightly different wording.

Your job:
1. Group labels that refer to the same document type together.
2. Assign each group a SHORT canonical name (1-3 words, e.g. "Payroll", "Tax Return", "Bank Statement").
3. Every label must be assigned to exactly one group.
4. Do NOT merge labels that are genuinely different document types.
5. Choose canonical names that are clean, professional, and generic enough to be a filename.

Labels to group:
{json.dumps(unique_labels, indent=2)}

Respond ONLY with a valid JSON object mapping each original label exactly to its canonical group name.
No explanation, no markdown, no extra text.

Example format:
{{
  "Payroll Cost Report": "Payroll",
  "Payroll Summary by Employee": "Payroll",
  "Tax Return 1040": "Tax Return",
  "W-2 Form": "Tax Return"
}}"""

    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model=OPENAI_CLASSIFY_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                response_format={"type": "json_object"},
            )
            raw     = response.choices[0].message.content.strip()
            mapping = json.loads(raw)

            # Fill in any labels GPT missed (safety fallback)
            for label in unique_labels:
                if label not in mapping:
                    print(f"[MERGER] ⚠️  GPT missed label '{label}' — using as-is.")
                    mapping[label] = label

            canonical_counts = defaultdict(list)
            for k, v in mapping.items():
                canonical_counts[v].append(k)

            print(f"[MERGER] ✅ Merged {len(unique_labels)} labels → "
                  f"{len(canonical_counts)} canonical categories:")
            for canonical, members in sorted(canonical_counts.items()):
                if len(members) == 1 and members[0] == canonical:
                    print(f"         • {canonical}")
                else:
                    print(f"         • {canonical}  ← merged from: {members}")

            return mapping

        except json.JSONDecodeError as e:
            print(f"[MERGER] ⚠️  JSON parse error on attempt {attempt + 1}: {e}")
        except Exception as e:
            print(f"[MERGER] ⚠️  API error on attempt {attempt + 1}: {e}")

    # Full fallback — no merging
    print("[MERGER] ❌ Auto-merge failed — each label will be its own category.")
    return {label: label for label in unique_labels}


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2: Slugify, group consecutive pages, split PDF
# ─────────────────────────────────────────────────────────────────────────────

def slugify(text: str) -> str:
    """Convert a category name to a safe filename slug."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "_", text)
    return text


def group_consecutive_pages(classifications: list[dict]) -> list[dict]:
    """
    1. Auto-merge raw GPT labels into canonical categories (one GPT call).
    2. Walk through pages IN ORDER and collect consecutive runs of the same
       canonical category — each unbroken run becomes its own group/PDF.

    Example:
        Input categories (page order): b b b a c a b b c c
        Output groups:
          group_id=1  b  pages [1,2,3]
          group_id=1  a  pages [4]
          group_id=1  c  pages [5]
          group_id=2  a  pages [6]
          group_id=2  b  pages [7,8]
          group_id=2  c  pages [9,10]

    group_id counts how many times that category has appeared so far,
    so filenames become  b_1.pdf, a_1.pdf, c_1.pdf, a_2.pdf, b_2.pdf, c_2.pdf
    """
    if not classifications:
        return []

    # Sort by page number to be safe
    sorted_cls = sorted(classifications, key=lambda x: x["page"])

    raw_labels = [item["category"] for item in sorted_cls]
    merge_map  = auto_merge_categories(raw_labels)

    # ── Walk pages and detect consecutive runs ────────────────────────────────
    groups: list[dict] = []
    # Tracks how many runs of each canonical category we've seen so far
    run_count: dict[str, int] = defaultdict(int)

    current_category: str | None = None
    current_pages:    list[int]  = []

    def flush():
        """Close the current run and append to groups."""
        if current_pages:
            run_count[current_category] += 1
            groups.append({
                "category": current_category,
                "pages":    list(current_pages),
                "group_id": run_count[current_category],
            })

    for item in sorted_cls:
        canonical = merge_map.get(item["category"], item["category"])

        if canonical == current_category:
            # Same category — extend current run
            current_pages.append(item["page"])
        else:
            # Different category — close previous run, start a new one
            flush()
            current_category = canonical
            current_pages    = [item["page"]]

    flush()  # Don't forget the last run

    return groups


def split_and_save_pdfs(
    source_pdf_path: str,
    groups: list[dict],
    output_dir: str = "output",
) -> list[dict]:
    """
    For each group (consecutive run), extract pages from the source PDF
    and save as a new PDF.

    Filename format:  <slug>_<group_id>.pdf
      e.g.  payroll_1.pdf, payroll_2.pdf, bank_statement_1.pdf
    If a category only ever appears once, the _1 suffix is still added
    for consistency — callers can strip it if they prefer.
    """
    output_dir  = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n[SPLITTER] Opening source PDF: {source_pdf_path}")
    src_pdf     = fitz.open(source_pdf_path)
    total_pages = src_pdf.page_count
    print(f"[SPLITTER] Source has {total_pages} pages.")
    print(f"[SPLITTER] Creating {len(groups)} output PDF(s)...\n")

    saved_files = []

    for group in groups:
        category = group["category"]
        pages    = group["pages"]
        group_id = group["group_id"]

        slug     = slugify(category)
        filename = f"{slug}_{group_id}.pdf"
        out_path = output_dir / filename

        out_pdf  = fitz.open()
        skipped  = []

        for page_num in pages:
            zero_idx = page_num - 1
            if 0 <= zero_idx < total_pages:
                out_pdf.insert_pdf(src_pdf, from_page=zero_idx, to_page=zero_idx)
            else:
                skipped.append(page_num)

        if len(out_pdf) == 0:
            print(f"[SPLITTER] ⚠️  Skipping {filename} — no valid pages.")
            out_pdf.close()
            continue

        out_pdf.save(str(out_path))
        out_pdf.close()

        record = {
            "file":     filename,
            "category": category,
            "pages":    pages,
            "group_id": group_id,
            "path":     str(out_path),
        }
        saved_files.append(record)

        skipped_note = f" (skipped invalid pages: {skipped})" if skipped else ""
        page_summary = (
            f"pages {pages}" if len(pages) <= 12
            else f"pages {pages[0]}–{pages[-1]} ({len(pages)} total)"
        )
        print(f"[SPLITTER] ✅  Saved: {filename}  [{page_summary}]{skipped_note}")

    src_pdf.close()
    print(f"\n[SPLITTER] Done! {len(saved_files)} PDFs saved to '{output_dir}/'")
    return saved_files


def save_report(
    saved_files: list[dict],
    classifications: list[dict],
    report_path: str = "output/classification_report.json",
):
    """Save a full JSON report of the classification + splitting results."""
    raw_labels = [c["category"] for c in classifications]

    # Re-use the merge map that was already computed — but to avoid an extra
    # GPT call here, we derive it from the saved_files canonical names vs the
    # raw classifications stored in the cache.  If we can't match, fall back.
    canonical_set = sorted(set(f["category"] for f in saved_files))

    report = {
        "summary": {
            "total_pages":        len(classifications),
            "total_output_files": len(saved_files),
            "raw_categories":     sorted(set(raw_labels)),
            "merged_categories":  canonical_set,
        },
        "output_files":         saved_files,
        "page_classifications": classifications,
    }

    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)

    print(f"[REPORT]   Full report saved → {report_path}")
    return report