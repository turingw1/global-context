#!/usr/bin/env python3
"""配置一次，以后一直能用。由 agent 运行，也可以自己运行；重复运行不会改动已有的文件。

  python3 tools/setup.py ~/GC          # 第一次：弹出网页请用户贴密钥，然后自检、建文件夹、打印报告
  python3 tools/setup.py               # 以后：通道没开就开起来，再自检一遍
  python3 tools/setup.py ~/gc-demo --demo      # 试用，用编出来的课程，不要密钥
  python3 tools/setup.py --stop        # 关掉后台通道
  python3 tools/setup.py --forget      # 关掉通道，并删掉存下的密钥

退出码：0 配好了；2 还在等用户贴密钥，贴完再运行一次同一条命令；1 出错。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import keystore
import new_workspace as nw
import sync
from gate import APP, PORT, check_url

TOOLS = Path(__file__).resolve().parent
HOME = Path(os.environ.get("GC_HOME") or Path.home() / ".global-context")      # 只放地址、文件夹位置和日志，没有密钥
SHANGHAI = dt.timezone(dt.timedelta(hours=8))
OFFICIAL = {      # 学院官网上公开的几页，自检时看看能不能打开。SOURCES.md 里写的是同样的地址
    "培养要求": "https://gc.sjtu.edu.cn/academics/undergraduate-program/academic-planning-rules/",
    "Honor Council": "https://gc.sjtu.edu.cn/academics/academic-integrity/honor-council/",
    "双学位": "https://gc.sjtu.edu.cn/ipo/en/program/page/1021",
    "交换": "https://gc.sjtu.edu.cn/ipo/en/program/page/1027",
    "校历": "https://gc.sjtu.edu.cn/academic-calendar/",
}
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(url: str, timeout: float = 30):
    with LOCAL.open(url, timeout=timeout) as r:
        return json.load(r)


# ---------- 通道 ----------

def status(gate: str, renew: bool = False):
    """通道的状态；没开返回 None；端口被别的程序占着就报错。"""
    try:
        s = get(gate + ("/status/renew" if renew else "/status"), 70)
    except (urllib.error.HTTPError, ValueError):
        s = {}
    except OSError:
        return None
    if s.get("app") != APP:
        sys.exit(f"{gate} 被别的程序占着。用 --port 换一个端口再试")
    return s


def start(gate: str, conf: dict, save: bool) -> dict:
    s = status(gate)
    if s and (s["demo"] != conf["demo"] or (not s["demo"] and s["canvas"] != conf["canvas"])):
        stop(s)                                     # 开着的是试用版或者别的学校，换成要的这个
        s = None
    if not s:
        cmd = [sys.executable, str(TOOLS / "gate.py"), "--serve", "--port", str(conf["port"]),
               *(["--demo"] if conf["demo"] else ["--canvas", conf["canvas"]]), *([] if save else ["--no-save"])]
        apart = {"creationflags": 0x00000208} if os.name == "nt" else {"start_new_session": True}      # agent 关了它也继续开着
        with open(HOME / "gate.log", "a", encoding="utf-8") as log:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **apart)
        for _ in range(50):
            time.sleep(0.2)
            s = status(gate)
            if s:
                return s
        sys.exit(f"通道没开起来，原因看 {HOME / 'gate.log'}")
    return s


def stop(s: dict) -> None:
    os.kill(int(s["pid"]), signal.SIGTERM)
    time.sleep(0.5)


# ---------- 自检 ----------

def term_of(c: dict):
    """(学年开头, 学期名)。读不出来就是 None。"""
    m = re.search(r"(20\d\d)-20\d\d\s+(Fall|Spring|Summer)", (c.get("term") or {}).get("name") or "")
    return (int(m.group(1)), m.group(2)) if m else None


def is_now(c: dict, now: dt.datetime) -> bool:
    t = c.get("term") or {}

    def at(k):
        return dt.datetime.fromisoformat(t[k].replace("Z", "+00:00")) if t.get(k) else None
    return bool(at("start_at") and at("end_at") and at("start_at") <= now <= at("end_at"))


def identity(current: list, every: list, now: dt.datetime) -> dict:
    """只从课程记录里推测，要让用户确认。"""
    mine = [c for c in every if not c.get("enrollments") or any(e.get("type") == "student" for e in c["enrollments"])]
    years = [term_of(c)[0] for c in mine if term_of(c)]
    out: dict = {}
    if years:
        first, today = min(years), now.year if now.month >= 8 else now.year - 1
        n = today - first + 1
        out["入学"], out["年级"] = f"{first} 级", {1: "大一", 2: "大二", 3: "大三", 4: "大四"}.get(n, f"第 {n} 学年")
    heads: dict = {}
    for c in mine:
        m = re.match(r"([A-Z]{2,5})\d", nw.code_of(c))
        if m:
            heads[m.group(1)] = heads.get(m.group(1), 0) + 1
    if heads:
        top = max(heads, key=lambda k: heads[k])
        if heads[top] >= 3:                        # 太少看不出方向
            out["上得最多的课"] = f"{top} 开头的，{heads[top]} 门"
    return out


def check_lectures(gate: str, current: list) -> tuple:
    why = "本学期还没有课"
    for c in current[:2]:                          # 试两门就够，不用每门都开一遍
        try:
            n = len(get(f"{gate}/lectures/{c['id']}", 55))
            return True, f"能取，试了{c['name']}，有 {n} 节"
        except urllib.error.HTTPError as e:
            try:
                why = json.load(e)["errors"][0]["message"]
            except (ValueError, KeyError, IndexError):
                why = f"返回 {e.code}"
        except OSError:
            why = "等太久了，过会儿再试"
    return False, why


def check_notices(gate: str, site) -> tuple:
    if not site:
        return False, "没找到 Undergraduate Students 站点，可能你不在里面"
    today = dt.datetime.now(SHANGHAI).date()
    rows = get(f"{gate}/api/v1/announcements?context_codes[]=course_{site['id']}&start_date={today - dt.timedelta(days=30)}"
               f"&end_date={today + dt.timedelta(days=1)}&per_page=100")
    newest = max(rows, key=lambda r: r["posted_at"])["title"] if rows else ""
    return True, f"近 30 天 {len(rows)} 条" + (f"，最新的是「{newest}」" if newest else "")


def check_site() -> tuple:
    def ok(url):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status == 200
        except OSError:
            return False
    with ThreadPoolExecutor(5) as ex:
        good = dict(zip(OFFICIAL, ex.map(ok, OFFICIAL.values())))
    bad = [k for k, v in good.items() if not v]
    return not bad, ("、".join(good) + "都能打开") if not bad else "打不开：" + "、".join(bad)


def inspect(gate: str, s: dict, folder: Path) -> tuple:
    """返回 (报告里的每一行, 推测的身份, 在上的课, 教务站点)。"""
    now = dt.datetime.now(dt.timezone.utc)
    active = nw.courses(gate)
    site = next((c for c in active if nw.is_notices(c)), None)
    active = [c for c in active if not nw.is_notices(c)]
    current = [c for c in active if is_now(c, now)] or active
    with ThreadPoolExecutor(4) as ex:
        past = ex.submit(nw.courses, gate, "completed")
        lectures, notices = ex.submit(check_lectures, gate, current), ex.submit(check_notices, gate, site)
        web = None if s["demo"] else ex.submit(check_site)
        every = active + [c for c in past.result() if not nw.is_notices(c)]
    who = identity(current, every, now)
    t = next((term_of(c) for c in current if term_of(c)), None)
    season = {"Fall": "秋季", "Spring": "春季", "Summer": "夏季"}
    lines = [(True, "Canvas", "试用的假 Canvas，课程都是编的" if s["demo"] else f"{urlsplit(s['canvas']).netloc} 通了"),
             (True, "密钥", "试用不需要" if s["demo"] else "存进系统钥匙串了，以后不用再贴" if s["saved"] else "只留在内存里，电脑重启后要再贴一次"),
             (bool(t), "学期", f"{t[0]}-{t[0] + 1} 学年{season[t[1]]}学期" if t else "没认出来"),
             (bool(current), "课程", f"{len(current)} 门：" + "、".join(c["name"] for c in current) if current else "没有在上的课"),
             (*notices.result()[:1], "教务通知", notices.result()[1]), (*lectures.result()[:1], "课堂回放", lectures.result()[1])]
    if web:
        lines.append((web.result()[0], "学院官网", web.result()[1]))
    here = dt.datetime.now().astimezone().utcoffset()
    if here != dt.timedelta(hours=8):
        lines.append((True, "时区", f"这台电脑不在上海时间（UTC{here.total_seconds() / 3600:+g}），截止时间会两个都写"))
    lines.append((None, "邮件和群消息", "还没接，需要时再说"))
    return lines, who, active, site


def report(lines: list, who: dict, folder: Path, fresh: bool, demo: bool) -> str:
    mark = {True: "通", False: "没通", None: "未接"}
    out = [f"[{mark[ok]}] {name}：{text}" for ok, name, text in lines] + ["", f"文件夹：{folder}"]
    if who and fresh:
        out.append(f"推测的身份：{'；'.join(f'{k}：{v}' for k, v in who.items())}。这是从课程记录推的，请用户确认。")
    return "\n".join(out)


def readable() -> None:
    """输出给 agent 看时用 UTF-8。Windows 默认用 GBK，中文会乱码，遇到生僻字还会出错。"""
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(errors="replace", **({} if s.isatty() else {"encoding": "utf-8"}))


def main() -> int:
    readable()
    ap = argparse.ArgumentParser(description="配置一次，以后一直能用")
    ap.add_argument("folder", nargs="?", help="工作文件夹，第一次默认 ~/GC")
    ap.add_argument("--canvas", metavar="地址", help="默认 https://oc.sjtu.edu.cn")
    ap.add_argument("--port", type=int)
    ap.add_argument("--demo", action="store_true", help="试用，不需要密钥")
    ap.add_argument("--no-save", action="store_true", help="密钥不存进系统钥匙串，电脑重启后要再贴")
    ap.add_argument("--wait", type=int, default=90, help="最多等用户多少秒")
    ap.add_argument("--stop", action="store_true", help="关掉后台通道")
    ap.add_argument("--forget", action="store_true", help="关掉通道并删掉存下的密钥")
    a = ap.parse_args()

    memo = HOME / ("demo.json" if a.demo else "config.json")
    old = json.loads(memo.read_text(encoding="utf-8")) if memo.exists() else {}
    conf = {"canvas": check_url(a.canvas or old.get("canvas") or "https://oc.sjtu.edu.cn"), "port": a.port or old.get("port") or PORT,
            "folder": str(Path(a.folder or old.get("folder") or ("~/gc-demo" if a.demo else "~/GC")).expanduser().resolve()), "demo": a.demo}
    gate, folder = f"http://127.0.0.1:{conf['port']}", Path(conf["folder"])
    if a.stop or a.forget:
        s = status(gate)
        if s:
            stop(s)
        gone = keystore.forget(urlsplit(conf["canvas"]).netloc) if a.forget else False
        print("通道关了。" + ("存下的密钥也删了。要彻底作废，再去 Canvas 设置页删掉那个许可证。" if gone else "没有找到存下的密钥。" if a.forget else ""))
        return 0
    if TOOLS.parent in (folder, *folder.parents):
        sys.exit("不要建在这个项目里面，免得以后把自己的资料一起公开。换个文件夹")

    HOME.mkdir(parents=True, exist_ok=True)
    memo.write_text(json.dumps(conf, ensure_ascii=False, indent=1), encoding="utf-8")      # 先记下，等用户贴密钥时再运行一次才接得上
    s = start(gate, conf, not a.no_save)
    deadline, told = time.time() + a.wait, False
    while True:
        s = status(gate, renew=not told) or sys.exit("通道意外关了，再运行一次")
        if s["state"] == "ready":
            break
        if s["state"] == "offline":
            sys.exit("连不上 Canvas。检查网络后再运行一次，不用重新贴密钥")
        if not told:
            told = True
            print("打开了一个网页，请用户照着做，把密钥贴进网页里（不要发到聊天里）。", flush=True)
        if time.time() > deadline:
            print("还在等用户贴密钥。用户说贴好了，就再运行一次同一条命令。")
            return 2
        time.sleep(1.5)

    lines, who, active, site = inspect(gate, s, folder)
    fresh = not (folder / "PROFILE.md").exists()
    nw.build(folder, active, gate, site=site, who=who, demo=a.demo)
    print("开始同步，第一次大约一分钟。", flush=True)
    done = sync.Sync(folder, gate).run({"courses", "notices", "policies", "programs", "wiki"}, a.demo)
    if a.demo and fresh:
        nw.seed_demo(folder)                        # 放在同步后面，不然删掉的那门课会被当成新课加回来
    text = report(lines, who, folder, fresh, a.demo) + "\n\n" + done
    (folder / "SETUP.md").write_text(f"# 上次自检：{dt.datetime.now(SHANGHAI):%Y-%m-%d %H:%M}（上海时间）\n\n{text}\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
