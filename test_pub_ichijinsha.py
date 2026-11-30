"""一迅社のパーサ（カレンダー・詳細ページ）、判型による採用、詳細ページの上限と順序、再取得しないこと、
失敗時の保持、埋め込みのレーベル必須ルールのテスト。ネットワークには出ない。手書きの小さな断片だけを使う。"""
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_backbone
import embed_safety as es
import isbnlib
import noncomic
import parse_pub as pp
import pubfetch

TODAY = datetime.date(2026, 11, 30)
PUB = "一迅社"
URL_NOV = pp.ichi_month_url("2026-11")
URL_DEC = pp.ichi_month_url("2026-12")


def isbn_of(code):
    body = "9784" + code
    return body + isbnlib.isbn13_check(body)


def li(code, title, author="嶋二"):
    au = f'<a href="/author/x" class="author">{author}</a>\n' if author else ""
    return (f'<li class="link"><span class="thumb_s"><img src="/img/{code}"></span>\n<div class="link_left">\n'
            f'<h3><a href="/detail/{code}">{title}</a></h3>\n{au}<p class="additional">x</p>\n</div>\n</li>\n')


def cal(*days):
    """days: (日付, [li, ...]) の並び"""
    body = "".join(f'<div class="month" id="month_{d}">{d}</div>\n<ul>\n{"".join(lis)}</ul>\n' for d, lis in days)
    return f'<html><body><div class="months date books">\n{body}</div></body></html>'


def detail(code, fmt, isbn=None, title="題"):
    isbn = isbn or isbn_of(code)
    return (f'<html><body><div class="book detail"><div class="right"><h2>{title}</h2>\n'
            f'<p>ISBN {isbn} ／ {fmt} 定価：869円（税込）　発売日 2026-12-15</p></div></div></body></html>')


def durl(code):
    return pp.ichi_detail_url(code)


def old(rid, date, **kw):
    return {"id": rid, "isbn13": None, "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧", "series_title": "旧",
            "author": "", "publisher": PUB, "label": None, "release_date": date, "source_url": "u", "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class IchiParserTest(unittest.TestCase):
    def test_calendar_fields(self):
        h = cal(("2026-12-15", [li("82510281", "坊ちゃんと若頭さん2")]),
                ("2026-12-16", [li("82510238", "琉球バッカニア(4)", "カミツキレイニー：原作　土井那羽：漫画"),
                                li("82510233", "小説", "月神 サキ：作　アオイ 冬子：絵")]))
        r = pp.parse_ichijinsha_calendar(h, ym="2026-12")
        self.assertEqual([b["ichi_code"] for b in r], ["82510281", "82510238", "82510233"])
        a, b, c = r
        self.assertEqual((a["release_date"], a["title_raw"], a["author"], a.get("roles")), ("2026-12-15", "坊ちゃんと若頭さん2", "嶋二", None))
        self.assertEqual((b["release_date"], b["author"], b["roles"]), ("2026-12-16", "カミツキレイニー / 土井那羽", ["原作", "漫画"]))
        self.assertEqual((c["author"], c["roles"]), ("月神 サキ / アオイ 冬子", ["作", "絵"]))
        self.assertEqual(a["source_url"], durl("82510281"))
        self.assertIsNone(a["isbn13"])
        self.assertIsNone(a["label"])
        self.assertEqual(a["publisher"], PUB)

    def test_ym_filter_and_structure_change(self):
        h = cal(("2026-11-30", [li("1", "A")]), ("2026-12-01", [li("2", "B")]))
        self.assertEqual([b["ichi_code"] for b in pp.parse_ichijinsha_calendar(h, ym="2026-12")], ["2"])
        with self.assertRaises(ValueError):
            pp.parse_ichijinsha_calendar("<html></html>")

    def test_authors_halfwidth_colon_dedupe_no_author(self):
        names, roles = pp._ichi_authors("さっちゃん：漫画　紫藤 むらさき:キャラクターデザイン　さっちゃん：原作")
        self.assertEqual((names, roles), (["さっちゃん", "紫藤 むらさき"], ["漫画", "キャラクターデザイン"]))
        r = pp.parse_ichijinsha_calendar(cal(("2026-12-15", [li("9", "A", author="")])))
        self.assertEqual(r[0]["author"], "")

    def test_volumes(self):
        cases = {"琉球バッカニア(4)": (4, "琉球バッカニア"), "超深宇宙より愛をこめて（3）": (3, "超深宇宙より愛をこめて"),
                 "坊ちゃんと若頭さん2": (2, "坊ちゃんと若頭さん"), "尽くします。１４": (14, "尽くします。"),
                 "お父さん（12）特装版": (12, "お父さん"), "魔女らしいですよ？４ 小冊子付特装版": (4, "魔女らしいですよ?"),
                 "虫かぶり姫 12巻": (12, "虫かぶり姫"), "魔力0で最強の大賢者 ～それは魔法ではない、物理だ！～ (13)": (13, "魔力0で最強の大賢者 ~それは魔法ではない、物理だ!"),
                 "ハロー、ルーミーラブ": (None, "ハロー、ルーミーラブ")}
        for raw, (vol, title) in cases.items():
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, PUB))
            self.assertEqual((v, disp), (vol, title), raw)
        self.assertIn("特装版", pp.parse_title(pp.volume_hint("お父さん（12）特装版", PUB))[3])

    def test_glued_volume_only_for_ichijinsha(self):
        self.assertEqual(pp.volume_hint("坊ちゃん2", "小学館"), "坊ちゃん2")
        self.assertEqual(pp.volume_hint("坊ちゃん2", PUB), "坊ちゃん 2")

    def test_detail_parser(self):
        d = pp.parse_ichijinsha_detail(detail("82510281", "B6版"))
        self.assertEqual(d, {"isbn13": isbn_of("82510281"), "format": "B6版"})
        self.assertEqual(pp.parse_ichijinsha_detail(detail("82510233", "四六版"))["format"], "四六版")
        self.assertEqual(pp.parse_ichijinsha_detail(detail("82510300", "B5横版"))["format"], "B5横版")
        self.assertEqual(pp.parse_ichijinsha_detail(detail("82510300", "文庫版"))["format"], "文庫版")
        self.assertEqual(pp.parse_ichijinsha_detail("<html></html>"), {"isbn13": None, "format": None})
        bad = pp.parse_ichijinsha_detail(detail("82510281", "B6版", isbn="9784825102812"))   # チェックディジット違い
        self.assertEqual(bad, {"isbn13": None, "format": "B6版"})

    def test_inclusion_rule(self):
        self.assertEqual(pp.ichi_is_comic("B6版", ["漫画", "原作"]), (True, False))
        self.assertEqual(pp.ichi_is_comic("B6版", None), (True, False))
        self.assertEqual(pp.ichi_is_comic("四六版", ["作", "絵"]), (False, False))
        self.assertEqual(pp.ichi_is_comic("文庫版", None), (False, False))
        self.assertEqual(pp.ichi_is_comic("B5横版", None), (False, False))
        self.assertEqual(pp.ichi_is_comic("B6版", ["作", "絵"]), (False, True))   # 食い違い: 外して警告
        self.assertEqual(pp.ichi_is_comic("B6版", ["作"]), (True, False))          # 「作」だけなら小説とはしない
        self.assertEqual(pp.ichi_is_comic(None, None), (False, False))

    def test_noncomic_keeps_comics(self):
        r = pp.parse_ichijinsha_calendar(cal(("2026-12-15", [li("1", "A(2)", "甲：原作　乙：漫画")])))
        self.assertFalse(noncomic.judge(build_backbone._process(r[0]))[0])


class IchiBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch
        self._max = build_backbone.MAX_ICHI_DETAILS

    def tearDown(self):
        pubfetch.fetch = self._fetch
        build_backbone.MAX_ICHI_DETAILS = self._max

    def ichi(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), fmts=None, today=TODAY):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=lambda s: None, ichi_formats=fmts)
        return m, out, rep

    def details(self, m):
        return [c for c in m.calls if c.startswith(pp.ICHI_BASE + "/detail/")]

    def test_b6_included_others_excluded_with_state(self):
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "坊ちゃんと若頭さん2", "嶋二"), li("82510233", "小説", "甲：作　乙：絵"),
                                              li("82510300", "画集", "編集部"), li("82510301", "文庫", "丙")])),
                 durl("82510281"): detail("82510281", "B6版"), durl("82510233"): detail("82510233", "四六版"),
                 durl("82510300"): detail("82510300", "B5横版"), durl("82510301"): detail("82510301", "文庫版")}
        fmts = {}
        m, out, rep = self.run_(pages, fmts=fmts)
        r = self.ichi(out)
        self.assertEqual([b["id"] for b in r], [isbn_of("82510281")])
        b = r[0]
        self.assertEqual((b["series_title"], b["volume"], b["isbn13"], b["ichi_code"]), ("坊ちゃんと若頭さん", 2, isbn_of("82510281"), "82510281"))
        self.assertIsNone(b["label"])
        self.assertEqual(b["source_url"], durl("82510281"))
        self.assertEqual(b["isbn10"], isbnlib.isbn13_to_isbn10(isbn_of("82510281")))
        self.assertEqual(fmts, {"82510233": "四六版", "82510300": "B5横版", "82510301": "文庫版"})
        self.assertEqual(rep["ichi_details"], 4)
        self.assertEqual(m.calls.count(URL_DEC), 1)
        self.assertEqual(m.calls.count(URL_NOV), 1)

    def test_b6_with_author_roles_sakuga_treated_as_novel_and_warned(self):
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "B6なのに小説", "甲：作　乙：絵")])), durl("82510281"): detail("82510281", "B6版")}
        fmts = {}
        _, out, rep = self.run_(pages, fmts=fmts)
        self.assertEqual(self.ichi(out), [])
        self.assertTrue(any("作+絵" in w for w in rep["warnings"]))
        self.assertEqual(fmts, {"82510281": "B6版"})   # 判型は覚える（取り直さない）

    def test_unknown_format_is_pending_not_published_and_retried(self):
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "A2")])), durl("82510281"): "<html>ISBN だけ</html>"}
        fmts = {}
        m, out, rep = self.run_(pages, fmts=fmts)
        self.assertEqual(self.ichi(out), [])
        self.assertEqual(fmts, {})
        self.assertTrue(any("判型" in w for w in rep["warnings"]))
        pages[durl("82510281")] = detail("82510281", "B6版")      # 翌日は読める
        m2, out2, _ = self.run_(pages, prev=out, fmts=fmts)
        self.assertEqual([b["id"] for b in self.ichi(out2)], [isbn_of("82510281")])
        self.assertEqual(self.details(m2), [durl("82510281")])
        # 詳細ページの取得自体が失敗(None)でも載せない
        pages[durl("82510281")] = None
        _, out3, _ = self.run_(pages, fmts={})
        self.assertEqual(self.ichi(out3), [])

    def test_cap_and_nearest_first(self):
        build_backbone.MAX_ICHI_DETAILS = 3
        codes = ["82510010", "82510011", "82510012", "82510013", "82510014"]
        pages = {URL_DEC: cal(("2026-12-20", [li(codes[3], "D"), li(codes[4], "E")]),
                              ("2026-12-02", [li(codes[1], "B")]), ("2026-12-01", [li(codes[0], "A")]),
                              ("2026-12-10", [li(codes[2], "C")])),
                 URL_NOV: cal(("2026-11-10", [li("82510999", "過去")]))}
        for c in codes + ["82510999"]:
            pages[durl(c)] = detail(c, "B6版")
        m, out, rep = self.run_(pages)
        # 今日(11/30)以降を近い順 → 12/01, 12/02, 12/10 の3件。12/20 の2件と今月の過去分は取らない
        self.assertEqual(self.details(m), [durl(codes[0]), durl(codes[1]), durl(codes[2])])
        self.assertEqual(rep["ichi_details"], 3)
        self.assertEqual(sorted(b["ichi_code"] for b in self.ichi(out)), sorted(codes[:3]))   # 未確認の分は載せない

    def test_past_days_of_this_month_come_after_upcoming(self):
        build_backbone.MAX_ICHI_DETAILS = 2
        pages = {URL_NOV: cal(("2026-11-10", [li("82510501", "過去")]), ("2026-11-30", [li("82510502", "今日")])),
                 URL_DEC: cal(("2026-12-02", [li("82510503", "先")]))}
        m, _, _ = self.run_(pages)
        self.assertEqual(self.details(m), [durl("82510502"), durl("82510503")])

    def test_no_refetch_for_known_codes(self):
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "坊ちゃんと若頭さん2"), li("82510233", "小説", "甲：作　乙：絵")])),
                 durl("82510281"): detail("82510281", "B6版"), durl("82510233"): detail("82510233", "四六版")}
        fmts = {}
        _, out1, _ = self.run_(pages, fmts=fmts)
        m, out2, rep = self.run_({URL_DEC: pages[URL_DEC]}, prev=out1, fmts=fmts)   # 詳細ページは今回出ない
        self.assertEqual(self.details(m), [])                # 採用分は前回レコードから、除外分は状態ファイルから
        self.assertEqual(rep["ichi_details"], 0)
        self.assertEqual([b["id"] for b in self.ichi(out2)], [isbn_of("82510281")])

    def test_state_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ichijinsha_formats.json"
            build_backbone.dump_ichi_formats(p, {})
            self.assertFalse(p.exists())                      # 空で未作成なら作らない
            build_backbone.dump_ichi_formats(p, {"82510300": "B5横版", "82510233": "四六版"})
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"82510233": "四六版", "82510300": "B5横版"})
            self.assertEqual(build_backbone.load_ichi_formats(p), {"82510233": "四六版", "82510300": "B5横版"})
            self.assertEqual(build_backbone.load_ichi_formats(Path(d) / "none.json"), {})
            p.write_text("[broken", encoding="utf-8")
            self.assertEqual(build_backbone.load_ichi_formats(p), {})

    def test_provisional_id_when_isbn_unreadable_then_replaced(self):
        h = detail("82510281", "B6版", isbn="9784825102812")      # ISBNが不正でも判型B6なら載せる（仮ID）
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "A2")])), durl("82510281"): h}
        _, out, _ = self.run_(pages)
        self.assertEqual([b["id"] for b in self.ichi(out)], ["ichi:82510281"])
        self.assertIsNone(self.ichi(out)[0]["isbn13"])

    def test_isbn_code_mismatch_warns(self):
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "A2")])), durl("82510281"): detail("82510281", "B6版", isbn=isbn_of("82510282"))}
        _, _, rep = self.run_(pages)
        self.assertTrue(any("対応しません" in w for w in rep["warnings"]))

    def test_page_failure_keeps_previous(self):
        prev = [old("ichi:a", "2026-12-14", ichi_code="a"), old("ichi:p", "2026-11-02", ichi_code="p")]
        for page in (None, "<html></html>"):
            _, out, rep = self.run_({URL_NOV: page, URL_DEC: page}, prev=prev)
            self.assertEqual({b["id"] for b in self.ichi(out)}, {"ichi:a", "ichi:p"})
            self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_next_month_missing_keeps_that_month(self):
        # 今月は取れ、来月が 404 のとき: 来月の前回分は残り、今月は置き換わる
        prev = [old("ichi:n", "2026-12-14", ichi_code="n"), old("ichi:c", "2026-11-30", ichi_code="c")]
        pages = {URL_NOV: cal(("2026-11-30", [li("82510601", "今日2")])), URL_DEC: None, durl("82510601"): detail("82510601", "B6版")}
        _, out, rep = self.run_(pages, prev=prev)
        ids = {b["id"] for b in self.ichi(out)}
        self.assertEqual(ids, {"ichi:n", isbn_of("82510601")})
        self.assertTrue(rep["publishers"][PUB]["ok"])
        self.assertTrue(any(PUB in w and "一部のページが失敗" in w for w in rep["warnings"]))

    def test_provisional_replaced_by_isbn_record(self):
        prev = [old("ichi:82510281", "2026-12-15", ichi_code="82510281")]
        pages = {URL_DEC: cal(("2026-12-15", [li("82510281", "A2")])), durl("82510281"): detail("82510281", "B6版")}
        _, out, _ = self.run_(pages, prev=prev)
        self.assertEqual([b["id"] for b in self.ichi(out)], [isbn_of("82510281")])

    def test_other_publisher_untouched(self):
        _, out, _ = self.run_({URL_DEC: cal(("2026-12-15", [li("82510281", "A2")])), durl("82510281"): detail("82510281", "B6版")},
                              prev=[old("x", "2026-12-10", publisher="小学館")])
        self.assertIn("x", {b["id"] for b in out})
        self.assertEqual(len(self.ichi(out)), 1)


class IchiEmbedTest(unittest.TestCase):
    RULES = es.load_rules()
    NO_OV = {"exclude": [], "exclude_series": [], "include": []}

    def book(self, **kw):
        b = {"id": "9784825102811", "title": "坊ちゃんと若頭さん 2", "series_key": "坊ちゃんと若頭さん", "publisher": PUB, "label": None,
             "release_date": "2026-12-15", "author": "嶋二"}
        b.update(kw)
        return b

    def test_rule_loaded_and_defaults(self):
        self.assertIn(PUB, self.RULES["require_label_publishers"])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text('{"ng_labels": [], "ng_keywords": []}', encoding="utf-8")
            self.assertEqual(es.load_rules(p)["require_label_publishers"], [])

    def test_no_label_excluded(self):
        for item in (None, {"title": "坊ちゃんと若頭さん2"}, {"title": "坊ちゃんと若頭さん(2)"}):
            show, cover, reason = es.judge(self.book(), item, self.RULES, self.NO_OV)
            self.assertFalse(show)
            self.assertIn("レーベル不明（一迅社）", reason)

    def test_gateau_excluded(self):
        show, _, reason = es.judge(self.book(), {"title": "坊ちゃんと若頭さん2 (gateauコミックス)"}, self.RULES, self.NO_OV)
        self.assertFalse(show)
        self.assertIn("NGレーベル", reason)

    def test_yuri_label_shown(self):
        self.assertEqual(es.judge(self.book(), {"title": "百合の本(2) (百合姫コミックス)"}, self.RULES, self.NO_OV)[:2], (True, True))

    def test_include_override_beats_label_requirement(self):
        ov = dict(self.NO_OV, include=[{"id": "9784825102811"}])
        self.assertTrue(es.judge(self.book(), None, self.RULES, ov)[0])

    def test_other_publishers_without_label_still_shown(self):
        self.assertTrue(es.judge(self.book(publisher="小学館"), None, self.RULES, self.NO_OV)[0])


if __name__ == "__main__":
    unittest.main()
