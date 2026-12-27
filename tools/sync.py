#!/usr/bin/env python3
"""把 context 收到本地：课程、教务通知、学院规则、海外项目、同学经验。每个文件都写明出处和日期。

  python3 tools/sync.py            # 更新一遍，改了什么记进 CHANGES.md
  python3 tools/sync.py --only courses,notices
  python3 tools/sync.py --files on   # 把课件也下载到本地，以后每次同步自动补新的；off 是不下载

只读，不删你的东西。取不到的那一项保留旧文件，并写明没取到。setup.py 配置完会自动运行一次。
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import sys
import tarfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import new_workspace as nw

SHANGHAI = dt.timezone(dt.timedelta(hours=8))
WEEK = "一二三四五六日"
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
GC = "https://gc.sjtu.edu.cn"
UG = GC + "/academics/undergraduate-program/"
IPO = GC + "/ipo/en/program/page/"
# (文件夹, 文件名, 标题, 地址, 正文所在区块)
PAGES = [
    ("policies", "degree-requirements", "培养要求与学业规定", UG + "academic-planning-rules/", "entry-content"),
    ("policies", "majors", "专业", UG + "degrees-programs/", "entry-content"),
    ("policies", "major-ece", "ECE 专业", UG + "degrees-programs/electrical-and-computer-engineering/", "entry-content"),
    ("policies", "major-me", "ME 专业", UG + "degrees-programs/mechanical-engineering-program/", "entry-content"),
    ("policies", "major-cs", "计算机科学与技术专业", UG + "degrees-programs/computer-science-and-technology/", "entry-content"),
    ("policies", "major-ds", "数据科学与大数据技术专业", UG + "degrees-programs/data-science-and-big-data-technology/", "entry-content"),
    ("policies", "minors", "辅修", UG + "minors/", "entry-content"),
    ("policies", "courses", "课程目录（学分、先修要求和开课学期点进每门课的链接看）", GC + "/academics/courses/courses-by-number/", "entry-content"),
    ("policies", "honor-code", "Honor Code（诚信守则，常说的 HC）", GC + "/academics/academic-integrity/honor-code/", "entry-content"),
    ("policies", "honor-council", "Honor Council", GC + "/academics/academic-integrity/honor-council/", "entry-content"),
    ("policies", "calendar", "校历", GC + "/academic-calendar/", "entry-content"),
    ("programs", "dual-degree", "双学位", IPO + "1021", "ala-section program-container"),
    ("programs", "gdp-master", "GDP（海外硕士衔接）", IPO + "1022", "ala-section program-container"),
    ("programs", "gdp-phd", "GDP（海外博士衔接）", IPO + "1152", "ala-section program-container"),
    ("programs", "exchange", "交换", IPO + "1027", "ala-section program-container"),
    ("programs", "winter-domestic", "国内冬季项目", IPO + "1025", "ala-section program-container"),
    ("programs", "winter-global", "海外冬季项目", IPO + "1026", "ala-section program-container"),
    ("programs", "credit-transfer", "学分转换", IPO + "1018", "ala-section program-container"),
]
WIKI = {"dd-wiki": "GC-Advising-Center/DD-Wiki", "survive-umji": "SurviveUMJI/SurviveUMJIManual"}
# 按标题分类，从上往下第一个对上的算
KINDS = [("海外", r"\bGDP\b|dual.?degree|\bDD\b|exchange|IPO|abroad|overseas|海外|交换|双学位|winter program"),
         ("奖学金", r"scholarship|奖学金|助学"), ("考试", r"exam|考试|四、六级|四六级|CET"),
         ("科研", r"research|科研|\bPRP\b|\bIPP\b|创新|ENGR490"),
         ("毕业", r"(?<!under)graduation|graduates? in|prospective graduate|毕业|thesis|diploma|三方|就业"), ("选课", r"course (list|selection|registration|schedule)|registration guideline|timetable|选课|课表|academic calendar|校历"),
         ("助教", r"\bTA\b|助教")]


class Text(HTMLParser):
    """网页转成好读的文字：保留标题、列表、表格和链接。region 是正文区块的 class，可以写几个，空的就全要。"""
    ASIDE = {"menulist", "et_pb_column_1_4"}      # 学院网页左边那一栏菜单
    BLOCK = {"p", "div", "br", "tr", "table", "ul", "ol", "section", "h1", "h2", "h3", "h4", "h5", "h6", "li"}

    def __init__(self, base: str = "", region: str = ""):
        super().__init__(convert_charrefs=True)
        self.base, self.region, self.depth, self.skip, self.out, self.href = base, set(region.split()), 0 if region else 1, 0, [], []
        self.aside, self.inside, self.cell = "", 0, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        names = set((a.get("class") or "").split())
        if self.aside:
            self.inside += tag == self.aside
        elif names & self.ASIDE:
            self.aside, self.inside = tag, 1
            self.skip += 1
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if self.region and tag == "div":
            if self.depth:
                self.depth += 1
            elif self.region & names:
                self.depth = 1
        if not self.depth or self.skip:
            return
        if tag in ("td", "th"):
            self.cell += 1
        elif tag == "tr":
            self.cell = 0
        if tag in self.BLOCK:                     # 表格里的分段不换行，一行还是一行
            self.out.append(" " if self.cell else "\n")
        if self.cell and tag[0] == "h" and tag != "th":
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.out.append("#" * min(6, int(tag[1]) + 1) + " ")
        elif tag == "li":
            self.out.append("- ")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag == "a":
            self.href.append(a.get("href") or "")
            self.out.append("[")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        if self.depth and not self.skip:
            if tag == "a" and self.href:
                h = self.href.pop()
                self.out.append(f"]({urljoin(self.base, h)})" if h and not h.startswith(("javascript", "#")) else "]")
            elif tag in ("td", "th"):
                self.cell = max(0, self.cell - 1)
            elif tag in self.BLOCK:
                self.out.append(" " if self.cell else "\n")
        if self.region and tag == "div" and self.depth:
            self.depth -= 1
        if self.aside and tag == self.aside:
            self.inside -= 1
            if not self.inside:
                self.aside = ""
                self.skip -= 1

    def handle_data(self, data):
        if self.depth and not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))

    def text(self) -> str:
        s = re.sub(r"\[\s*\]\([^)]*\)|\[\s*\]", "", "".join(self.out))
        lines = [re.sub(r"[ \t\u00a0]+", " ", x).strip() for x in s.split("\n")]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(x for x in lines if x not in ("-", "|", "#", "##", "###", "####", "#####", "######"))).strip()


def plain(html: str, base: str = "", region: str = "") -> str:
    p = Text(base, region)
    p.feed(html or "")
    return p.text()


def when(iso, week: bool = True) -> str:
    if not iso:
        return "没写"
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(SHANGHAI)
    return f"{t:%Y-%m-%d}" + (f"（周{WEEK[t.weekday()]}）{t:%H:%M}" if week else "")


def clock(here: dt.timedelta) -> str:
    """电脑不在上海时区时，提醒 agent 截止要写两个时间。这一句不能有空行，下次同步靠空行分段。"""
    gap = (here - dt.timedelta(hours=8)).total_seconds() / 3600
    return f"**这台电脑不在上海时区，现在比上海{'早' if gap > 0 else '晚'} {abs(gap):g} 小时。告诉我截止时，每条都写两个时间：上海时间和本机时间。**\n" if gap else ""


def slug(s: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "-", s).strip("-")[:60].strip("-") or "untitled"


BIG = 100 * 1024 * 1024
VIDEO = re.compile(r"\.(mp4|mov|m4v|mkv|avi|wmv|flv|webm|mp3|m4a|wav)$", re.I)


def safe(s: str) -> str:
    """能在 Mac 和 Windows 上当文件名用，也出不了这个文件夹。"""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s).strip(" .") or "_"
    stem, dot = os.path.splitext(s)
    return ("_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem) else "") + stem[:100].rstrip(" .") + dot[:12]


class Sync:
    def __init__(self, root: Path, gate: str, files: bool | None = None):
        self.root, self.gate, self.log, self.failed = root, gate, [], []
        self.memo = root / ".sync.json"
        self.old = json.loads(self.memo.read_text(encoding="utf-8")) if self.memo.exists() else {}
        self.new = json.loads(json.dumps(self.old))
        self.queue, self.size = [], [0, 0]                         # 要下载的课件；能下载的一共几个、多大
        if files is not None:
            self.new["files"] = files
            if self.old:                                           # 先记下选择，下载到一半断了，下次还会接着下
                self.memo.write_text(json.dumps({**self.old, "files": files}, ensure_ascii=False), encoding="utf-8")
        self.today = f"{dt.datetime.now(SHANGHAI):%Y-%m-%d}"

    def api(self, path: str) -> list:
        out, url = [], f"{self.gate}/api/v1/{path}"
        while url:
            with LOCAL.open(url, timeout=60) as r:
                got = json.load(r)
                m = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link", ""))
            if isinstance(got, dict):
                return [got]
            out += got
            url = m.group(1) if m else None
        return out

    def put(self, rel: str, text: str) -> str:
        """内容变了才写。返回 新、改，或者空。"""
        p = self.root / rel
        strip = lambda s: re.sub(r"(?m)^- 抓取：.*$", "", s)      # noqa: E731
        was = p.read_text(encoding="utf-8") if p.exists() else None
        if was is not None and strip(was) == strip(text):
            return ""
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return "新" if was is None else "改"

    def tried(self, name: str, work) -> None:
        try:
            work()
        except Exception as e:      # 一项出错不影响别的，记下来告诉用户
            self.failed.append(f"{name}（{getattr(e, 'code', '') or type(e).__name__}）")

    # ---------- 课程 ----------
    def course(self, c: dict) -> None:
        cid, code, dest = c["id"], nw.code_of(c), f"courses/{nw.code_of(c)}/canvas"
        name, head = c.get("name") or code, f"- 出处：Canvas 课程 {c['id']}\n- 抓取：{self.today}\n"

        def assignments():
            rows = self.api(f"courses/{cid}/assignments?include[]=submission&per_page=100")
            seen = self.new.setdefault("assignments", {})
            text = [f"# {name}：作业\n\n{head}- 时间都是上海时间。截止没写时看锁定时间，锁定后交不了\n"]
            for a in sorted(rows, key=lambda a: a.get("due_at") or a.get("lock_at") or "9999"):
                s = a.get("submission") or {}
                kinds = a.get("submission_types") or []
                state = "线下进行" if set(kinds) & {"none", "on_paper"} else "已交" if s.get("submitted_at") else "没交"
                text.append(f"\n## {a['name']}\n\n- 截止：{when(a.get('due_at'))}\n- 锁定：{when(a.get('lock_at'))}\n- 状态：{state}"
                            + (f"，得分 {s['score']}" if s.get("score") is not None else "") + f"\n- 满分：{a.get('points_possible')}\n- 链接：{a.get('html_url')}\n"
                            + (f"\n{plain(a.get('description'), self.gate)}\n" if a.get("description") else ""))
                key, now = str(a["id"]), {"due": a.get("due_at"), "lock": a.get("lock_at")}
                was = seen.get(key)
                if was is None and self.old:
                    self.log.append(f"{code} 新作业：{a['name']}，截止 {when(now['due'] or now['lock'])}")
                elif was and was != now:
                    self.log.append(f"{code} 改了时间：{a['name']}，截止 {when(was['due'])} → {when(now['due'])}，锁定 {when(was['lock'])} → {when(now['lock'])}")
                seen[key] = now
            self.put(f"{dest}/assignments.md", "".join(text))

        def announcements():
            start = dt.datetime.now(SHANGHAI).date() - dt.timedelta(days=200)
            rows = self.api(f"announcements?context_codes[]=course_{cid}&start_date={start}&end_date={dt.date.today() + dt.timedelta(days=2)}&per_page=100")
            text = [f"# {name}：公告\n\n{head}- 范围：近 200 天，新的在前。和作业说明对不上时，以日期新的为准\n"]
            seen = self.new.setdefault("announcements", {})
            for a in sorted((a for a in rows if a.get("posted_at")), key=lambda a: a["posted_at"], reverse=True):      # 没有发布时间的还没发出来
                text.append(f"\n## {when(a['posted_at'], False)} {a['title']}\n\n{plain(a.get('message'), self.gate)}\n")
                key = f"{cid}|{a['posted_at']}|{a['title']}"
                if key not in seen and self.old:
                    self.log.append(f"{code} 新公告：{a['title']}")
                seen[key] = 1
            self.put(f"{dest}/announcements.md", "".join(text))

        def grading():
            groups = self.api(f"courses/{cid}/assignment_groups?per_page=100")
            info = self.api(f"courses/{cid}?include[]=syllabus_body")[0]
            self.put(f"{dest}/grading.md", f"# {name}：评分和大纲\n\n{head}\n## 每部分占总评\n\n" + ("\n".join(f"- {g['name']}：{g.get('group_weight') or 0}%" for g in groups) or "Canvas 上没写")
                     + f"\n\n## 大纲\n\n{plain(info.get('syllabus_body') or '', self.gate) or 'Canvas 上没写，去文件里找 syllabus'}\n")

        def files():
            where = {f["id"]: re.sub(r"^course files/?", "", f["full_name"]) for f in self.api(f"courses/{cid}/folders?per_page=100")}
            rows = sorted(self.api(f"courses/{cid}/files?per_page=100"), key=lambda f: f.get("updated_at") or "", reverse=True)
            on, used = self.new.get("files"), set()
            for f in rows:
                if not f.get("url") or VIDEO.search(f["display_name"]) or (f.get("size") or 0) > BIG:
                    continue
                self.size[0] += 1
                self.size[1] += f.get("size") or 0
                spot = "/".join(safe(x) for x in [*filter(None, where.get(f.get("folder_id"), "").split("/")), f["display_name"]])
                if spot.lower() in used:
                    spot = f"{os.path.splitext(spot)[0]}-{f['id']}{os.path.splitext(spot)[1]}"
                used.add(spot.lower())
                if on:
                    self.queue.append((code, f"{dest}/files/{spot}", f["url"], f.get("updated_at")))
            note = "已经下载到这门课的 `canvas/files/`，文件夹和 Canvas 上一样。视频和超过 100 MB 的没下载" if on else ("只有清单" if on is False else "只有清单，还没问过用户要不要全部下载") + "。要看哪个再下载，下载到这门课的 `canvas/files/`"
            self.put(f"{dest}/files.md", f"# {name}：文件清单\n\n{head}- {note}\n\n| 更新 | 文件夹 | 文件 | 下载 |\n|---|---|---|---|\n"
                     + "\n".join(f"| {when(f.get('updated_at'), False)} | {where.get(f.get('folder_id'), '')} | {f['display_name']} | {f['url']} |" for f in rows) + "\n")
        for what, work in (("作业", assignments), ("公告", announcements), ("评分", grading), ("文件", files)):
            self.tried(f"{code} {what}", work)

    def fetch(self, code: str, rel: str, url: str, updated: str | None) -> None:
        """老师更新过的，旧的改名留着，免得盖掉用户写在上面的笔记。"""
        p = self.root / rel
        stamp = dt.datetime.fromisoformat((updated or "2000-01-01T00:00:00Z").replace("Z", "+00:00")).timestamp()
        got = self.new.setdefault("got", {})
        if p.exists() and p.stat().st_mtime >= stamp - 2 and got.get(rel, updated) == updated:
            got[rel] = updated
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        part = p.with_name(p.name + ".part")
        with LOCAL.open(url, timeout=300) as r:
            part.write_bytes(r.read())
        os.utime(part, (stamp, stamp))
        if p.exists():
            p.replace(p.with_name(f"{p.stem}（旧版 {dt.datetime.fromtimestamp(p.stat().st_mtime, SHANGHAI):%Y-%m-%d}）{p.suffix}"))
            self.log.append(f"{code} 课件更新：{p.name}")
        elif self.old.get("got"):
            self.log.append(f"{code} 新课件：{p.name}")
        part.replace(p)
        got[rel] = updated

    # ---------- 教务通知 ----------
    def notices(self, site: dict) -> None:
        def work():
            today = dt.datetime.now(SHANGHAI).date()
            rows = self.api(f"announcements?context_codes[]=course_{site['id']}&start_date={today - dt.timedelta(days=550)}&end_date={today + dt.timedelta(days=2)}&per_page=100")
            index = []
            for a in sorted((a for a in rows if a.get("posted_at")), key=lambda a: a["posted_at"], reverse=True):      # 没有发布时间的还没发出来
                day, kind = when(a["posted_at"], False), next((k for k, r in KINDS if re.search(r, a["title"], re.I)), "其他")
                name = f"{day}-{slug(a['title'])}-{a['id']}.md"      # 同一天会有同名的，加上编号
                got = self.put(f"notices/{name}", f"# {a['title']}\n\n- 发布：{when(a['posted_at'])}\n- 分类：{kind}\n- 出处：{a.get('html_url')}\n- 抓取：{self.today}\n- 适用哪一级：看正文，没写就说明没写\n\n{plain(a.get('message'), self.gate)}\n")
                if got and self.old:
                    self.log.append(f"教务通知{'更新' if got == '改' else ''}（{kind}）：{a['title']}")
                index.append((kind, day, a["title"], name))
            order = ["选课", "考试", "海外", "奖学金", "科研", "毕业", "助教", "其他"]
            self.put("notices/index.md", f"# 教务通知目录\n\n- 出处：Canvas「{site.get('name')}」站点（{site['id']}）\n- 抓取：{self.today}\n- 范围：近一年半，查得到上一届的申请通知，{len(index)} 条。分类是按标题自动分的，可能不准\n"
                     + "".join(f"\n## {k}\n\n" + "\n".join(f"- {d} [{t}]({n})" for kk, d, t, n in index if kk == k) + "\n" for k in order if any(i[0] == k for i in index)))
        self.tried("教务通知", work)

    # ---------- 学院官网、同学经验 ----------
    def page(self, spec: tuple) -> None:
        folder, name, title, url, region = spec

        def work():
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                html = r.read().decode("utf-8", "ignore")
            body = plain(html, url, region)
            if len(body) < 80:
                raise ValueError("没读到正文")
            body = re.sub(r"\]\((https://gc\.sjtu\.edu\.cn/[^\s)]+\.xlsx?)\)", lambda m: m.group(0) + self.sheet(folder, m.group(1)), body)
            m = re.search(r'article:modified_time" content="(\d{4}-\d\d-\d\d)', html)
            got = self.put(f"{folder}/{name}.md", f"# {title}\n\n- 出处：{url}\n- 页面更新：{m.group(1) if m else '页面没写'}\n- 抓取：{self.today}\n- 适用哪一级：看正文，没写就说明没写\n\n{body}\n")
            if got == "改":
                self.log.append(f"学院官网改了：{title}")
        self.tried(title, work)

    def sheet(self, folder: str, url: str) -> str:
        """网页上挂的表格（各年级的学业进度核对表）也存一份。取不到就只留链接。"""
        p = self.root / folder / "files" / safe(url.rsplit("/", 1)[1])
        try:
            if not p.exists():
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                    data = r.read()
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            return f"，已存到 `files/{p.name}`"
        except OSError:
            return ""

    def wiki(self) -> None:
        for name, repo in WIKI.items():
            def work(name=name, repo=repo):
                with urllib.request.urlopen(f"https://codeload.github.com/{repo}/tar.gz/HEAD", timeout=60) as r:
                    box = tarfile.open(fileobj=io.BytesIO(r.read(30_000_000)), mode="r:gz")
                for m in box.getmembers():
                    parts = Path(m.name).parts[1:]
                    if m.isfile() and m.size < 400_000 and m.name.endswith(".md") and parts and ".." not in parts:
                        self.put("/".join(("wiki", name, *parts)), f"<!-- 出处：https://github.com/{repo} 同学经验，不是官方规定。抓取 {self.today} -->\n\n" + box.extractfile(m).read().decode("utf-8", "ignore"))
            if not (self.root / "wiki" / name).exists():        # 这两份多年没更新，取一次就够
                self.tried(f"同学经验 {name}", work)

    def known(self, found: list, site: dict | None, demo: bool) -> list:
        """没见过的课自动建好文件夹；见过、但文件夹被用户删了的，就是不想管，跳过。"""
        seen, keep = set(self.old.get("courses", [])), []
        for c in found:
            home = self.root / "courses" / nw.code_of(c)
            if not home.exists():
                if c["id"] in seen:
                    continue
                nw.build(self.root, [c], self.gate, site=site, demo=demo)
                if self.old:
                    self.log.append(f"新课接上了：{c.get('name') or nw.code_of(c)}（`courses/{nw.code_of(c)}`）")
            keep.append(c)
        self.new["courses"] = sorted(seen | {c["id"] for c in found})
        return keep

    def run(self, only: set, demo: bool) -> str:
        active = nw.courses(self.gate)
        site = next((c for c in active if nw.is_notices(c)), None)
        jobs = [lambda c=c: self.course(c) for c in self.known([c for c in active if not nw.is_notices(c)], site, demo)] if "courses" in only else []
        if "notices" in only and site:
            jobs.append(lambda: self.notices(site))
        if not demo:
            jobs += [lambda p=p: self.page(p) for p in PAGES if p[0] in only]
            if "wiki" in only:
                jobs.append(self.wiki)
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(lambda f: f(), jobs))
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(lambda q: self.tried(f"{q[0]} 课件 {q[1].rsplit('/', 1)[1]}", lambda: self.fetch(*q)), self.queue))
        first = not self.old
        self.new["time"] = f"{dt.datetime.now(SHANGHAI):%Y-%m-%d %H:%M}"
        self.memo.write_text(json.dumps(self.new, ensure_ascii=False), encoding="utf-8")
        body = (["第一次同步，之后有变化会记在这里"] if first else sorted(self.log) or ["没有变化"]) + [f"没取到：{x}。" + ("" if first else "旧文件还在，") + "不代表没有内容" for x in sorted(self.failed)]
        log = self.root / "CHANGES.md"
        was = log.read_text(encoding="utf-8").split("\n\n", 1)[1] if log.exists() else ""
        log.write_text(f"# 变化\n{clock(dt.datetime.now().astimezone().utcoffset())}\n## {self.new['time']}\n\n" + "\n".join(f"- {x}" for x in body) + "\n\n" + was[:60_000], encoding="utf-8")
        count = {d: sum(1 for _ in (self.root / d).rglob("*.md")) for d in ("courses", "notices", "policies", "programs", "wiki")}
        return "\n".join([f"同步好了：教务通知 {max(0, count['notices'] - 1)} 条，学院规则 {count['policies']} 份，海外项目 {count['programs']} 份，同学经验 {count['wiki']} 篇"] + self.told() + [f"- {x}" for x in body[:30]])

    def told(self) -> list:
        n, size = self.size[0], self.size[1] / 1024 / 1024
        size = f"{size:.0f} MB" if size >= 1 else "不到 1 MB"
        if not n or self.new.get("files") is False:
            return []
        return [f"课件：{n} 个，共 {size}，" + ("都在每门课的 `canvas/files/` 里" if self.new.get("files") else "现在只有清单。还没问过用户要不要下载到本地")]


def main() -> None:
    from setup import HOME, readable
    readable()
    ap = argparse.ArgumentParser(description="把 context 收到本地")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--only", default="courses,notices,policies,programs,wiki", help="只更新哪几类，逗号隔开")
    ap.add_argument("--files", choices=("on", "off"), help="要不要把课件下载到本地，选一次就行")
    a = ap.parse_args()
    memo = HOME / ("demo.json" if a.demo else "config.json")
    if not memo.exists():
        sys.exit("还没配置，先运行 tools/setup.py")
    conf = json.loads(memo.read_text(encoding="utf-8"))
    text = Sync(Path(conf["folder"]), f"http://127.0.0.1:{conf['port']}", {"on": True, "off": False}.get(a.files)).run(set(a.only.split(",")), a.demo)
    note = Path(conf["folder"]) / "SETUP.md"
    if a.files and note.exists():                    # 用户选过了，自检记录里那句"还没问过"就不对了
        now = next((x for x in text.splitlines() if x.startswith("课件：")), "课件：只有清单，用户选了不下载")
        note.write_text(re.sub(r"(?m)^课件：.*$", lambda _: now, note.read_text(encoding="utf-8")), encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
