"""Local document attachments. Text extraction never executes document contents."""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

IMAGE_SUFFIXES=(".png",".jpg",".jpeg")
SUFFIXES=(".tex",".pdf",".txt",".md",".csv",".docx")+IMAGE_SUFFIXES
TEXT_SUFFIXES=(".tex",".txt",".md",".csv")
MAX_TEXT=2_000_000
MAX_BINARY=20_000_000
MAX_IMAGE=8_000_000
MAX_IMAGE_PIXELS=32_000_000
MAX_PAGES=100
IMPORT_DIR="imports"
KNOWLEDGE_DIR="knowledge"

def document_limit(suffix):
    if suffix in IMAGE_SUFFIXES:
        return MAX_IMAGE
    return MAX_TEXT if suffix in TEXT_SUFFIXES else MAX_BINARY

def jpeg_dimensions(data):
    # JPEG frame headers precede the compressed scan data.
    offset=2
    while offset+4<=len(data) and data[offset]==0xff:
        offset+=1
        marker=data[offset]
        if marker==0xff:
            continue
        if marker in (0xda,0xd9):
            break
        length=int.from_bytes(data[offset+1:offset+3],"big")
        if length<2 or offset+1+length>len(data):
            break
        if 0xc0<=marker<=0xcf and marker not in (0xc4,0xc8,0xcc) and length>=8:
            height=int.from_bytes(data[offset+4:offset+6],"big")
            width=int.from_bytes(data[offset+6:offset+8],"big")
            return width,height
        offset+=1+length
    raise ValueError("Could not read JPEG dimensions.")

def read_image(path):
    with Path(path).open("rb") as file:
        data=file.read(MAX_IMAGE+1)
    if len(data)>MAX_IMAGE:
        raise ValueError("Image exceeds the 8 MB limit.")
    png=data.startswith(b"\x89PNG\r\n\x1a\n") and len(data)>=24 and data[12:16]==b"IHDR"
    jpeg=data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
    if not (png or jpeg):
        raise ValueError("Choose a valid PNG or JPEG image.")
    if png:
        width=int.from_bytes(data[16:20],"big")
        height=int.from_bytes(data[20:24],"big")
    else:
        width,height=jpeg_dimensions(data)
    if not width or not height or width*height>MAX_IMAGE_PIXELS:
        raise ValueError("Image exceeds the pixel limit; crop or resize it before importing.")
    return data

def render_pdf_page(path,page):
    renderer=shutil.which("pdftoppm")
    if not renderer:
        raise ValueError("Rendering scanned PDFs requires Poppler's pdftoppm. Install poppler-utils in WSL or import a PNG screenshot of the page.")
    with tempfile.TemporaryDirectory(prefix="texmatica-page-") as tmp:
        output=Path(tmp)/"page"
        args=[renderer,"-f",str(page),"-l",str(page),"-scale-to","1800",
              "-singlefile","-png",str(Path(path).resolve()),str(output)]
        prlimit=shutil.which("prlimit") if sys.platform.startswith("linux") else None
        if prlimit:
            args=[prlimit,"--as=1073741824","--cpu=15","--fsize=8000000","--"]+args
        try:
            subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           timeout=20,check=True)
            return read_image(output.with_suffix(".png"))
        except (OSError,subprocess.SubprocessError) as exc:
            raise ValueError(f"Could not render PDF page {page}. Try importing a screenshot of the page.") from exc

def checked_document(path):
    path=Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Document not found or not a regular file: {str(path)!r}. Use /import PATH or /attach PATH to select an existing file.")
    if path.suffix.lower() not in SUFFIXES:
        raise ValueError(f"Unsupported document type: {str(path)!r}. Supported extensions: "+", ".join(SUFFIXES)+".")
    limit=document_limit(path.suffix.lower())
    if path.stat().st_size>limit:
        raise ValueError(f"{path.name} exceeds the {limit//1_000_000} MB import limit.")
    return path

def is_imported(path,root):
    resolved=Path(path).resolve()
    root=Path(root).resolve()
    return any(resolved.is_relative_to(root/folder) for folder in (IMPORT_DIR, KNOWLEDGE_DIR))

def import_document(path,root,*,collection=IMPORT_DIR):
    if collection not in (IMPORT_DIR, KNOWLEDGE_DIR):
        raise ValueError("Unknown reference collection.")
    source=checked_document(path)
    folder=Path(root).resolve()/collection
    if folder.is_symlink():
        raise ValueError(f"The {collection} directory must not be a symbolic link.")
    folder.mkdir(exist_ok=True)
    limit=document_limit(source.suffix.lower())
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
        extract_document(destination,allow_visual=True)
        return destination
    fd,tmp=tempfile.mkstemp(prefix=".import-",suffix=source.suffix.lower(),dir=folder)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
        extract_document(Path(tmp),allow_visual=True)
        try:
            with destination.open("xb") as out:
                out.write(data)
        except FileExistsError:
            if destination.is_symlink() or destination.read_bytes()!=data:
                raise ValueError("Import name collision; retry.")
        return destination
    finally:
        Path(tmp).unlink(missing_ok=True)

def extract_document(path,*,allow_visual=False):
    """Return (page number or None, extracted text) pairs plus coverage notices."""
    path=checked_document(path)
    suffix=path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        read_image(path)
        if not allow_visual:
            raise ValueError("Image references require a local vision-capable Ollama model.")
        return [(None,"")],[]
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
        operation="--inspect-pdf" if allow_visual else "--extract-pdf"
        result=subprocess.run([sys.executable,"-m","document_imports",operation,str(path)],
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

def extract_pdf(path,*,allow_visual=False):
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
            if allow_visual:
                pages.append((i,""))
            continue
        size+=len(text.encode("utf-8"))
        if size>MAX_TEXT:
            raise ValueError("PDF extracted text exceeds the 2 MB limit.")
        pages.append((i,text))
    if not pages:
        raise ValueError("No readable text found. Scanned PDFs need OCR before import.")
    notices=["PDF extraction may lose equation layout, diagrams or symbol fidelity; check against the original."]
    if missing and not allow_visual:
        notices.append("Pages without extractable text: "+", ".join(map(str,missing))+". OCR may be needed.")
    return {"pages":pages,"notices":notices}

if __name__=="__main__":
    if len(sys.argv)!=3 or sys.argv[1] not in ("--extract-pdf","--inspect-pdf"):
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
        print(json.dumps(extract_pdf(checked_document(sys.argv[2]),
                                     allow_visual=sys.argv[1]=="--inspect-pdf"),ensure_ascii=True))
    except Exception as exc:
        print(str(exc)[:600],file=sys.stderr)
        sys.exit(1)
