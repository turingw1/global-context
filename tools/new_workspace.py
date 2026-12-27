#!/usr/bin/env python3
"""建工作文件夹：一个总管，每门课一个文件夹。setup.py 会自动调用；自己运行的话，先开着 gate.py。

  python3 tools/new_workspace.py ~/Courses           # 正式
  python3 tools/new_workspace.py ~/crew-demo --demo  # 试用，会放几条编好的记录

可以重复运行：只补新课，已有的文件一个都不改。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

PYTHON = "python3" if os.name != "nt" else "py" if shutil.which("py") else "python"      # Windows 上的 python3 常常只是微软商店的空壳
TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def day(ago: int = 0) -> str:
    """学校当地的日期。电脑可能在别的时区。"""
    return (dt.datetime.now(dt.timezone(dt.timedelta(hours=8))) - dt.timedelta(days=ago)).strftime("%Y-%m-%d")


def is_notices(c: dict) -> bool:
    """学院给本科生发通知的站点，混在课程列表里，但不是课。"""
    return (c.get("name") or "").strip().lower() == "undergraduate students"


def courses(gate: str, state: str = "active") -> list[dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    out, url = [], f"{gate}/api/v1/courses?enrollment_state={state}&include[]=term&per_page=100"
    try:
        while url:
            with opener.open(url, timeout=60) as r:
                out += json.load(r)
                m = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link", ""))
                url = m.group(1) if m else None
    except urllib.error.HTTPError as e:
        sys.exit(f"取课程列表时 Canvas 返回 {e.code}")
    except OSError:
        sys.exit(f"连不上只读通道（{gate}）。先运行 tools/setup.py")
    return [c for c in out if c.get("name") or c.get("course_code")]


def code_of(c: dict) -> str:
    """短代码，也当文件夹名。交大的 (2026-2027-1)-ABC1234J-01-课名 只取中间的课号。"""
    raw = c.get("course_code") or c["name"]
    m = re.match(r"\(\d{4}-\d{4}-\d\)-([A-Za-z]+\d+[A-Za-z]?)-", raw)
    return m.group(1).upper() if m else (re.sub(r"[^\w-]+", "-", raw).strip("-")[:60] or f"course-{c['id']}")


def put(path: Path, text: str) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def build(root: Path, found: list[dict], gate: str, site: dict | None = None, who: dict | None = None, demo: bool = False) -> list[str]:
    site = site or next((c for c in found if is_notices(c)), None)
    found = [c for c in found if not is_notices(c)]
    tool = f'{PYTHON} "{Path(__file__).resolve().parent / "setup.py"}"' + (" --demo" if demo else "")
    guess = "\n".join(f"- {k}：{v}" for k, v in (who or {}).items()) or "- 没推出来"
    for name in ("CANVAS.md", "SOURCES.md", "PROFILE.md"):
        text = (TEMPLATES / name).read_text(encoding="utf-8").replace("http://127.0.0.1:8787", gate)
        for k, v in (("setup", tool), ("sync", tool.replace("setup.py", "sync.py")), ("notices", site["id"] if site else "没找到"), ("guess", guess), ("today", day())):
            text = text.replace("{{%s}}" % k, str(v))
        put(root / name, text)
    for t in (TEMPLATES / "folders").iterdir():          # records、inbox、wiki 各放一页说明
        put(root / t.stem / "README.md", t.read_text(encoding="utf-8"))
    for t in (TEMPLATES / "manager").iterdir():
        put(root / "manager" / t.name, t.read_text(encoding="utf-8").replace("{{sync}}", tool.replace("setup.py", "sync.py")))
    put(root / "manager" / "CLAUDE.md", "@AGENTS.md\n")      # Claude Code 读 CLAUDE.md，其他 agent 大多读 AGENTS.md
    made, used = [], {}
    for c in sorted(found, key=lambda c: c["id"]):
        code = code_of(c)
        if code in used:                                     # 同一课号两个班
            code = f"{code}-{c['id']}"
        used[code] = c["id"]
        home = root / "courses" / code
        fresh = not (home / "AGENTS.md").exists()
        for t in (TEMPLATES / "course").iterdir():
            text = t.read_text(encoding="utf-8")
            for k, v in (("name", c.get("name") or code), ("code", code), ("id", c["id"]), ("sync", tool.replace("setup.py", "sync.py"))):
                text = text.replace("{{%s}}" % k, str(v))
            put(home / t.name, text)
        put(home / "CLAUDE.md", "@AGENTS.md\n")
        if fresh:
            made.append(code)
            with open(root / "manager" / "ROSTER.md", "a", encoding="utf-8") as f:
                f.write(f"| {code} {c.get('name') or ''} | `../courses/{code}` | 这台 | 还没开 |\n")
    return made


def seed_demo(root: Path) -> None:
    """放几条编好的记录，演示交接：已经定的事、别的电脑上的课、还没做完的作业。"""
    m = root / "manager"
    with open(m / "DECISIONS.md", "a", encoding="utf-8") as f:
        f.write(f"- {day(6)}：「期末观测计划等老师发了题目再说，先别提醒我」\n"
                f"- {day(1)}：「风筝那个 Lab 2 不补了」\n")
    roster = (m / "ROSTER.md").read_text(encoding="utf-8")
    for old, new in (("| TEA1010J 茶叶科学导论 | `../courses/TEA1010J` | 这台 | 还没开 |", "| TEA1010J 茶叶科学导论 | `../courses/TEA1010J` | 这台 | 茶叶作业 |"),
                     ("| STAR3050J 观星基础 | `../courses/STAR3050J` | 这台 | 还没开 |", "| STAR3050J 观星基础 | 不在这台 | 宿舍台式机 | 观星 |")):
        roster = roster.replace(old, new)
    (m / "ROSTER.md").write_text(roster, encoding="utf-8")
    shutil.rmtree(root / "courses" / "STAR3050J")                        # 刚建的试用课程，这门课演示"在另一台电脑上"
    (root / "courses" / "TEA1010J" / "HANDOFF.md").write_text(f"""# 交接：茶叶科学导论

更新于：{day(1)}

## 现在到哪了

HW2 的记录表做好了，在 `HW2 记录表.csv`，三个水温各一行，味道那列空着。

## 还差什么，卡在谁

- 卡在你：泡三杯同一种茶（60、80、95 度），把味道填进表里。填完我来写对比。

## 可以交的

还没有。

## 已经定了的事

- {day(1)}：「小测 1 才 5 分，不补了」
""", encoding="utf-8")
    (root / "courses" / "TEA1010J" / "HW2 记录表.csv").write_text("水温,味道\n60,\n80,\n95,\n", encoding="utf-8")
    (root / "courses" / "KITE2200J" / "Lab 3 我的数据.csv").write_text(
        "长度cm,第几次,断裂力N\n30,1,41\n30,2,43\n30,3,42\n40,1,33\n40,2,31\n40,3,32\n50,1,25\n50,2,27\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="建总管和课程文件夹")
    ap.add_argument("folder", help="放在哪里，例如 ~/Courses")
    ap.add_argument("--demo", action="store_true", help="放几条编好的记录，只用于试用")
    ap.add_argument("--gate", default="http://127.0.0.1:8787", help="只读通道的地址")
    a = ap.parse_args()
    root = Path(a.folder).expanduser().resolve()
    if TEMPLATES.parent in (root, *root.parents):
        sys.exit("不要建在这个项目里面，免得以后把自己的课程一起公开。换个文件夹")
    if a.demo and root.exists() and any(root.iterdir()):
        sys.exit(f"{root} 里已经有东西了，试用请换一个新文件夹")
    made = build(root, courses(a.gate.rstrip("/")), a.gate.rstrip("/"))
    if a.demo:
        seed_demo(root)
    print(f"建好了：{root}\n新建的课：{'、'.join(made) or '没有新课'}\n"
          f"下一步：在 {root / 'manager'} 打开你的 agent，说「这周要干什么」")


if __name__ == "__main__":
    main()
