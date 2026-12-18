# Settlements Hub (Phase 1: Local Ingestion & Staging Engine)

A 100% offline, air-gapped system for ingesting mixed-format settlement documents (`.eml`, `.pdf`, `.png`, `.jpg`), extracting and canonicalizing composite keys (`Account Number` × `Receipt Number` × `Customer Name`), and staging them in a local SQLite database for instant validation.

Designed to mirror the visual identity and tech stack of **`team-allocation-calendar`** for a seamless user experience.

---

## 🔒 Confidentiality & Privacy

* **100% Local**: Zero cloud calls, zero external APIs, zero data leaves this machine.
* **Database**: Local SQLite stored in `data/settlements.db` with sub-millisecond indexed retrieval on composite keys.
* **Text Mirror**: Raw extracted transcripts are archived in `data/extracted_text/` for transparent human auditability.

---

## ⚡ Features Implemented in Phase 1

1. **Multi-Format Batch Ingestion**:
   * **`.eml` (Emails)**: Native MIME parsing of headers, text/HTML bodies, and recursive extraction of nested attachments.
   * **`.pdf` (Digital & Scanned)**: High-speed extraction of text and layout tables (average latency ~10ms).
   * **Images (`.png`, `.jpg`, `.jpeg`, `.webp`)**: Local OCR and metadata extraction.

2. **Composite Key Extraction & Normalization**:
   * Extracts and canonicalizes:
     * `Account Number` (normalizes punctuation, prefixes, and whitespace)
     * `Receipt Number` (UTR / Transaction ID / Receipt reference)
     * `Customer Name` (cleans trailing phrases, title-cased)
   * Tracks amounts and transaction dates.
   * Categorizes status: `COMPLETE_KEY` (all 3 found), `PARTIAL_KEY` (1-2 found), or `NO_KEY`.

3. **User Interface (Matches `team-allocation-calendar`)**:
   * **Vite + React 19 + TypeScript + Tailwind CSS v4** with identical dark/light theme tokens and midnight slate canvas.
   * **Sidebar Navigation**: Batch Ingestion, Staging & Quick Validation, Batch History, Template Rules (Phase 2), Settings.
   * **Multi-File Dropzone**: Drag-and-drop batch upload with real-time extraction progress.
   * **Interactive Staging Table**: Search across keys, filter by status and format, copy-to-clipboard badges.
   * **Raw Text Inspector Modal**: Side-by-side view of raw OCR text transcript and parsed JSON database record.

---

## 🚀 How to Run

### Method 1: Single-Click Launch (Recommended)
Double-click `start.bat` or run:
```bash
python backend/app.py
```
Then open your browser at **`http://127.0.0.1:5001`**.

### Method 2: Frontend Dev Server (with Hot Reloading)
In terminal 1:
```bash
python backend/app.py
```
In terminal 2:
```bash
cmd.exe /c "npm run dev"
```
Then open **`http://localhost:3001`**.

---

## 📁 Directory Structure

```
Settlements Automation/
├── backend/
│   ├── app.py                # Local Flask REST API & static server
│   ├── database.py           # SQLite manager & schema definitions
│   ├── extractor.py          # EML, PDF, and Image extractor
│   └── test_extraction.py    # Local verification test script
├── data/
│   ├── settlements.db        # Local SQLite database (Confidential)
│   ├── uploads/              # Uploaded raw batch files
│   └── extracted_text/       # Clean text mirror files for rapid review
├── src/
│   ├── components/           # UI Components matching team-allocation-calendar
│   ├── lib/                  # Utilities (cn, formatting)
│   ├── types/                # TypeScript interface definitions
│   ├── App.tsx               # Primary application view
│   ├── index.css             # Tailwind v4 & Shadcn theme tokens
│   └── main.tsx              # React 19 entrypoint
├── package.json
├── vite.config.ts
└── start.bat
```
