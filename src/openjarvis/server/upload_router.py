"""Study Material: add, list, look inside, replace and delete documents.

A document is stored as passages. Each passage of a PDF remembers its page, and
each document the hash of its content, so the same file is never kept twice.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import logging
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, List, Literal, NamedTuple, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from openjarvis.connectors.store import KnowledgeStore
from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.engine import google_common
from openjarvis.server import assistants, ocr, pdf_text
from openjarvis.server.glossary import clean
from openjarvis.server.origin import require_trusted_origin
from openjarvis.server.tutor_knowledge import TUTOR_SHELF, detect_subjects, shelf_of

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/v1/connectors/upload",
    tags=["upload"],
    dependencies=[Depends(require_trusted_origin)],
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_ALLOWED_EXTENSIONS = {".txt", ".md", ".csv", ".pdf", ".docx"} | _IMAGE_EXTENSIONS


SUBJECTS = ("physics", "chemistry", "mathematics")
#: How much of a document is looked at to tell its subject.
SUBJECT_PASSAGES = 40


def _chunk_text(text: str, max_chars: int = 1000) -> List[str]:
    """Split *text* into ~max_chars pieces at paragraph boundaries."""
    paragraphs = text.split("\n\n")
    chunks: List[str] = []
    current = ""
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if current and len(current) + len(para) + 2 > max_chars:
            chunks.append(current.strip())
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current.strip():
        chunks.append(current.strip())
    # Guard against very large paragraphs that exceed max_chars
    final: List[str] = []
    for chunk in chunks:
        while len(chunk) > max_chars:
            # Find last space within limit
            split_at = chunk.rfind(" ", 0, max_chars)
            if split_at == -1:
                split_at = max_chars
            final.append(chunk[:split_at].strip())
            chunk = chunk[split_at:].strip()
        if chunk:
            final.append(chunk)
    return final


def _extract_pdf_pages(data: bytes) -> List[str]:
    """The usable text layer of each page of a PDF."""
    try:
        return pdf_text.read_pages(data)
    except pdf_text.PdfReaderMissing as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from None


def _extract_text_from_docx(data: bytes) -> str:
    """Extract text from a .docx file using python-docx."""
    try:
        from docx import Document  # type: ignore[import-untyped]

        doc = Document(io.BytesIO(data))
        return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except ImportError:
        raise HTTPException(
            status_code=500,
            detail=(
                "DOCX parsing requires python-docx. "
                "Install with: pip install python-docx"
            ),
        )


class Part(NamedTuple):
    """Text from one page, from a few scanned pages read together, or neither."""

    text: str
    first: Optional[int] = None
    last: Optional[int] = None


class FileText(NamedTuple):
    parts: List[Part]
    ocr_pages: int = 0
    #: Some pages that needed OCR could not be read.
    incomplete: bool = False


async def _read_pdf(data: bytes, allow_cloud: bool) -> FileText:
    """A PDF's text, with OCR for the pages that have no real text layer."""
    pages = await asyncio.to_thread(_extract_pdf_pages, data)
    parts = {i: Part(text, i + 1, i + 1) for i, text in enumerate(pages)}
    scanned = [i for i, text in enumerate(pages) if ocr.is_empty_page(text)]
    read, incomplete = 0, False
    if scanned:
        try:
            reading = await ocr.read_pages(
                data, ocr.PDF_MIME, scanned, allow_cloud=allow_cloud
            )
        except Exception as exc:  # the pages with text are still worth keeping
            google_common.log_failure(logger, "Could not read scanned pages", exc)
            incomplete = True
        else:
            for section in reading.sections:
                for index in section.pages:
                    parts.pop(index, None)
                first, last = section.pages[0], section.pages[-1]
                parts[first] = Part(section.text, first + 1, last + 1)
            read, incomplete = reading.pages_read, reading.truncated
    found = [parts[i] for i in sorted(parts) if parts[i].text.strip()]
    return FileText(found, read, incomplete)


async def read_document(data: bytes, ext: str, allow_cloud: bool) -> FileText:
    """A file's text; scans go to Google only if *allow_cloud* is true."""
    if ext == ".pdf":
        return await _read_pdf(data, allow_cloud)
    if ext == ".docx":
        text = await asyncio.to_thread(_extract_text_from_docx, data)
        return FileText([Part(text)])
    if ext in _IMAGE_EXTENSIONS:
        mime = google_common.sniff_image_mime(data)
        reading = await ocr.read_pages(data, mime, allow_cloud=allow_cloud)
        found = reading.result()
        return FileText([Part(found.text)], reading.pages_read, found.truncated)
    try:
        return FileText([Part(data.decode("utf-8-sig"))])
    except UnicodeDecodeError:
        return FileText([Part(data.decode("latin-1"))])


def _nothing_read(filename: str, needed_ocr: bool) -> str:
    message = f'No text could be read from "{filename}", so nothing was added from it.'
    if needed_ocr and ocr.tesseract_path() is None:
        message += (
            " To read scans and pictures offline, install Tesseract "
            "(brew install tesseract tesseract-lang)."
        )
    return message


def open_store() -> KnowledgeStore:
    """Return a KnowledgeStore pointing at the default knowledge DB."""
    db_path = DEFAULT_CONFIG_DIR / "knowledge.db"
    return KnowledgeStore(db_path=db_path)


def _chunks(parts: List[Part]) -> List[tuple[str, dict]]:
    """Passages with the pages each came from, in reading order."""
    found: List[tuple[str, dict]] = []
    for part in parts:
        where = {"page": part.first, "page_end": part.last} if part.first else {}
        found += [(chunk, where) for chunk in _chunk_text(clean(part.text))]
    return found


def _titles(store: KnowledgeStore, shelf: str, but_not: List[str]) -> set[str]:
    """The names in use on *shelf*, leaving out the documents *but_not*."""
    rows = store._conn.execute(
        "SELECT DISTINCT doc_id, title FROM knowledge_chunks WHERE source = ? "
        "AND deleted_at IS NULL",
        (shelf,),
    ).fetchall()
    return {row["title"] for row in rows if row["doc_id"] not in but_not}


def _free_title(title: str, taken: set[str]) -> str:
    """*title*, numbered if another document already has it."""
    if title not in taken:
        return title
    stem, dot, ext = title.rpartition(".")
    if not dot or not re.fullmatch(r"[A-Za-z0-9]{1,5}", ext):
        stem, dot, ext = title, "", ""
    number = 2
    while f"{stem} ({number}){dot}{ext}" in taken:
        number += 1
    return f"{stem} ({number}){dot}{ext}"


def same_content(store: KnowledgeStore, shelf: str, digest: str) -> List[str]:
    """The ids of the documents on *shelf* with the content *digest*."""
    rows = store._conn.execute(
        "SELECT DISTINCT doc_id FROM knowledge_chunks WHERE source = ? "
        "AND json_extract(metadata, '$.file_hash') = ? AND deleted_at IS NULL",
        (shelf, digest),
    ).fetchall()
    return [row["doc_id"] for row in rows]


def _subject(title: str, chunks: List[tuple[str, dict]]) -> str:
    """The subject a document is about, from its name and first pages, or ""."""
    # In parts: a word such as "energy" is in every subject, so the most parts win.
    parts = [title, *(text for text, _ in chunks[:SUBJECT_PASSAGES])]
    votes = Counter(found[0] for part in parts if (found := detect_subjects([part])))
    return votes.most_common(1)[0][0] if votes else ""


class Saved(NamedTuple):
    chunks: int
    title: str
    #: The same content was there before and has been replaced.
    again: bool
    doc_id: str = ""


def _kept_subject(store: KnowledgeStore, doc_ids: List[str]) -> Optional[str]:
    """The subject the learner chose for one of *doc_ids*, if they chose one."""
    for doc_id in doc_ids:
        row = store._conn.execute(
            "SELECT json_extract(metadata, '$.subject') AS subject "
            "FROM knowledge_chunks WHERE doc_id = ? "
            "AND json_extract(metadata, '$.subject_chosen') = 1 LIMIT 1",
            (doc_id,),
        ).fetchone()
        if row:
            return row["subject"] or ""
    return None


def save_document(
    store: KnowledgeStore,
    parts: List[Part],
    *,
    title: str,
    doc_type: str,
    digest: str,
    replaces: str = "",
    shelf: str = TUTOR_SHELF,
    extra: Optional[dict[str, Any]] = None,
) -> Saved:
    """Store one document. Older copies go only once the new one is complete.

    *extra* is kept with it: where it came from, such as ``folder`` or ``note``.
    """
    chunks = _chunks(parts)
    if not chunks:
        return Saved(0, title, False)
    same = same_content(store, shelf, digest)
    old = list(dict.fromkeys([*same, *([replaces] if replaces else [])]))
    title = _free_title(title, _titles(store, shelf, old))
    about = {"file_hash": digest, **(extra or {})}
    if shelf == TUTOR_SHELF:
        # What the learner chose stays when a document is replaced.
        chosen = _kept_subject(store, old)
        about["subject"] = _subject(title, chunks) if chosen is None else chosen
        if chosen is not None:
            about["subject_chosen"] = 1
    doc_id = str(uuid.uuid4())
    try:
        for index, (chunk, where) in enumerate(chunks):
            store.store(
                chunk,
                source=shelf,
                doc_type=doc_type,
                doc_id=doc_id,
                title=title,
                chunk_index=index,
                metadata={**where, **about},
            )
    except Exception:
        store.delete(doc_id)
        raise
    for older in old:
        store.delete(older)
    return Saved(len(chunks), title, bool(same), doc_id)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class PasteRequest(BaseModel):
    title: str = ""
    content: str
    #: Whose Study Material; the tutor's when left out.
    assistant: str = ""


class SubjectRequest(BaseModel):
    subject: Literal["", "physics", "chemistry", "mathematics"]


class IngestResponse(BaseModel):
    chunks_added: int
    source: str = "upload"
    #: Pages (a picture counts as one) whose text was read by OCR.
    ocr_pages: int = 0
    #: What could not be read, in words for the user.
    warning: Optional[str] = None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/ingest", response_model=IngestResponse)
async def ingest_paste(body: PasteRequest) -> IngestResponse:
    """Ingest pasted text into the knowledge store."""
    text = body.content.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Content is empty")
    shelf = shelf_for(body.assistant)

    with open_store() as store:
        saved = await asyncio.to_thread(
            save_document,
            store,
            [Part(text)],
            title=body.title.strip() or "Pasted text",
            doc_type="paste",
            digest=hashlib.sha256(text.encode("utf-8", "replace")).hexdigest(),
            shelf=shelf,
        )
    logger.info("Ingested %d chunks from pasted text", saved.chunks)
    return IngestResponse(chunks_added=saved.chunks)


@router.post("/ingest/files", response_model=IngestResponse)
async def ingest_files(
    files: List[UploadFile] = File(...),
    title: Optional[str] = Form(None),
    adultConfirmed: Optional[str] = Form(None),
    replaces: Optional[str] = Form(None),
    assistant: str = Form(""),
) -> IngestResponse:
    """Ingest uploaded files into the knowledge store.

    Without ``adultConfirmed=true`` scans are read on this computer only. A
    single file may take the place of the document whose id is *replaces*.
    """
    # Google's terms require adults, so nothing is sent there unconfirmed.
    allow_cloud = adultConfirmed == "true"
    shelf = shelf_for(assistant)
    # Every type is checked first, so a refusal never leaves half an upload.
    named = []
    for upload in files:
        filename = upload.filename or "untitled"
        ext = ""
        if "." in filename:
            ext = "." + filename.rsplit(".", 1)[-1].lower()

        if ext not in _ALLOWED_EXTENSIONS:
            allowed = ", ".join(sorted(_ALLOWED_EXTENSIONS))
            raise HTTPException(
                status_code=400,
                detail=(f"Unsupported file type: {ext}. Allowed: {allowed}"),
            )
        named.append((upload, filename, ext))

    if replaces and len(named) != 1:
        raise HTTPException(status_code=400, detail="Choose one file to replace it.")

    total_chunks = 0
    ocr_pages = 0
    warnings: List[str] = []

    with open_store() as store:
        if replaces and _shelf_with(store, replaces) != shelf:
            raise _missing()
        for upload, filename, ext in named:
            needs_ocr = ext == ".pdf" or ext in _IMAGE_EXTENSIONS
            wanted = filename
            if title and title.strip():
                name = title.strip()
                # One title for several files would make them look like one.
                wanted = name if len(named) == 1 else f"{name}: {filename}"
            try:
                data = await upload.read()
                found = await read_document(data, ext, allow_cloud)
                saved = await asyncio.to_thread(
                    save_document,
                    store,
                    found.parts,
                    title=wanted,
                    doc_type=ext.lstrip("."),
                    digest=hashlib.sha256(data).hexdigest(),
                    replaces=replaces or "",
                    shelf=shelf,
                )
            except HTTPException:
                raise
            except Exception as exc:  # one bad file must not lose the others
                google_common.log_failure(logger, "Could not ingest a file", exc)
                warnings.append(
                    f'"{filename}" could not be read or saved. It may be damaged or '
                    "password-protected."
                )
                continue
            if not saved.chunks:
                warnings.append(_nothing_read(filename, needs_ocr))
                continue

            total_chunks += saved.chunks
            ocr_pages += found.ocr_pages
            if saved.again and not replaces:
                warnings.append(
                    f'"{filename}" was already in Study Material, so it was read '
                    "again instead of being added twice."
                )
            elif saved.title != wanted:
                warnings.append(
                    f'Another file is already called "{wanted}", so this one was '
                    f'added as "{saved.title}".'
                )
            if found.incomplete:
                warnings.append(
                    f'Only part of "{filename}" was added: some scanned pages could '
                    f"not be read (at most {ocr.MAX_PAGES} are read per file)."
                )
            logger.info("Ingested %d chunks from an uploaded file", saved.chunks)

    return IngestResponse(
        chunks_added=total_chunks,
        ocr_pages=ocr_pages,
        warning=" ".join(warnings) or None,
    )


def shelf_for(assistant_id: str) -> str:
    """The shelf of an assistant, which must exist."""
    if assistant_id:
        try:
            assistants.get(assistant_id)
        except assistants.AssistantError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from None
    return shelf_of(assistant_id)


def _shelf_with(store: KnowledgeStore, doc_id: str) -> str:
    """The shelf that holds a document, or "" if it is not in Study Material.

    Connected accounts keep their documents in the same store.
    """
    row = store._conn.execute(
        "SELECT source FROM knowledge_chunks WHERE doc_id = ? "
        "AND (source = ? OR source LIKE ?) AND deleted_at IS NULL LIMIT 1",
        (doc_id, TUTOR_SHELF, f"{TUTOR_SHELF}:%"),
    ).fetchone()
    return row["source"] if row else ""


def _missing() -> HTTPException:
    return HTTPException(status_code=404, detail="That file is not here any more.")


def _origin(row: Any) -> str:
    if row["note"]:
        return "note"
    return "folder" if row["folder"] else "upload"


@router.get("/files")
def list_files(assistant: str = "") -> dict[str, Any]:
    """Every document in Study Material, newest first."""
    shelf = shelf_for(assistant)
    with open_store() as store:
        rows = store._conn.execute(
            "SELECT doc_id, title, doc_type, COUNT(*) AS passages, "
            "MAX(json_extract(metadata, '$.page_end')) AS pages, "
            "MAX(json_extract(metadata, '$.subject')) AS subject, "
            "MAX(json_extract(metadata, '$.folder')) AS folder, "
            "MAX(json_extract(metadata, '$.note')) AS note, "
            "MAX(json_extract(metadata, '$.versions')) AS versions, "
            "MAX(created_at) AS added FROM knowledge_chunks "
            "WHERE source = ? AND deleted_at IS NULL "
            "GROUP BY doc_id ORDER BY added DESC, MAX(rowid) DESC",
            (shelf,),
        ).fetchall()
    return {
        "files": [
            {
                "id": row["doc_id"],
                "title": row["title"] or "Uploaded document",
                "type": row["doc_type"],
                "passages": row["passages"],
                #: The last page with text; null if page numbers are not known.
                "pages": row["pages"],
                "subject": row["subject"] or "",
                #: "upload", "folder" or "note"; where it is in the folder, the
                #: id of the web note and how many versions of it are kept.
                "origin": _origin(row),
                "path": row["folder"] or "",
                "note": row["note"] or "",
                "versions": row["versions"] or 0,
                "added": datetime.fromtimestamp(
                    row["added"], tz=timezone.utc
                ).isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/files/{doc_id}")
def read_file(
    doc_id: str,
    start: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    """Some of the text that was read from a document, to check it."""
    with open_store() as store:
        if not _shelf_with(store, doc_id):
            raise _missing()
        rows = store._conn.execute(
            "SELECT content, json_extract(metadata, '$.page') AS page, "
            "COUNT(*) OVER () AS total FROM knowledge_chunks "
            "WHERE doc_id = ? AND deleted_at IS NULL "
            "ORDER BY chunk_index LIMIT ? OFFSET ?",
            (doc_id, limit, start),
        ).fetchall()
    return {
        "passages": [{"page": row["page"], "text": row["content"]} for row in rows],
        "total": rows[0]["total"] if rows else 0,
    }


@router.patch("/files/{doc_id}")
def set_subject(doc_id: str, body: SubjectRequest) -> dict[str, str]:
    """Put a document under another subject; the choice is remembered."""
    with open_store() as store:
        if not _shelf_with(store, doc_id):
            raise _missing()
        with store._conn:
            store._conn.execute(
                "UPDATE knowledge_chunks SET metadata = json_set(metadata, "
                "'$.subject', ?, '$.subject_chosen', 1) WHERE doc_id = ?",
                (body.subject, doc_id),
            )
    return {"subject": body.subject}


@router.delete("/files/{doc_id}")
def delete_file(doc_id: str) -> dict[str, bool]:
    """Remove a document from Study Material. The original file is untouched."""
    with open_store() as store:
        # Checked first: other sources keep their documents in the same place.
        if not _shelf_with(store, doc_id):
            raise _missing()
        note = store._conn.execute(
            "SELECT json_extract(metadata, '$.note') FROM knowledge_chunks "
            "WHERE doc_id = ? LIMIT 1",
            (doc_id,),
        ).fetchone()[0]
        store.delete(doc_id)
    if note:
        from openjarvis.server import study_notes  # it uses this module

        with contextlib.suppress(study_notes.NoteError):
            study_notes.delete(note)
    return {"deleted": True}
