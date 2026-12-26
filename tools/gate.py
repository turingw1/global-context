#!/usr/bin/env python3
"""只读通道：agent 只连这里，拿不到 Canvas token，也交不了作业。

平时不用直接运行它，setup.py 会在后台把它开起来。想自己开：

  试用：  python3 tools/gate.py --demo
  正式：  python3 tools/gate.py --canvas https://canvas.example.edu

自己开的时候，密钥（Canvas access token）由你本人在终端输入，只留在这个进程的内存里。
setup.py 开的时候，密钥由你贴进本机网页，直接交给这个进程，再存进系统钥匙串，见 keystore.py。
通道只放行名单里的读取请求。其余一律拒绝，并在这个窗口里显示出来。
只用 Python 标准库，3.9 以上。
"""
from __future__ import annotations

import argparse
import getpass
import html
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import keystore
from lectures import LectureError, SjtuLectures

PORT = 8787
APP = "global-context"
LOOPBACK = {"127.0.0.1", "localhost"}
REFUSED = "只读通道：不能提交、修改或打开这个地址。交作业请本人在 Canvas 网页上操作。"

# 名单之外的读取也拒绝。比如 external_tools/sessionless_launch 虽然是读取，
# 但会返回一个免登录链接，拿着它能在第三方作业平台上以你的身份操作。
ALLOW = [re.compile(p) for p in (
    r"/api/v1/courses(/\d+)?",
    r"/api/v1/courses/\d+/(assignments|assignment_groups|discussion_topics|files|folders|modules|pages|quizzes|tabs)(/[\w.%-]+)?",
    r"/api/v1/courses/\d+/modules/\d+/items",
    r"/api/v1/courses/\d+/assignments/\d+/submissions/self",      # 自己交了什么、老师的批语；只能读
    r"/api/v1/announcements",
    r"/api/v1/folders/\d+/(files|folders)",
    r"/api/v1/files/\d+",
    r"(/courses/\d+)?/files/\d+/download",
    r"/api/v1/users/self(/(todo|upcoming_events|missing_submissions))?",
    r"/api/v1/(planner/items|calendar_events)",
)]


LECTURES = re.compile(r"/lectures/(\d+)(?:/(\d+))?")      # 课堂内容，由通道自己去取，见 lectures.py


def allowed(method: str, path: str) -> bool:
    if method not in ("GET", "HEAD") or ".." in path or re.search(r"%(2e|2f|5c)", path, re.I):
        return False
    return any(p.fullmatch(path) for p in ALLOW)


def origin(url: str) -> tuple:
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port


def check_url(url: str) -> str:
    p = urlsplit(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        sys.exit(f"Canvas 地址不对：{url!r}。要写完整，例如 https://canvas.example.edu")
    if p.scheme == "http" and p.hostname not in LOOPBACK:
        sys.exit("Canvas 地址必须用 https，否则 token 会明文传输")
    return f"{p.scheme}://{p.netloc}"


class Upstream:
    """真正带着 token 去请求 Canvas 的地方。"""

    def __init__(self, base: str, token: str):
        self.base, self._token = base, token
        outer = self

        class Redirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                new = super().redirect_request(req, fp, code, msg, headers, newurl)
                if new and origin(newurl) == origin(outer.base):      # 跳到别的站点时不带 token
                    new.add_unredirected_header("Authorization", f"Bearer {outer._token}")
                return new

        handlers: list = [Redirect()]
        if urlsplit(base).hostname in LOOPBACK:
            handlers.append(urllib.request.ProxyHandler({}))
        self._open = urllib.request.build_opener(*handlers).open

    def send(self, method: str, target: str):
        req = urllib.request.Request(self.base + target, method=method)
        req.add_unredirected_header("Authorization", f"Bearer {self._token}")
        try:
            return self._open(req, timeout=60)
        except urllib.error.HTTPError as e:       # 4xx、5xx 原样交给 agent，让它知道没查到
            return e


    def json(self, target: str):
        """通道自己用的，不经过名单。只有 lectures.py 会调。"""
        with self.send("GET", target) as r:
            if r.status != 200:
                raise LectureError(f"Canvas 返回 {r.status}，课堂内容没取到")
            return json.loads(r.read())


def localize(obj, base: str, here: str):
    """文件下载地址改成走通道；html_url 不动，那是给你本人点开的。"""
    if isinstance(obj, list):
        return [localize(x, base, here) for x in obj]
    if isinstance(obj, dict):
        return {k: here + v[len(base):] if k == "url" and isinstance(v, str) and v.startswith(base + "/")
                else localize(v, base, here) for k, v in obj.items()}
    return obj


BAD = "Canvas 不认这个密钥，可能少复制了一段。再贴一次。"
NET = "连不上 Canvas。检查一下网络，再点一次。"


def sjtu_lectures(up: Upstream):
    return SjtuLectures(up.json) if (urlsplit(up.base).hostname or "").endswith(".sjtu.edu.cn") else None


class Desk:
    """管密钥：手上有没有、还能不能用、没有就请用户贴。"""

    def __init__(self, base: str, up: Upstream | None = None, lectures=None, save: bool = True, make_lectures=sjtu_lectures, demo: bool = False):
        self.base, self.up, self.lectures, self.save = base, up, lectures, save
        self.make_lectures, self.demo = make_lectures, demo
        self.host = urlsplit(base).netloc
        self.saved, self.blocked, self.opened = False, 0, 0.0
        self.path = f"/key/{secrets.token_urlsafe(24)}"         # 只有打开的那个网页知道
        self.lock = threading.Lock()

    def accept(self, key: str) -> str:
        """试一下这个密钥，能用就留下。返回空表示成功，否则是给用户看的一句话。"""
        if not re.fullmatch(r"[\w~.\-]{8,300}", key):
            return BAD
        up = Upstream(self.base, key)
        try:
            with up.send("GET", "/api/v1/users/self") as r:
                if r.status in (401, 403):
                    return BAD
                if r.status != 200:
                    return NET
        except OSError:
            return NET
        if self.lectures and hasattr(self.lectures, "chrome"):
            self.lectures.close()
        self.up, self.lectures = up, self.make_lectures(up)
        self.saved = self.save and keystore.save(self.host, key)
        return ""

    def renew(self, port: int, show=webbrowser.open) -> str:
        """确认密钥还能用。返回 ready、offline，或者 asked（已经打开网页，在等用户贴）。"""
        with self.lock:
            if self.up:
                try:
                    with self.up.send("GET", "/api/v1/users/self") as r:
                        if r.status == 200:
                            return "ready"
                        if r.status not in (401, 403):
                            return "offline"
                except OSError:
                    return "offline"
                self.up = None
            old = keystore.load(self.host) if self.save else ""
            if old:
                why = self.accept(old)
                if why != BAD:
                    return "offline" if why else "ready"
            if time.time() - self.opened > 60:                  # 短时间内不重复弹网页
                self.opened = time.time()
                show(f"http://127.0.0.1:{port}{self.path}")
            return "asked"

    def page(self, error: str = "", done: bool = False) -> bytes:
        e = html.escape
        if done:
            kept = "密钥存进了这台电脑的系统钥匙串，以后不用再来。" if self.saved else "密钥只留在内存里，电脑重启后要再贴一次。"
            body = f'<div class="ok">✓</div><h1>连上了</h1><p>{kept}</p><p>这个网页可以关掉了，回到你的 agent。</p>'
        else:
            body = (f'<h1>连接 Canvas</h1><p>只用做这一次，大约一分钟。</p>{f"<div class=bad>{e(error)}</div>" if error else ""}<ol>'
                    f'<li>打开 <a href="{e(self.base)}/profile/settings" target="_blank" rel="noopener noreferrer">Canvas 的设置页</a>，用你平时的账号登录。</li>'
                    '<li>往下找到<b>允许融入使用的外部软件</b>，点<b>创建新访问许可证</b>（英文界面是 New Access Token）。用途随便写，过期留空。</li>'
                    '<li>点<b>生成令牌</b>，把出现的那串字符<b>整段复制</b>下来。它只显示一次。</li><li>贴到这里：</li></ol>'
                    '<form method="post"><input name="key" type="password" autocomplete="off" autofocus placeholder="粘贴密钥"><button>连接</button></form>'
                    '<p class="note">密钥直接交给这台电脑上的只读通道，不经过 agent。通道只能读，不能交作业。不要把它发到聊天里。</p>')
        return Path(__file__).with_name("keypage.html").read_text(encoding="utf-8").replace("{{body}}", body).encode()


def make_server(up: Upstream | None, port: int, log=print, lectures=None, desk: Desk | None = None) -> ThreadingHTTPServer:
    desk = desk or Desk(up.base, up, lectures, save=False)

    class Gate(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def key_page(self, here: str):
            """用户贴密钥的网页。"""
            error, done = "", False
            if self.command == "POST":
                if self.headers.get("Origin") not in (None, here):
                    return self.error(403, "只接受本机网页")
                form = parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)).decode("utf-8", "replace"))
                error = desk.accept((form.get("key") or [""])[0].strip())
                done = not error
            self.reply(200, desk.page(error, done), "text/html; charset=utf-8")

        def reply(self, status, body: bytes, ctype="application/json; charset=utf-8", link=""):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if link:
                self.send_header("Link", link)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def error(self, status, text):
            self.reply(status, json.dumps({"errors": [{"message": text}]}, ensure_ascii=False).encode())

        def lecture(self, cid: int, lid: str | None):
            lectures = desk.lectures
            if not lectures:
                return self.error(404, "这个学校的课堂实录还没接上，取不到老师课上说的内容。这不代表没有内容")
            try:
                if lid:
                    return self.reply(200, lectures.text(cid, int(lid)).encode(), "text/plain; charset=utf-8")
                self.reply(200, json.dumps(lectures.listing(cid), ensure_ascii=False).encode())
            except LectureError as e:
                self.error(502, f"{e}。这不代表没有内容")
            except (OSError, ValueError, KeyError) as e:
                self.error(502, f"课堂内容没取到（{type(e).__name__}）。这不代表没有内容")

        def handle_any(self):
            here = f"http://127.0.0.1:{self.server.server_port}"
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOOPBACK:
                return self.error(403, "只接受本机访问")          # 防网页借域名解析绕进来
            path = urlsplit(self.path).path
            if path == desk.path and self.command in ("GET", "POST"):
                return self.key_page(here)
            if path in ("/status", "/status/renew") and self.command == "GET":
                state = desk.renew(self.server.server_port) if path.endswith("renew") else "ready" if desk.up else "no key"
                return self.reply(200, json.dumps({"app": APP, "state": state, "canvas": desk.base, "saved": desk.saved, "demo": desk.demo,
                                                   "blocked": desk.blocked, "pid": os.getpid()}).encode())
            up = desk.up
            m = LECTURES.fullmatch(path)
            if not up and (m or allowed(self.command, path)):
                return self.error(503, "通道开着，但还没有密钥。运行 setup.py，让用户把密钥贴进弹出的网页")
            if m and self.command == "GET":
                return self.lecture(int(m.group(1)), m.group(2))
            if not allowed(self.command, path):
                left = min(int(self.headers.get("Content-Length") or 0), 20_000_000)
                while left > 0:                                     # 读完再回，免得对方只看到连接断开
                    left -= len(self.rfile.read(min(left, 65536))) or left
                desk.blocked += 1
                log(f"[拦下] {self.command} {path}")
                return self.error(403, REFUSED)
            try:
                with up.send(self.command, self.path) as r:
                    ctype, link = r.headers.get("Content-Type", ""), r.headers.get("Link", "")
                    status, body = r.status, r.read()
            except OSError as e:
                return self.error(502, f"连不上 Canvas：{getattr(e, 'reason', e)}。这不代表没有内容")
            if path.startswith("/api/") and "json" in ctype and self.command == "GET":
                try:
                    body = json.dumps(localize(json.loads(body), up.base, here), ensure_ascii=False).encode()
                except ValueError:
                    pass
            self.reply(status, body, ctype or "application/octet-stream", link.replace(up.base, here))

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any

    try:
        return ThreadingHTTPServer(("127.0.0.1", port), Gate)
    except OSError as e:
        sys.exit(f"端口 {port} 用不了（{e.strerror}）。可能已经开了一个通道；也可以用 --port 换一个")


def main() -> None:
    ap = argparse.ArgumentParser(description="Canvas 只读通道")
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--demo", action="store_true", help="用假 Canvas 和编出来的课程，不需要账号")
    how.add_argument("--canvas", metavar="地址", help="你学校的 Canvas 地址")
    ap.add_argument("--serve", action="store_true", help="在后台运行，由 setup.py 使用")
    ap.add_argument("--no-save", action="store_true", help="密钥不存进系统钥匙串")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()

    fake = None
    if a.demo:
        from fake_canvas import FakeCanvas
        fake = FakeCanvas()
        base, token = fake.url, fake.token
    elif a.serve:
        base = check_url(a.canvas)
    else:
        if not sys.stdin.isatty():
            sys.exit("请在你自己的终端里运行，token 要由你本人输入")
        base, token = check_url(a.canvas), getpass.getpass("粘贴 Canvas access token（不显示）：").strip()
    if a.serve:
        desk = Desk(base, Upstream(base, token) if fake else None, fake, save=not (fake or a.no_save), demo=bool(fake))
        stamp = lambda s: print(time.strftime("%m-%d %H:%M"), s, flush=True)      # noqa: E731
        return make_server(None, a.port, log=stamp, desk=desk).serve_forever()
    up = Upstream(base, token)
    try:
        with up.send("GET", "/api/v1/users/self") as r:
            if r.status != 200:
                sys.exit(f"Canvas 返回 {r.status}，token 可能不对或已过期")
    except OSError as e:
        sys.exit(f"连不上 Canvas：{getattr(e, 'reason', e)}")

    server = make_server(up, a.port, log=lambda s: print(s, flush=True), lectures=fake or sjtu_lectures(up))
    print(f"只读通道开着：http://127.0.0.1:{a.port}\n这个窗口别关。被拦下的请求会显示在下面。Ctrl+C 结束。", flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        if fake and sys.stdin.isatty():
            input("想看老师临时改作业，就按一下回车。\n")
            fake.update()
            print("老师刚把 Lab 3 提前了一天，还发了公告。再问总管一次试试。", flush=True)
        threading.Event().wait()
    except (KeyboardInterrupt, EOFError):
        print("\n通道已关，agent 不能再查 Canvas。")


if __name__ == "__main__":
    main()
