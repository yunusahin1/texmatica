"""Compile with Linux Bubblewrap + local TeX Live, or the isolated Docker image."""
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import sys
from pathlib import Path
from terminal_ui import stage, message, result
from publication import layout_notices

IMAGE = "tutorial-cli-tex:pdf-v1"
BUILD_COMMAND = "docker build -f docker/Dockerfile -t " + IMAGE + " ."
MAX_PDF_BYTES = 64 * 1024 * 1024

class CompileError(RuntimeError):
    pass

def docker_available():
    docker = shutil.which("docker")
    if not docker:
        return False
    try:
        return subprocess.run([docker, "image", "inspect", IMAGE],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=4, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

# Only system TeX installation paths are visible in the sandbox. No home,
# project, credentials, host /tmp, or network is mounted.
SYSTEM_PATHS = ("/usr", "/bin", "/sbin", "/lib", "/lib64",
                "/etc/texmf", "/etc/fonts", "/etc/ld.so.cache",
                "/etc/alternatives", "/var/lib/texmf", "/var/cache/fontconfig",
                "/etc/localtime")

LOCAL_SCRIPT = """set -eu
mkdir -p "$TEXMFVAR" "$TEXMFCONFIG" "$TEXMFCACHE" "$XDG_CACHE_HOME"
cat > document.tex
"$1" -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex >&2
"$1" -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex >&2
test -s document.pdf
cat document.pdf
"""

def local_tools(engine_name=None):
    if not sys.platform.startswith("linux"):
        return None
    bwrap = shutil.which("bwrap")
    engine_names = (engine_name,) if engine_name else ("lualatex", "pdflatex")
    engine = next((path for name in engine_names if (path := shutil.which(name))), None)
    # Do not mount arbitrary user-controlled executable directories.
    if not bwrap or not engine or Path(bwrap).name != "bwrap" or Path(engine).name not in ("lualatex", "pdflatex"):
        return None
    if not any(engine.startswith(prefix) for prefix in ("/usr/", "/bin/")):
        return None
    return bwrap, engine

def sandbox_args(bwrap):
    args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session",
            "--cap-drop", "ALL", "--clearenv"]
    for path in SYSTEM_PATHS:
        if os.path.exists(path):
            args += ["--ro-bind", path, path]
    args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
             "--tmpfs", "/work", "--chdir", "/work"]
    for key, value in {
        "HOME": "/work", "TMPDIR": "/tmp", "USER": "texmatica", "LOGNAME": "texmatica",
        "XDG_CACHE_HOME": "/work/cache",
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "TEXMFVAR": "/work/texmf-var", "TEXMFCONFIG": "/work/texmf-config",
        # LuaLaTeX probes the cache by opening a file for writing. A relative
        # path works with restricted TeX file writes and stays inside /work.
        "TEXMFCACHE": "texmf-cache",
        # LuaLaTeX reads system font and Unicode data by absolute path.
        # Bubblewrap limits reads to the mounted system paths and private files.
        "openin_any": "a", "openout_any": "p",
    }.items():
        args += ["--setenv", key, value]
    return args

def probe_local(tools):
    if not tools:
        return False
    try:
        # Check namespace support and whether the installed engine is usable
        # inside the allowlisted filesystem, not just on the host PATH.
        proc = subprocess.run(sandbox_args(tools[0]) + ["--", tools[1], "--version"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5, check=False)
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

def local_available():
    return probe_local(local_tools()) or probe_local(local_tools("pdflatex"))

def available():
    return local_available() or docker_available()

def compiler_setup_hint():
    if sys.platform.startswith("linux"):
        if not (shutil.which("lualatex") or shutil.which("pdflatex")):
            reason = "No local LaTeX engine found on PATH. Install TeX Live."
        elif not shutil.which("bwrap"):
            reason = "Local TeX Live found; install Bubblewrap (Debian/Ubuntu: sudo apt install bubblewrap)."
        else:
            reason = "Local TeX Live/Bubblewrap sandbox is unavailable. Check whether user namespaces are permitted."
        return reason + " Alternatively use Docker: " + BUILD_COMMAND
    return "Install/start Docker and build the isolated compiler: " + BUILD_COMMAND

def compile_local(source, tools):
    """Use installed LaTeX, with private tmpfs and no network or host project."""
    bwrap, engine = tools
    args = sandbox_args(bwrap)
    # prlimit is inside the sandbox; it bounds CPU, address space and each
    # output file. The overall wall-clock timeout also covers both passes.
    args += ["--", "/usr/bin/prlimit", "--cpu=75", "--as=1610612736",
             "--fsize=67108864", "--", "/bin/sh", "-c", LOCAL_SCRIPT, "texmatica", engine]
    try:
        with tempfile.TemporaryFile() as pdf_file, tempfile.TemporaryFile() as diagnostics:
            proc = subprocess.run(args, input=source.encode("utf-8"),
                                  stdout=pdf_file, stderr=diagnostics,
                                  timeout=90, check=False)
            size = diagnostics.tell()
            diagnostics.seek(max(0, size - 16000))
            log = diagnostics.read().decode("utf-8", errors="replace")
            if proc.returncode != 0:
                if log.lstrip().startswith(("bwrap:", "prlimit:")):
                    raise CompileError("Local TeX sandbox failed: " + log[-800:])
                return {"ok": False, "log": log, "pdf": None, "backend": "local", "engine": Path(engine).name}
            if not 0 < pdf_file.tell() <= MAX_PDF_BYTES:
                raise CompileError("Local compiler produced no PDF or exceeded the size limit.")
            pdf_file.seek(0)
            pdf = pdf_file.read()
            if not valid_pdf(pdf):
                raise CompileError("Local compiler returned incomplete PDF bytes.")
            return {"ok": True, "log": log, "pdf": pdf, "backend": "local", "engine": Path(engine).name}
    except subprocess.TimeoutExpired as exc:
        raise CompileError("Local TeX compilation timed out.") from exc
    except OSError as exc:
        raise CompileError(str(exc)) from exc

def prefers_pdftex(source):
    """Use pdfLaTeX for ordinary Latin-script math; Unicode engines for other scripts.

    The generated preamble explicitly supports both engines. External documents
    that require fontspec or unicode-math should keep LuaLaTeX.
    """
    visible = re.sub(r"(?m)^%[^\n]*", "", source)
    if "unicode-math" in visible or ("fontspec" in visible and r"\ifPDFTeX" not in visible):
        return False
    return all(ord(c) <= 0x024f or c in "–—‘’“”…" for c in visible)

def startup_failure(log):
    lower = log.lower()
    return bool(re.search(r"luaotfload[^\n]*(?:fatal error|\|\s*error\s*:)",lower)) or any(
            s in lower for s in ("can't find the format file", "cannot find the format",
                                 "bwrap:", "prlimit:", "no writable cache","no writeable cache"))

def unicode_failure(log):
    lower = log.lower()
    return any(s in lower for s in ("unicode character", "not set up for use with latex",
                                    "requires either xetex or luatex", "requires xetex or luatex"))

def compiler_diagnostic(log, limit=900):
    """Keep the first useful error rather than only the final TeX traceback."""
    lines = log.splitlines()
    for i,line in enumerate(lines):
        if re.match(r"\s*(?:\S+\.tex:\d+:|! )",line) and "Fatal error occurred" not in line:
            return "\n".join(lines[i:i+5])[:limit]
    for i,line in enumerate(lines):
        if re.search(r"(?i)(fatal error|error:|^!|cannot |can't |no writable cache|attempt to |not found|bwrap:|prlimit:)", line):
            if "no output PDF file" in line or "Fatal error occurred" in line:
                continue
            return "\n".join(lines[max(0,i-1):i+5])[:limit]
    return log[-limit:]

def compile_source(source):
    """Prefer a compatible installed engine, with bounded isolated fallbacks."""
    last = None
    infrastructure = None
    if local_available():
        primary = local_tools("pdflatex") if prefers_pdftex(source) else local_tools("lualatex")
        primary = primary or local_tools()
        candidates = [primary] if primary else []
        if primary:
            alternate_name = "lualatex" if Path(primary[1]).name == "pdflatex" else "pdflatex"
            alternate = local_tools(alternate_name)
            if alternate and alternate != primary:
                candidates.append(alternate)
        for index, tools in enumerate(candidates):
            try:
                outcome = compile_local(source, tools)
            except CompileError as exc:
                infrastructure = exc
                if index+1 < len(candidates):
                    stage("Local compiler unavailable; trying another installed engine")
                continue
            if outcome["ok"]:
                return outcome
            if last is None:
                last = outcome
            log = outcome["log"]
            recoverable = startup_failure(log) or (Path(tools[1]).name == "pdflatex" and unicode_failure(log))
            if not recoverable:
                return outcome
            if index+1 < len(candidates):
                stage("Compiler initialization or Unicode issue; trying another installed engine")
        if last is not None and not docker_available():
            return last
        if infrastructure is not None and last is None and not docker_available():
            raise infrastructure
    return compile_docker(source)

def compile_docker(source):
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
                return {"ok": False, "log": log, "pdf": None, "backend": "docker", "engine": "lualatex"}
            size = pdf_file.tell()
            if not 0 < size <= MAX_PDF_BYTES:
                raise CompileError("Compiler did not produce a PDF within the size limit. Rebuild the compiler image if needed: " + BUILD_COMMAND)
            pdf_file.seek(0)
            pdf = pdf_file.read()
            if not valid_pdf(pdf):
                raise CompileError("Compiler output is not a complete PDF. Rebuild the compiler image: " + BUILD_COMMAND)
            return {"ok": True, "log": log, "pdf": pdf, "backend": "docker", "engine": "lualatex"}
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
    Never run unisolated TeX, and never claim success without PDF bytes.
    """
    source_path = Path(source_path)
    destination = source_path.with_suffix(".pdf")
    try:
        if not available():
            raise CompileError(compiler_setup_hint())
        stage("Compiling final PDF")
        source = source_path.read_bytes()
        outcome = compile_source(source.decode("utf-8"))
        if not outcome["ok"]:
            raise CompileError(compiler_diagnostic(outcome["log"]) or "LaTeX compilation failed.")
        if source_path.read_bytes() != source:
            raise CompileError("Source changed during compilation; retry /compile.")
        write_pdf(destination, outcome.get("pdf"))
        backend = outcome.get("backend", "docker")
        engine = outcome.get("engine", "TeX Live")
        result(f"PDF: {destination} ({engine if backend == 'local' else 'Docker'})", path=destination)
        for notice in layout_notices(outcome.get("log","")):
            message("Warning: "+notice,"yellow",error=True)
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
