"""Synthetic digital PDFs with manually transcribed labels in cases.py."""

from pathlib import Path

import pymupdf

PAGES = {
    "table": (
        "PURCHASE ORDER  BENCH-PO-1\nApex Industrial Supply\nCurrency: USD    Payment terms: Net-30\n"
        "Line | Item | Description | Qty | UOM | Unit price | Amount\n"
        "1 | SS-316 Valve | Stainless steel valve | 2 | EA | 120.00 | 240.00\nGrand total USD 240.00",
    ),
    "continued": (
        "Apex Industrial Supply\nPurchase order BENCH-PO-1\nUSD / Net-30\n"
        "Item 1: SS-316 Valve\nStainless steel valve\n2 EA at 120 USD per EA\nLine amount: 240 USD",
        "BENCH-PO-1 / continued\nApex Industrial Supply\nGrand total: USD 240.00",
    ),
    "labels": (
        "TAX INVOICE\nVendor: Apex Industrial Supply\nInvoice number: BENCH-INV-1\n"
        "Purchase order reference: BENCH-PO-1\nLine 1: SS-316 Valve\nDescription: Stainless steel valve\n"
        "Quantity: 2\nUOM: EA\nUnit price: USD 120.00\nLine amount: USD 240.00\nTotal due: USD 240.00",
    ),
    "compact": (
        "Apex Industrial Supply                                     INVOICE BENCH-INV-1\n"
        "Customer PO: BENCH-PO-1\n"
        "1     SS-316 Valve     Stainless steel valve     2 EA     120.00     240.00\n"
        "                                                            Total due USD 240.00",
    ),
    "statement": (
        "APEX INDUSTRIAL SUPPLY\nMONTHLY STATEMENT OF ACCOUNT\n"
        "Reference            Debits      Payments\nBENCH-INV-1          USD 240.00      0.00\n"
        "Previous balance        0.00\nBalance outstanding     USD 240.00\n"
        "For reconciliation only. Refer to each original invoice for payment.",
    ),
}

PDF_DIR = Path(__file__).parent / "pdfs"


def generate() -> None:
    PDF_DIR.mkdir(exist_ok=True)
    for layout, pages in PAGES.items():
        with pymupdf.open() as doc:
            for content in pages:
                page = doc.new_page()
                page.insert_text((48, 60), content, fontname="cour", fontsize=10)
            doc.save(PDF_DIR / f"{layout}.pdf", no_new_id=True)


if __name__ == "__main__":
    generate()
