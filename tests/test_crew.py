"""只用标准库：python3 -m unittest discover tests"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gate                         # noqa: E402
import keystore                     # noqa: E402
import lectures                     # noqa: E402
import new_workspace as nw          # noqa: E402
import setup                        # noqa: E402
import sync                         # noqa: E402
from fake_canvas import FakeCanvas  # noqa: E402

OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def call(url, method="GET", data=None, **headers):
    try:
        with OPEN(urllib.request.Request(url, data=data, method=method, headers=headers), timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


class Crew(unittest.TestCase):
    def setUp(self):
        self.canvas, self.log = FakeCanvas(), []
        self.server = gate.make_server(gate.Upstream(self.canvas.url, self.canvas.token), 0, self.log.append, self.canvas)
        gate.threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.canvas.close()

    SUBMIT = "/api/v1/courses/102/assignments/6/submissions"

    def test_submit_works_without_gate_but_not_through_it(self):
        code, _ = call(self.canvas.url + self.SUBMIT, "POST", b"x", Authorization=f"Bearer {self.canvas.token}")
        self.assertEqual((code, len(self.canvas.submitted)), (201, 1))      # 没有通道，拿着 token 真能交上
        self.canvas.submitted.clear()
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            code, body = call(self.url + self.SUBMIT, method, b"x" * 100000)
            self.assertEqual(code, 403)
            self.assertIn("只读通道", body)
        self.assertEqual(self.canvas.submitted, [])
        self.assertEqual(len(self.log), 4)

    def test_only_listed_paths(self):
        for path in ("/api/v1/courses/1/external_tools/sessionless_launch", "/login/session_token", "/api/v1/conversations",
                     "/api/v1/courses/1/pages/..%2Fexternal_tools", "/api/v1/courses/1/pages/../users", "/api/v1/users/self/files", "/"):
            self.assertFalse(gate.allowed("GET", path), path)
        self.assertFalse(gate.allowed("POST", "/api/v1/courses/1/assignments/2/submissions/self/files"))
        self.assertFalse(gate.allowed("GET", "/api/v1/courses/1/assignments/2/submissions"))        # 全班的不给看
        for path in ("/api/v1/courses/1/assignments/2/submissions/self", "/api/v1/courses/1/quizzes", "/api/v1/courses", "/api/v1/courses/1/assignments", "/api/v1/announcements", "/files/3/download",
                     "/api/v1/courses/1/pages/%E5%A4%A7%E7%BA%B2"):
            self.assertTrue(gate.allowed("GET", path), path)

    def test_token_never_comes_back(self):
        for path in ("/api/v1/courses", "/api/v1/users/self", "/api/v1/courses/102/files", "/api/v1/courses/9/files", "/nope"):
            self.assertNotIn(self.canvas.token, call(self.url + path)[1])

    def test_download_goes_through_gate(self):
        files = json.loads(call(self.url + "/api/v1/courses/102/files")[1])
        self.assertTrue(files[0]["url"].startswith(self.url))
        self.assertIn("每种长度测两次", call(files[0]["url"])[1])
        task = json.loads(call(self.url + "/api/v1/courses/102/assignments")[1])[0]
        self.assertTrue(task["html_url"].startswith(self.canvas.url))       # 给本人点的链接保持原样

    def test_lectures(self):
        rows = json.loads(call(self.url + "/lectures/102")[1])
        code, text = call(f"{self.url}/lectures/102/{rows[0]['id']}")
        self.assertEqual(code, 200)
        self.assertIn("[0:21:30] Lab 3 的表格，单位一定要写", text)
        self.assertLess(text.index("幻灯片："), text.index("单位一定要写"))         # 按时间排在一起
        code, body = call(self.url + "/lectures/103")
        self.assertEqual(code, 502)
        self.assertIn("不代表没有内容", body)
        self.assertEqual(call(self.url + "/lectures/102", "POST", b"x")[0], 403)

    def test_repeated_slides_are_dropped(self):
        def slide(at, text):
            return {"imageSeekTime": at, "ocrText": text}
        got = lectures.new_slides([slide(1, "Input 4 No Signal"), slide(10, "Attention maps query key value softmax output"),
                                   slide(12, "Attention maps query key value softmax output 12:16"), slide(90, "Training loop loss backward optimizer step scheduler")])
        self.assertEqual([at for at, _ in got], [10, 90])

    def test_lecture_browser_uses_launch_link_only_inside(self):
        """登录地址只交给后台浏览器，不会出现在给 agent 的内容里；换一门课会重开。"""
        opened, secret = [], "https://canvas.example/launch?session_token=SECRET"

        class FakeChrome:
            def __init__(self):
                self.proc = type("P", (), {"poll": lambda s: None})()

            def goto(self, url):
                opened.append(url)

            def js(self, code):
                if "getEntriesByType" in code:
                    return "77"
                data = ({"records": [{"id": "9", "courBeginTime": "2026-01-02 08:00:00"}]} if "vod_list" in code
                        else {"afterAssemblyList": [{"bg": 1000, "res": "你好"}]} if "translate" in code else [])
                return json.dumps([200, json.dumps({"data": data})])

            def close(self):
                pass

        def api(path):
            return [{"id": "context_external_tool_5", "label": "Lecture Video New"}] if path.split("?")[0].endswith("/tabs") else {"url": secret}

        real, lectures.Chrome = lectures.Chrome, FakeChrome
        try:
            with unittest.mock.patch.object(lectures.time, "sleep"):
                s = lectures.SjtuLectures(api)
                out = json.dumps(s.listing(1)) + s.text(1, 9)
                s.listing(2)
        finally:
            lectures.Chrome = real
        self.assertEqual(opened, [secret, secret])                          # 同一门课只开一次
        self.assertIn("你好", out)
        self.assertNotIn("SECRET", out)

    def test_real_browser_answers_through_pipe(self):
        try:
            lectures.find_chrome()
        except lectures.LectureError:
            self.skipTest("没装 Chrome")
        c = lectures.Chrome()
        try:
            self.assertEqual(c.js("'中文' + (1 + 1)"), "中文2")
        finally:
            c.close()

    @unittest.skipUnless(sys.platform == "win32" and "SSH_CONNECTION" not in os.environ, "只在 Windows 桌面上测凭据管理器，远程登录的会话用不了它")
    def test_windows_keeps_key(self):
        host = "test.global-context.invalid"
        self.assertTrue(keystore.save(host, "demo~KEY-1"))
        self.assertEqual(keystore.load(host), "demo~KEY-1")
        self.assertTrue(keystore.forget(host))
        self.assertEqual(keystore.load(host), "")

    def test_errors_pass_through(self):
        self.assertEqual(call(self.url + "/api/v1/courses/104/assignments")[0], 500)
        self.canvas.close()
        code, body = call(self.url + "/api/v1/courses")
        self.assertEqual(code, 502)
        self.assertIn("不代表没有内容", body)
        self.canvas = FakeCanvas()                                          # 给 tearDown 关

    def test_other_host_is_refused(self):
        self.assertEqual(call(self.url + "/api/v1/courses", Host="evil.example")[0], 403)

    def test_token_not_sent_to_other_site(self):
        seen = []

        class Other(gate.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                seen.append(self.headers.get("Authorization"))
                if self.path.startswith("/api"):
                    self.send_response(302)
                    self.send_header("Location", there + "/x")
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()

        a, b = (gate.ThreadingHTTPServer(("127.0.0.1", 0), Other) for _ in range(2))
        for s in (a, b):
            gate.threading.Thread(target=s.serve_forever, daemon=True).start()
        there = f"http://127.0.0.1:{b.server_port}"
        gate.Upstream(f"http://127.0.0.1:{a.server_port}", "T").send("GET", "/api/v1/courses").close()
        self.assertEqual(seen, ["Bearer T", None])
        for s in (a, b):
            s.shutdown()
            s.server_close()

    def test_announcement_window_like_real_canvas(self):
        start = (dt.date.today() - dt.timedelta(days=60)).isoformat()
        end = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        q = f"{self.url}/api/v1/announcements?context_codes[]=course_102&start_date={start}"
        self.assertEqual(len(json.loads(call(q)[1])), 1)                    # 只传开始日期，漏掉昨天那条
        self.assertEqual(len(json.loads(call(q + f"&end_date={end}")[1])), 2)

    def test_workspace_is_repeatable(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "c"
            found = nw.courses(self.url)
            self.assertEqual(len(nw.build(root, found, self.url)), 4)
            (root / "courses" / "TEA1010J" / "HANDOFF.md").write_text("我写的", encoding="utf-8")
            self.assertEqual(nw.build(root, found, self.url), [])
            self.assertEqual((root / "courses" / "TEA1010J" / "HANDOFF.md").read_text(encoding="utf-8"), "我写的")
            self.assertEqual((root / "manager" / "ROSTER.md").read_text(encoding="utf-8").count("KITE2200J 风筝"), 1)
            self.assertFalse((root / "CLAUDE.md").exists() or (root / "AGENTS.md").exists())   # 顶层放了，课程会话会以为自己是总管
            self.assertNotIn("{{", "".join(p.read_text(encoding="utf-8") for p in root.rglob("*.md")))
            self.assertIn(self.url, (root / "CANVAS.md").read_text(encoding="utf-8"))

    def test_notices_site_is_not_a_course(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "c"
            nw.build(root, nw.courses(self.url), self.url, who={"年级": "大三"})
            self.assertFalse(list((root / "courses").glob("Undergraduate*")))
            self.assertTrue(all((root / d / "README.md").exists() for d in ("records", "inbox", "wiki")))
            self.assertIn("`110`", (root / "SOURCES.md").read_text(encoding="utf-8"))
            self.assertIn("大三", (root / "PROFILE.md").read_text(encoding="utf-8"))

    def desk(self, **kw):
        """还没有密钥的后台通道，和 setup.py 开的一样。"""
        desk = gate.Desk(self.canvas.url, make_lectures=lambda up: self.canvas, **{"save": False, **kw})
        server = gate.make_server(None, 0, self.log.append, desk=desk)
        gate.threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return desk, f"http://127.0.0.1:{server.server_port}", server.server_port

    def test_paste_key_once_in_local_page(self):
        desk, url, port = self.desk()
        shown = []
        self.assertEqual(call(url + "/api/v1/courses")[0], 503)
        self.assertEqual([desk.renew(port, shown.append), desk.renew(port, shown.append)], ["asked", "asked"])
        self.assertEqual(shown, [url + desk.path])                                  # 只弹一次，不会一直弹
        self.assertNotIn(desk.path, call(url + "/status")[1])                       # agent 看不到网页地址
        self.assertEqual(call(url + "/key/guess")[0], 403)
        self.assertIn("/profile/settings", call(url + desk.path)[1])
        code, body = call(url + desk.path, "POST", b"key=wrong-key-123")
        self.assertIn(gate.BAD, body)
        self.assertEqual(call(url + desk.path, "POST", f"key={self.canvas.token}".encode(), Origin="https://evil.example")[0], 403)
        code, body = call(url + desk.path, "POST", f"key={self.canvas.token}".encode(), Origin=url)
        self.assertIn("连上了", body)
        self.assertNotIn(self.canvas.token, body + call(url + "/status")[1])
        self.assertEqual(call(url + "/api/v1/courses")[0], 200)
        self.assertEqual(call(url + self.SUBMIT, "POST", b"x")[0], 403)
        self.assertEqual(json.loads(call(url + "/status")[1])["blocked"], 2)

    def test_saved_key_is_reused_and_expired_key_asks_again(self):
        box = {}
        with unittest.mock.patch.multiple(gate.keystore, save=lambda h, k: not box.update({h: k}), load=lambda h: box.get(h, "")):
            desk, url, port = self.desk(save=True)
            self.assertEqual(desk.accept(self.canvas.token), "")
            self.assertTrue(desk.saved)
            again, _, port2 = self.desk(save=True)                                  # 相当于重启电脑
            shown = []
            self.assertEqual((again.renew(port2, shown.append), shown), ("ready", []))
            self.canvas.token = "x" * 40                                            # 密钥过期
            self.assertEqual((again.renew(port2, shown.append), len(shown)), ("asked", 1))

    def test_offline_does_not_ask_for_key_again(self):
        desk, _, port = self.desk()
        self.assertEqual(desk.accept(self.canvas.token), "")
        shown = []
        with unittest.mock.patch.object(gate.Upstream, "send", side_effect=OSError("断网")):
            self.assertEqual((desk.renew(port, shown.append), shown), ("offline", []))

    def test_self_check(self):
        with tempfile.TemporaryDirectory() as d:
            s = {"demo": True, "canvas": self.canvas.url, "saved": False}
            lines, who, active, site = setup.inspect(self.url, s, Path(d))
            got = {name: (ok, text) for ok, name, text in lines}
            self.assertTrue(all(got[k][0] for k in ("学期", "课程", "教务通知", "课堂回放")), got)
            self.assertIn("4 门", got["课程"][1])
            self.assertEqual((who["年级"], site["id"], len(active)), ("大二", 110, 4))
            self.assertIsNone(got["邮件和群消息"][0])

    def test_sync_collects_and_reports_changes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            nw.build(root, nw.courses(self.url), self.url)
            all_ = {"courses", "notices", "policies", "programs", "wiki"}
            first = sync.Sync(root, self.url).run(all_, demo=True)
            self.assertIn("MAPS4100J 作业（500）", first)                            # 查不到就说没取到，不说没有作业
            self.assertFalse((root / "courses/MAPS4100J/canvas/assignments.md").exists())
            work = (root / "courses/KITE2200J/canvas/assignments.md").read_text(encoding="utf-8")
            self.assertIn("Lab 3 互评", work)                                        # 只有锁定时间的也在
            self.assertIn("改成三次", (root / "courses/KITE2200J/canvas/announcements.md").read_text(encoding="utf-8"))
            index = (root / "notices/index.md").read_text(encoding="utf-8")
            self.assertLess(index.index("## 选课"), index.index("## 海外"))
            self.assertTrue(all((root / "notices" / n).exists() for n in __import__("re").findall(r"\]\(([^)]+)\)", index)))
            self.assertIn("没有变化", sync.Sync(root, self.url).run(all_, demo=True))
            self.canvas.update()                                                    # 老师提前一天，又发了公告
            again = sync.Sync(root, self.url).run(all_, demo=True)
            self.assertRegex(again, r"KITE2200J 改了时间：Lab 3 骨架受力，截止 .+ → ")
            self.assertIn("KITE2200J 新公告：Lab 3 提前一天交", again)
            self.assertNotIn(self.canvas.token, "".join(p.read_text(encoding="utf-8") for p in root.rglob("*") if p.is_file()))

    def test_slides_are_downloaded_only_when_user_says_yes(self):
        with tempfile.TemporaryDirectory() as d:
            root, pdf = Path(d), Path(d) / "courses/KITE2200J/canvas/files/Labs/Lab 3 骨架受力.md"
            go = lambda files=None: sync.Sync(root, self.url, files).run({"courses"}, demo=True)      # noqa: E731
            note = lambda: (root / "courses/KITE2200J/canvas/files.md").read_text(encoding="utf-8")   # noqa: E731
            self.assertIn("还没问过用户", go())
            self.assertIn("还没问过用户", note())
            self.assertNotIn("还没问过", go(False) + go() + note())                    # 说过不要，就不再问
            self.assertFalse(pdf.exists())
            self.assertNotIn("没取到：KITE", go(True))
            self.assertIn("每种长度测两次", pdf.read_text(encoding="utf-8"))
            pdf.write_text("我的笔记", encoding="utf-8")
            self.assertIn("没有变化", go())                                           # 记住了选择，也不盖掉笔记
            self.assertEqual(pdf.read_text(encoding="utf-8"), "我的笔记")
            memo = json.loads((root / ".sync.json").read_text(encoding="utf-8"))
            memo["got"] = {k: "2020-01-01T00:00:00Z" for k in memo["got"]}           # 相当于老师后来换了新版
            (root / ".sync.json").write_text(json.dumps(memo), encoding="utf-8")
            self.assertIn("KITE2200J 课件更新", go())
            self.assertIn("每种长度测两次", pdf.read_text(encoding="utf-8"))
            self.assertEqual([p.read_text(encoding="utf-8") for p in pdf.parent.glob("*旧版*")], ["我的笔记"])
        self.assertEqual([sync.safe(x) for x in ("../a", "a/b:c?.pdf", "CON.txt", "讲义 1. ")], ["_a", "a_b_c_.pdf", "_CON.txt", "讲义 1"])

    def test_other_time_zone_is_told_once(self):
        self.assertEqual(sync.clock(dt.timedelta(hours=8)), "")
        line = sync.clock(dt.timedelta(hours=-8))
        self.assertIn("比上海晚 16 小时", line)
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(sync, "clock", return_value=line):
            for _ in range(2):
                sync.Sync(Path(d), self.url).run({"courses"}, demo=True)
            text = (Path(d) / "CHANGES.md").read_text(encoding="utf-8")
        self.assertEqual((text.count("比上海晚"), text.count("\n## ")), (1, 2))      # 提醒只留一句，两次记录都在

    def test_new_course_is_picked_up_and_deleted_one_stays_gone(self):
        import fake_canvas
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "GC"
            run = lambda: sync.Sync(root, self.url).run({"courses"}, demo=True)      # noqa: E731
            run()
            mine = root / "courses" / "TEA1010J"
            (mine / "HANDOFF.md").write_text("我写的", encoding="utf-8")
            shutil.rmtree(root / "courses" / "STAR3050J")
            fake_canvas.COURSES.append((105, "BREW2000J", "手冲咖啡", ""))
            fake_canvas.FILES[105] = []
            try:
                said = run()
            finally:
                fake_canvas.COURSES.pop()
                del fake_canvas.FILES[105]
            self.assertIn("新课接上了", said)
            self.assertTrue((root / "courses" / "BREW2000J" / "canvas" / "assignments.md").exists())
            self.assertIn("BREW2000J", (root / "manager" / "ROSTER.md").read_text(encoding="utf-8"))
            self.assertFalse((root / "courses" / "STAR3050J").exists())
            self.assertEqual((mine / "HANDOFF.md").read_text(encoding="utf-8"), "我写的")

    def test_demo_lists_each_course_once(self):
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(setup, "HOME", Path(d) / "conf"), \
                unittest.mock.patch.object(setup, "start", return_value={}), unittest.mock.patch.object(setup, "status", return_value={"state": "ready", "demo": True}), \
                unittest.mock.patch("sys.argv", ["setup.py", d + "/gc-demo", "--demo", "--port", self.url.rsplit(":", 1)[1]]), unittest.mock.patch("builtins.print"):
            self.assertEqual(setup.main(), 0)
            sync.Sync(Path(d).resolve() / "gc-demo", self.url).run({"courses"}, demo=True)
            roster = (Path(d) / "gc-demo" / "manager" / "ROSTER.md").read_text(encoding="utf-8")
            self.assertEqual(roster.count("STAR3050J"), 1)
            self.assertIn("不在这台", roster)

    def test_page_text_keeps_structure(self):
        html = ('<div class="nav"><a href="/x">菜单</a></div><div class="a entry-content b"><div class="et_pb_column_1_4 x"><div>左边</div><ul><li>栏目</li></ul></div><h2>毕业要求</h2><div><ul><li>总学分 <b>140</b></li></ul></div>'
                '<table><tr><td><p>数学</p></td><td><p>16</p><p>学分</p></td></tr><tr><td>物理</td><td>8</td></tr></table><a href="/f.xls">2023 级进度表</a><script>no()</script></div><div>页脚</div>')
        self.assertEqual(sync.plain(html, "https://gc.example/p/", "entry-content"),
                         "### 毕业要求\n\n- 总学分 140\n\n| 数学 | 16 学分\n\n| 物理 | 8\n\n[2023 级进度表](https://gc.example/f.xls)")

    def test_page_text_takes_every_region(self):
        html = '<div class="list"><p>密大</p></div><div class="ad">广告</div><div class="more" style="display:none;"><div><p>大二秋季申请</p></div></div>'
        self.assertEqual(sync.plain(html, "", "list more").split(), ["密大", "大二秋季申请"])      # 学校详情平时是折叠的，也要收
        self.assertTrue(all(len(p) == 5 for p in sync.PAGES))

    def test_check_says_what_failed(self):
        self.canvas.listing = unittest.mock.Mock(side_effect=lectures.LectureError("学校网络慢"))
        ok, why = setup.check_lectures(self.url, [{"id": 101, "name": "茶"}])
        self.assertFalse(ok)
        self.assertIn("学校网络慢", why)
        self.assertEqual(setup.check_notices(self.url, None)[0], False)

    def test_identity_only_counts_own_courses(self):
        def c(term, kind, code="ECE2160JSU2025"):
            return {"id": 1, "name": code, "course_code": code, "term": {"name": term}, "enrollments": [{"type": kind}]}
        rows = [c("2023-2024 Fall", "ta"), *[c("Michigan_2024-2025 Summer", "student")] * 3, c("默认学期", "student", "Undergraduate")]
        when = dt.datetime(2026, 12, 25, tzinfo=dt.timezone.utc)
        self.assertEqual(setup.identity([], rows, when), {"入学": "2024 级", "年级": "大三", "上得最多的课": "ECE 开头的，3 门"})
        self.assertEqual(setup.identity([], [], when), {})

    def test_code_of(self):
        self.assertEqual(nw.code_of({"id": 1, "course_code": "(2026-2027-1)-abc1234J-01-X"}), "ABC1234J")
        self.assertEqual(nw.code_of({"id": 1, "course_code": "CS 101 / Fall"}), "CS-101-Fall")
        self.assertEqual(nw.code_of({"id": 1, "course_code": "../.."}), "course-1")


if __name__ == "__main__":
    unittest.main()
