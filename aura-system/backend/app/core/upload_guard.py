"""
Upload validation. Only plain documents are accepted: .pdf .txt .md .csv .json.

A file must pass three independent checks, so renaming a file does not get it through:
  1. the extension is on the allowlist (the last extension counts: "a.pdf.exe" is an .exe),
  2. the leading bytes are not those of an executable, archive or script,
  3. the content matches its extension (PDF header for .pdf; real text for the rest).
"""

from pathlib import PurePosixPath, PureWindowsPath
from typing import Tuple

from app.core.config import settings

ALLOWED_EXTENSIONS = frozenset({".pdf", ".txt", ".md", ".csv", ".json"})

# Leading bytes of formats that must never be accepted, whatever the filename says.
_FORBIDDEN_SIGNATURES: Tuple[Tuple[bytes, str], ...] = (
    (b"MZ", "Windows executable"),
    (b"\x7fELF", "Linux executable"),
    (b"\xca\xfe\xba\xbe", "Java class / Mach-O binary"),
    (b"\xcf\xfa\xed\xfe", "Mach-O executable"),
    (b"\xfe\xed\xfa\xcf", "Mach-O executable"),
    (b"PK\x03\x04", "zip archive (also docx, jar, apk)"),
    (b"PK\x05\x06", "zip archive"),
    (b"Rar!\x1a\x07", "rar archive"),
    (b"7z\xbc\xaf\x27\x1c", "7-zip archive"),
    (b"\x1f\x8b", "gzip archive"),
    (b"BZh", "bzip2 archive"),
    (b"\xfd7zXZ\x00", "xz archive"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "legacy Office / installer file"),
    (b"#!", "script"),
)


class UploadRejected(Exception):
    """The file is not allowed. `status_code` is the HTTP status to answer with."""

    def __init__(self, message: str, status_code: int = 415):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def extension_of(filename: str) -> str:
    name = PureWindowsPath(PurePosixPath(filename or "").name).name  # drop any directory part
    return PurePosixPath(name).suffix.lower()


def validate_upload(filename: str, data: bytes) -> str:
    """Returns the normalised extension, or raises UploadRejected."""
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise UploadRejected(f"File is larger than the {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.", 413)
    if not data:
        raise UploadRejected("The file is empty.", 400)

    ext = extension_of(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected(
            f"File type '{ext or 'unknown'}' is not allowed. Upload PDF, TXT, MD, CSV or JSON files.", 415)

    head = data[:16]
    for signature, label in _FORBIDDEN_SIGNATURES:
        if head.startswith(signature):
            raise UploadRejected(f"This file looks like a {label}, which is not allowed.", 415)

    if ext == ".pdf":
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise UploadRejected("This file is named .pdf but is not a PDF.", 415)
    else:
        if b"\x00" in data[:8192]:
            raise UploadRejected(f"This file is named {ext} but contains binary data.", 415)
        try:
            data[:65536].decode("utf-8")
        except UnicodeDecodeError as err:
            # A multi-byte character cut by the 64 KB slice is fine; anything earlier is not text.
            if err.start < min(len(data), 65536) - 4:
                raise UploadRejected(f"This file is named {ext} but is not valid UTF-8 text.", 415)
    return ext


async def read_limited(upload) -> bytes:
    """Reads an UploadFile without ever holding more than the size limit (+1 byte) in memory."""
    data = await upload.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise UploadRejected(f"File is larger than the {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.", 413)
    return data
