"""把 Canvas 密钥存进系统钥匙串：macOS 用"钥匙串"，Linux 用 secret-tool。别的系统暂时不存，每次重开要再贴一次。

密钥只从标准输入递给系统工具，不出现在命令行参数里，也不写文件。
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


def kind() -> str:
    if sys.platform == "darwin" and shutil.which("security"):
        return "mac"
    return "linux" if sys.platform.startswith("linux") and shutil.which("secret-tool") else ""


def save(host: str, key: str) -> bool:
    if not re.fullmatch(r"[\w~.\-]+", key) or not re.fullmatch(r"[\w.:\-]+", host):      # 只收正常字符，免得拼进命令出错
        return False
    if kind() == "mac":
        _run(["security", "-i"], f'add-generic-password -U -a "{host}" -s "{NAME}" -w "{key}"\n')
    elif kind() == "linux":
        _run(["secret-tool", "store", "--label=Global Context", "service", NAME, "host", host], key)
    return load(host) == key


def load(host: str) -> str:
    if kind() == "mac":
        code, out = _run(["security", "find-generic-password", "-a", host, "-s", NAME, "-w"])
    elif kind() == "linux":
        code, out = _run(["secret-tool", "lookup", "service", NAME, "host", host])
    else:
        return ""
    return out.strip() if code == 0 else ""


def forget(host: str) -> bool:
    if kind() == "mac":
        return _run(["security", "delete-generic-password", "-a", host, "-s", NAME])[0] == 0
    if kind() == "linux":
        return _run(["secret-tool", "clear", "service", NAME, "host", host])[0] == 0
    return False
