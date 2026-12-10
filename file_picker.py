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
from pathlib import Path

PICKER_SCRIPT=r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.OpenFileDialog
$owner = New-Object System.Windows.Forms.Form
try {
    $dialog.Title = 'Import document into TeXMatica'
    $dialog.Filter = 'Supported documents (*.pdf;*.tex;*.txt;*.md;*.csv;*.docx)|*.pdf;*.tex;*.txt;*.md;*.csv;*.docx|PDF (*.pdf)|*.pdf|LaTeX (*.tex)|*.tex|Text (*.txt;*.md;*.csv)|*.txt;*.md;*.csv|Word (*.docx)|*.docx'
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

def choose_document(*,wsl=False):
    """Return a selected local Path, or None if the user cancels."""
    if not wsl and sys.platform!="win32":
        raise ValueError("Native Windows file selection is unavailable. Use /import PATH (Tab completes paths).")
    powershell=shutil.which("powershell.exe")
    if not powershell and wsl:
        default=Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
        if default.is_file():
            powershell=str(default)
    if not powershell:
        raise ValueError("Windows PowerShell is unavailable. Enable WSL interoperability or use /import PATH.")
    encoded=base64.b64encode(PICKER_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        result=subprocess.run([powershell,"-NoLogo","-NoProfile","-NonInteractive","-STA",
                               "-EncodedCommand",encoded],capture_output=True,timeout=600,check=False)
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
    return windows_to_wsl(name) if wsl else Path(name)
