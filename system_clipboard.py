"""Explicit user-requested system clipboard integration; no shell execution."""
import os
import platform
import shutil
import subprocess
import sys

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
