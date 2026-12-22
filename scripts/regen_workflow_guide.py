#!/usr/bin/env python3
"""Regenerate NY AD2 Workflow Guide PDF with updated Step 2 text."""
from fpdf import FPDF  # pyright: ignore[reportMissingModuleSource]
from fpdf.enums import XPos, YPos  # pyright: ignore[reportMissingModuleSource]

class Guide(FPDF):
    pass

pdf = Guide(orientation='P', unit='mm', format='Letter')
pdf.set_auto_page_break(auto=True, margin=15)
pdf.set_margins(15, 15, 15)

# Register Unicode font
pdf.add_font("ArialU", "", r"C:\Windows\Fonts\arial.ttf", uni=True)
pdf.add_font("ArialU", "B", r"C:\Windows\Fonts\arialbd.ttf", uni=True)
pdf.add_font("ArialU", "I", r"C:\Windows\Fonts\ariali.ttf", uni=True)
pdf.add_font("ArialU", "BI", r"C:\Windows\Fonts\arialbi.ttf", uni=True)

def heading(text, size=14):
    pdf.set_font("ArialU", "B", size)
    pdf.multi_cell(0, 7, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(1)

def body(text, size=10):
    pdf.set_font("ArialU", "", size)
    pdf.multi_cell(0, 5, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

def bullet(text, size=10):
    pdf.set_font("ArialU", "", size)
    pdf.multi_cell(0, 5, "  - " + text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

pdf.add_page()
pdf.set_font("ArialU", "B", 10)
pdf.set_text_color(90, 90, 90)
pdf.cell(0, 6, "STANDARD OPERATING PROCEDURE & SYSTEM AUTOMATION GUIDE", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
pdf.set_font("ArialU", "B", 20)
pdf.set_text_color(10, 30, 60)
pdf.multi_cell(0, 9, "New York Supreme Court \u2014 Appellate Division, 2nd Dept (NYSCEF) Workflow Guide", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
pdf.set_font("ArialU", "I", 10)
pdf.set_text_color(60, 60, 60)
pdf.multi_cell(0, 5, "Merged reference combining the NY Supreme Court \u2014 2nd Department Manual Download Job Aid with BPM Court AutoScan system automation rules.", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
pdf.set_text_color(0, 0, 0)
pdf.ln(3)

heading("1. Official Court Sources & Jurisdictional Scope", 13)
body("Both the manual collection procedure and the BPM Court AutoScan automation pull handdown calendars from the Appellate Division, Second Judicial Department and retrieve filed brief PDFs from the New York State Courts Electronic Filing (NYSCEF) portal.")
bullet("AD2 Handdowns Calendar (Motions & Decisions): https://www.nycourts.gov/courts/ad2/handdowns.shtml")
bullet("NYSCEF Case Search Portal: https://iapps.courts.state.ny.us/nyscef/CaseSearch")
bullet("Mandatory Search Scope: Search By Full Case Number, strictly narrowed to County = Appellate Division - 2nd Dept.")

heading("2. End-to-End Workflow: Manual Job Aid vs. AutoScan Automation", 13)
body("The table below maps each step of the manual download job aid directly to how BPM Court AutoScan executes and verifies the process inside the Manual Court Collection workspace.")

# Table header
pdf.set_fill_color(20, 40, 70)
pdf.set_text_color(255, 255, 255)
pdf.set_font("ArialU", "B", 10)
col_w = [30, 75, 75]
headers = ["Workflow Stage", "Manual Download Job Aid (SOP)", "BPM Court AutoScan Automation"]
for i, h in enumerate(headers):
    pdf.cell(col_w[i], 8, h, border=1, fill=True, new_x=XPos.RIGHT if i < 2 else XPos.LMARGIN, new_y=YPos.TOP if i < 2 else YPos.NEXT, align="C")
pdf.set_text_color(0, 0, 0)

def table_row(stage_lines, manual_lines, auto_lines):
    y_start = pdf.get_y()
    x_start = pdf.l_margin
    def cell_height(lines, w):
        text = " ".join(lines)
        cpl = max(1, int(w / 2.2))
        lines_needed = max(1, (len(text) + cpl - 1) // cpl)
        for l in lines:
            lines_needed = max(lines_needed, (len(l) + cpl - 1) // cpl)
        return lines_needed * 5 + 4
    h1 = cell_height(stage_lines, col_w[0])
    h2 = cell_height(manual_lines, col_w[1])
    h3 = cell_height(auto_lines, col_w[2])
    row_h = max(h1, h2, h3)
    # draw borders
    pdf.set_draw_color(180, 180, 180)
    x = x_start
    for w in col_w:
        pdf.rect(x, y_start, w, row_h)
        x += w
    pdf.set_y(y_start + 1)
    # stage
    pdf.set_font("ArialU", "B", 9)
    pdf.set_x(x_start + 2)
    for line in stage_lines:
        pdf.cell(col_w[0] - 4, 5, line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_y(y_start + 1)
    pdf.set_font("ArialU", "", 9)
    pdf.set_x(x_start + col_w[0] + 2)
    for line in manual_lines.split("\n"):
        pdf.multi_cell(col_w[1] - 4, 5, line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_y(y_start + 1)
    pdf.set_x(x_start + col_w[0] + col_w[1] + 2)
    for line in auto_lines.split("\n"):
        pdf.multi_cell(col_w[2] - 4, 5, line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_y(y_start + row_h)

table_row(
    ["Step 1", "Court & Month", "Selection"],
    "Open the AD2 Handdowns calendar, navigate to the assigned month and year, and download each yellow Motions PDF list and blue Decisions PDF list.",
    "Select New York \u2014 AD2 (NYSCEF) in Assigned Court and click Connect. Choose your Month & Year to load all Motion Lists and Decisions into the left table (or click Open Site to view the live calendar)."
)

table_row(
    ["Step 2", "Docket Number", "Extraction"],
    "Inspect each downloaded list PDF and read the Case Number column (e.g., 2025-09578, 2025-03835 +1, 2026-01920). Skip administrative rows without a case number (e.g., Mtr of Scheduling Orders or mass withdrawal orders).",
    "Select specific dates/documents in the left table (multi-select with Ctrl+click / Shift+click), then click Scan & Download (Ctrl+R) \u2014 only the selected documents are scanned. The parser extracts, normalizes, and deduplicates docket numbers automatically while skipping non-docket rows."
)

pdf.set_font("ArialU", "I", 8)
pdf.set_text_color(100, 100, 100)
pdf.cell(0, 6, "BPM Court AutoScan \u2014 NY Supreme Court (AD2 / NYSCEF) Workflow Guide  Page 1 of 3", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
pdf.set_text_color(0, 0, 0)

pdf.add_page()
heading("3. Target Documents to Collect (Official NY AD2 List)", 13)
body("Only filings falling under the three authorized document categories below are collected from matched NYSCEF dockets.")

# 3-col list
pdf.set_font("ArialU", "B", 10)
cols = [
    ("BRIEFS (All Kinds of Briefs)", ["Appellant / Petitioner Brief", "Appellee / Respondent Brief", "Appellant Reply Brief", "Amicus Brief", "Cross-Appellant Brief", "Supplemental Brief", "Anders Brief"]),
    ("PLEADINGS", ["Petition for Review", "Petition for Rehearing", "Petition for Writ of Mandamus", "Petition for Writ of Certiorari", "Petition for Writ of Habeas Corpus"]),
    ("MOTIONS", ["Motion for Rehearing", "Motion for Review", "Motion for Reconsideration"]),
]
y0 = pdf.get_y()
for ci, (title, items) in enumerate(cols):
    x = 15 + ci * 60
    pdf.set_xy(x, y0)
    pdf.set_font("ArialU", "B", 10)
    pdf.cell(58, 6, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("ArialU", "", 10)
    for it in items:
        pdf.set_x(x)
        pdf.cell(58, 5, "- " + it[:28], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
pdf.set_y(y0 + 45)

heading("4. System Rules, Exclusions & Workspace Controls", 13)
pdf.set_font("ArialU", "B", 10)
pdf.cell(0, 5, "Strict Original Filename Preservation:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
body("Downloaded PDFs are saved with their exact original NYSCEF file names without modification or renaming. If two filings share an identical filename, AutoScan flags a COLLISION rather than silently overwriting an existing file.")
pdf.set_font("ArialU", "B", 10)
pdf.cell(0, 5, "Excluded Filings:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
body("Rows marked *** DELETED *** and non-target docket entries\u2014such as Notices of Appeal, Proofs of Service, Records on Appeal, Orders, and Notices of Appearance\u2014are skipped unless they match an authorized Brief, Pleading, or Motion rule.")
pdf.set_font("ArialU", "B", 10)
pdf.cell(0, 5, "Saved Progress & Verification:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
body("Scan state persists automatically per month (NY_AD2_YYYY-MM.json). Enable Re-scan (verify) before starting a scan to re-check previously processed dockets, or use Load docket list to test a custom list of case numbers.")
pdf.set_font("ArialU", "B", 10)
pdf.cell(0, 5, "Workspace Tabs & Shortcuts:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
body("Use Collected Hub to browse downloaded PDFs by month and case, Later Check to review NO_BRIEF / NOT_FOUND / ERROR items, and Accuracy to audit verification metrics. Keyboard shortcuts: Ctrl+R Scan & Download \u2022 Ctrl+D Download All PDFs \u2022 Esc Stop \u2022 Ctrl+L Focus Scan Log.")

pdf.set_font("ArialU", "I", 8)
pdf.set_text_color(100, 100, 100)
pdf.cell(0, 6, "BPM Court AutoScan \u2014 NY Supreme Court (AD2 / NYSCEF) Workflow Guide  Page 2 of 3", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
pdf.set_text_color(0, 0, 0)

pdf.add_page()
heading("5. Security and Compliance", 13)
for line in [
    "Do not bypass CAPTCHA.",
    "Do not circumvent authentication or access restrictions.",
    "Respect website terms and rate limits.",
    "Never expose passwords, cookies, or session tokens.",
    "Do not download restricted documents without authorization.",
    "Require approval for potentially destructive operations."
]:
    bullet(line)

pdf.set_font("ArialU", "I", 8)
pdf.set_text_color(100, 100, 100)
pdf.cell(0, 6, "BPM Court AutoScan \u2014 NY Supreme Court (AD2 / NYSCEF) Workflow Guide  Page 3 of 3", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

from pathlib import Path
output_path = Path(__file__).resolve().parent.parent / "docs" / "workflow_guide" / "NY AD2 Workflow Guide.pdf"
pdf.output(str(output_path))
print("PDF regenerated successfully with Arial Unicode font")