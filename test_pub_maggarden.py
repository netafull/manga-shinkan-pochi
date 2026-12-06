"""マッグガーデンのカレンダーのパーサ（コミックス欄だけ・電子専売の除外・日付・ISBN）、取得する月、失敗時の保持、
激減ガードが効くこと、埋め込みの追加キーワードのテスト。ネットワークには出ない。実ページの構造を真似た手書きの小さな断片だけを使う。"""
import datetime
import sys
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

TODAY = datetime.date(2026, 12, 6)
PUB = "マッグガーデン"
URL_DEC = pp.mag_month_url("2026-12")
URL_JAN = pp.mag_month_url("2027-01")


def isbn_of(n):
    body = "97848000" + f"{n:04d}"
    return body + isbnlib.isbn13_check(body)


def art(n, title, author="安村洋平", isbn=True, aid=16000):
    if isbn:
        meta = ('B6判 836円（税込）　<br class="onlySP">■ISBNコード10：4800018463　<br class="onlySP">'
                f'■ISBNコード13：{isbn_of(n) if isbn is True else isbn}')
    else:
        meta = "電子専売"
    return (f'<article class="tabBox1list__content"><div class="tabBox1list__contentBottom"><div class="inner">'
            f'<div class="leftside"><a href="https://www.mag-garden.co.jp/comics/{aid + n}/"><div class="trim"><img src="x.jpg" alt="{title}"></div></a></div>'
            f'<div class="rightside"><div class="tagarea">\n</div><a class="textlink" href="https://www.mag-garden.co.jp/comics/{aid + n}/">'
            f'<h3 class="name">{title}</h3>\n<p class="writer">{author}</p>\n<p>\n{meta}\n</p></a></div></div></div></article>\n')


def box(tab, *days):
    """days: (見出しの日付 '2026.12.10', [article, ...])。空なら「該当作品はございません」"""
    if not days:
        inner = '<p style="text-align: center;">該当作品はございません。</p>'
    else:
        inner = "".join(f'<h2 class="calendartitle">\n{d}<span class="week">木</span></h2>\n{"".join(a)}' for d, a in days)
    return f'<div id="tabBox{tab}" class="hidden"><div class="listblock">{inner}</div></div>\n'


def page(comics=(), books=(), mags=()):
    allbox = box(1, *(list(comics) + list(books)))
    return ('<html><body><main class="calendar"><div id="tabBoxes">' + allbox + box(2, *comics) + box(4, *books) + box(5, *mags)
            + "</div></main></body></html>")


def old(rid, date, **kw):
    return {"id": rid, "isbn13": None, "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧", "series_title": "旧",
            "author": "", "publisher": PUB, "label": None, "release_date": date, "source_url": "u", "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class MagParserTest(unittest.TestCase):
    def test_fields_and_date_formats(self):
        h = page([("2026.12.10", [art(1, "迷宮ブラックカンパニー 15"), art(2, "敵の令嬢 THE COMIC 2", "A／B／C／A")]),
                  ("2027.1.8", [art(3, "ゴリアンの純情な純愛", "菅辺吾郎")])])
        r = pp.parse_maggarden_calendar(h)
        self.assertEqual(len(r), 3)
        a, b, c = r
        self.assertEqual((a["release_date"], a["title_raw"], a["author"], a["isbn13"]), ("2026-12-10", "迷宮ブラックカンパニー 15", "安村洋平", isbn_of(1)))
        self.assertEqual(b["author"], "A / B / C")                       # 「／」区切り・重複は1回
        self.assertEqual(c["release_date"], "2027-01-08")                # 月日がゼロ詰めでない
        self.assertEqual(a["source_url"], "https://www.mag-garden.co.jp/comics/16001/")
        self.assertEqual(a["publisher"], PUB)
        self.assertIsNone(a["label"])
        self.assertNotIn("roles", a)

    def test_only_comics_tab_is_read(self):
        h = page(comics=[("2026.12.10", [art(1, "漫画 1")])], books=[("2026.12.10", [art(2, "小説 2")])])
        r = pp.parse_maggarden_calendar(h)
        self.assertEqual([b["title_raw"] for b in r], ["漫画 1"])        # 全て欄・書籍欄の小説は拾わない

    def test_electronic_only_without_isbn_skipped(self):
        h = page([("2026.12.15", [art(1, "紙 1"), art(2, "電子のみ 2", isbn=False)])])
        self.assertEqual([b["title_raw"] for b in pp.parse_maggarden_calendar(h)], ["紙 1"])

    def test_invalid_isbn_skipped(self):
        h = page([("2026.12.15", [art(1, "不正 1", isbn="9784800018466")])])   # チェックディジット違い
        self.assertEqual(pp.parse_maggarden_calendar(h), [])

    def test_ym_filter(self):
        h = page([("2026.11.30", [art(1, "A 1")]), ("2026.12.01", [art(2, "B 2")])])
        self.assertEqual([b["title_raw"] for b in pp.parse_maggarden_calendar(h, ym="2026-12")], ["B 2"])

    def test_empty_comics_tab_is_empty_list_and_structure_change_raises(self):
        self.assertEqual(pp.parse_maggarden_calendar(page()), [])
        with self.assertRaises(ValueError):
            pp.parse_maggarden_calendar("<html></html>")

    def test_entities_and_whitespace_in_title(self):
        h = page([("2026.12.10", [art(1, "A&amp;B  ～副題～\n C 3", "甲&amp;乙")])])
        b = pp.parse_maggarden_calendar(h)[0]
        self.assertEqual((b["title_raw"], b["author"]), ("A&B ～副題～ C 3", "甲&乙"))

    def test_months_and_url(self):
        self.assertEqual(pp.mag_months(TODAY), ["2026-12", "2027-01"])
        self.assertEqual(URL_DEC, "https://www.mag-garden.co.jp/calendar/?years=2026&month=12")
        self.assertEqual(URL_JAN, "https://www.mag-garden.co.jp/calendar/?years=2027&month=01")

    def test_volumes(self):
        cases = {"迷宮ブラックカンパニー 15": (15, "迷宮ブラックカンパニー"), "魔術師の杖 THE COMIC 2": (2, "魔術師の杖 THE COMIC"),
                 "無能と呼ばれた『精霊たらし』 ～実は異能で～＠COMIC 9": (9, "無能と呼ばれた『精霊たらし』 ~実は異能で~@COMIC"),
                 "ゴリアンの純情な純愛": (None, "ゴリアンの純情な純愛")}
        for raw, (vol, title) in cases.items():
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, PUB))
            self.assertEqual((v, disp), (vol, title), raw)

    def test_noncomic_keeps_comics(self):
        r = pp.parse_maggarden_calendar(page([("2026.12.10", [art(1, "迷宮ブラックカンパニー 15")])]))
        self.assertFalse(noncomic.judge(build_backbone._process(r[0]))[0])


class MagBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def mag(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), today=TODAY):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=lambda s: None)
        return m, out, rep

    def test_records_and_requests(self):
        pages = {URL_DEC: page([("2026.12.10", [art(1, "迷宮ブラックカンパニー 15")])]),
                 URL_JAN: page([("2027.1.8", [art(2, "空賊ハックと蒸気の姫 7")])])}
        m, out, rep = self.run_(pages)
        r = self.mag(out)
        self.assertEqual({b["id"] for b in r}, {isbn_of(1), isbn_of(2)})
        b = [x for x in r if x["id"] == isbn_of(1)][0]
        self.assertEqual((b["series_title"], b["volume"], b["isbn13"], b["release_date"]), ("迷宮ブラックカンパニー", 15, isbn_of(1), "2026-12-10"))
        self.assertEqual(b["isbn10"], isbnlib.isbn13_to_isbn10(isbn_of(1)))
        self.assertEqual(b["author"], "安村洋平")
        self.assertEqual([c for c in m.calls if "mag-garden" in c], [URL_DEC, URL_JAN])   # 各1回・詳細ページは取らない
        self.assertTrue(rep["publishers"][PUB]["ok"])

    def test_page_failure_keeps_previous(self):
        prev = [old("a", "2026-12-14"), old("p", "2026-11-02")]
        for pg in (None, "<html></html>", page()):
            _, out, rep = self.run_({URL_DEC: pg, URL_JAN: pg}, prev=prev)
            self.assertEqual({b["id"] for b in self.mag(out)}, {"a", "p"})
            self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_next_month_missing_keeps_that_month(self):
        prev = [old("n", "2027-01-14"), old("c", "2026-12-20")]
        pages = {URL_DEC: page([("2026.12.10", [art(1, "A 1")])]), URL_JAN: None}
        _, out, rep = self.run_(pages, prev=prev)
        # 12月は取れたので置き換わり(c は消える)、1月は取れなかったので前回(n)を保持
        self.assertEqual({b["id"] for b in self.mag(out)}, {"n", isbn_of(1)})
        self.assertTrue(any(PUB in w and "一部のページが失敗" in w for w in rep["warnings"]))

    def test_drop_guard_applies(self):
        prev = [old(f"p{i}", f"2026-12-{10 + i:02d}") for i in range(10)]
        pages = {URL_DEC: page([("2026.12.10", [art(1, "A 1"), art(2, "B 2")])]), URL_JAN: page([("2027.1.8", [art(3, "C 3")])])}
        _, out, rep = self.run_(pages, prev=prev)
        ids = {b["id"] for b in self.mag(out)}
        self.assertTrue({f"p{i}" for i in range(10)} <= ids)      # 12月は 10 → 2 件に激減: 前回を保持
        self.assertIn(isbn_of(1), ids)                              # 新しく取れた本は追加
        self.assertTrue(any(PUB in w and "激減" in w for w in rep["warnings"]))

    def test_other_publisher_untouched(self):
        _, out, _ = self.run_({URL_DEC: page([("2026.12.10", [art(1, "A 1")])])}, prev=[old("x", "2026-12-10", publisher="小学館")])
        self.assertIn("x", {b["id"] for b in out})
        self.assertEqual(len(self.mag(out)), 1)


class MagEmbedTest(unittest.TestCase):
    RULES = es.load_rules()
    NO_OV = {"exclude": [], "exclude_series": [], "include": []}

    def book(self, title):
        return {"id": "9784800018380", "title": title, "series_key": title, "publisher": PUB, "label": None,
                "release_date": "2026-12-15", "author": "甲"}

    def test_added_keywords_exclude(self):
        for t in ("貞操逆転世界で成り上がりを目指して男騎士になった僕は、ヤリモク女たちに身体を狙われまくる 2", "貞操逆転の世界 1", "ヤリモクの話 1"):
            show, _, _reason = es.judge(self.book(t), None, self.RULES, self.NO_OV)
            self.assertFalse(show, t)

    def test_normal_title_shown_without_label(self):
        self.assertTrue(es.judge(self.book("迷宮ブラックカンパニー 15"), None, self.RULES, self.NO_OV)[0])


if __name__ == "__main__":
    unittest.main()
