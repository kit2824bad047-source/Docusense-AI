"""Plain text extraction with safe encoding fallbacks."""

from pathlib import Path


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


def extract_txt(path: Path) -> dict:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError("Could not read the TXT file.") from exc

    if not raw:
        raise ValueError("The TXT file is empty.")

    encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    text = None
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if text is None:
        raise ValueError("The TXT file could not be decoded safely.")

    text = clean_text(text)
    if not text:
        raise ValueError("The TXT file contains no extractable text.")

    return {"text": text, "page_count": None, "pages": []}
