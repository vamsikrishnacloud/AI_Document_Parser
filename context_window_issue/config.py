# config.py
"""
Central configuration — edit this file before running.
"""

# ── API Keys ──────────────────────────────────────────────────────────────────
MISTRAL_API_KEY = ""
OPENAI_API_KEY  = ""

# ── Model names ───────────────────────────────────────────────────────────────
MISTRAL_OCR_MODEL      = "mistral-ocr-latest"
# EXTRACTION_MODEL       = "gpt-5-nano"
EXTRACTION_MODEL       = "gpt-4o-mini"

# ── Chunking settings ─────────────────────────────────────────────────────────
CHUNK_SIZE             = 2    # pages per chunk
SUMMARY_MAX_TOKENS     = 16384   # carry-forward summary length

# ── Extraction settings ───────────────────────────────────────────────────────
EXTRACTION_MAX_TOKENS  = 16384
EXTRACTION_TEMPERATURE = 0.0

# ── Paths ─────────────────────────────────────────────────────────────────────
OCR_RESULTS_PATH   = "output_context_pf/ocr_results.json"
FINAL_OUTPUT_PATH  = "output_context_pf/extracted_data.json"
CHUNKS_DEBUG_PATH  = "output_context_pf/chunks_debug.json"

# ── Schema ────────────────────────────────────────────────────────────────────
# Payroll extraction schema for insurance claims mapping.
# Primary key is "employee_name_emp_id" (e.g. "John_Doe_E001").

RECORD_SCHEMA = {
    "description": "Payroll register extraction for insurance claims",
    "primary_key": "employee_name_emp_id",

    # Top-level fields on the whole document (not per-employee)
    "top_level_fields": {
        "named_insured":         "string | null",
        "ordinary_payroll_ends": "string | null",
    },

    # Fields per employee (constant across all their checks)
    "employee_fields": {
        "employee_name": "string | null",
        "emp_id":        "string | null",
        "hire_date":     "string | null",   # MM/DD/YYYY
        "hourly_rate":   "number | null",
        "status":        "string | null",
        "state":         "string | null",
    },

    # Fields per individual paycheck
    "check_fields": {
        "date":            "string | null",   # MM/DD/YYYY check/pay date
        "period_beg_date": "string | null",   # MM/DD/YYYY
        "period_end_date": "string | null",   # MM/DD/YYYY
        "gross":           "number",          # total gross wages
        "overtime":        "number",          # 0.00 if not broken out separately
        "tips":            "number",          # 0.00 if not present
        "er_futa":         "number",          # 0.6% of first $7,000 YTD per employee
        "er_fica_ss":      "number",          # gross * 0.062
        "er_fica_med":     "number",          # gross * 0.0145
        "sui":             "number | null",   # null if not shown on payroll
        "er_percentage":   "number",          # (all ER taxes / gross) * 100, 1 dp
        "ytd_gross":       "number | null",
        "check_number":    "string | null",
        "net_pay":         "number | null",
        "payment_method":  "string | null",
    },

    # Average across all pre-loss checks (computed after all chunks processed)
    "pre_loss_average_fields": {
        "gross":         "number",
        "overtime":      "number",
        "tips":          "number",
        "er_futa":       "number",
        "er_fica_ss":    "number",
        "er_fica_med":   "number",
        "sui":           "number | null",
        "er_percentage": "number",
    },
}