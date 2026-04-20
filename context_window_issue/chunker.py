# chunker.py
"""
Step 2 — Split OCR pages into context-carrying chunks.

Each chunk looks like:
{
    "chunk_index": 0,
    "page_range": [1, 5],
    "text": "...combined text of pages 1-5...",
    "previous_summary": ""          ← empty for chunk 0
}
{
    "chunk_index": 1,
    "page_range": [6, 10],
    "text": "...combined text of pages 6-10...",
    "previous_summary": "...summary of chunk 0..."   ← carries context forward
}
"""

import json
from pathlib import Path

from config import CHUNK_SIZE, CHUNKS_DEBUG_PATH


def build_chunks(ocr_pages: list[dict], chunk_size: int = CHUNK_SIZE) -> list[dict]:
    """
    Split OCR pages into overlapping context chunks.

    Args:
        ocr_pages:   Output from ocr.py  →  [{"page": 1, "text": "..."}, ...]
        chunk_size:  Number of pages per chunk (default from config)

    Returns:
        List of chunk dicts. previous_summary is empty string until
        summarizer.py fills it in (done in pipeline.py).
    """
    chunks = []

    # Sort pages just in case OCR returned them out of order
    ocr_pages = sorted(ocr_pages, key=lambda p: p["page"])

    total_pages = len(ocr_pages)
    print(f"[Chunker] Total pages: {total_pages} | Chunk size: {chunk_size}")

    for i in range(0, total_pages, chunk_size):
        page_slice   = ocr_pages[i : i + chunk_size]
        page_numbers = [p["page"] for p in page_slice]

        # Combine page texts with clear page markers so the LLM knows boundaries
        combined_text = "\n\n".join(
            f"--- PAGE {p['page']} ---\n{p['text']}"
            for p in page_slice
        )

        chunk = {
            "chunk_index":      len(chunks),
            "page_range":       [page_numbers[0], page_numbers[-1]],
            "text":             combined_text,
            "previous_summary": "",   # filled later by pipeline
        }
        chunks.append(chunk)

    print(f"[Chunker] ✅ Built {len(chunks)} chunks.")
    return chunks


def save_chunks_debug(chunks: list[dict], path: str = CHUNKS_DEBUG_PATH):
    """Save chunk structure for debugging (without heavy text if needed)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    debug = [
        {
            "chunk_index":  c["chunk_index"],
            "page_range":   c["page_range"],
            "text_length":  len(c["text"]),
            "has_summary":  bool(c["previous_summary"]),
        }
        for c in chunks
    ]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(debug, f, indent=2)
    print(f"[Chunker] Debug info saved → {path}")