"""Explicit user-requested system clipboard integration; no shell execution."""
import os
import platform
import shutil
import subprocess
import sys
from document_imports import MAX_IMAGE, MAX_IMAGE_PIXELS
from file_picker import powershell_command, powershell_executable

CLIPBOARD_IMAGE_SCRIPT=r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$image = [System.Windows.Forms.Clipboard]::GetImage()
if ($null -eq $image) { exit 0 }
$buffer = New-Object System.IO.MemoryStream
try {
    if (([long]$image.Width * $image.Height) -gt __PIXEL_LIMIT__) { throw 'Clipboard image is too large.' }
    $image.Save($buffer, [System.Drawing.Imaging.ImageFormat]::Png)
    if ($buffer.Length -gt __BYTE_LIMIT__) { throw 'Clipboard image exceeds the byte limit.' }
    $buffer.Position = 0
    $output = [Console]::OpenStandardOutput()
    $buffer.CopyTo($output)
    $output.Flush()
} finally {
    $buffer.Dispose()
    $image.Dispose()
}
"""

def read_windows_image(*,wsl=False):
    if not wsl and sys.platform!="win32":
        raise ValueError("Clipboard image import is available on Windows and WSL. Save the image and use /import PATH.")
    script=(CLIPBOARD_IMAGE_SCRIPT.replace("__BYTE_LIMIT__",str(MAX_IMAGE))
            .replace("__PIXEL_LIMIT__",str(MAX_IMAGE_PIXELS)))
    try:
        result=subprocess.run(powershell_command(powershell_executable(wsl),script),
                              capture_output=True,timeout=12,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("Could not read the Windows clipboard. Save the image and use /import PATH.") from exc
    if result.returncode or len(result.stdout)>MAX_IMAGE:
        raise ValueError("Could not read a clipboard image within the limits. Save or crop it and use /import PATH.")
    if not result.stdout:
        raise ValueError("The Windows clipboard has no image. Copy an image or screenshot first.")
    return result.stdout

def copy_text(text):
    if not text:
        return False
    wsl=sys.platform.startswith("linux") and (
        os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP")
        or "microsoft" in platform.release().lower())
    candidates=[]
    if wsl or sys.platform=="win32":
        candidates.append((["clip.exe"],text.encode("utf-16")))
    if sys.platform=="darwin":
        candidates.append((["pbcopy"],text.encode("utf-8")))
    elif sys.platform.startswith("linux"):
        if os.environ.get("WAYLAND_DISPLAY"):
            candidates.append((["wl-copy"],text.encode("utf-8")))
        if os.environ.get("DISPLAY"):
            candidates.extend([(["xclip","-selection","clipboard"],text.encode("utf-8")),
                               (["xsel","--clipboard","--input"],text.encode("utf-8"))])
    for args,data in candidates:
        command=shutil.which(args[0])
        if not command:
            continue
        try:
            done=subprocess.run([command]+args[1:],input=data,stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,timeout=3,check=False)
            if done.returncode==0:
                return True
        except (OSError,subprocess.TimeoutExpired):
            continue
    return False
