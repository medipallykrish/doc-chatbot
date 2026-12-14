from fastapi import FastAPI, File, UploadFile, HTTPException
import shutil
import uuid
from pathlib import Path
from datetime import datetime

import olefile
from fastapi.responses import FileResponse
from pypdf import PdfReader

from app.chat_router import router as chat_router

app = FastAPI()
app.include_router(chat_router)


@app.post("/api/documents")
async def processDocument(file: UploadFile = File(...)):
    return ("Document Received")

app.frontend("/", directory="dist", fallback="index.html")

BASE_DIR = Path(__file__).parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

MAX_BYTES = 10 * 1024 * 1024
ZIP = b"PK\x03\x04"                          # docx, xlsx
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"    # doc, xls
SIGNATURES = {".pdf": b"%PDF", ".docx": ZIP, ".xlsx": ZIP, ".doc": OLE, ".xls": OLE}

def pdf_metadata(stream):
    reader = PdfReader(stream)
    if reader.is_encrypted:
        return {"Encrypted": "True"}
    info = reader.metadata
    if info is None:
        return {"Pages": len(reader.pages)}
    return {
        "Title": info.get("/Title"),
        "Author": info.get("/Author"),
        "Subject": info.get("/Subject"),
        "Created with": info.get("/Creator"),
        "Created": info.creation_date,
        "Modified": info.modification_date,
        "Pages": len(reader.pages)
    }

def docx_metadata(stream):
    return {}

def xlsx_metadata(stream):
    return {}

def legacy_metadata(stream):
    return {}

EXTRACTORS = {
    ".pdf": pdf_metadata,
    ".docx": docx_metadata,
    ".xlsx": xlsx_metadata,
    ".doc": legacy_metadata,
    ".xls": legacy_metadata,
}

def clean(value):
    """Turn library-specific values into JSON-safe strings."""
    if isinstance(value, bytes):
        value = value.decode("cp1252", errors="replace")
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value).strip("\x00 ")

@app.post("/upload", status_code=201)
def upload(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SIGNATURES:
        raise HTTPException(415, "Only PDF, Word and Excel files are allowed")
    if file.size > MAX_BYTES:
        raise HTTPException(413, "File must be 10 MB or smaller")

    signature = SIGNATURES[ext]
    if file.file.read(len(signature)) != signature:
        raise HTTPException(415, "File content does not match its extension")
    file.file.seek(0)

    try:
        properties = EXTRACTORS[ext](file.file)
        properties = {k: clean(v) for k, v in properties.items() if v not in (None, "", b"")}
    except Exception:
        raise HTTPException(422, "Could not read the document; it may be corrupted")
    file.file.seek(0)

    stored_name = f"{uuid.uuid4().hex}{ext}"
    with (UPLOAD_DIR / stored_name).open("wb") as out:
        shutil.copyfileobj(file.file, out)

    return {
        "file": {
            "File name": file.filename,
            "Type": ext.lstrip(".").upper(),
            "Size": f"{file.size / 1024:.1f} KB",
            "Stored as": stored_name,
        },
        "properties": properties,
    }
