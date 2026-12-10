"""Optional Docker-only TeX compiler. Never invoke a host TeX executable."""
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from terminal_ui import stage, message, result

IMAGE = "tutorial-cli-tex:pdf-v1"
BUILD_COMMAND = "docker build -f docker/Dockerfile -t " + IMAGE + " ."
MAX_PDF_BYTES = 64 * 1024 * 1024

class CompileError(RuntimeError):
    pass

def available():
    docker = shutil.which("docker")
    if not docker:
        return False
    try:
        return subprocess.run([docker, "image", "inspect", IMAGE],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=4, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

def compile_source(source):
    """Compile via stdin, no host mounts, no network, no shell escape, bounded resources.

    Requires a trusted locally built image. Docker isolation is not a formal security
    guarantee; keep Docker and its host patched and use a dedicated VM if appropriate.
    """
    docker = shutil.which("docker")
    if not docker:
        raise CompileError("Docker is not installed.")
    name = "tutorial-tex-" + uuid.uuid4().hex
    args = [docker, "run", "--rm", "-i", "--name", name, "--pull=never",
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit=64",
            "--memory=768m", "--cpus=1", "--user=65534:65534",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=128m,mode=1777",
            "--workdir=/tmp", IMAGE]
    try:
        # The compiler sends diagnostics to stderr and PDF bytes to stdout.
        # No bind mount or container access to the host project is required.
        with tempfile.TemporaryFile() as pdf_file, tempfile.TemporaryFile() as diagnostics:
            proc = subprocess.run(args, input=source.encode("utf-8"), stdout=pdf_file,
                                  stderr=diagnostics, timeout=90, check=False)
            size = diagnostics.tell()
            diagnostics.seek(max(0, size - 16000))
            log = diagnostics.read().decode("utf-8", errors="replace")
            if proc.returncode in (125,126,127):
                raise CompileError("Container could not run: " + log[-500:])
            if proc.returncode != 0:
                return {"ok": False, "log": log, "pdf": None}
            size = pdf_file.tell()
            if not 0 < size <= MAX_PDF_BYTES:
                raise CompileError("Compiler did not produce a PDF within the size limit. Rebuild the compiler image if needed: " + BUILD_COMMAND)
            pdf_file.seek(0)
            pdf = pdf_file.read()
            if not valid_pdf(pdf):
                raise CompileError("Compiler output is not a complete PDF. Rebuild the compiler image: " + BUILD_COMMAND)
            return {"ok": True, "log": log, "pdf": pdf}
    except subprocess.TimeoutExpired as exc:
        raise CompileError("Compiler timed out.") from exc
    except OSError as exc:
        raise CompileError(str(exc)) from exc
    finally:
        # Best-effort cleanup even when the client times out.
        try:
            subprocess.run([docker, "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass

def valid_pdf(data):
    # Basic transport integrity, not a full PDF parser or safety certificate.
    return (isinstance(data, bytes) and 0 < len(data) <= MAX_PDF_BYTES
            and data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"))

def write_pdf(path, data):
    if not valid_pdf(data):
        raise CompileError("Missing or incomplete PDF bytes.")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            file.write(data)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

def publish_pdf(source_path):
    """Compile exactly the saved source, then atomically publish its sibling PDF.

    Keep a previous PDF on failure but explicitly warn that it may be stale.
    Never run a host TeX command, and never claim success without PDF bytes.
    """
    source_path = Path(source_path)
    destination = source_path.with_suffix(".pdf")
    try:
        if not available():
            raise CompileError("Isolated PDF compiler unavailable. Install/start Docker and build the image from the repository: " + BUILD_COMMAND)
        stage("Compiling final PDF")
        source = source_path.read_bytes()
        outcome = compile_source(source.decode("utf-8"))
        if not outcome["ok"]:
            raise CompileError(outcome["log"][-800:] or "LaTeX compilation failed.")
        if source_path.read_bytes() != source:
            raise CompileError("Source changed during compilation; retry /compile.")
        write_pdf(destination, outcome.get("pdf"))
        result(f"PDF: {destination}")
        return destination
    except (CompileError, OSError, ValueError) as exc:
        message(f"Warning: PDF not updated. LaTeX source retained at {source_path}. {exc}", "yellow", error=True)
        if destination.exists():
            message(f"Warning: Existing PDF may be stale: {destination}", "yellow", error=True)
        return None

def error_unit(source, log):
    """Map a file-line diagnostic to the body marker, not to the preamble."""
    matches = re.findall(r"(?:document\.tex:|(?m:^l\.))\s*(\d+)", log)
    if not matches:
        return None
    line = int(matches[0])
    active = None
    for index, text in enumerate(source.splitlines(), 1):
        if index > line:
            break
        marker = re.fullmatch(r"% tutorial-unit (\d+)", text)
        if marker:
            active = int(marker.group(1))-1
        elif text == "% tutorial-end-unit":
            active = None
    return active
