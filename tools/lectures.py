"""课堂实录：回放列表、老师讲课的语音转写、幻灯片文字。目前只支持上海交大（v.sjtu.edu.cn）。

做法：用 Canvas token 换一个一次性的登录地址，在后台开一个临时的无痕 Chrome 打开它，
再在那个页面里读字幕。登录状态只在这个 Chrome 的内存里，关掉就没了。
agent 只拿得到文字，碰不到这个浏览器。只用 Python 标准库，另外要装 Chrome。
"""
from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

HOST = "v.sjtu.edu.cn"
API = "/jy-application-resourcemanage/v1"
LABEL = re.compile(r"lecture video new|课堂视频.*新", re.I)
CHROMES = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
           *(os.path.join(os.environ.get(d, ""), p) for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")      # Windows 自带 Edge，同一个内核
             for d in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"))]


class LectureError(Exception):
    """给使用者看的一句话。"""


def find_chrome() -> str:
    for c in [os.environ.get("CREW_CHROME", ""), *CHROMES]:
        path = c if c and Path(c).is_file() else shutil.which(c) if c else None
        if path:
            return path
    raise LectureError("取课堂内容要用 Chrome，这台电脑上没找到。装好后再试，或者用环境变量 CREW_CHROME 指明位置")


class Chrome:
    """通过管道控制的后台 Chrome。不开调试端口，别的程序连不上它。"""

    def __init__(self):
        exe = find_chrome()
        self.dir = tempfile.mkdtemp(prefix="crew-")
        child_in, self.w = os.pipe()
        self.r, child_out = os.pipe()
        if os.name == "nt":
            import msvcrt
            for fd in (child_in, child_out, self.r, self.w):
                msvcrt.setmode(fd, os.O_BINARY)
            pipes = [msvcrt.get_osfhandle(fd) for fd in (child_in, child_out)]
            for h in pipes:
                os.set_handle_inheritable(h, True)
            a, b, extra = child_in, child_out, [f"--remote-debugging-io-pipes={pipes[0]},{pipes[1]}"]
            wiring = {"startupinfo": subprocess.STARTUPINFO(lpAttributeList={"handle_list": pipes})}      # 只把这两根管道交给它
        else:
            import fcntl
            a, b = (fcntl.fcntl(fd, fcntl.F_DUPFD, 20) for fd in (child_in, child_out))      # 先挪到高位，免得互相覆盖
            os.close(child_in)
            os.close(child_out)

            def wire():
                os.dup2(a, 3)
                os.dup2(b, 4)

            extra, wiring = [], {"preexec_fn": wire, "pass_fds": (3, 4, a, b)}

        self.proc = subprocess.Popen(
            [exe, *extra, "--headless=new", "--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check", "--mute-audio",
             "--use-mock-keychain", "--password-store=basic", f"--user-data-dir={self.dir}", "about:blank"],
            **wiring, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(a)
        os.close(b)
        self.n, self.buf = 0, b""
        ctx = self.call("Target.createBrowserContext")["browserContextId"]                # 无痕，cookie 不写进硬盘
        target = self.call("Target.createTarget", url="about:blank", browserContextId=ctx)["targetId"]
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]

    def call(self, method: str, session: str | None = None, **params) -> dict:
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params, **({"sessionId": session} if session else {})}
        os.write(self.w, json.dumps(msg).encode() + b"\0")
        while True:
            while b"\0" not in self.buf:
                chunk = os.read(self.r, 1 << 20)
                if not chunk:
                    raise LectureError("后台浏览器意外退出了，再试一次")
                self.buf += chunk
            line, self.buf = self.buf.split(b"\0", 1)
            got = json.loads(line)
            if got.get("id") == self.n:
                if "error" in got:
                    raise LectureError("后台浏览器没有响应，再试一次")
                return got["result"]

    def goto(self, url: str) -> None:
        self.call("Page.navigate", self.session, url=url)

    def js(self, code: str):
        return self.call("Runtime.evaluate", self.session, expression=code, awaitPromise=True, returnByValue=True)["result"].get("value")

    def close(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(5)
        for fd in (self.r, self.w):
            os.close(fd)
        shutil.rmtree(self.dir, ignore_errors=True)


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def records(data) -> list[dict]:
    """在返回里找到第一个"由字典组成的列表"。"""
    if isinstance(data, list):
        return data if data and isinstance(data[0], dict) else []
    if isinstance(data, dict):
        for v in data.values():
            found = records(v)
            if found:
                return found
    return []


def new_slides(slides: list[dict]) -> list[tuple[float, str]]:
    """画面每动一下就会截一张，大多重复。只留和最近几张明显不同的，每张最多 600 字。"""
    kept: list[tuple[float, str]] = []
    for p in sorted(slides, key=lambda p: float(p.get("imageSeekTime") or 0)):
        text = " ".join((p.get("ocrText") or "").split())[:600]
        words = set(re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]", text))
        if len(words) < 6:                       # 只有时钟、信号提示之类
            continue
        recent = [set(re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]", t)) for _, t in kept[-4:]]
        if all(len(words & r) < 0.7 * len(words) for r in recent):
            kept.append((float(p.get("imageSeekTime") or 0), text))
    return kept


def to_text(title: str, speech: list[dict], slides: list[dict]) -> str:
    """把讲课的话和幻灯片文字按时间排在一起。"""
    rows = [(int(s.get("bg") or 0) / 1000, 1, (s.get("res") or "").strip()) for s in speech]
    if not any(r[2] for r in rows):
        raise LectureError("这节课还没有字幕")
    rows += [(at, 0, text) for at, text in new_slides(slides)]
    lines = [f"[{clock(t)}] {'幻灯片：' if kind == 0 else ''}{text}" for t, kind, text in sorted(rows) if text]
    return (f"# {title}\n\n语音转写，错字多，英文术语尤其不准，拿幻灯片文字对照着读。开头几分钟常是课前杂音。\n\n" + "\n".join(lines) + "\n")


class SjtuLectures:
    """api(path) 是带 token 的 Canvas 只读请求，由通道传进来。"""

    def __init__(self, api):
        self.api, self.lock = api, threading.Lock()
        self.chrome: Chrome | None = None
        self.course: int | None = None
        self.items: list[dict] = []
        atexit.register(self.close)

    def close(self) -> None:
        if self.chrome:
            self.chrome.close()
        self.chrome, self.course, self.items = None, None, []

    def _fetch(self, path: str):
        got = json.loads(self.chrome.js(f"fetch({json.dumps(API + path)}).then(async r => JSON.stringify([r.status, await r.text()]))") or "[0, null]")
        if got[0] != 200:
            raise LectureError(f"课堂实录返回 {got[0]}，没取到")
        return json.loads(got[1]).get("data")

    def _open(self, cid: int) -> None:
        if self.course == cid and self.chrome and self.chrome.proc.poll() is None:
            return
        self.close()
        tab = next((t for t in self.api(f"/api/v1/courses/{cid}/tabs?per_page=100")
                    if str(t.get("id", "")).startswith("context_external_tool_") and LABEL.search(t.get("label") or "")), None)
        if not tab:
            raise LectureError("这门课在 Canvas 上没有课堂视频")
        tool = tab["id"].rsplit("_", 1)[1]
        launch = self.api(f"/api/v1/courses/{cid}/external_tools/sessionless_launch?id={tool}&launch_type=course_navigation")
        self.chrome = Chrome()
        self.chrome.goto(launch["url"])
        find = ("location.host !== %s ? '' : (performance.getEntriesByType('resource').map(e => decodeURIComponent(e.name)"
                ".match(/teclIds?(?:\\[\\])?=(\\d+)/)).filter(Boolean)[0] || [])[1] || ''") % json.dumps(HOST)
        for _ in range(100):
            time.sleep(0.4)
            tecl = self.chrome.js(find)
            if tecl:
                break
        else:
            self.close()
            raise LectureError("课堂实录 40 秒没打开，可能是学校网络慢，过会儿再试")
        self.items = records(self._fetch(f"/subject_vod_list_new?page.pageIndex=1&page.pageSize=1000&teclIds={tecl}"))
        self.course = cid

    def listing(self, cid: int) -> list[dict]:
        with self.lock:
            self._open(cid)
            rows = [{"id": int(v["id"]), "begin": v.get("courBeginTime"), "end": v.get("courEndTime")} for v in self.items if v.get("id")]
        return sorted(rows, key=lambda r: r["begin"] or "", reverse=True)

    def text(self, cid: int, lid: int) -> str:
        with self.lock:
            self._open(cid)
            item = next((v for v in self.items if str(v.get("id")) == str(lid)), None)
            if not item:
                raise LectureError("这门课没有这一节，先看列表")
            speech = self._fetch(f"/course/ai/translate/{int(lid)}?useOriginal=true") or {}
            slides = records(self._fetch(f"/course/ai/ppt?courseId={int(lid)}"))
        said = speech.get("afterAssemblyList") or speech.get("beforeAssemblyList") or [] if isinstance(speech, dict) else []
        return to_text(f"{item.get('courBeginTime')} 的课", said, slides)
