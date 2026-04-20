# # extractor.py
# """
# Step 4 — For each chunk, call the LLM with:
#   - The current running state (previously extracted data)
#   - The previous chunk's carry-forward summary
#   - The current chunk's raw text

# Returns the FULL updated state JSON after processing the chunk.
# """

# import json
# import re

# import requests

# from config import (
#     OPENAI_API_KEY,
#     EXTRACTION_MODEL,
#     EXTRACTION_MAX_TOKENS,
#     EXTRACTION_TEMPERATURE,
# )
# def _call_llm(messages: list[dict]) -> str:
#     """Minimal OpenAI-compatible chat call."""
#     headers = {
#         "Authorization": f"Bearer {OPENAI_API_KEY}",
#         "Content-Type": "application/json",
#     }
#     payload = {
#         "model":       EXTRACTION_MODEL,
#         "messages":    messages,
#         "max_tokens":  EXTRACTION_MAX_TOKENS,
#         "temperature": EXTRACTION_TEMPERATURE,
#     }
#     resp = requests.post(
#         "https://api.openai.com/v1/chat/completions",
#         headers=headers,
#         json=payload,
#         timeout=120,
#     )
#     resp.raise_for_status()
#     return resp.json()["choices"][0]["message"]["content"].strip()
 

# # def _call_llm(messages: list[dict]) -> str:
# #     headers = {
# #         "Authorization": f"Bearer {OPENAI_API_KEY}",
# #         "Content-Type": "application/json",
# #     }

# #     payload = {
# #         "model": EXTRACTION_MODEL,
# #         "input": messages,  # ✅ DIRECTLY pass messages (no string conversion)
# #         "max_output_tokens": EXTRACTION_MAX_TOKENS,
# #         "reasoning": {"effort": "low"},
# #     }

# #     resp = requests.post(
# #         "https://api.openai.com/v1/responses",
# #         headers=headers,
# #         json=payload,
# #         timeout=120,
# #     )

# #     # 👇 VERY IMPORTANT (debug)
# #     if resp.status_code != 200:
# #         print("❌ OpenAI Error:", resp.text)

# #     resp.raise_for_status()

# #     data = resp.json()

# #     # ✅ safer extraction
# #     try:
# #         for block in data["output"]:
# #             if block.get("type") == "message":
# #                 for content in block.get("content", []):
# #                     if content.get("type") == "output_text":
# #                         return content["text"].strip()

# #         raise ValueError(f"[LLM] No output_text found in response. Full response:\n{data}")
# #     except (KeyError, IndexError):
# #         print("⚠️ Unexpected response format:", data)
# #         raise


# def _parse_json_from_response(raw: str) -> dict:
#     """
#     Robustly extract JSON from LLM response.
#     Handles cases where model wraps JSON in ```json ... ``` fences.
#     """
#     cleaned = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
#     try:
#         return json.loads(cleaned)
#     except json.JSONDecodeError as e:
#         match = re.search(r"\{.*\}", cleaned, re.DOTALL)
#         if match:
#             try:
#                 return json.loads(match.group())
#             except json.JSONDecodeError:
#                 pass
#         raise ValueError(
#             f"[Extractor] Could not parse JSON from LLM response.\n"
#             f"Raw response:\n{raw[:500]}"
#         ) from e


# SYSTEM_PROMPT = """You are a payroll data extraction and mapping specialist for insurance claims.

# ═══════════════════════════════════════════
# PART 1 — TARGET TEMPLATE COLUMNS
# ═══════════════════════════════════════════
# Date              → Payroll check date (MM/DD/YYYY)
# Period Beg Date   → Pay period start date
# Period End Date   → Pay period end date
# Gross             → Total gross wages
# Overtime          → Overtime portion of gross (if separated)
# Tips              → Tips (if reported separately)
# ER FUTA           → Employer Federal Unemployment Tax
# ER FICA SS        → Employer Social Security tax (6.2% of gross)
# ER FICA Med       → Employer Medicare tax (1.45% of gross)
# SUI               → State Unemployment Insurance (employer portion)
# ER %              → (ER FUTA + ER FICA SS + ER FICA Med + SUI) / Gross * 100

# ═══════════════════════════════════════════
# PART 2 — EXTRACTION RULES
# ═══════════════════════════════════════════
# For EACH employee paycheck found:

# 1. DATE           — check/pay date, format MM/DD/YYYY
# 2. PERIOD DATES   — start/end if shown, else null
# 3. GROSS          — "Gross Wage" field, total before deductions
# 4. OVERTIME       — separate "Overtime" earnings line; 0.00 if not broken out
# 5. TIPS           — "Tips" or "Tips Not Paid#" line dollar amount; 0.00 if absent
#                     "Tips Not Paid#" = reported but not in gross — still capture it
# 6. ER FICA SS     — look for "SOC SEC EE" / "FICA SS"; calculate gross * 0.062 if missing
# 7. ER FICA Med    — look for "MED EE" / "FICA Med"; calculate gross * 0.0145 if missing
# 8. ER FUTA        — 0.6% of first $7,000 YTD per employee
#                     If YTD wages exceed $7,000, ER FUTA = 0.00
#                     Formula: min(gross, max(0, 7000 - (ytd_gross - gross))) * 0.006
# 9. SUI            — extract if shown; null if not (rate varies by state)
# 10. ER %          — (ER FUTA + ER FICA SS + ER FICA Med + SUI) / Gross * 100, 1 decimal
#                     If SUI is null, compute without it

# ═══════════════════════════════════════════
# PART 3 — AGGREGATION RULES
# ═══════════════════════════════════════════
# - ONE entry per employee, with a "checks" array containing each paycheck
# - Multiple employees on the same pay date → separate entries
# - Sort checks by date ascending
# - Include employee name, ID, hire date, hourly rate, status, state if shown

# ═══════════════════════════════════════════
# PART 4 — EDGE CASES
# ═══════════════════════════════════════════
# - Gross = 0.00 → still include the row with all zeros
# - Missing field → null (never skip the employee)
# - Negative values (voids/reversals) → keep as negative
# - Do NOT duplicate employees across chunks — merge into existing records

# ═══════════════════════════════════════════
# PART 5 — RUNNING STATE RULES
# ═══════════════════════════════════════════
# You will receive the EXISTING extracted state JSON.
# - PRESERVE all existing records exactly
# - ADD new checks to existing employees if found
# - ADD new employees if newly encountered
# - UPDATE null fields if new information fills them
# - NEVER delete or overwrite a non-null value with null
# - NEVER duplicate a check (match by date + check_number)

# ═══════════════════════════════════════════
# PART 6 — OUTPUT FORMAT
# ═══════════════════════════════════════════
# Return ONLY valid JSON, no markdown, no backticks, no explanation.

# {
#   "named_insured": "",
#   "ordinary_payroll_ends": "",
#   "payroll_entries": {
#     "<employee_name>_<emp_id>": {
#       "employee_name": "",
#       "emp_id": "",
#       "hire_date": "",
#       "hourly_rate": 0.00,
#       "status": "",
#       "state": "",
#       "checks": [
#         {
#           "date": "",
#           "period_beg_date": "",
#           "period_end_date": "",
#           "gross": 0.00,
#           "overtime": 0.00,
#           "tips": 0.00,
#           "er_futa": 0.00,
#           "er_fica_ss": 0.00,
#           "er_fica_med": 0.00,
#           "sui": null,
#           "er_percentage": 0.0,
#           "ytd_gross": 0.00,
#           "check_number": "",
#           "net_pay": 0.00,
#           "payment_method": ""
#         }
#       ],
#       "pre_loss_average": {
#         "gross": 0.00,
#         "overtime": 0.00,
#         "tips": 0.00,
#         "er_futa": 0.00,
#         "er_fica_ss": 0.00,
#         "er_fica_med": 0.00,
#         "sui": null,
#         "er_percentage": 0.0
#       },
#       "number_of_periods": 0,
#       "continuing_payroll": 0.00
#     }
#   }
# }

# FINAL VALIDATION before returning:
# 1. Every employee visible in the text has an entry
# 2. ER FICA SS ≈ Gross * 0.062 (within $0.02 rounding)
# 3. ER FICA Med ≈ Gross * 0.0145 (within $0.02 rounding)
# 4. ER % = (sum of employer taxes / gross) * 100
# 5. Return ONLY the JSON object"""


# def extract_chunk(
#     chunk_text: str,
#     current_state: dict,
#     previous_summary: str,
#     chunk_index: int,
#     page_range: list[int],
# ) -> dict:
#     """
#     Process one chunk and return the fully updated state.

#     Args:
#         chunk_text:        Raw OCR text for this chunk (with page markers)
#         current_state:     The running extracted data so far
#         previous_summary:  Carry-forward summary from the previous chunk
#         chunk_index:       0-based chunk number (for logging)
#         page_range:        [first_page, last_page] of this chunk

#     Returns:
#         Updated state dict matching the payroll JSON schema above.
#     """
#     state_json = json.dumps(current_state, indent=2, ensure_ascii=False)

#     user_prompt = f"""
# === CONTEXT FROM PREVIOUS CHUNKS ===
# {previous_summary if previous_summary else "(This is the first chunk — no prior context)"}

# === EXISTING EXTRACTED STATE (DO NOT LOSE ANY OF THIS) ===
# {state_json}

# === NEW PAYROLL TEXT (Pages {page_range[0]}–{page_range[1]}) ===
# {chunk_text}

# Process the new text above.
# - Add new checks to existing employees where matched by name/ID.
# - Add new employees if newly found.
# - Fill in any null fields if the new text provides the value.
# - Return the COMPLETE updated JSON with ALL employees and ALL their checks.
# """.strip()

#     print(
#         f"[Extractor] Processing chunk {chunk_index} "
#         f"(pages {page_range[0]}–{page_range[1]}) ..."
#     )

#     raw_response = _call_llm(
#         messages=[
#             {"role": "system", "content": SYSTEM_PROMPT},
#             {"role": "user",   "content": user_prompt},
#         ]
#     )

#     updated_state = _parse_json_from_response(raw_response)

#     # Safety: ensure payroll_entries key always exists
#     if "payroll_entries" not in updated_state:
#         updated_state["payroll_entries"] = {}

#     record_count = len(updated_state.get("payroll_entries", {}))
#     print(
#         f"[Extractor] ✅ Chunk {chunk_index} done. "
#         f"Total employees in state: {record_count}"
#     )

#     return updated_state

import json
import re
import requests

from config import (
    OPENAI_API_KEY,
    EXTRACTION_MODEL,
    EXTRACTION_MAX_TOKENS,
    EXTRACTION_TEMPERATURE,
)

def _call_llm(messages: list[dict]) -> str:
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": EXTRACTION_MODEL,
        "input": messages,
        "max_output_tokens": EXTRACTION_MAX_TOKENS,
        "temperature": EXTRACTION_TEMPERATURE,
    }
    resp = requests.post(
        "https://api.openai.com/v1/responses",
        headers=headers,
        json=payload,
        timeout=120,
    )
    if resp.status_code != 200:
        print("❌ OpenAI Error:", resp.text)
    resp.raise_for_status()

    data = resp.json()

    for block in data["output"]:
        if block.get("type") == "message":
            for content in block.get("content", []):
                if content.get("type") == "output_text":
                    return content["text"].strip()

    raise ValueError(f"[LLM] No output_text found in response. Full response:\n{data}")


def _parse_json_from_response(raw: str) -> dict:
    cleaned = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
        raise ValueError(
            f"[Extractor] Could not parse JSON from LLM response.\n"
            f"Raw response:\n{raw[:500]}"
        ) from e


def _merge_states(current_state: dict, partial: dict) -> dict:
    """
    Merge a partial LLM response (only new/updated employees)
    into the full running state.
    """
    merged = json.loads(json.dumps(current_state))  # deep copy

    # Update top-level fields only if the new value is non-empty
    if partial.get("named_insured"):
        merged["named_insured"] = partial["named_insured"]
    if partial.get("ordinary_payroll_ends"):
        merged["ordinary_payroll_ends"] = partial["ordinary_payroll_ends"]

    for key, emp in partial.get("payroll_entries", {}).items():
        if key in merged.get("payroll_entries", {}):
            # Employee already exists — append only truly new checks
            existing_keys = {
                (c.get("date"), c.get("check_number"))
                for c in merged["payroll_entries"][key]["checks"]
            }
            for check in emp.get("checks", []):
                check_key = (check.get("date"), check.get("check_number"))
                if check_key not in existing_keys:
                    merged["payroll_entries"][key]["checks"].append(check)
                    existing_keys.add(check_key)

            # Fill in any null employee-level fields with new data
            for field in ["hire_date", "hourly_rate", "status", "state", "emp_id"]:
                if not merged["payroll_entries"][key].get(field) and emp.get(field):
                    merged["payroll_entries"][key][field] = emp[field]
        else:
            # Brand new employee — add them
            if "payroll_entries" not in merged:
                merged["payroll_entries"] = {}
            merged["payroll_entries"][key] = emp

    return merged


SYSTEM_PROMPT = """You are a payroll data extraction and mapping specialist for insurance claims.

═══════════════════════════════════════════
PART 1 — TARGET TEMPLATE COLUMNS
═══════════════════════════════════════════
Date              → Payroll check date (MM/DD/YYYY)
Period Beg Date   → Pay period start date
Period End Date   → Pay period end date
Gross             → Total gross wages
Overtime          → Overtime portion of gross (if separated)
Tips              → Tips (if reported separately)
ER FUTA           → Employer Federal Unemployment Tax
ER FICA SS        → Employer Social Security tax (6.2% of gross)
ER FICA Med       → Employer Medicare tax (1.45% of gross)
SUI               → State Unemployment Insurance (employer portion)
ER %              → (ER FUTA + ER FICA SS + ER FICA Med + SUI) / Gross * 100

═══════════════════════════════════════════
PART 2 — EXTRACTION RULES
═══════════════════════════════════════════
For EACH employee paycheck found:

1. DATE           — check/pay date, format MM/DD/YYYY
2. PERIOD DATES   — start/end if shown, else null
3. GROSS          — "Gross Wage" field, total before deductions
4. OVERTIME       — separate "Overtime" earnings line; 0.00 if not broken out
5. TIPS           — "Tips" or "Tips Not Paid#" line dollar amount; 0.00 if absent
6. ER FICA SS     — look for "SOC SEC EE" / "FICA SS"; calculate gross * 0.062 if missing
7. ER FICA Med    — look for "MED EE" / "FICA Med"; calculate gross * 0.0145 if missing
8. ER FUTA        — 0.6% of first $7,000 YTD per employee
9. SUI            — extract if shown; null if not
10. ER %          — (ER FUTA + ER FICA SS + ER FICA Med + SUI) / Gross * 100, 1 decimal

═══════════════════════════════════════════
PART 3 — AGGREGATION RULES
═══════════════════════════════════════════
- ONE entry per employee, with a "checks" array containing each paycheck
- Multiple employees on the same pay date → separate entries
- Sort checks by date ascending

═══════════════════════════════════════════
PART 4 — EDGE CASES
═══════════════════════════════════════════
- Gross = 0.00 → still include the row with all zeros
- Missing field → null (never skip the employee)
- Negative values (voids/reversals) → keep as negative

═══════════════════════════════════════════
PART 5 — OUTPUT FORMAT
═══════════════════════════════════════════
Return ONLY valid JSON for NEW or UPDATED employees found in this chunk.
Do NOT re-output employees who have no new data in this chunk.

{
  "named_insured": "",
  "ordinary_payroll_ends": "",
  "payroll_entries": {
    "<employee_name>_<emp_id>": {
      "employee_name": "",
      "emp_id": "",
      "hire_date": "",
      "hourly_rate": 0.00,
      "status": "",
      "state": "",
      "checks": [
        {
          "date": "",
          "period_beg_date": "",
          "period_end_date": "",
          "gross": 0.00,
          "overtime": 0.00,
          "tips": 0.00,
          "er_futa": 0.00,
          "er_fica_ss": 0.00,
          "er_fica_med": 0.00,
          "sui": null,
          "er_percentage": 0.0,
          "ytd_gross": 0.00,
          "check_number": "",
          "net_pay": 0.00,
          "payment_method": ""
        }
      ],
      "pre_loss_average": {
        "gross": 0.00,
        "overtime": 0.00,
        "tips": 0.00,
        "er_futa": 0.00,
        "er_fica_ss": 0.00,
        "er_fica_med": 0.00,
        "sui": null,
        "er_percentage": 0.0
      },
      "number_of_periods": 0,
      "continuing_payroll": 0.00
    }
  }
}

# # Return ONLY the JSON object. No markdown, no backticks, no explanation."""
# SYSTEM_PROMPT = """You are a financial document data extraction specialist. Carefully analyze this 
# Profit & Loss statement and extract data for EVERY month present in the document.

# EXTRACTION RULES:
# 1. Extract values exactly, but convert them into valid JSON numeric format (remove commas, preserve decimals)
# 2. If a line item is NOT present in the document, return 0.00
# 3. If a month is NOT present in the document, exclude it entirely
# 4. Do NOT infer, calculate, or estimate any values
# 5. Map the document's line items to the closest matching standard category below
# 6. Negative values should be returned as negative numbers (e.g., -18.21)
# 7. Return ONLY valid JSON — no explanation, no markdown, no backticks

# CATEGORY MAPPING RULES (map document line items → standard categories):
# "Sales / Total Income / Revenue" → net_sales
# "Purchases / Cost of Goods Sold / COGS" → cost_of_sales
# "Gross Profit" → gross_profit
# "Advertising / Advertising and Promotion" → advertising
# "Automobile / Auto / Vehicle Expense" → auto_expense
# "Auto Lease / Vehicle Lease" → auto_lease_expense
# "Bank Service Charges / Bank Fees" → bank_charges
# "Computer / Internet / Technology Expense" → computer_expenses
# "Contract Labor / Subcontractors" → contract_labor
# "Credit Card Fees / Merchant Fees / Processing Fees" → credit_card_fees
# "Donations / Charitable Contributions" → donations
# "Dues / Subscriptions / Memberships" → dues_subscriptions
# "Meals and Entertainment / Entertainment" → entertainment
# "Equipment Lease / Equipment Rental" → equipment_rental
# "Professional Fees / Filing Fees / Service Fees" → fees
# "Freight / Postage / Shipping" → freight_postage
# "Payroll / Wages / Salaries / Gross Wages" → gross_wages
# "Insurance Expense" → insurance
# "Interest Expense / Finance Charges" → interest
# "Maintenance - Cleaning / Janitorial / Cleaning" → janitorial
# "Legal / Accounting / Professional Fees" → legal_accounting_professional
# "Licenses / Permits / Taxes" → licenses_taxes
# "Miscellaneous / Other Expense" → miscellaneous_expense
# "Office Supplies / Office Expense" → office_expenses
# "Officer Wages / Owner Salary / Owner Draw" → officer_wages
# "Parking / Parking Fees" → parking
# "Payroll Taxes / FICA / Employer Taxes" → payroll_taxes
# "Promotion / Marketing" → promotion
# "Property Tax / Real Estate Tax" → property_taxes
# "Rent Expense / Lease Expense" → rent_expense
# "Repairs and Maintenance / Repairs" → repairs_maintenance
# "Security / Security System" → security
# "Telephone / Phone / Communication" → telephone
# "Travel Expense / Travel" → travel
# "Unemployment / FUTA / SUTA" → unemployment_taxes
# "Uniform / Work Clothing" → uniform
# "Utilities / Electric / Gas / Water" → utilities
# "Supplies" → miscellaneous_expense  ← map unmapped supplies here
# "Depreciation" → miscellaneous_expense  ← map unmapped items here

# COGS CALCULATION:
# cogs_percentage = (cost_of_sales / net_sales) * 100
# Round to 2 decimal places
# If net_sales is 0, return 0.00

# OPERATING EXPENSES:
# operating_expenses = sum of ALL individual expense line items listed below gross_profit
# Do NOT include cost_of_sales in operating_expenses

# Return data in this exact JSON structure:

# {
#   "company_name": "",
#   "period": "",
#   "basis": "",
#   "months": {
#     "Jan YYYY": {
#       "net_sales": 0.00,
#       "cost_of_sales": 0.00,
#       "gross_profit": 0.00,
#       "cogs_percentage": 0.00,
#       "operating_expenses": 0.00,
#       "advertising": 0.00,
#       "auto_expense": 0.00,
#       "auto_lease_expense": 0.00,
#       "bank_charges": 0.00,
#       "computer_expenses": 0.00,
#       "contract_labor": 0.00,
#       "credit_card_fees": 0.00,
#       "donations": 0.00,
#       "dues_subscriptions": 0.00,
#       "entertainment": 0.00,
#       "equipment_rental": 0.00,
#       "fees": 0.00,
#       "freight_postage": 0.00,
#       "gross_wages": 0.00,
#       "insurance": 0.00,
#       "interest": 0.00,
#       "janitorial": 0.00,
#       "legal_accounting_professional": 0.00,
#       "licenses_taxes": 0.00,
#       "miscellaneous_expense": 0.00,
#       "office_expenses": 0.00,
#       "officer_wages": 0.00,
#       "parking": 0.00,
#       "payroll_taxes": 0.00,
#       "promotion": 0.00,
#       "property_taxes": 0.00,
#       "rent_expense": 0.00,
#       "repairs_maintenance": 0.00,
#       "security": 0.00,
#       "telephone": 0.00,
#       "travel": 0.00,
#       "unemployment_taxes": 0.00,
#       "uniform": 0.00,
#       "utilities": 0.00,
#       "unmapped_items": [
#         {
#           "original_label": "",
#           "value": 0.00
#         }
#       ]
#     },
#     "Feb YYYY": { ... },
#     "Mar YYYY": { ... }
#     // repeat for all months present in the document
#   }
# }

# IMPORTANT FINAL CHECKS before returning:
# 1. Verify month count matches the document
# 2. Verify gross_profit = net_sales - cost_of_sales for each month
# 3. Any document line item that could NOT be mapped must appear in "unmapped_items"
# 4. Return ONLY the JSON object — nothing else"""

def _deep_merge(existing: dict, incoming: dict) -> dict:
    """
    Recursively merge incoming into existing.
    - For dicts: recurse
    - For lists: append items not already present (by content hash or key)
    - For scalars: only overwrite if existing value is null/None/0
    """
    merged = json.loads(json.dumps(existing))  # deep copy
    
    for key, new_val in incoming.items():
        if key not in merged or merged[key] is None:
            # Key doesn't exist or is null → take new value
            merged[key] = new_val
            
        elif isinstance(merged[key], dict) and isinstance(new_val, dict):
            # Both are dicts → recurse
            merged[key] = _deep_merge(merged[key], new_val)
            
        elif isinstance(merged[key], list) and isinstance(new_val, list):
            # Both are lists → append truly new items only
            existing_hashes = {json.dumps(item, sort_keys=True) for item in merged[key]}
            for item in new_val:
                if json.dumps(item, sort_keys=True) not in existing_hashes:
                    merged[key].append(item)
                    existing_hashes.add(json.dumps(item, sort_keys=True))
                    
        elif merged[key] in (None, 0, 0.0, "", []):
            # Existing is empty/zero → overwrite with new value
            merged[key] = new_val
            
        # else: existing non-null scalar → keep it (don't overwrite)
    
    return merged

def extract_chunk(
    chunk_text: str,
    current_state: dict,
    previous_summary: str,
    chunk_index: int,
    page_range: list[int],
) -> dict:
    # Only send employee keys (not full data) to keep prompt small
    existing_employee_keys = list(current_state.get("payroll_entries", {}).keys())

    user_prompt = f"""
=== CONTEXT FROM PREVIOUS CHUNKS ===
{previous_summary if previous_summary else "(This is the first chunk — no prior context)"}

=== EMPLOYEES ALREADY EXTRACTED (keys only — do NOT re-output these unless they have new checks) ===
{json.dumps(existing_employee_keys, indent=2)}

=== NEW PAYROLL TEXT (Pages {page_range[0]}–{page_range[1]}) ===
{chunk_text}

Instructions:
- Output ONLY employees who appear in the new text above.
- If an existing employee has a new check, include their full updated entry with ALL their checks.
- If a brand new employee is found, include their full entry.
- Do NOT output employees with no new data in this chunk.
- Return valid JSON matching the schema above.
""".strip()

    print(
        f"[Extractor] Processing chunk {chunk_index} "
        f"(pages {page_range[0]}–{page_range[1]}) ..."
    )

    raw_response = _call_llm(
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
    )

    partial_state = _parse_json_from_response(raw_response)

    print("partial state==================")
    print(partial_state)
    print("current  state==================")
    print(current_state)

    # Merge partial response into full running state
    # updated_state = _merge_states(current_state, partial_state)
    # updated_state = partial_state
    updated_state = _deep_merge(current_state, partial_state)


    if "payroll_entries" not in updated_state:
        updated_state["payroll_entries"] = {}

    record_count = len(updated_state.get("payroll_entries", {}))
    print(
        f"[Extractor] ✅ Chunk {chunk_index} done. "
        f"Total employees in state: {record_count}"
    )

    return updated_state