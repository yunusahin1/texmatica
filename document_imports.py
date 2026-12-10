"""Local document attachments. Text extraction never executes document contents."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

SUFFIXES=(".tex",".pdf",".txt",".md",".csv",".docx")
TEXT_SUFFIXES=(".tex",".txt",".md",".csv")
MAX_TEXT=2_000_000
MAX_BINARY=20_000_000
MAX_PAGES=100
IMPORT_DIR="imports"

def checked_document(path):
    path=Path(path).expanduser().resolve()
    if path.suffix.lower() not in SUFFIXES or not path.is_file():
        raise ValueError("Choose an existing TeX, PDF, TXT, Markdown, CSV or DOCX file.")
    limit=MAX_TEXT if path.suffix.lower() in TEXT_SUFFIXES else MAX_BINARY
    if path.stat().st_size>limit:
        raise ValueError(f"{path.name} exceeds the {limit//1_000_000} MB import limit.")
    return path

def is_imported(path,root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve()/IMPORT_DIR)
        return True
    except ValueError:
        return False

def import_document(path,root):
    source=checked_document(path)
    folder=Path(root).resolve()/IMPORT_DIR
    if folder.is_symlink():
        raise ValueError("The imports directory must not be a symbolic link.")
    folder.mkdir(exist_ok=True)
    limit=MAX_TEXT if source.suffix.lower() in TEXT_SUFFIXES else MAX_BINARY
    with source.open("rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Import requires a regular file.")
        data=handle.read(limit+1)
    if len(data)>limit:
        raise ValueError("File exceeded its import limit while being read.")
    # Validate extraction before attaching, including PDF password/scan errors.
    # Preserve the original bytes; never overwrite an existing import.
    stem=re.sub(r"[^\w.-]+","-",source.stem,flags=re.UNICODE).strip(".-")[:80] or "document"
    digest=hashlib.sha256(data).hexdigest()[:12]
    destination=folder/(stem+"-"+digest+source.suffix.lower())
    if destination.is_symlink():
        raise ValueError("Refusing to overwrite a symbolic link.")
    if destination.exists():
        if destination.read_bytes()!=data:
            raise ValueError("Import name collision; rename the source and retry.")
        extract_document(destination)
        return destination
    fd,tmp=tempfile.mkstemp(prefix=".import-",suffix=source.suffix.lower(),dir=folder)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
        extract_document(Path(tmp))
        try:
            with destination.open("xb") as out:
                out.write(data)
        except FileExistsError:
            if destination.is_symlink() or destination.read_bytes()!=data:
                raise ValueError("Import name collision; retry.")
        return destination
    finally:
        Path(tmp).unlink(missing_ok=True)

def extract_document(path):
    """Return (page number or None, extracted text) pairs plus coverage notices."""
    path=checked_document(path)
    suffix=path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        with path.open("rb") as f:
            data=f.read(MAX_TEXT+1)
        if len(data)>MAX_TEXT:
            raise ValueError("Text document exceeds its reading limit.")
        try:
            text=data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise ValueError("Save text documents in UTF-8 before importing.") from exc
        if not text.strip() or "\x00" in text:
            raise ValueError("Document has no readable text.")
        return [(None,text)],[]
    if suffix==".docx":
        try:
            with zipfile.ZipFile(path) as archive:
                entry=archive.getinfo("word/document.xml")
                if entry.file_size>MAX_TEXT*2:
                    raise ValueError("DOCX document XML exceeds the extraction limit.")
                xml=archive.read(entry)
            # Standard ElementTree does not resolve external entities; explicitly
            # reject DTD/entity declarations to avoid expansion attacks.
            if re.search(br"<!\s*(?:DOCTYPE|ENTITY)",xml,re.I):
                raise ValueError("DOCX contains unsupported XML declarations.")
            root=ElementTree.fromstring(xml)
        except (zipfile.BadZipFile,KeyError,ElementTree.ParseError) as exc:
            raise ValueError("Invalid or unsupported DOCX document.") from exc
        ns="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        mathns="{http://schemas.openxmlformats.org/officeDocument/2006/math}"
        paragraphs=["".join(t.text or "" for t in p.iter() if t.tag in (ns+"t",mathns+"t"))
                    for p in root.iter(ns+"p")]
        text="\n".join(paragraphs)
        if len(text.encode("utf-8"))>MAX_TEXT:
            raise ValueError("DOCX extracted text exceeds its reading limit.")
        if not text.strip():
            raise ValueError("DOCX contains no readable text.")
        notices=["DOCX text extraction omits images, formatting and may flatten equations."]
        return [(None,text)],notices
    # Run PDF parsing in a separate bounded-time process. No shell, network
    # service or PDF JavaScript execution. POSIX also caps address space.
    try:
        result=subprocess.run([sys.executable,"-m","document_imports","--extract-pdf",str(path)],
                              capture_output=True,timeout=35,check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("PDF extraction timed out; try a smaller PDF.") from exc
    except OSError as exc:
        raise ValueError("PDF extraction process could not start.") from exc
    if result.returncode:
        raise ValueError("PDF extraction failed: "+result.stderr.decode("utf-8",errors="replace")[-600:].strip())
    if len(result.stdout)>MAX_TEXT*6:
        raise ValueError("PDF extraction output exceeds its reading limit.")
    try:
        data=json.loads(result.stdout)
        return [(int(n),t) for n,t in data["pages"]],data["notices"]
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError("Invalid PDF extraction output.") from exc

def extract_pdf(path):
    from pypdf import PdfReader
    reader=PdfReader(str(path),strict=False)
    if reader.is_encrypted:
        raise ValueError("Password-protected PDF; unlock a local copy first.")
    if len(reader.pages)>MAX_PAGES:
        raise ValueError(f"PDF exceeds {MAX_PAGES} pages; split it into smaller files.")
    pages=[]
    missing=[]
    size=0
    for i,page in enumerate(reader.pages,1):
        text=page.extract_text() or ""
        if not text.strip():
            missing.append(i)
            continue
        size+=len(text.encode("utf-8"))
        if size>MAX_TEXT:
            raise ValueError("PDF extracted text exceeds the 2 MB limit.")
        pages.append((i,text))
    if not pages:
        raise ValueError("No readable text found. Scanned PDFs need OCR before import.")
    notices=["PDF extraction may lose equation layout, diagrams or symbol fidelity; check against the original."]
    if missing:
        notices.append("Pages without extractable text: "+", ".join(map(str,missing))+". OCR may be needed.")
    return {"pages":pages,"notices":notices}

if __name__=="__main__":
    if len(sys.argv)!=3 or sys.argv[1]!="--extract-pdf":
        sys.exit(2)
    try:
        if os.name=="posix":
            try:
                import resource
                if sys.platform.startswith("linux"):
                    resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
                resource.setrlimit(resource.RLIMIT_CPU,(30,30))
            except (ImportError,OSError,ValueError):
                pass
        print(json.dumps(extract_pdf(checked_document(sys.argv[2])),ensure_ascii=True))
    except Exception as exc:
        print(str(exc)[:600],file=sys.stderr)
        sys.exit(1)
