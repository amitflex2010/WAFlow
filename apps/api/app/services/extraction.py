"""What a file is, the text in it, and that text cut into pieces small enough to search."""

import csv
import io
import zipfile

import docx
from pypdf import PdfReader

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CSV = "text/csv"
TEXT = "text/plain"

MAX_PAGES = 300
MAX_CSV_ROWS = 5000
MAX_TEXT = 500_000
MAX_UNPACKED = 50 * 1024 * 1024  # a DOCX is a zip, and a small one can unpack to gigabytes
CHUNK = 1200
OVERLAP = 200


class Unreadable(Exception):
    """The message is shown to the tenant."""


def sniff(filename: str, data: bytes) -> str | None:
    """The type, judged by what is inside. None: not one we read."""
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return DOCX if "word/document.xml" in archive.namelist() else None
        except zipfile.BadZipFile:
            return None
    # Text has no signature, so the name must also say it is text.
    kind = {"txt": TEXT, "md": TEXT, "csv": CSV}.get(filename.rsplit(".", 1)[-1].lower())
    if kind is None or b"\x00" in data:
        return None
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return kind


def _pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise Unreadable("The PDF is password protected.")
    if len(reader.pages) > MAX_PAGES:
        raise Unreadable(f"The PDF has more than {MAX_PAGES} pages.")
    parts, length = [], 0
    for page in reader.pages:
        parts.append(page.extract_text() or "")
        length += len(parts[-1])
        if length > MAX_TEXT:
            break
    return "\n".join(parts)


def _docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
            raise Unreadable("The document is too large once unpacked.")
    document = docx.Document(io.BytesIO(data))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        parts += [" | ".join(cell.text for cell in row.cells) for row in table.rows]
    return "\n".join(parts)


def _csv(data: bytes) -> str:
    """Each row as "column: value", so a piece of the file still says what its numbers mean."""
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    header = next(rows, [])
    lines = []
    for number, row in enumerate(rows, 1):
        if number > MAX_CSV_ROWS:
            raise Unreadable(f"The CSV has more than {MAX_CSV_ROWS} rows.")
        cells = [f"{name.strip()}: {value.strip()}" for name, value in zip(header, row, strict=False) if value.strip()]
        if cells:
            lines.append("; ".join(cells))
    return "\n".join(lines) if lines else " ".join(header)


def text_of(mime: str, data: bytes) -> str:
    try:
        if mime == PDF:
            found = _pdf(data)
        elif mime == DOCX:
            found = _docx(data)
        elif mime == CSV:
            found = _csv(data)
        else:
            found = data.decode("utf-8-sig")
    except Unreadable:
        raise
    except Exception:  # the parsers raise many kinds of error on a damaged file
        raise Unreadable("The file could not be read. It may be damaged.") from None
    found = found.replace("\x00", "").strip()
    if not found:
        raise Unreadable("No readable text. A scanned PDF (a picture of a page) cannot be read.")
    if len(found) > MAX_TEXT:
        raise Unreadable("The file holds too much text. Split it into smaller files.")
    return found


def chunks(text: str) -> list[str]:
    """Pieces of at most CHUNK characters, cut between words where possible, each repeating the end of the last."""
    pieces, start = [], 0
    while start < len(text):
        end = min(start + CHUNK, len(text))
        if end < len(text):
            cut = max(text.rfind("\n", start + CHUNK // 2, end), text.rfind(" ", start + CHUNK // 2, end))
            end = cut if cut > start else end
        if piece := text[start:end].strip():
            pieces.append(piece)
        if end >= len(text):
            break
        back = end - OVERLAP
        word = text.find(" ", back, end)
        start = word + 1 if word != -1 else back
    return pieces
