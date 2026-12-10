"""Optional Docker-only TeX compiler. Never invoke a host TeX executable."""
import os
import re
import shutil
import subprocess
import tempfile
import uuid

IMAGE = "tutorial-cli-tex:local"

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
        with tempfile.TemporaryFile() as output:
            proc = subprocess.run(args, input=source.encode("utf-8"), stdout=output,
                                  stderr=subprocess.STDOUT, timeout=90, check=False)
            size = output.tell()
            output.seek(max(0, size - 16000))
            log = output.read().decode("utf-8", errors="replace")
        if proc.returncode in (125,126,127):
            raise CompileError("Container could not run: " + log[-500:])
        return {"ok": proc.returncode == 0, "log": log}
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
