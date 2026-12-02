# -*- coding: utf-8 -*-
"""dc_collector 의 네트워크 없이 확인할 수 있는 부분 테스트.
실행:  python -m unittest test_dc_collector -v   (이 폴더에서)

※ 여기 HTML 은 코드가 기대하는 구조를 손으로 적은 것입니다. 디시 화면 구조가 바뀌었는지까지
  확인하려면 실제 목록·글 페이지를 저장해서 같은 방식으로 테스트를 추가하세요."""
import builtins
import csv
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import requests
from bs4 import BeautifulSoup

import dc_collector as dc

LIST_HTML = """
<table><tbody>
<tr class="ub-content" data-type="icon_notice">
  <td class="gall_num">1</td><td class="gall_subject">공지</td>
  <td class="gall_tit"><a href="/mgallery/board/view/?id=t&no=1">공지글</a></td>
  <td class="gall_writer" data-nick="관리자" data-uid="admin"></td>
  <td class="gall_date" title="2026-10-30 10:00:00">10.30</td><td class="gall_recommend">0</td>
</tr>
<tr class="ub-content" data-type="icon_pic">
  <td class="gall_num">123</td>
  <td class="gall_subject"><p class="subject_inner">📃번역</p>📃번..</td>
  <td class="gall_tit">
    <a href="/mgallery/board/view/?id=t&no=123">핫산) 만화 1화</a>
    <a class="reply_numbox" href="/mgallery/board/view/?id=t&no=123&t=cv"><span class="reply_num">[85/2]</span></a>
  </td>
  <td class="gall_writer" data-nick="닉" data-ip="1.2"></td>
  <td class="gall_date" title="2026-10-30 12:34:56">10.30</td><td class="gall_recommend">77</td>
</tr>
<tr class="ub-content" data-type="icon_txt">
  <td class="gall_num">124</td><td class="gall_subject">일반</td>
  <td class="gall_tit"><a href="/mgallery/board/view/?id=t&no=124">글만 있음</a></td>
  <td class="gall_writer" data-nick="고닉" data-uid="abc"></td>
  <td class="gall_date" title="2026-10-31 01:02:03">10.31</td><td class="gall_recommend">-</td>
</tr>
<tr class="ub-content" data-type="icon_pic">
  <td class="gall_num">AD</td><td class="gall_subject">AD</td>
  <td class="gall_tit"><a href="/x/view/">광고</a></td>
  <td class="gall_date" title="2026-10-31 01:02:03">10.31</td>
</tr>
</tbody></table>
"""

VIEW_HTML = """
<div class="view_content_wrap">
<div class="write_div">
  <p>본문 <a href="https://x.com/someone/status/1">트윗</a> 그리고 https://www.pixiv.net/artworks/5. 끝</p>
  <p><a href="https://gall.dcinside.com/mgallery/board/view/?id=t&no=9">디시 링크</a></p>
  <img src="https://dcimg1.dcinside.com/viewimage.php?id=a&no=1">
  <img class="written_dccon" src="https://dcimg5.dcinside.com/dccon.php?no=zz">
  <img src="https://dcimg1.dcinside.com/viewimage.php?id=a&no=1">
  <img src="https://other.example.com/a.jpg">
  <div class="dc_series">
    <div>[시리즈] 선생전생</div>
    <a href="https://gall.dcinside.com/mgallery/board/view/?id=t&no=100">· 핫산) 선생전생 1화</a>
    <a href="https://gall.dcinside.com/t/101">· 선생전생 2화.manhwa</a>
  </div>
</div>
</div>
"""

ATTACH_HTML = """
<ul class="appending_file">
  <li><a href="https://image.dcinside.com/download.php?no=1&f_no=a.JPG">a.JPG</a></li>
  <li><a href="https://image.dcinside.com/download.php?no=2&f_no=b.mp4">b.mp4</a></li>
  <li><a href="javascript:;">c.png</a></li>
</ul>
<div class="write_div"><img src="https://dcimg1.dcinside.com/viewimage.php?id=a&no=1"></div>
"""

GOOD_SETTINGS = {
    "gallery_url": "https://gall.dcinside.com/mgallery/board/lists/?id=projectmx",
    "tab": {"label": "개념글", "exception_mode": "recommend", "search_head": ""},
    "start": "2026-10-30", "end": "2026-10-31", "save_dir": "D:\\x",
}


def soup(html):
    return BeautifulSoup(html, "html.parser")


def post(no=123, title="핫산) 만화 1화", subject="📃번역", **kw):
    p = {"no": no, "date": datetime(2026, 10, 30, 12, 34), "title": title, "subject": subject,
         "type": "icon_pic", "recommend": 7, "comments": 3, "author": "닉(1.2)"}
    p.update(kw)
    return p


class UtilTests(unittest.TestCase):
    def test_sanitize_filename(self):
        self.assertEqual(dc.sanitize_filename('a/b:c*?"<>|d'), "abcd")
        self.assertEqual(dc.sanitize_filename("  끝에 점...  "), "끝에 점")
        self.assertEqual(dc.sanitize_filename("???"), "제목없음")
        self.assertEqual(len(dc.sanitize_filename("가" * 200)), dc.TITLE_MAX_LEN)

    def test_keywords(self):
        self.assertEqual(dc.parse_keywords("광고, AI ,ai，홍보"), ["광고", "AI", "홍보"])
        self.assertEqual(dc.match_keyword("소설 번역 올림", ["소설번역"]), "소설번역")
        self.assertEqual(dc.match_keyword("MANHWA 1화", ["manhwa"]), "manhwa")
        self.assertIsNone(dc.match_keyword("그림", ["만화"]))

    def test_pick_heads(self):
        labels = ["일반", "📃번역", "📢공!지"]
        self.assertEqual(dc.pick_heads("2, 공지", labels), (["📃번역", "📢공!지"], []))
        self.assertEqual(dc.pick_heads("없는것", labels), ([], ["없는것"]))

    def test_head_labels_uses_head_key(self):
        tabs = [{"label": "전체글", "exception_mode": "", "search_head": ""},
                {"label": "말머리: 이름: 콜론", "head": "이름: 콜론", "exception_mode": "", "search_head": "3"}]
        self.assertEqual(dc.head_labels(tabs), ["이름: 콜론"])

    def test_csv_safe(self):
        self.assertEqual(dc.csv_safe("=1+1"), "'=1+1")
        self.assertEqual(dc.csv_safe(12), "12")

    def test_ask_strips_invisible_chars(self):
        with mock.patch.object(builtins, "input", return_value='\ufeff "https://a\u200b.b" \u2060'):
            self.assertEqual(dc.ask("주소"), "https://a.b")

    def test_ask_date_survives_odd_input(self):
        answers = iter(["0000-01-01", "9999-12-40", "2026-02-30", "abc", "2026.11.1"])
        with mock.patch.object(builtins, "input", lambda *_: next(answers)), \
                mock.patch.object(builtins, "print") as out:
            self.assertEqual(dc.ask_date("날짜", ""), date(2026, 11, 1))
        printed = " ".join(str(c.args[0]) for c in out.call_args_list)
        self.assertIn("12월은 31일까지", printed)
        self.assertIn("2월은 28일까지", printed)

    def test_ask_int(self):
        answers = iter(["x", "-1", "5"])
        with mock.patch.object(builtins, "input", lambda *_: next(answers)), mock.patch.object(builtins, "print"):
            self.assertEqual(dc.ask_int("몇 장", 0), 5)

    def test_search_first_page(self):
        for first_true in (2, 3, 7, 40, 129):
            for start in (1, 5):
                target = start + first_true
                with mock.patch.object(builtins, "print"):
                    self.assertEqual(dc.search_first_page(lambda p: p >= target, start), target)


class GalleryTests(unittest.TestCase):
    def test_kinds(self):
        g = dc.Gallery("https://gall.dcinside.com/mgallery/board/lists/?id=projectmx&exception_mode=recommend")
        self.assertEqual((g.id, g.kind, g.url_exception_mode), ("projectmx", "mgallery", "recommend"))
        self.assertEqual(g.view_url(5), "https://gall.dcinside.com/mgallery/board/view/?id=projectmx&no=5")

    def test_rejects(self):
        for bad in ("https://dcinside.com.example.net/board/lists/?id=a",
                    "https://notdcinside.com/board/lists/?id=a",
                    "https://m.dcinside.com/board/a",
                    "https://gall.dcinside.com/board/lists/",
                    "https://gall.dcinside.com/board/lists/?id=a%26no%3D1"):
            with self.assertRaises(ValueError, msg=bad):
                dc.Gallery(bad)


class ParseTests(unittest.TestCase):
    def test_parse_list(self):
        posts = dc.parse_list(soup(LIST_HTML))
        self.assertEqual([p["no"] for p in posts], [123, 124])
        p = posts[0]
        self.assertEqual(p["title"], "핫산) 만화 1화")
        self.assertEqual(p["subject"], "📃번역")
        self.assertEqual(p["author"], "닉(1.2)")
        self.assertEqual((p["comments"], p["recommend"]), (85, 77))
        self.assertEqual(p["date"], datetime(2026, 10, 30, 12, 34, 56))
        self.assertEqual(posts[1]["author"], "고닉(abc)")
        self.assertEqual(posts[1]["recommend"], 0)

    def test_extract_images_body(self):
        imgs = dc.extract_images(soup(VIEW_HTML))
        self.assertEqual([i["url"] for i in imgs], ["https://dcimg1.dcinside.com/viewimage.php?id=a&no=1"])

    def test_extract_images_attachments_first(self):
        imgs = dc.extract_images(soup(ATTACH_HTML))
        self.assertEqual(imgs, [{"url": "https://image.dcinside.com/download.php?no=1&f_no=a.JPG",
                                 "ext_hint": ".jpg"}])

    def test_extract_extras(self):
        body = soup(VIEW_HTML).select_one("div.write_div")
        ex = dc.extract_extras(body)
        self.assertEqual(ex["links"], ["https://x.com/someone/status/1", "https://www.pixiv.net/artworks/5"])
        self.assertEqual(ex["series_name"], "선생전생")
        self.assertEqual(ex["series"], [
            dc.SeriesEntry("핫산) 선생전생 1화", "https://gall.dcinside.com/mgallery/board/view/?id=t&no=100", "선생전생"),
            dc.SeriesEntry("선생전생 2화.manhwa", "https://gall.dcinside.com/t/101", "선생전생")])
        self.assertEqual(dc.series_summary(ex), "선생전생 (2개)")
        self.assertIsNotNone(body.select_one("div.dc_series"), "원본 본문은 건드리지 않아야 함")

    def test_series_without_box(self):
        body = soup('<div class="write_div"><p>시리즈 모음</p><p>· 1화</p><p>· 2화</p><p>끝</p></div>')
        ex = dc.extract_extras(body.select_one("div.write_div"))
        self.assertEqual(ex["series"], [dc.SeriesEntry("1화"), dc.SeriesEntry("2화")])
        self.assertEqual(dc.series_summary(ex), "모음 (2개)")

    def test_series_helpers(self):
        self.assertEqual(dc.series_category("핫산) 제목"), "핫산")
        self.assertEqual(dc.series_category("제목.manhwa"), "manhwa")
        self.assertEqual(dc.link_post_no("https://gall.dcinside.com/x/view/?id=t&no=100"), "100")
        self.assertEqual(dc.link_post_no("https://gall.dcinside.com/t/101"), "101")
        name, entries = dc.parse_old_series_cell("[시리즈] 이름\n· 1화  (https://a/1)\n· 2화")
        self.assertEqual(name, "이름")
        self.assertEqual(entries, [dc.SeriesEntry("1화", "https://a/1", "이름"), dc.SeriesEntry("2화", "", "이름")])

    def test_prefilter(self):
        heads = {dc.norm_head("📢공!지")}
        self.assertEqual(dc.prefilter_post(post(subject="📢공!지"), heads, [], [], "body")[0], "excluded_head")
        self.assertEqual(dc.prefilter_post(post(title="소설 번역"), set(), ["소설번역"], [], "body")[0], "excluded")
        self.assertEqual(dc.prefilter_post(post(title="그림"), set(), [], ["만화"], "title")[0], "not_included")
        self.assertIsNone(dc.prefilter_post(post(title="그림"), set(), [], ["만화"], "body"))
        self.assertIsNone(dc.prefilter_post(post(), set(), ["소설"], ["만화"], "title"))


class SettingsTests(unittest.TestCase):
    def test_defaults_filled(self):
        cfg = dc.normalize_settings(dict(GOOD_SETTINGS, include_keywords=None))
        for k, v in dc.SETTING_DEFAULTS.items():
            self.assertEqual(cfg[k], v, k)
        self.assertTrue(dc.describe_settings(cfg))
        self.assertTrue(dc.settings_pairs(cfg, dc.Gallery(cfg["gallery_url"]), Path("x")))

    def test_bad_settings(self):
        bads = [[], {}, dict(GOOD_SETTINGS, mode="imgae"), dict(GOOD_SETTINGS, start="2026-13-01"),
                dict(GOOD_SETTINGS, tab="개념글"), dict(GOOD_SETTINGS, gallery_url="https://example.com/?id=a"),
                dict(GOOD_SETTINGS, subfolder_min_images="5"), dict(GOOD_SETTINGS, exclude_heads="공지"),
                {k: v for k, v in GOOD_SETTINGS.items() if k != "save_dir"}]
        for bad in bads:
            with self.assertRaises(ValueError, msg=repr(bad)[:60]):
                dc.normalize_settings(bad)

    def test_load_and_save(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "dc_settings.json"
            with mock.patch.object(dc, "SETTINGS_FILE", f), mock.patch.object(builtins, "print"):
                self.assertIsNone(dc.load_settings())
                f.write_text("{ 깨진 json", encoding="utf-8")
                self.assertIsNone(dc.load_settings())
                f.write_text('{"gallery_url": "x"}', encoding="utf-8")
                self.assertIsNone(dc.load_settings())
                cfg = dc.normalize_settings(GOOD_SETTINGS)
                self.assertTrue(dc.save_settings(cfg))
                self.assertEqual(dc.load_settings(), cfg)
                self.assertEqual([p.name for p in Path(d).iterdir()], ["dc_settings.json"])

    def test_real_settings_file(self):
        real = Path(dc.__file__).with_name("dc_settings.json")
        if not real.exists():
            self.skipTest("dc_settings.json 없음")
        import json
        dc.normalize_settings(json.loads(real.read_text(encoding="utf-8")))


class FakeResp:
    def __init__(self, chunks, headers=None, status=200, fail_after=None):
        self.status_code, self.chunks, self.fail_after = status, chunks, fail_after
        self.headers = {"Content-Type": "image/png"}
        self.headers.update(headers or {})
        self.closed = False

    def iter_content(self, _size):
        for i, c in enumerate(self.chunks):
            if self.fail_after is not None and i >= self.fail_after:
                raise requests.exceptions.ChunkedEncodingError("끊김")
            yield c

    def close(self):
        self.closed = True


class FakeHttp:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    def get(self, url, referer=None, stream=False, delay=None):
        self.calls += 1
        return self.responses.pop(0)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        patcher = mock.patch.object(dc, "RETRY_WAIT_ERROR", 0)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_ok(self):
        http = FakeHttp([FakeResp([b"abc", b"de"], {"Content-Length": "5"})])
        out = dc.download_image(http, "u", "r", self.dir, "s_01", "")
        self.assertEqual((out.name, out.read_bytes(), http.calls), ("s_01.png", b"abcde", 1))

    def test_retry_after_broken_stream(self):
        http = FakeHttp([FakeResp([b"abc", b"de"], fail_after=1), FakeResp([b"abc", b"de"])])
        out = dc.download_image(http, "u", "r", self.dir, "s_01", ".jpeg")
        self.assertEqual((out.name, out.read_bytes(), http.calls), ("s_01.jpg", b"abcde", 2))

    def test_retry_after_short_body(self):
        http = FakeHttp([FakeResp([b"abc"], {"Content-Length": "5"}), FakeResp([b"abcde"], {"Content-Length": "5"})])
        out = dc.download_image(http, "u", "r", self.dir, "s_01", "")
        self.assertEqual((out.read_bytes(), http.calls), (b"abcde", 2))

    def test_gives_up(self):
        http = FakeHttp([FakeResp([b"abc"], {"Content-Length": "5"}) for _ in range(dc.DOWNLOAD_RETRY)])
        with self.assertRaises(RuntimeError):
            dc.download_image(http, "u", "r", self.dir, "s_01", "")
        self.assertEqual(http.calls, dc.DOWNLOAD_RETRY)
        self.assertEqual([p for p in self.dir.iterdir() if p.suffix != ".part"], [])

    def test_gzip_length_not_compared(self):
        http = FakeHttp([FakeResp([b"abcde"], {"Content-Length": "3", "Content-Encoding": "gzip"})])
        self.assertEqual(dc.download_image(http, "u", "r", self.dir, "s", "").read_bytes(), b"abcde")

    def test_http_error_not_retried(self):
        http = FakeHttp([FakeResp([], status=404)])
        with self.assertRaises(RuntimeError):
            dc.download_image(http, "u", "r", self.dir, "s", "")
        self.assertEqual(http.calls, 1)


class StoreAndLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(builtins, "print")
        p.start()
        self.addCleanup(p.stop)

    def rows(self, name):
        with open(self.root / name, encoding="utf-8-sig", newline="") as f:
            return list(csv.reader(f))

    def test_store_flat(self):
        st = dc.Store(self.root, "t", "갤", 5)
        p = post()
        self.assertEqual(st.stem(p, "01"), "2026-10-30_123_핫산) 만화 1화_01")
        self.assertEqual(st.post_dir(p, 2), self.root)
        self.assertEqual(st.post_dir(p, 5), self.root / "2026-10-30_123_핫산) 만화 1화")
        self.assertFalse(st.is_done(p, "image"))
        st.mark_done(p, "image")
        st2 = dc.Store(self.root, "t", "갤", 5)
        self.assertTrue(st2.is_done(p, "image"))
        self.assertFalse(st2.is_done(p, "image+c"))

    def test_store_folder_layout_finds_existing_dir(self):
        (self.root / "2026-10-30_123_예전 제목").mkdir()
        (self.root / "2026-10-30_1234_다른 글").mkdir()
        with mock.patch.object(dc, "SAVE_LAYOUT", "folder"):
            st = dc.Store(self.root, "t", "갤")
            self.assertEqual(st.post_dir(post()), self.root / "2026-10-30_123_예전 제목")
            self.assertEqual(st.post_dir(post(no=999, title="새 글")), self.root / "2026-10-30_999_새 글")

    def test_download_log_and_series(self):
        ex = {"links": ["https://x.com/1"], "series_name": "선생전생",
              "series": [dc.SeriesEntry("핫산) 1화", "https://gall.dcinside.com/t/100", "선생전생")]}
        with dc.DownloadLog(self.root, "개념글") as log:
            p = post(extras=ex, title="=제목")
            log.add("이미지", self.root / "a_01.jpg", self.root, p, "link")
            log.add("이미지", self.root / "a_02.jpg", self.root, p, "link")
            self.assertIsNone(log.needs_backfill(123))
        rows = self.rows(dc.LOG_FILE_NAME)
        self.assertEqual(rows[0], dc.DownloadLog.HEADER)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][2], "a_01.jpg")
        self.assertEqual(rows[1][5], "'=제목")
        self.assertEqual((rows[1][12], rows[1][13]), ("https://x.com/1", "선생전생 (1개)"))
        self.assertEqual((rows[2][12], rows[2][13]), ("", ""))
        srows = self.rows(dc.SERIES_FILE_NAME)
        self.assertEqual(srows[1], ["123", "닉(1.2)", "선생전생", "핫산", "핫산) 1화",
                                    "https://gall.dcinside.com/t/100", "100"])

    def test_upgrade_old_file_and_backfill(self):
        old_header = ["저장일시", "종류", "파일명", "작성일시", "글번호", "제목", "작성자", "탭", "말머리", "추천", "글링크"]
        with open(self.root / dc.LOG_FILE_NAME, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([old_header, ["t", "이미지", "a.jpg", "d", "123", "제목", "닉", "개념글", "", "7", "L"]])
        log = dc.DownloadLog(self.root, "개념글")
        self.assertEqual(log.count_blank(), 1)
        self.assertEqual(log.needs_backfill(123), "fill")
        log.backfill(post(extras={"links": ["https://x.com/1"], "series": [], "series_name": ""}), "L", self.root)
        log.close()
        rows = self.rows(dc.LOG_FILE_NAME)
        self.assertEqual(rows[0], dc.DownloadLog.HEADER)
        self.assertEqual(len(rows), 2)
        H = dc.DownloadLog.HEADER
        self.assertEqual((rows[1][H.index("댓글수")], rows[1][H.index("외부링크")], rows[1][H.index("글링크")]),
                         ("3", "https://x.com/1", "L"))
        self.assertEqual(dc.DownloadLog(self.root).count_blank(), 0)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [dc.LOG_FILE_NAME])

    def test_convert_old_series(self):
        H = dc.DownloadLog.HEADER
        row = [""] * len(H)
        row[H.index("글번호")], row[H.index("작성자")], row[H.index("댓글수")] = "123", "닉", "1"
        row[H.index("시리즈")] = "[시리즈] 이름\n· 1화  (https://gall.dcinside.com/t/100)\n· 2화"
        with open(self.root / dc.LOG_FILE_NAME, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([H, row])
        log = dc.DownloadLog(self.root)
        log.convert_old_series()
        self.assertEqual(self.rows(dc.LOG_FILE_NAME)[1][H.index("시리즈")], "이름 (2개)")
        self.assertEqual([r[4] for r in self.rows(dc.SERIES_FILE_NAME)[1:]], ["1화", "2화"])
        backups = [p for p in self.root.iterdir() if "_백업_" in p.name]
        self.assertEqual(len(backups), 1)
        log.convert_old_series()          # 두 번째는 할 일이 없어 백업을 또 만들지 않음
        self.assertEqual(len([p for p in self.root.iterdir() if "_백업_" in p.name]), 1)

    def test_convert_keeps_no_backup_when_series_file_locked(self):
        H = dc.DownloadLog.HEADER
        row = [""] * len(H)
        row[H.index("글번호")] = "123"
        row[H.index("시리즈")] = "[시리즈] 이름\n· 1화"
        with open(self.root / dc.LOG_FILE_NAME, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([H, row])
        log = dc.DownloadLog(self.root)
        with mock.patch.object(dc, "append_csv_rows", side_effect=PermissionError):
            log.convert_old_series()
        self.assertEqual(self.rows(dc.LOG_FILE_NAME)[1][H.index("시리즈")], row[H.index("시리즈")])
        self.assertEqual([p for p in self.root.iterdir() if "_백업_" in p.name], [])

    def test_runlog(self):
        with dc.RunLog(self.root, datetime(2026, 11, 1), [("탭", "개념글")]) as rl:
            rl.post(1, post(), "L", "저장", "이미지 1장")
            rl.finish([("실패", "0개")], [])
        text = rl.path.read_text(encoding="utf-8-sig")
        self.assertIn("[결과]", text)
        self.assertIsNone(rl.f)


class ListingTests(unittest.TestCase):
    def test_first_page_failure_is_recorded(self):
        class BadHttp:
            def get_html(self, *a, **k):
                raise RuntimeError("HTTP 403")

        failures = []
        gal = dc.Gallery("https://gall.dcinside.com/board/lists/?id=t")
        with mock.patch.object(builtins, "print"):
            got = list(dc.iter_range_posts(BadHttp(), gal, {"label": "전체글"}, datetime(2026, 10, 1),
                                           datetime(2026, 10, 31), failures, "2026-10-01", {"pages": 0, "seen": 0}))
        self.assertEqual(got, [])
        self.assertEqual(len(failures), 1)
        self.assertIn("403", failures[0]["reason"])

    def test_plain_tab_listing(self):
        pages = {1: LIST_HTML, 2: "<table></table>"}

        class Http:
            def get_html(self, url, **k):
                return soup(pages[int(url.split("&page=")[1].split("&")[0])])

        gal = dc.Gallery("https://gall.dcinside.com/board/lists/?id=t")
        with mock.patch.object(builtins, "print"):
            got = list(dc.iter_range_posts(Http(), gal, {"label": "전체글"}, datetime(2026, 10, 31),
                                           datetime(2026, 10, 31, 23, 59, 59), [], "2026-10-31", {"pages": 0, "seen": 0}))
        self.assertEqual([p["no"] for p in got], [124])


if __name__ == "__main__":
    unittest.main()
