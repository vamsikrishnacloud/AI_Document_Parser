from openai import OpenAI
import base64
from dotenv import load_dotenv
import os

load_dotenv()

GPT_API_KEY = os.getenv("GPT_API_KEY")
# print("API KEY:", GPT_API_KEY)

client = OpenAI(api_key=GPT_API_KEY)

# with open("image (20).png", "rb") as f:
#     pdf_bytes = f.read()

# response = client.chat.completions.create(        # ✅ correct API
#     model="gpt-5-nano",                         # ✅ correct model
#     messages=[
#         {
#             "role": "user",
#             "content": [
#                 {
#                     "type": "text",
#                     "text": """Extract ALL content from this form.

# Rules:
# - Extract all key-value pairs (labels and their filled values)
# - Detect checkboxes and their state: use true if checked, false if unchecked
# - Also extract any paragraph text, instructions, or body text as-is
# - Preserve exact wording
# - Return JSON only

# Format:
# {
#   "fields": {
#     "key": "value"
#   },
#   "additional_text": [
#     "paragraph or instruction text here"
#   ]
# }"""
#                 },
#                 {
#                     "type": "image_url",
#                     "image_url": {
#                         "url": f"data:image/jpeg;base64,{base64.b64encode(pdf_bytes).decode('utf-8')}"
#                     }
#                 }
#             ]
#         }
#     ]
# )

# print(response.choices[0].message.content)        # ✅ correct output


from openai import OpenAI
import base64
from dotenv import load_dotenv
import os

load_dotenv()

GPT_API_KEY = os.getenv("GPT_API_KEY")
client = OpenAI(api_key=GPT_API_KEY)

with open("01-12-24 Payroll.pdf", "rb") as f:
    pdf_bytes = f.read()

response = client.responses.create(        # ✅ Responses API - supports PDF
    model="gpt-5-nano",
    input=[
        {
            "role": "user",
            "content": [
                {
                    "type": "input_file",  # ✅ valid only in Responses API
                    "filename": "01-12-24 Payroll.pdf",
                    "file_data": f"data:application/pdf;base64,{base64.b64encode(pdf_bytes).decode('utf-8')}",
                },
                {
                    "type": "input_text",  # ✅ input_text in Responses API
                    "text": """You are a payroll data extraction and mapping specialist for insurance claims.

You will receive two inputs:
1. A payroll register/report (Image 1)
2. A target spreadsheet template (Image 2)

═══════════════════════════════════════════
PART 1 — UNDERSTAND THE TARGET TEMPLATE
═══════════════════════════════════════════
The spreadsheet columns are:
Date              → Payroll check date
Period Beg Date   → Pay period start date
Period End Date   → Pay period end date
Gross             → Total gross wages
Overtime          → Overtime portion of gross (if separated)
Tips              → Tips (if reported separately)
ER FUTA           → Employer Federal Unemployment Tax
ER FICA SS        → Employer Social Security tax (6.2% of gross)
ER FICA Med       → Employer Medicare tax (1.45% of gross)
SUI               → State Unemployment Insurance (employer portion)
ER %              → Employer tax burden % = 
                      (ER FUTA + ER FICA SS + ER FICA Med + SUI) / Gross * 100

═══════════════════════════════════════════
PART 2 — EXTRACTION RULES FROM PAYROLL
═══════════════════════════════════════════
For EACH employee paycheck found in the payroll document:

1. DATE
   - Extract the check date or pay date
   - Format as MM/DD/YYYY

2. PERIOD BEG DATE & PERIOD END DATE
   - Extract pay period start and end dates if shown
   - If not explicitly shown, leave null

3. GROSS
   - Use "Gross Wage" field from the paycheck
   - This is total gross before any deductions

4. OVERTIME
   - Extract if there is a separate "Overtime" earnings line
   - If overtime is not broken out separately, return 0.00

5. TIPS
   - Look for "Tips" or "Tips Not Paid#" line in earnings
   - Extract the Dollar amount from that line
   - If not present, return 0.00

6. ER FICA SS (Employer Social Security)
   - Look for "SOC SEC EE" or "FICA SS" in the Taxes section
   - The EMPLOYER portion = same rate as employee (6.2%)
   - Calculate as: Gross * 0.062 if not explicitly shown
   - Round to 2 decimal places

7. ER FICA Med (Employer Medicare)
   - Look for "MED EE" or "FICA Med" in the Taxes section
   - The EMPLOYER portion = same rate as employee (1.45%)
   - Calculate as: Gross * 0.0145 if not explicitly shown
   - Round to 2 decimal places

8. ER FUTA (Federal Unemployment)
   - Typically 0.6% of first $7,000 per employee per year
   - If not shown on payroll, calculate as: min(Gross, 7000) * 0.006
   - Once an employee's YTD wages exceed $7,000, ER FUTA = 0.00
   - Use YTD wages from payroll to determine if wage base is exceeded

9. SUI (State Unemployment Insurance)
   - Extract if shown on payroll
   - If not shown, return null (rate varies by state/employer)

10. ER %
    - Calculate as: 
      (ER FUTA + ER FICA SS + ER FICA Med + SUI) / Gross * 100
    - Round to 1 decimal place
    - If SUI is null, calculate without it and note it

═══════════════════════════════════════════
PART 3 — AGGREGATION RULES
═══════════════════════════════════════════
Extract ONE row per employee per pay period
If multiple employees share the same pay date, 
  create SEPARATE rows for each employee
Include employee name in the JSON for reference
Sort rows by Date ascending

═══════════════════════════════════════════
PART 4 — EDGE CASE HANDLING
═══════════════════════════════════════════
If Gross Wage = 0.00, still include the row with all zeros
If a field is completely missing from source, return null
Do NOT skip any employee found in the payroll
Negative values (voids/reversals) should be kept as negative
"Tips Not Paid#" means tips reported but not included in 
   gross wages — still capture the dollar amount under "tips"

═══════════════════════════════════════════
PART 5 — OUTPUT FORMAT
═══════════════════════════════════════════
Return ONLY valid JSON, no markdown, no backticks, no explanation.

{
  "named_insured": "",
  "ordinary_payroll_ends": "",
  "payroll_entries": {
    "employee_name_emp_id": {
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

FINAL VALIDATION before returning:
1. Every employee visible in the payroll image has an entry
2. ER FICA SS ≈ Gross * 0.062 (verify within $0.02 rounding)
3. ER FICA Med ≈ Gross * 0.0145 (verify within $0.02 rounding)
4. ER % = (sum of employer taxes / gross) * 100
5. Return ONLY the JSON object"""
                }
            ]
        }
    ]
)

print(response.output_text)  # ✅ Responses API output

output=response.output_text

import json

try:
    parsed = json.loads(output)
    with open("output.json", "w", encoding="utf-8") as f:
        json.dump(parsed, f, indent=4, ensure_ascii=False)
except json.JSONDecodeError:
    with open("output.json", "w", encoding="utf-8") as f:
        f.write(output)