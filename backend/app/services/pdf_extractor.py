"""PDF text extraction using PyMuPDF."""

from pathlib import Path

import pymupdf


def clean_page_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    output = []
    blank_pending = False
    for line in lines:
        if line:
            if blank_pending and output:
                output.append("")
            output.append(line)
            blank_pending = False
        else:
            blank_pending = True
    return "\n".join(output).strip()


def extract_pdf(path: Path) -> dict:
    try:
        document = pymupdf.open(str(path))
    except Exception as exc:
        raise ValueError("The PDF file is corrupted or is not a valid PDF document.") from exc

    try:
        if document.is_encrypted:
            raise ValueError("The PDF is password-protected and cannot be extracted.")

        page_count = document.page_count
        if page_count == 0:
            raise ValueError("The PDF file contains no pages.")

        pages = []
        for page_number in range(page_count):
            raw_text = document.load_page(page_number).get_text("text")
            pages.append({"page": page_number + 1, "text": clean_page_text(raw_text)})

        combined_text = "\n\n".join(
            f"Page {page['page']}\n{page['text']}" if page["text"] else f"Page {page['page']}"
            for page in pages
        )
        total_text = "\n".join(page["text"] for page in pages if page["text"])

        if not total_text.strip():
            raise ValueError("Scanned PDF detected: no extractable text was found. OCR support is not yet implemented.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The PDF could not be extracted safely.") from exc
    finally:
        document.close()

    return {"text": combined_text.strip(), "page_count": page_count, "pages": pages}
