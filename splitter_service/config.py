# config.py
import os
from dotenv import load_dotenv

load_dotenv()

# ── API Keys ────────────────────────────────────────────────────────────────
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "")
OPENAI_API_KEY  = os.getenv("OPENAI_API_KEY",  "")

# ── Models ──────────────────────────────────────────────────────────────────
MISTRAL_OCR_MODEL   = "mistral-ocr-latest"
OPENAI_CLASSIFY_MODEL = "gpt-4o-mini"
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")
MISTRAL_CLASSIFY_MODEL = "mistral-large-latest"

# ── Pipeline Settings ───────────────────────────────────────────────────────
BATCH_SIZE = 10          # How many pages sent to GPT at once for classification
MAX_CHARS_PER_PAGE = 20000  # Truncate OCR text per page to save tokens

# ── Paths ───────────────────────────────────────────────────────────────────
OUTPUT_DIR  = "output_gpt_splitter_service_test"   # Where split PDFs are saved
REPORT_FILE = "output/classification_report.json"