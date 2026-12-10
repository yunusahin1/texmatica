"""Native Windows document picker, including Windows interop from WSL.

The PowerShell program is constant: selected file names are returned as data,
never interpolated into code or passed through a shell.
"""
import base64
import binascii
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from document_imports import SUFFIXES, document_limit

PICKER_SCRIPT=r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.OpenFileDialog
$owner = New-Object System.Windows.Forms.Form
try {
    $dialog.Title = 'Import document into TeXMatica'
    $dialog.Filter = 'Supported files|*.pdf;*.tex;*.txt;*.md;*.csv;*.docx;*.png;*.jpg;*.jpeg|PDF (*.pdf)|*.pdf|LaTeX (*.tex)|*.tex|Text (*.txt;*.md;*.csv)|*.txt;*.md;*.csv|Word (*.docx)|*.docx|Images (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg'
    $dialog.Multiselect = $false
    $dialog.CheckFileExists = $true
    $dialog.CheckPathExists = $true
    $dialog.RestoreDirectory = $true
    $dialog.InitialDirectory = [Environment]::GetFolderPath('MyDocuments')
    $owner.ShowInTaskbar = $false
    $owner.TopMost = $true
    $owner.Opacity = 0
    $owner.Width = 1
    $owner.Height = 1
    $owner.StartPosition = 'CenterScreen'
    $owner.Show()
    $owner.Activate()
    if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($dialog.FileName)
        [Console]::WriteLine([Convert]::ToBase64String($bytes))
    }
} finally {
    $dialog.Dispose()
    $owner.Dispose()
}
"""

# The read bridge uses Windows' own filesystem access, including virtual
# drives such as Google Drive for desktop. Only selected file bytes are read.
READ_SCRIPT=r"""
$ErrorActionPreference = 'Stop'
$path = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__PATH_DATA__'))
$limit = __BYTE_LIMIT__
$source = [System.IO.File]::OpenRead($path)
try {
    if ($source.Length -gt $limit) { throw 'Document exceeds import size limit.' }
    $output = [Console]::OpenStandardOutput()
    $buffer = New-Object byte[] 65536
    $total = 0
    while (($count = $source.Read($buffer, 0, $buffer.Length)) -gt 0) {
        $total += $count
        if ($total -gt $limit) { throw 'Document exceeds import size limit.' }
        $output.Write($buffer, 0, $count)
    }
    $output.Flush()
} finally {
    $source.Dispose()
}
"""

def powershell_executable(wsl=False):
    executable=shutil.which("powershell.exe")
    if not executable and wsl:
        default=Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
        if default.is_file():
            executable=str(default)
    if not executable:
        raise ValueError("Windows PowerShell is unavailable. Enable WSL interoperability or use /import PATH.")
    return executable

def powershell_command(executable,script):
    encoded=base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [executable,"-NoLogo","-NoProfile","-NonInteractive","-STA",
            "-EncodedCommand",encoded]

def is_windows_path(name):
    return isinstance(name,str) and bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|//)",name))

@contextmanager
def local_windows_document(name):
    """Yield the selected file via a mount or a private, temporary byte copy.

    No admin rights, drive mounts or writes to the original Windows file.
    The caller must import the temporary copy before leaving this context.
    """
    if not is_windows_path(name) or any(c in name for c in "\x00\r\n"):
        raise ValueError("Invalid Windows document path.")
    filename=PureWindowsPath(name).name
    suffix=PureWindowsPath(filename).suffix.lower()
    if suffix not in SUFFIXES or not filename or any(c in filename for c in "\x00\r\n/\\"):
        raise ValueError("Choose a supported document file.")
    try:
        mapped=windows_to_wsl(name)
    except ValueError:
        mapped=None
    # A mapped Windows file can resolve to a virtual/cache filename with a
    # different extension. In that case preserve the selected name through
    # the byte bridge instead of handing an unsupported path to the importer.
    try:
        usable=(mapped is not None and mapped.is_file() and
                mapped.resolve().suffix.lower()==suffix)
    except (OSError,RuntimeError):
        usable=False
    if usable:
        yield mapped
        return
    limit=document_limit(suffix)
    encoded_path=base64.b64encode(name.encode("utf-8")).decode("ascii")
    script=READ_SCRIPT.replace("__PATH_DATA__",encoded_path).replace("__BYTE_LIMIT__",str(limit))
    try:
        response=subprocess.run(powershell_command(powershell_executable(wsl=True),script),
                                capture_output=True,timeout=120,check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Windows could not read the selected file in time. Make it available offline in Google Drive and retry.") from exc
    except OSError as exc:
        raise ValueError("Windows file transfer could not start. Check WSL interoperability.") from exc
    if response.returncode:
        diagnostic=response.stderr.decode("utf-8",errors="replace").strip()[-500:]
        raise ValueError("Windows could not read the selected document. Make sure the file is available in Windows and within the import size limit. "+diagnostic)
    if not response.stdout or len(response.stdout)>limit:
        raise ValueError("Selected document is empty or exceeds its import size limit.")
    with tempfile.TemporaryDirectory(prefix="texmatica-windows-import-") as directory:
        local=Path(directory)/filename
        local.write_bytes(response.stdout)
        yield local

def windows_to_wsl(name):
    """Map a user-selected Windows path without executing it.

    WSL's wslpath does not reliably handle every UNC spelling. Handle the
    current distribution's UNC namespace directly; never map another distro
    onto the current Linux root. Try both drive-path spellings and check
    ordinary mounted-drive candidates before reporting an error.
    """
    if not isinstance(name,str) or not name or any(c in name for c in "\x00\r\n"):
        raise ValueError("Invalid Windows path.")
    original=name
    # Normalize extended-length Windows paths, not ordinary UNC paths.
    if name.lower().startswith("\\\\?\\unc\\"):
        name="\\\\"+name[8:]
    elif name.startswith("\\\\?\\"):
        name=name[4:]
    normalized=name.replace("\\","/")
    unc=re.fullmatch(r"//(?:wsl\$|wsl\.localhost)/([^/]+)(/.*)?",normalized,re.I)
    if unc:
        distro=os.environ.get("WSL_DISTRO_NAME","")
        if distro and unc.group(1).casefold()==distro.casefold():
            return Path(unc.group(2) or "/")
    converter=shutil.which("wslpath")
    diagnostics=[]
    if converter:
        for candidate in dict.fromkeys((name,normalized)):
            try:
                result=subprocess.run([converter,"-u",candidate],capture_output=True,
                                      timeout=5,check=False)
                if result.returncode:
                    error=result.stderr.decode("utf-8",errors="replace").strip()
                    if error:
                        diagnostics.append(error[:200])
                    continue
                converted=result.stdout.decode("utf-8").rstrip("\r\n")
                if converted.startswith("/") and not any(c in converted for c in "\x00\r\n"):
                    return Path(converted)
                diagnostics.append("wslpath did not return an absolute Linux path")
            except (OSError,subprocess.SubprocessError,UnicodeError) as exc:
                diagnostics.append(str(exc)[:200])
    else:
        diagnostics.append("wslpath not found")
    drive=re.fullmatch(r"([a-zA-Z]):(/.*)",normalized)
    if drive:
        letter,tail=drive.groups()
        candidates=[]
        # Honor nondefault WSL automount locations when reported by the kernel.
        try:
            with open("/proc/self/mountinfo",encoding="utf-8",errors="replace") as mounts:
                for line in mounts:
                    left,sep,right=line.partition(" - ")
                    fields=left.split()
                    fs=right.split()
                    if not sep or len(fields)<5 or len(fs)<2:
                        continue
                    mount=re.sub(r"\\([0-7]{3})",lambda m:chr(int(m.group(1),8)),fields[4])
                    source=re.sub(r"\\([0-7]{3})",lambda m:chr(int(m.group(1),8)),fs[1])
                    if re.match(re.escape(letter)+r":(?:[\\/]|$)",source,re.I):
                        candidates.append(Path(mount)/tail.lstrip("/"))
        except OSError:
            pass
        candidates.append(Path("/mnt")/letter.lower()/tail.lstrip("/"))
        for candidate in dict.fromkeys(candidates):
            if candidate.is_file():
                return candidate
    if unc and os.environ.get("WSL_DISTRO_NAME") and unc.group(1).casefold()!=os.environ["WSL_DISTRO_NAME"].casefold():
        diagnostics.append("selected file is in another WSL distribution")
    detail="; ".join(dict.fromkeys(diagnostics)) or "no mounted path found"
    # repr protects the diagnostic from terminal control characters.
    raise ValueError(f"Could not map Windows path {original!r} into WSL ({detail!r}). "
                     "Select a file in this WSL distribution or an accessible Windows drive, "
                     "or use /import PATH.")

def choose_document(*,wsl=False,raw_windows=False):
    """Return a selected local Path, or None if the user cancels."""
    if not wsl and sys.platform!="win32":
        raise ValueError("Native Windows file selection is unavailable. Use /import PATH (Tab completes paths).")
    powershell=powershell_executable(wsl)
    try:
        result=subprocess.run(powershell_command(powershell,PICKER_SCRIPT),
                              capture_output=True,timeout=600,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("Windows file picker could not finish. Use /import PATH instead.") from exc
    if result.returncode:
        raise ValueError("Windows file picker failed. Check WSL interoperability or use /import PATH.")
    output=result.stdout.strip()
    if not output:
        return None
    try:
        name=base64.b64decode(output,validate=True).decode("utf-8")
    except (ValueError,UnicodeError,binascii.Error) as exc:
        raise ValueError("Windows file picker returned an unreadable path. Use /import PATH.") from exc
    if not name or any(c in name for c in "\x00\r\n"):
        raise ValueError("Windows file picker returned an invalid path.")
    if wsl and raw_windows:
        return name
    return windows_to_wsl(name) if wsl else Path(name)
