"""Native Windows document picker, including Windows interop from WSL.

The PowerShell program is constant: selected file names are returned as data,
never interpolated into code or passed through a shell.
"""
import base64
import binascii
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
    if wsl:
        converter=shutil.which("wslpath")
        if not converter:
            raise ValueError("wslpath is unavailable; use /import with a Linux file path.")
        try:
            converted=subprocess.run([converter,"-u",name],capture_output=True,
                                     timeout=5,check=True)
            name=converted.stdout.decode("utf-8").rstrip("\r\n")
        except (OSError,subprocess.SubprocessError,UnicodeError) as exc:
            raise ValueError("Could not convert the selected Windows path. Use /import PATH.") from exc
        if not name.startswith("/") or any(c in name for c in "\x00\r\n"):
            raise ValueError("Windows path could not be mapped into WSL.")
    return Path(name)
