# Kentucky Appellate BPM — Checkbox Rules Reference

This guide separates the rules from your **Processing Reminders Summary** and **Kentucky Appellate BPM Master Instructions** into clear categories so you know exactly what logic belongs under each checkbox in `AutoProcessTab` and what belongs elsewhere in the pipeline.

## 1. Checkbox: `Check for Lexis Advance Duplicates (DupLA)`

**Purpose:** Before sorting or cleaning a PDF, check **Lexis Advance** (via Chrome CDP on port `9222`) to verify whether the filing already exists in Lexis Advance so duplicates are excluded and properly tagged.

### Rules & Targets

* **Match criteria (via port `9222`):**
  * Compare **docket number**, **court**, **case/document title**, and **filing date** against existing records in Lexis Advance.
* **Confirmed Lexis Advance duplicates:**
  * Append `_DupLA` before the `.pdf` extension (e.g., `KYCOA_2024-CA-0017_AppellantBrief_DupLA.pdf`).
  * Indicate the specific Lexis site in the filename when required before sending for audit.
  * Route the confirmed duplicate to `EXCLUDED/`.
* **Consolidated cases (pre-sort dedup):**
  * Collect and process only **one copy** of the document; exclude all other duplicates of the same case.
* **Important distinctions:**
  * Only append `_DupLA` for **confirmed Lexis Advance duplicates**. Documents excluded for other reasons retain their original filenames.
  * Related briefs filed under **different docket numbers** are **not** automatically duplicates, even when their contents are similar.
  * *Manual review note:* When you have already manually cleared uploaded PDFs in Lexis Advance, uncheck this option to avoid re-running duplicate checks.

### Output & Tracking

* Keep the original filename intact for non-DupLA exclusions.
* Log confirmed duplicate matches (including the matched Lexis citation/site) in the processor log and results table.

## 2. Checkbox: `Auto-Delete Removable Attachment Pages`

**Purpose:** Keep the qualifying brief, but **remove prohibited or unnecessary attached pages** (appendices, exhibits, Westlaw printouts, medical/bank attachments, PII pages, reverse-side scans) when deleting them leaves the main brief intact.

### Rules & Targets

* **Westlaw-generated attachments:**
  * Pages with `WESTLAW` / `WESTLAW EDGE` branding, Thomson Reuters copyright headers/footers, KeyCite info, or downloaded Westlaw opinions, statutes, and rules.
  * *Important distinction:* Do **not** delete substantive pages that only contain inline `WL` citations (e.g., `2024 WL 3165319`). Do **not** misclassify Lexis-formatted opinions as Westlaw.
* **Appendix dividers / cover sheets:**
  * Unnecessary divider pages immediately preceding a removed Westlaw or prohibited attachment.
* **Medical record attachments:**
  * Hospital records, charts, physician/lab/diagnostic reports, nursing notes, clinical notes, psychiatric/psychological evaluations, prescription records, and confidential medical photographs.
* **Bank & financial record attachments:**
  * Bank statements, checks, deposit slips, routing/account numbers, credit/debit card numbers, loan/mortgage account numbers, wire transfer details, and banking credentials.
* **Confidential / PII attachment pages:**
  * Attached pages exposing private residential addresses, SSNs/TINs, driver's license/passport/SID/inmate IDs, exposed full dates of birth, private phone numbers/emails, or **photographs/images of minors** (under 18).
* **Unnecessary reverse-side scans & bleed-through:**
  * Faint mirrored scans from the back of a page with no independent substantive content.

### Output & Tracking

* Always track exact **physical PDF page numbers** (starting from page 1).
* Preserve clean, unrelated appendices.
* Do **not** delete substantive legal arguments, court filing stamps, or original cover pages unless authorized.
* Log affected documents in the Running Deletion Tracker and route to `Pages for Deletions` when manual cleanup is required.

## 3. Checkbox: `Exclude Body Violations (Full Address / PII / Illegible)`

**Purpose:** **Exclude the entire PDF** (move to `EXCLUDED/`) when a prohibited item or defect appears inside the **substantive document body** and cannot be removed without breaking the brief.

### Rules & Targets

* **Full private/residential address in body:**
  * House number + street name, apartment/unit, or private mailing address inside the brief body, footnotes, or pro se signature block.
  * *Exemptions:* Do **not** trigger on attorney/law firm, court, government, or commercial property addresses.
* **Unredacted PII in body:**
  * Bank account/routing numbers, SSNs/government IDs, exposed full dates of birth, or private phone/email inside substantive pages where approved redaction is unavailable.
* **Protected victim's full name:**
  * Full name of a sexual-offense victim (rape, sexual abuse, sodomy, sexual exploitation, etc.). Victim initials are generally acceptable under the Kentucky rule.
* **Graphic descriptions:**
  * Explicit or graphic descriptions of sexual abuse in factual backgrounds, arguments, or testimony.
* **Illegible words / handwritten documents:**
  * Genuinely unreadable words, blurry/cropped/faint/overlapping scans, or handwritten substantive briefs.
  * *Important distinction:* Distinguish genuine illegibility from OCR errors on readable images, and from ordinary handwritten signatures or dates.
* **Missing substantive pages / incomplete brief:**
  * Missing cover page, missing legal arguments/conclusions, or abruptly cut-off text.

### Other Hard-Exclude Rules (Full PDF Exclude)

* **Standalone nonqualifying documents:** Receipt Notice, Filing Notice, Court Order, Judgment, Court Opinion, Certificate, Complaint, standalone Appendix/Exhibit/Transcript, or trial court record.
* **Restricted case types:** Adoption, Termination of Parental Rights, and Juvenile Delinquency.
* **Filing status:** Stricken, withdrawn, rejected, sealed, confidential, or superseded filings.

## 4. Items Outside Those Three Checkboxes

These rules from your **Processing Reminders Summary** belong in other stages of `AutoProcessTab` / `pipeline.py`:

| Rule / Reminder | Where It Belongs | Action |
| :--- | :--- | :--- |
| **Docket Number Verification** | Metadata Verification / Sticky Note Commenting | **KY:** Add `"MR"` comment when processed together. **All states:** Verify unclear/missing dockets via the court website. |
| **Missing Document Date & Info** | Metadata Verification / Sticky Note Commenting (`STICKY NOTES` KPI) | Search the court website for the correct filing date, court name, case name, document title, and docket number; add the verified date as a comment. |
| **Upload-Ready Output (Clean Mode)** | `chk_clean_mode` | Outputs only `INCLUDED/` and `EXCLUDED/` folders with no extra backup files. |