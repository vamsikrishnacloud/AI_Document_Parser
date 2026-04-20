# summarizer.py
"""
Step 3 — After each chunk, generate a short carry-forward summary
so the next chunk's extraction prompt stays aware of:
  - Which employees have been seen
  - Which checks have been recorded
  - Which fields are still null / incomplete
  - YTD gross values (critical for ER FUTA $7,000 wage base)
  - Any document structure patterns noticed
"""

import json
import requests

from config import (
    OPENAI_API_KEY,
    EXTRACTION_MODEL,
    SUMMARY_MAX_TOKENS,
)


def _call_llm(messages: list[dict], max_tokens: int) -> str:
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model":       EXTRACTION_MODEL,
        "messages":    messages,
        "max_tokens":  max_tokens,
        "temperature": 0.0,
    }
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers=headers,
        json=payload,
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()

# def _call_llm(messages: list[dict], max_tokens: int) -> str:
#     headers = {
#         "Authorization": f"Bearer {OPENAI_API_KEY}",
#         "Content-Type": "application/json",
#     }

#     # Convert messages → single input string (GPT-5 uses input instead of messages)
#     formatted_input = ""
#     for msg in messages:
#         role = msg["role"].upper()
#         formatted_input += f"{role}:\n{msg['content']}\n\n"

#     payload = {
#         "model": EXTRACTION_MODEL,   # 👈 switched model here
#         "input": messages,
#         "max_output_tokens": max_tokens,
#         "reasoning": {"effort": "low"},
        
#     }

#     resp = requests.post(
#         "https://api.openai.com/v1/responses",  # 👈 NEW endpoint
#         headers=headers,
#         json=payload,
#         timeout=60,
#     )
#     resp.raise_for_status()
#     data = resp.json()
#     # return resp.json()["output"][0]["content"][0]["text"].strip()
#     for block in data["output"]:
#         if block.get("type") == "message":
#             for content in block.get("content", []):
#                 if content.get("type") == "output_text":
#                     return content["text"].strip()

#     raise ValueError(f"[Summarizer] No output_text found. Response:\n{data}")

def generate_summary(chunk_text: str, current_state: dict) -> str:
    """
    Produce a concise carry-forward summary for the NEXT chunk prompt.

    Covers:
    - Employees seen so far (name + emp_id)
    - Number of checks recorded per employee
    - Latest YTD gross per employee (needed for ER FUTA wage base tracking)
    - Any fields still null that the next chunk should watch for
    - Document structure patterns (e.g. where dates/salaries appear)

    Args:
        chunk_text:     Raw text of the just-processed chunk
        current_state:  The running extracted JSON state so far

    Returns:
        Plain-text bullet-point summary.
    """
    # Build a compact employee summary to avoid token explosion
    employees_preview = []
    for key, emp in current_state.get("payroll_entries", {}).items():
        checks = emp.get("checks", [])
        latest_ytd = checks[-1].get("ytd_gross") if checks else None
        null_fields = [
            f for f in ["hire_date", "hourly_rate", "status", "state"]
            if not emp.get(f)
        ]
        employees_preview.append(
            f"  • {emp.get('employee_name', key)} (ID: {emp.get('emp_id', '?')}) "
            f"— {len(checks)} check(s), latest YTD gross: {latest_ytd}, "
            f"null fields: {null_fields or 'none'}"
        )

    employees_str = "\n".join(employees_preview) if employees_preview else "  (none yet)"

    system_prompt = (
        "You are a payroll document analysis assistant. "
        "Write a SHORT carry-forward summary for the next extraction step."
    )

    user_prompt = f"""
A chunk of a payroll document was just processed.

=== EMPLOYEES IN STATE SO FAR ===
{employees_str}

=== CHUNK TEXT (just processed, first 2000 chars) ===
{chunk_text[:2000]}{"... [truncated]" if len(chunk_text) > 2000 else ""}

Write a concise summary (max 10 bullet points) covering:
1. Employees found so far — name, ID, check count
2. YTD gross per employee (important for ER FUTA $7,000 wage base)
3. Which employees are still missing fields (hire_date, rate, SUI, etc.)
4. Any partially-seen employees whose data may continue in the next chunk
5. Document layout patterns noticed (e.g. "check date appears at top right",
   "SUI not present in this payroll", "tips line labeled 'Tips Not Paid#'")

Keep it under 200 words. Use bullet points.
""".strip()

    summary = _call_llm(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        max_tokens=SUMMARY_MAX_TOKENS,
    )

    print(f"[Summarizer] ✅ Summary generated ({len(summary)} chars)")
    return summary