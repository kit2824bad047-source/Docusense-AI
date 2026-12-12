"""DOCX paragraph and table extraction."""

from pathlib import Path

from docx import Document


def clean_text(text: str) -> str:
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


def extract_docx(path: Path) -> dict:
    try:
        document = Document(str(path))
    except Exception as exc:
        raise ValueError("The DOCX file is corrupted or is not a valid Word document.") from exc

    parts = []
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = "".join(node.text or "" for node in child.iter() if node.tag.rsplit("}", 1)[-1] == "t")
            if text.strip():
                parts.append(clean_text(text))
        elif tag == "tbl":
            for table_row in child.xpath(".//w:tr"):
                cells = []
                for table_cell in table_row.xpath("./w:tc"):
                    cell_text = " ".join(
                        node_text.strip()
                        for node_text in table_cell.xpath(".//w:t/text()")
                        if node_text.strip()
                    )
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    parts.append(" | ".join(cells))

    text = clean_text("\n".join(parts))
    if not text:
        raise ValueError("The DOCX file contains no extractable text.")

    return {"text": text, "page_count": None, "pages": []}
