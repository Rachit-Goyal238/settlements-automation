# Image Based, Email Based and Excel Based - Repo Kit (Yes Bank)

**Source:** Dec 24, 2026 Audit Meeting Notes + Real Folder Structure (`Repo Process`)

---

## Given Excel Files (Total - 4)
1. **Repo Tracker MIS (Monthly)** — e.g. `Repo Tracker - Aug'26.xlsx` (Primary target output workbook; 116 columns, ~392 rows)
2. **Repokit Status (Monthly)** — e.g. `Repokit status - Aug'26.xlsx` (`LAN No`, `Customer Name`, `Repokit status`)
3. **LRN Data** — `LRN/LRN Data.xlsx` (`Loan Number`, `Customer Name`, `Type`, `LRN link`)
4. **Presale Data** — `Presale/Presale Data...xlsx` (`Repo Month`, `Loan Number`, `Customer Name`, `Type`, `LRN link`)

## Given Unstructured Folders / Files (Monthly)
- **Repokits** (`Repokits/*.pdf`) — Multi-page scanned PDF repo kits named by Loan Number (e.g. `ALN000101349868.pdf`)
- **Repokit Issuance Approvals** (`Repokit issuance apporval/*.msg` or `.eml`) — Approval email chains (e.g. from Vinay Ojha / NCH / CH)
- **Release Documents** (`Release documents/<LAN No>_<CUSTOMER NAME>/`) — Release approval `.msg`/`.eml` emails, Indemnity Bonds, Agreement/Witness scans, KYC scans, Release Letters (`.pdf`, `.jpg`, `.jpeg`, `.png`, `.tif`)

---

## Output File
**Target Workbook:** `Repo Tracker - <Month>.xlsx` (all original columns left untouched; append the following columns strictly at the end):
1. `Repokit PDF Status`
2. `Repokit No. Match`
3. `Issuance Approval Status`
4. `Repo Timing Check`
5. `LRN File / Link Status`
6. `Pre-Sale File / Link Status`
7. `Release Docs Status`
8. `KYC Check`
9. `Indemnity Bond / BSR Check`
10. `Inventory / Stamp / Signature Check`
11. `Final Observations`

---

## Primary Composite Key Hierarchy
1. **Loan Number / LAN No** *(primary key across 98–99% of PDFs, emails, images, and folders; handle aliases such as Agreement Number, AGR, AGR MNT, short codes)*
2. **Customer Name** *(fallback when Loan Number is missing)*
3. **Repokit No. / Replicate Number** *(fallback when both above are missing)*

---

## Process Segregation Rule
Restrict audit checks strictly to the row's process type from MIS:
- **`Repo/ Surrender` column:** `Repo` vs `Surrender`
- **`Current Status of Vehicle` column:** `Instock` vs `Repo Release` vs `Repo Sale`
- Do **not** check Release/Indemnity Bond/Buyer KYC documents on `Instock` cases.
- **Duplicate Vehicle Loans:** When a vehicle has two loan numbers (original loan + top-up loan), verify both loan numbers in the month's folder.

---

## Validation Process Rules

### 1. Repo Kit PDF & Summary Page Validation (`LAN No` × `Customer Name` × `Repokit No.`)
- Locate `<LAN No>.pdf` in `Repokits/`.
- If missing:
  - Mark `Repokit PDF Status` = **`Not Found`**
  - If Release Docs are also missing (for a `Repo Release` case), add marker **`Release Document Not Available`**.
- Verify **first page / summary page**:
  - Match **Customer Name**, **Loan Number** (incl. `AGR` / `Agreement No.`), and printed **Repokit No. / Replicate No.** vs MIS.
  - Verify issuance & expiry dates, assigned agency, requesting & approving authorities, possession date, and repo return date.
  - Verify **agency signatures and stamps** on every page.
  - Flag any **Replicate / Repokit No. mismatch** between physical PDF and MIS.

### 2. Authority Letter & Surrender Letter Validation
- **Authority Letter:** Verify authorized agency name, bank name (Yes Bank), and mandatory signatures & stamps.
- **Surrender Letter:** Cross-reference `Repo/ Surrender` in MIS — customer signature is **only required if `Surrender` case**.

### 3. Police Position Intimation Letters (Pre- & Post-Possession)
- Verify Yes Bank signatures, duplicate record maintenance, and police officer signature/stamp.
- Check date and time details; ensure intimation dates match earlier communications.
- Flag **missing time details** as an observation.

### 4. Inventory Sheet, Timing & Mileage Checks
- Must be **office or bank copy** only.
- **Repo Timing Rule:** Repossession time must fall between **8:00 AM and 7:00 PM**. Flag outside window as observation.
- **Time Gap Rule:** Must have a valid gap (**≥ 1 hour**) between repossession time and yard/parking arrival time. Flag **identical timestamps** as observation.
- **Mileage Rule:** Flag **identical mileage** between towing vs running conditions.
- Verify **yard details** and **notary / bond stamps**.
- **Cutting / Overwriting / Blank Fields:** Any cutting, overwriting, or blank agency boxes = observation.
  - **Explicit Exception:** Blank **name and signature of the person surrendering the asset** are **exempt** (do NOT flag as observation).

### 5. Repokit Issuance Approval (Email) Verification
- Check `Repokit issuance apporval/*.msg` / `*.eml` matching `LAN No` / `Customer Name` / `Registration No`.
- Confirm **approving authority** (e.g., Vinay Ojha / NCH / CH) and extract exact approval timestamp.
- Confirm **repossession occurred after the exact approval timestamp**.

### 6. LRN & Pre-Sale Links (Manual Link Exemption)
- System **does NOT auto-open external Credgenics / pre-sale links**.
- **If link/file IS present** in `LRN Data.xlsx` or `Presale Data...xlsx`: auto-populate into `LRN File / Link Status` / `Pre-Sale File / Link Status`.
- **If missing / blank:** leave cell **empty** for manual team download & update.

### 7. Release Documentation, Indemnity Bond, BSR & KYC (`Current Status = Repo Release`)
- Check `Release documents/<LAN No>_<CUSTOMER NAME>/`.
- **Indemnity Bond:** Verify bond present, **release amount matches sale amount**, **customer & witness signatures**, **customer designated as first party**, and stamp duty calculation.
- **BSR Approval:** Verify loan number, customer name, vehicle details, and authorization (e.g., Javeid Khan) prior to yard exit.
- **KYC Validation:**
  - **PAN Card** → **Allowed** (`PAN (Allowed)`)
  - **Aadhaar Card** → **Observation** (`Aadhaar Found (Observation)`)
- **Release Letter:** Must be on standard paper with **Yes Bank stamp** and customer signatures across inventory pages.

---

## Standardized Observation Markers
- **Single missing item:** `Not Found`
- **Both Repo Kit and Release Docs missing (on Release case):** `Release Document Not Available`
- **Presence columns** (emails, customer availability, bonds, KYC): `Yes` when present, `Not Found` when missing
- **Clean row:** `No observation`
