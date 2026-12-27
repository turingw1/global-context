"""把 Canvas 密钥存进系统：macOS 用"钥匙串"，Windows 用"凭据管理器"，Linux 用 secret-tool。别的系统不存，每次重开要再贴一次。

密钥只从标准输入或系统接口递过去，不出现在命令行参数里，也不写文件。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys

NAME = "global-context-canvas"


def _run(cmd: list, text: str = "") -> tuple:
    try:
        p = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def _vault(do: str, host: str, key: str = "") -> str | bool:
    """Windows 凭据管理器。do 是 write、read、delete。"""
    import ctypes
    from ctypes import wintypes as w

    class Credential(ctypes.Structure):
        _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR), ("LastWritten", w.FILETIME),
                    ("Size", w.DWORD), ("Blob", ctypes.c_void_p), ("Persist", w.DWORD), ("AttributeCount", w.DWORD),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]

    api, name, generic, this_pc = ctypes.WinDLL("advapi32", use_last_error=True), f"{NAME}:{host}", 1, 2
    if do == "write":
        raw = ctypes.create_string_buffer(key.encode())
        c = Credential(Type=generic, TargetName=name, Size=len(key.encode()), Blob=ctypes.cast(raw, ctypes.c_void_p), Persist=this_pc, UserName=host)
        return bool(api.CredWriteW(ctypes.byref(c), 0))
    if do == "delete":
        return bool(api.CredDeleteW(name, generic, 0))
    got = ctypes.POINTER(Credential)()
    if not api.CredReadW(name, generic, 0, ctypes.byref(got)):
        return ""
    try:
        return ctypes.string_at(got.contents.Blob, got.contents.Size).decode()
    finally:
        api.CredFree(got)


def kind() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin" and shutil.which("security"):
        return "mac"
    return "linux" if sys.platform.startswith("linux") and shutil.which("secret-tool") else ""


def save(host: str, key: str) -> bool:
    if not re.fullmatch(r"[\w~.\-]+", key) or not re.fullmatch(r"[\w.:\-]+", host):      # 只收正常字符，免得拼进命令出错
        return False
    if kind() == "mac":
        _run(["security", "-i"], f'add-generic-password -U -a "{host}" -s "{NAME}" -w "{key}"\n')
    elif kind() == "windows":
        _vault("write", host, key)
    elif kind() == "linux":
        _run(["secret-tool", "store", "--label=Global Context", "service", NAME, "host", host], key)
    return load(host) == key


def load(host: str) -> str:
    if kind() == "windows":
        return _vault("read", host)
    if kind() == "mac":
        code, out = _run(["security", "find-generic-password", "-a", host, "-s", NAME, "-w"])
    elif kind() == "linux":
        code, out = _run(["secret-tool", "lookup", "service", NAME, "host", host])
    else:
        return ""
    return out.strip() if code == 0 else ""


def forget(host: str) -> bool:
    if kind() == "windows":
        return _vault("delete", host)
    if kind() == "mac":
        return _run(["security", "delete-generic-password", "-a", host, "-s", NAME])[0] == 0
    if kind() == "linux":
        return _run(["secret-tool", "clear", "service", NAME, "host", host])[0] == 0
    return False
