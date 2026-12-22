#!/usr/bin/env python3
"""
Reusable PyMuPDF script to delete page(s) from a PDF.
Saves to a NEW output file (never overwrites the original per project rules).
Usage: python delete_pdf_page.py <input_pdf> <page_number> [output_pdf]

Page numbers are 1-indexed (page 1 = first page).
"""

import sys
import os
import pymupdf


def delete_pdf_page(input_path: str, page_number: int, output_path: str = None) -> str:
    """
    Delete a page from a PDF and save to a new file.

    Args:
        input_path: Path to the source PDF
        page_number: 1-indexed page number to delete
        output_path: Optional output path. If None, appends '_deleted' to input filename.

    Returns:
        Path to the output PDF

    Raises:
        ValueError: If page number is out of range
        FileNotFoundError: If input file doesn't exist
    """
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if output_path is None:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_deleted{ext}"

    doc = pymupdf.open(input_path)
    total_pages = len(doc)

    # Convert to 0-indexed
    page_index = page_number - 1

    if page_index < 0 or page_index >= total_pages:
        doc.close()
        raise ValueError(f"Page {page_number} is out of range (1-{total_pages})")

    print(f"Original PDF: {total_pages} pages")
    print(f"Deleting page {page_number} (0-indexed: {page_index})")

    doc.delete_page(page_index)

    print(f"New PDF: {len(doc)} pages")
    print(f"Saving to: {output_path}")

    doc.save(output_path)
    doc.close()

    return output_path


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    input_pdf = sys.argv[1]
    page_number = int(sys.argv[2])
    output_pdf = sys.argv[3] if len(sys.argv) > 3 else None

    try:
        result = delete_pdf_page(input_pdf, page_number, output_pdf)
        print(f"\nSuccess! Output saved to: {result}")
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()