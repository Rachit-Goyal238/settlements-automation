import fitz
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import email.message

test_dir = Path("test_samples")
test_dir.mkdir(exist_ok=True)

# 1. Create a sample PDF
doc = fitz.open()
page = doc.new_page()
pdf_text = """
SETTLEMENT ADVICE / TAX INVOICE
Invoice No: INV-2026-9901
Date: 2026-11-20
Customer Name: Acme Global Logistics
Account Number: ACCT-982144
Receipt Number: RCPT-771209
Bill To: Acme Global Logistics

Description                  Qty     Rate         Amount
------------------------------------------------------------
Logistics Settlement Fee       1   $4,500.00    $4,500.00
Platform Processing Fee        1     $250.00      $250.00
------------------------------------------------------------
Total Payable:                                  $4,750.00
"""
page.insert_text((50, 50), pdf_text, fontsize=12)
doc.save(test_dir / "sample_invoice.pdf")
doc.close()

# 2. Create a sample Image Receipt (.png)
img = Image.new("RGB", (600, 300), color=(255, 255, 255))
draw = ImageDraw.Draw(img)
img_text = """
BANK DEPOSIT CONFIRMATION SLIP
---------------------------------------
Customer Name: Acme Global Logistics
Account No: ACCT-982144
Receipt No: RCPT-771209
Amount Deposited: $4,750.00
Date: 2026-11-20 14:32:00
Status: Cleared & Confirmed
"""
draw.text((30, 30), img_text, fill=(0, 0, 0))
img.save(test_dir / "sample_bank_slip.png")

# 3. Create a sample EML (.eml)
eml_msg = email.message.EmailMessage()
eml_msg["From"] = "settlements@payments-gateway.com"
eml_msg["To"] = "finance@acmelogistics.com"
eml_msg["Subject"] = "Settlement Notice: Ref RCPT-771209 / ACCT-982144"
eml_msg["Date"] = "Wed, 20 Nov 2026 14:40:00 +0000"
eml_msg.set_content("""
Dear Finance Team,

Please be advised that settlement for Customer Name: Acme Global Logistics has completed.

Details:
Account Number: ACCT-982144
Receipt Number: RCPT-771209
Net Payout Amount: $4,750.00

Attached is the internal advice report.

Regards,
Settlement Operations
""")

with open(test_dir / "sample_notice.eml", "wb") as f:
    f.write(eml_msg.as_bytes())

print("Created sample test files in test_samples/")
