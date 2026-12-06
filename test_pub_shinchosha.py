"""新潮社（バンチコミックス）のシリーズ一覧のパーサ（ISBN-13の導出・雑誌/記念号の除外・今月以降だけ・最古月の欠け）、
取得URL、失敗時の保持、激減ガードが効くこと、埋め込みへの影響のテスト。ネットワークには出ない。
実ページの構造を真似た手書きの小さな断片だけを使う。"""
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
PUB = "新潮社"
URL = pp.SHINCHO_LIST_URL


def item(bid, title, author="甲／著", date="2026/12/09"):
    return ('<div class="l-col-3">\n    <div class="mod-itemA"><a href="https://www.shinchosha.co.jp/book/%s/">\n'
            '      <div class="mod-itemA__head"><div class="mod-itemA__figure">'
            '<div class="mod-itemA__image"><div class="mod-itemA__thumbnail"><img src="//www.shinchosha.co.jp/x/%s_l.jpg"></div></div>'
            '</div></div>\n      <div class="mod-itemA__main">\n        <h3 class="mod-itemA__title">%s</h3>\n'
            '        <div class="mod-itemA__data"><div class="mod-itemA__dataCell">\n'
            '            <p class="mod-itemA__name">%s</p>\n            <p class="mod-itemA__price">880円</p>\n          </div>\n'
            '          <div class="mod-itemA__dataCell">\n            <p class="mod-date">%s</p>\n          </div></div>\n'
            '        <ul class="mod-itemA__format" data-format-type="60,900"></ul>\n      </div>\n'
            '    <!-- /.mod-itemA --></a></div>\n  </div>\n') % (bid, bid, title, author, date)


def page(*items):
    return ('<html><body><div class="l-row" id="result-list"><p>1 〜 50／全1,480件</p></div>'
            '<div class="l-row type-100 l-each-4">' + "".join(items) + "</div></body></html>")


def isbn_of(bid):
    body = "978410" + bid
    return body + isbnlib.isbn13_check(body)


def old(rid, date, **kw):
    return {"id": rid, "isbn13": None, "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧", "series_title": "旧",
            "author": "", "publisher": PUB, "label": "バンチコミックス", "release_date": date, "source_url": "u", "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class ShinchoParserTest(unittest.TestCase):
    def test_isbn_from_book_id(self):
        self.assertEqual(pp.shincho_isbn13("773014"), "9784107730145")     # 実ページの /book/773014/ の ISBN 978-4-10-773014-5
        self.assertTrue(isbnlib.valid_isbn13(pp.shincho_isbn13("772927")))
        for bad in ("77301", "7730145", "abc123", "", None):
            self.assertIsNone(pp.shincho_isbn13(bad))

    def test_fields(self):
        h = page(item("773021", "ファーストペンギン・レクイエム　1巻", "タダノなつ／著", "2027/02/09"),
                 item("773022", "裏道不動産　2巻", "滝島一統／原作、森本尚司／漫画", "2027/02/09"))
        a, b = pp.parse_shinchosha_series(h)
        self.assertEqual((a["release_date"], a["title_raw"], a["author"], a["isbn13"]),
                         ("2027-02-09", "ファーストペンギン・レクイエム 1巻", "タダノなつ", "9784107730213"))
        self.assertEqual(b["author"], "滝島一統 / 森本尚司")               # 役割（原作・漫画）は名前から外す
        self.assertEqual((a["publisher"], a["label"]), (PUB, "バンチコミックス"))
        self.assertEqual(a["source_url"], "https://www.shinchosha.co.jp/book/773021/")
        self.assertEqual(set(a), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})   # 表紙・価格・紹介文は持たない

    def test_authors_with_roles_and_duplicates(self):
        h = page(item("773019", "それでも、親を愛する子供たち　6巻", "押川剛／原作、鈴木マサカズ／構成、うえのともや／作画"),
                 item("773011", "怪獣自衛隊　25巻", "井上淳哉／著、白土晴一／企画協力"),
                 item("773030", "A&amp;B　1巻", "甲／原作、甲／漫画"))
        r = pp.parse_shinchosha_series(h)
        self.assertEqual(r[0]["author"], "押川剛 / 鈴木マサカズ / うえのともや")
        self.assertEqual(r[1]["author"], "井上淳哉 / 白土晴一")
        self.assertEqual((r[2]["title_raw"], r[2]["author"]), ("A&B 1巻", "甲"))

    def test_magazines_and_anthologies_excluded(self):
        h = page(item("773014", "くらげバンチ13周年記念号", "くらげバンチ編集部／編", "2027/02/09"),
                 item("773040", "別冊バンチ傑作選", "バンチ編集部／編"),
                 item("773041", "短編アンソロジー 1巻", "甲／編"),
                 item("773042", "月刊誌 2027年1月号", "甲／著"),
                 item("773021", "ファーストペンギン・レクイエム　1巻", "タダノなつ／著"))
        self.assertEqual([b["isbn13"] for b in pp.parse_shinchosha_series(h)], [isbn_of("773021")])

    def test_only_excluded_is_empty_list_not_error(self):
        self.assertEqual(pp.parse_shinchosha_series(page(item("773014", "くらげバンチ13周年記念号", "くらげバンチ編集部／編"))), [])

    def test_structure_change_raises(self):
        for h in ("<html></html>", page(), page('<div class="mod-itemA"><a href="https://www.shinchosha.co.jp/book/773021/">x<!-- /.mod-itemA --></a></div>')):
            with self.assertRaises(ValueError):
                pp.parse_shinchosha_series(h)

    def test_today_keeps_this_month_and_later_only(self):
        h = page(item("773021", "A 1巻", date="2027/02/09"), item("773015", "B 1巻", date="2026/12/09"),
                 item("772994", "C 1巻", date="2026/11/09"), item("772984", "D 1巻", date="2026/10/08"))
        r = pp.parse_shinchosha_series(h, today=TODAY)
        self.assertEqual([b["release_date"] for b in r], ["2027-02-09", "2026-12-09"])    # 11月・10月は前回データが残るので読まない
        self.assertEqual(len(pp.parse_shinchosha_series(h)), 4)

    def test_oldest_month_dropped_when_list_does_not_reach_month_start(self):
        # 50件で今月の頭まで届かない（最古が12月）→ その月は欠けている恐れがあるので捨てる（捨てないと月ごとの置き換えで前回の本が消える）
        h = page(item("773021", "A 1巻", date="2027/02/09"), item("773015", "B 1巻", date="2026/12/09"), item("773016", "C 1巻", date="2026/12/20"))
        self.assertEqual([b["title_raw"] for b in pp.parse_shinchosha_series(h, today=TODAY)], ["A 1巻"])

    def test_date_not_zero_padded_and_whitespace(self):
        r = pp.parse_shinchosha_series(page(item("773015", "ドルおじ　#ドールに沼ったおじさんの話\n　5巻", date="2026/1/7")))
        self.assertEqual((r[0]["release_date"], r[0]["title_raw"]), ("2026-01-07", "ドルおじ #ドールに沼ったおじさんの話 5巻"))

    def test_url(self):
        self.assertEqual(URL, "https://www.shinchosha.co.jp/series/bunch/index.html?query=&group=comic&sort=date_desc&count=50")
        self.assertNotIn("/search/", URL)
        self.assertNotIn("detail_search", URL)

    def test_volumes(self):
        cases = {"ガールクラッシュ 6巻": (6, "ガールクラッシュ"), "ひみつ─佐世保事件で妹を喪ったぼくの話─ (上)": (1, "ひみつ─佐世保事件で妹を喪ったぼくの話─"),
                 "ひみつ─佐世保事件で妹を喪ったぼくの話─ (下)": (2, "ひみつ─佐世保事件で妹を喪ったぼくの話─"),
                 "北西鉄道事件─シャーロック・ホームズの未公開事件記録─": (None, "北西鉄道事件─シャーロック・ホームズの未公開事件記録─")}
        for raw, (vol, title) in cases.items():
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, PUB))
            self.assertEqual((v, disp), (vol, title), raw)

    def test_jouge_paren_only_for_shinchosha(self):
        self.assertEqual(pp.volume_hint("何かの話 (上)", "小学館"), "何かの話 (上)")   # 他社の挙動は変えない
        self.assertNotEqual(pp.volume_hint("何かの話 (上)", PUB), "何かの話 (上)")

    def test_noncomic_keeps_comics(self):
        r = pp.parse_shinchosha_series(page(item("772927", "ガールクラッシュ　6巻")))
        self.assertFalse(noncomic.judge(build_backbone._process(r[0]))[0])


class ShinchoBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def shi(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), today=TODAY):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=lambda s: None)
        return m, out, rep

    def good(self):
        return page(item("773021", "ファーストペンギン・レクイエム　1巻", date="2027/02/09"), item("773015", "理解のない夫くん　1巻", date="2027/01/07"),
                    item("772927", "ガールクラッシュ　6巻", date="2026/12/09"), item("772994", "前月の本　1巻", date="2026/11/09"))

    def test_records_and_single_request(self):
        m, out, rep = self.run_({URL: self.good()})
        r = self.shi(out)
        self.assertEqual({b["id"] for b in r}, {isbn_of("773021"), isbn_of("773015"), isbn_of("772927")})   # 11月分は読まない
        b = [x for x in r if x["id"] == isbn_of("772927")][0]
        self.assertEqual((b["series_title"], b["volume"], b["isbn13"], b["release_date"], b["label"]),
                         ("ガールクラッシュ", 6, isbn_of("772927"), "2026-12-09", "バンチコミックス"))
        self.assertEqual(b["isbn10"], isbnlib.isbn13_to_isbn10(isbn_of("772927")))
        self.assertEqual([c for c in m.calls if "shinchosha" in c], [URL])     # 一覧1回だけ・詳細ページは取らない
        self.assertTrue(rep["publishers"][PUB]["ok"])

    def test_past_months_are_kept_from_previous(self):
        prev = [old("p1", "2026-11-09"), old("p2", "2026-10-08")]
        _, out, _ = self.run_({URL: self.good()}, prev=prev)
        self.assertTrue({"p1", "p2"} <= {b["id"] for b in self.shi(out)})

    def test_page_failure_keeps_previous(self):
        prev = [old("a", "2026-12-14"), old("p", "2026-11-02")]
        for pg in (None, "<html></html>", page(item("773014", "くらげバンチ13周年記念号", "くらげバンチ編集部／編"))):
            _, out, rep = self.run_({URL: pg}, prev=prev)
            self.assertEqual({b["id"] for b in self.shi(out)}, {"a", "p"})
            self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_drop_guard_applies(self):
        prev = [old(f"p{i}", f"2026-12-{10 + i:02d}") for i in range(10)]
        pg = page(item("772927", "A　1巻", date="2026/12/09"), item("773005", "B　2巻", date="2026/12/09"), item("773015", "C　1巻", date="2027/01/07"),
                  item("772994", "前月　1巻", date="2026/11/09"))
        _, out, rep = self.run_({URL: pg}, prev=prev)
        ids = {b["id"] for b in self.shi(out)}
        self.assertTrue({f"p{i}" for i in range(10)} <= ids)      # 12月は 10 → 2 件に激減: 前回を保持
        self.assertIn(isbn_of("772927"), ids)                      # 新しく取れた本は追加
        self.assertTrue(any(PUB in w and "激減" in w for w in rep["warnings"]))

    def test_other_publisher_untouched(self):
        _, out, _ = self.run_({URL: self.good()}, prev=[old("x", "2026-12-10", publisher="小学館")])
        self.assertIn("x", {b["id"] for b in out})
        self.assertEqual(len(self.shi(out)), 3)


class ShinchoEmbedTest(unittest.TestCase):
    RULES = es.load_rules()
    NO_OV = {"exclude": [], "exclude_series": [], "include": []}

    def test_label_not_excluded(self):
        b = {"id": isbn_of("772927"), "title": "ガールクラッシュ 6", "series_key": "ガールクラッシュ", "publisher": PUB,
             "label": "バンチコミックス", "release_date": "2026-12-09", "author": "タヤマ碧"}
        self.assertTrue(es.judge(b, None, self.RULES, self.NO_OV)[0])


class ShinchoBuildSiteTest(unittest.TestCase):
    def test_publisher_table(self):
        import build
        self.assertEqual(build.PUBLISHERS["shinchosha"][0], PUB)
        self.assertTrue(build.PUBLISHERS["shinchosha"][1].startswith("https://www.shinchosha.co.jp/series/bunch/"))


if __name__ == "__main__":
    unittest.main()
