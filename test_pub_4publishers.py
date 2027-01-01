"""TOブックス・リイド社・日本文芸社・実業之日本社（2026-12-27 追加）のパーサ、取得URLと回数、詳細ページの上限と引き継ぎ、
失敗時の保持、除外の規則、403/429 での停止、埋め込みのNG、ビルドに出ることのテスト。
ネットワークには出ない。fixtures/{tobooks,leed,nihonbungeisha,jitsugyo}/ は実ページ（2026-12-21・12-27取得）から必要な部分だけを残した抜粋
（表紙画像・価格・紹介文は入れていない）。"""
import datetime
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "scripts"))
import build
import build_backbone
import embed_safety as es
import isbnlib
import parse_pub as pp
import pubfetch

FIX = ROOT / "fixtures"
TODAY = datetime.date(2027, 1, 5)   # 今月=2027-01・来月=2027-02（fixtures の月）
NO_OV = {"exclude": [], "exclude_series": [], "include": []}


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


def isbn(prefix, i):
    first12 = f"{prefix}{i:0{12 - len(prefix)}d}"
    return first12 + isbnlib.isbn13_check(first12)


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class RunBase(unittest.TestCase):
    PUB = None

    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def run_(self, pages, prev=(), today=TODAY):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=lambda s: None)
        return m, [b for b in out if b["publisher"] == self.PUB], rep, out

    def old(self, i, date, prefix, **kw):
        return {"id": isbn(prefix, i), "isbn13": isbn(prefix, i), "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧",
                "series_title": "旧", "author": "", "publisher": self.PUB, "label": None, "release_date": date,
                "source_url": "https://example.invalid/", "editions": [], **kw}


# ---------- TOブックス ----------
def tob_page(*items, has_next=False):
    """items: (contents id, 題名, ISBN, 発売日 YYYY年MM月DD日, 判型)"""
    lis = "".join(
        f'<li><a class="search_ul_a opac" href="https://tobooks.jp/contents/{c}"><div class="search_ul_text">'
        f'<div class="search_ul_tags"><p class="search_ul_tag1 cat02">少年マンガ</p><p class="search_ul_tag2 cat15">LEVINコミックス</p></div>'
        f'<h2 class="search_ul_ttl">{t}</h2><div class="search_ul_author"><p>作者A</p></div>'
        f'<div class="search_ul_data"><p><b>発売日：</b>{d}</p><p><b>ISBN：</b>{i}</p><p><b>判型：</b>{f}</p></div></div></a></li>'
        for c, t, i, d, f in items)
    nxt = '<a href="x&amp;page=2" rel="next" class="pager_chunk_link">»</a>' if has_next else ""
    return f'<ul id="search_ul" class="mb70">{lis}</ul><div class="pagination-container">{nxt}</div>'


class TOBooksParserTest(unittest.TestCase):
    def test_january_fixture(self):
        h = fx("tobooks/list_2027-01.html")
        r = pp.parse_tobooks_list(h, ym="2027-01")
        self.assertEqual(len(r), 14)   # 20件のうち、電子書店限定版3件・スペシャルプライスパック3件を除く
        self.assertTrue(pp.tob_has_next(h))
        titles = [b["title_raw"] for b in r]
        self.assertFalse(any("限定" in t or "パック" in t for t in titles))
        self.assertEqual(len({b["isbn13"] for b in r}), 14)
        b = [x for x in r if x["isbn13"] == "9784868542568"][0]
        self.assertEqual((b["release_date"], b["label"], b["author"], b["publisher"], b["source_url"]),
                         ("2027-01-15", "LEVINコミックス", "江戸屋ぽち / 炎頭 / KeG", "TOブックス", "https://tobooks.jp/contents/23206"))
        self.assertEqual(set(b), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})

    def test_february_fixture_last_page(self):
        h = fx("tobooks/list_2027-02.html")
        self.assertEqual(len(pp.parse_tobooks_list(h, ym="2027-02")), 14)   # 19件のうち電子書店限定版5件を除く
        self.assertFalse(pp.tob_has_next(h))
        self.assertEqual(pp.parse_tobooks_list(h, ym="2027-01"), [])

    def test_ebook_only_variant_and_pack_and_duplicates(self):
        h = tob_page(("1", "作品@COMIC 第4巻", isbn("978486854", 1), "2027年01月10日", "B6判"),
                     ("2", "作品@COMIC 第4巻【シーモア限定描き下ろしマンガ付き】", isbn("978486854", 1), "2027年01月10日", ""),
                     ("3", "作品@COMIC 第4巻【Renta!限定描き下ろしマンガ付き】", isbn("978486854", 2), "2027年01月10日", ""),
                     ("4", "作品@COMIC スペシャルプライスパック（1～3巻）", isbn("978486854", 3), "2027年01月10日", "B6判"),
                     ("5", "別作品@COMIC 第1巻", isbn("978486854", 4), "2027年01月10日", ""),        # 判型がまだ空でも紙の本として載せる
                     ("6", "別作品@COMIC 第1巻", isbn("978486854", 4), "2027年01月10日", "B6判"),     # 同じISBNは1件
                     ("7", "壊れ@COMIC 第1巻", "9784868540000", "2027年01月10日", "B6判"))              # チェックディジット違い
        self.assertEqual([b["source_url"][-1] for b in pp.parse_tobooks_list(h)], ["1", "5"])

    def test_structure_change_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_tobooks_list("<html>メンテナンス中</html>")
        self.assertEqual(pp.parse_tobooks_list('<ul id="search_ul"></ul>'), [])

    def test_urls(self):
        self.assertEqual(pp.tob_month_url("2027-02"),
                         "https://tobooks.jp/contents?sp%5Bcomic%5D=1&release_date_from=2027-02-01&release_date_to=2027-02-28"
                         "&status%5Bpreorder%5D=1&status%5Bavailable%5D=1")
        self.assertTrue(pp.tob_month_url("2027-01", 2).endswith("release_date_to=2027-01-31&status%5Bpreorder%5D=1&status%5Bavailable%5D=1&page=2"))
        self.assertEqual(pp.tob_months(datetime.date(2026, 12, 27)), ["2026-12", "2027-01"])

    def test_volumes(self):
        for raw, vol, title in (("あくまで怠惰な悪役貴族@COMIC 第3巻", 3, "あくまで怠惰な悪役貴族@COMIC"),
                                ("紅の魔術師に全てを注ぎます。好き。@COMIC 第3巻～聖女の力を軽く見積もられ婚約破棄されました。後悔しても知りません～", 3,
                                 "紅の魔術師に全てを注ぎます。好き。@COMIC"),
                                ("今日も絵に描いた餅が美味い@COMIC 第15巻", 15, "今日も絵に描いた餅が美味い@COMIC")):
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, pp.TOB_PUB))
            self.assertEqual((v, disp), (vol, title), raw)


class TOBooksRunTest(RunBase):
    PUB = "TOブックス"
    JAN1, JAN2, FEB = pp.tob_month_url("2027-01"), pp.tob_month_url("2027-01", 2), pp.tob_month_url("2027-02")

    def pages(self):
        return {self.JAN1: fx("tobooks/list_2027-01.html"),
                self.JAN2: tob_page(("9", "二頁目@COMIC 第2巻", isbn("978486854", 9), "2027年01月25日", "B6判")),
                self.FEB: fx("tobooks/list_2027-02.html")}

    def test_months_pages_and_no_details(self):
        m, o, rep, _ = self.run_(self.pages())
        tob = [c for c in m.calls if "tobooks.jp" in c]
        self.assertEqual(tob, [self.JAN1, self.JAN2, self.FEB])   # 次のページがある月だけ2ページ目。詳細ページは取らない
        self.assertEqual(len(o), 14 + 1 + 14)
        self.assertTrue(rep["publishers"][self.PUB]["ok"])
        b = [x for x in o if x["isbn13"] == "9784868542452"][0]
        self.assertEqual((b["volume"], b["series_title"]), (3, "紅の魔術師に全てを注ぎます。好き。@COMIC"))
        self.assertEqual(b["isbn10"], isbnlib.isbn13_to_isbn10("9784868542452"))

    def test_failed_second_page_keeps_previous_for_that_month(self):
        pg = self.pages()
        pg[self.JAN2] = None
        prev = [self.old(1, "2027-01-20", "978486855"), self.old(2, "2027-02-20", "978486855")]
        m, o, rep, _ = self.run_(pg, prev=prev)
        ids = {b["id"] for b in o}
        self.assertIn(isbn("978486855", 1), ids)          # 1月は前回のまま
        self.assertNotIn("9784868542568", ids)            # 1月の1ページ目の本も入れない（月の一部だけで置き換えない）
        self.assertNotIn(isbn("978486855", 2), ids)       # 2月は成功したので置き換え
        self.assertIn("9784868542971", ids)
        self.assertTrue(any("TOブックス" in w and "取得失敗" in w for w in rep["warnings"]))

    def test_page_cap(self):
        pg = {self.JAN1: tob_page(("1", "a 1", isbn("978486854", 1), "2027年01月10日", "B6判"), has_next=True),
              self.JAN2: tob_page(("2", "b 1", isbn("978486854", 2), "2027年01月10日", "B6判"), has_next=True),
              pp.tob_month_url("2027-01", 3): tob_page(("3", "c 1", isbn("978486854", 3), "2027年01月10日", "B6判"), has_next=True),
              self.FEB: fx("tobooks/list_2027-02.html")}
        m, o, rep, _ = self.run_(pg)
        self.assertEqual(len([c for c in m.calls if "2027-01-01" in c]), pp.TOB_MAX_PAGES)
        self.assertFalse(any(b["release_date"].startswith("2027-01") for b in o))
        self.assertTrue(any("最大ページ数" in w for w in rep["warnings"]))


# ---------- リイド社 ----------
class LeedTest(RunBase):
    PUB = "リイド社"

    def test_parse_newbooks(self):
        r = pp.parse_leed_list(fx("leed/newbooks.html"))
        self.assertEqual(len(r), 21)   # 24件のうち雑誌2件・ムック1件を除く
        self.assertFalse(any("コミック乱" in b["title_raw"] or "J Movie" in b["title_raw"] for b in r))
        by = {b["isbn13"]: b for b in r}
        self.assertEqual(by["9784845872596"]["label"], None)              # ゴルゴ13: カテゴリーが著者名だけ
        self.assertEqual(by["9784845872633"]["label"], "SPコミックス")
        self.assertEqual(by["9784845872633"]["author"], "かどたひろし / 梶研吾")   # ［画］［原作］は外す
        self.assertEqual(by["9784845872749"]["label"], "ボーダーコミックス")
        self.assertEqual(by["9784845872893"]["label"], "torch comics")
        self.assertEqual(by["9784845872640"]["label"], "リイドカフェコミックス")
        self.assertEqual(sum(1 for b in r if b["label"] == "蒼天"), 14)
        self.assertEqual((by["9784845872756"]["release_date"], by["9784845872756"]["source_url"]),
                         ("2026-12-22", "https://www.leed.co.jp/9784845872756"))
        self.assertEqual(set(by["9784845872756"]), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})

    def test_parse_nextbooks_and_structure(self):
        r = pp.parse_leed_list(fx("leed/nextbooks.html"))
        self.assertEqual(len(r), 23)
        self.assertEqual(sum(1 for b in r if b["label"] == "蒼天"), 19)
        with self.assertRaises(ValueError):
            pp.parse_leed_list("<html>トップページ</html>")

    def test_volumes(self):
        for raw, vol, ed in (("ビジャの女王 （11）", 11, []), ("宙に参る （6） 特装版", 6, ["特装版"]),
                             ("#介護ロボットが人類を削減している （下）", 2, []), ("ゴルゴ１３ （223）", 223, [])):
            _k, v, _d, f = pp.parse_title(pp.volume_hint(raw, pp.LEED_PUB))
            self.assertEqual((v, f), (vol, ed), raw)

    def test_run_two_pages_only(self):
        pg = {pp.LEED_URLS[0]: fx("leed/newbooks.html"), pp.LEED_URLS[1]: fx("leed/nextbooks.html")}
        m, o, rep, _ = self.run_(pg, today=datetime.date(2026, 12, 27))
        self.assertEqual([c for c in m.calls if "leed.co.jp" in c], pp.LEED_URLS)
        self.assertEqual(len(o), 44)
        self.assertTrue(rep["publishers"][self.PUB]["ok"])

    def test_one_page_failure_keeps_that_month(self):
        prev = [self.old(1, "2027-01-20", "978484587")]
        m, o, rep, _ = self.run_({pp.LEED_URLS[0]: fx("leed/newbooks.html")}, prev=prev, today=datetime.date(2026, 12, 27))
        self.assertIn(isbn("978484587", 1), {b["id"] for b in o})
        self.assertEqual(len(o), 22)


# ---------- 日本文芸社 ----------
def nbs_detail(title, isbn13, genre=("コミックス", "ニチブンコミックス"), kind="単行本"):
    g = "&nbsp;&gt;&nbsp;".join(f'<a href="/search/g1.html">{x}</a>' for x in genre)
    return (f'<div class="titleWrap"><h1>{title}（{kind}）</h1></div><table class="detail"><tbody>'
            f'<tr><th>著者</th><td><a href="/author/a1.html">作者A</a> 著</td></tr><tr><th>ジャンル</th><td>{g}</td></tr>'
            f'<tr><th>出版年月日</th><td>2027/01/19</td></tr><tr><th>ISBN</th><td>{isbn13}</td></tr></tbody></table>')


class NBSParserTest(unittest.TestCase):
    def test_calendar(self):
        r = pp.parse_nbs_calendar(fx("nihonbungeisha/calendar_2027-02.html"), ym="2027-02")
        self.assertEqual(len(r), 10)   # [新刊: 書籍] は読まない
        self.assertEqual(r[0], {"nbs_id": "b10215850", "title": "～銀牙伝説～レクイエム", "release_date": "2027-02-09"})
        self.assertEqual(len(pp.parse_nbs_calendar(fx("nihonbungeisha/calendar_2027-01.html"), ym="2027-01")), 6)

    def test_calendar_wrong_month_or_structure_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_nbs_calendar(fx("nihonbungeisha/calendar_2027-02.html"), ym="2027-01")
        with self.assertRaises(ValueError):
            pp.parse_nbs_calendar("<html></html>", ym="2027-01")

    def test_detail(self):
        d = pp.parse_nbs_detail(fx("nihonbungeisha/detail_b10211489_comic.html"))
        self.assertEqual(d, {"title": "江戸前の旬 136", "kind": "単行本", "author": "九十九森 / さとう輝", "genre": "コミックス",
                             "label": "ニチブンコミックス", "isbn13": "9784537174649", "release_date": "2027-01-07"})
        self.assertTrue(pp.nbs_is_comic(d))
        b = pp.parse_nbs_detail(fx("nihonbungeisha/detail_b10205460_book.html"))
        self.assertEqual((b["title"], b["genre"]), ("ぬいぐるみのすべて", "書籍"))
        self.assertFalse(pp.nbs_is_comic(b))
        with self.assertRaises(ValueError):
            pp.parse_nbs_detail("<html></html>")
        rec = pp.nbs_record("b10211489", d, "2027-01-08")
        self.assertEqual(rec, {"isbn13": "9784537174649", "title_raw": "江戸前の旬 136", "author": "九十九森 / さとう輝", "publisher": "日本文芸社",
                               "label": "ニチブンコミックス", "release_date": "2027-01-08",
                               "source_url": "https://www.nihonbungeisha.co.jp/book/b10211489.html"})
        _k, v, disp, _f = pp.parse_title(pp.volume_hint(rec["title_raw"], pp.NBS_PUB))
        self.assertEqual((v, disp), (136, "江戸前の旬"))

    def test_urls(self):
        self.assertEqual(pp.nbs_month_url("2027-02"), "https://www.nihonbungeisha.co.jp/calendar/?year=2027&month=02")
        self.assertEqual(pp.nbs_book_id("https://www.nihonbungeisha.co.jp/book/b10211489.html"), "b10211489")
        self.assertIsNone(pp.nbs_book_id("https://www.takeshobo.co.jp/book/b10211489.html"))


class NBSRunTest(RunBase):
    PUB = "日本文芸社"
    JAN, FEB = pp.nbs_month_url("2027-01"), pp.nbs_month_url("2027-02")

    def pages(self):
        pg = {self.JAN: fx("nihonbungeisha/calendar_2027-01.html"), self.FEB: fx("nihonbungeisha/calendar_2027-02.html")}
        for ym, m in (("2027-01", self.JAN), ("2027-02", self.FEB)):
            for i, it in enumerate(pp.parse_nbs_calendar(pg[m], ym=ym)):
                pg[pp.nbs_book_url(it["nbs_id"])] = nbs_detail(f"{it['title']} {i + 1}", isbn("978453717", int(it["nbs_id"][1:]) % 1000))
        pg[pp.nbs_book_url("b10211489")] = fx("nihonbungeisha/detail_b10211489_comic.html")
        return pg

    def test_first_run_capped_nearest_first_then_carry_over(self):
        pg = self.pages()
        m, o, rep, out = self.run_(pg)
        det = [c for c in m.calls if "/book/" in c]
        cap = build_backbone.MAX_NBS_DETAILS
        self.assertEqual(rep["nbs_details"], cap)
        self.assertEqual(det[:3], [pp.nbs_book_url(x) for x in ("b10211489", "b10211487", "b10211488")])   # 今日(1/5)以降で発売日が近い順
        self.assertEqual(len(o), cap)
        self.assertTrue(any("未取得の本が 11 件" in w for w in rep["warnings"]))
        m2, o2, rep2, out2 = self.run_(pg, prev=out, today=TODAY + datetime.timedelta(days=1))
        det2 = [c for c in m2.calls if "/book/" in c]
        self.assertFalse(set(det) & set(det2))                   # 載せた本は詳細を取り直さない
        self.assertEqual(len(o2), 2 * cap)
        m3, o3, _, out3 = self.run_(pg, prev=out2, today=TODAY + datetime.timedelta(days=2))
        self.assertEqual(len(o3), 3 * cap)
        _m4, o4, rep4, out4 = self.run_(pg, prev=out3, today=TODAY + datetime.timedelta(days=3))
        self.assertEqual((rep4["nbs_details"], len(o4)), (1, 16))
        m5, _o5, rep5, _ = self.run_(pg, prev=out4, today=TODAY + datetime.timedelta(days=4))
        self.assertEqual(rep5["nbs_details"], 0)
        self.assertEqual(len([c for c in m5.calls if "nihonbungeisha" in c]), 2)   # 定常はカレンダー2回だけ

    def test_release_date_follows_calendar(self):
        pg = self.pages()
        prev = [{**self.old(0, "2027-01-02", "978453717"), "id": "9784537174649", "isbn13": "9784537174649", "title": "江戸前の旬 136",
                 "label": "ニチブンコミックス", "source_url": pp.nbs_book_url("b10211489")}]
        m, o, _, _ = self.run_(pg, prev=prev)
        self.assertNotIn(pp.nbs_book_url("b10211489"), m.calls)
        b = [x for x in o if x["id"] == "9784537174649"][0]
        self.assertEqual((b["release_date"], b["title"], b["volume"]), ("2027-01-07", "江戸前の旬 136", 136))

    def test_non_comic_and_broken_details_not_listed(self):
        pg = {self.JAN: fx("nihonbungeisha/calendar_2027-01.html"), self.FEB: "<html></html>"}
        ids = [it["nbs_id"] for it in pp.parse_nbs_calendar(pg[self.JAN], ym="2027-01")]
        pg[pp.nbs_book_url(ids[0])] = nbs_detail("A 1", isbn("978453717", 1), genre=("書籍", "実用"))
        pg[pp.nbs_book_url(ids[1])] = "<html>メンテナンス</html>"
        pg[pp.nbs_book_url(ids[2])] = None
        pg[pp.nbs_book_url(ids[3])] = nbs_detail("D 1", isbn("978453717", 4))
        pg[pp.nbs_book_url(ids[4])] = nbs_detail("E 1", isbn("978453717", 5), kind="電子書籍")
        m, o, rep, _ = self.run_(pg)
        self.assertEqual([b["id"] for b in o], [isbn("978453717", 4)])
        self.assertEqual(sum(1 for w in rep["warnings"] if "日本文芸社" in w and "載せません" in w), 2)
        self.assertTrue(any("日本文芸社" in w and "解析に失敗" in w for w in rep["warnings"]))

    def test_calendar_failure_keeps_previous(self):
        prev = [self.old(1, "2027-01-20", "978453717"), self.old(2, "2027-02-20", "978453717")]
        m, o, rep, _ = self.run_({}, prev=prev)
        self.assertEqual({b["id"] for b in o}, {isbn("978453717", 1), isbn("978453717", 2)})
        self.assertFalse(rep["publishers"][self.PUB]["ok"])
        self.assertEqual([c for c in m.calls if "/book/" in c and "nihonbungeisha" in c], [])


# ---------- 実業之日本社 ----------
class JNTest(RunBase):
    PUB = "実業之日本社"
    G9, G10 = pp.jn_list_url(9), pp.jn_list_url(10)

    def test_parse(self):
        r = pp.parse_jn_list(fx("jitsugyo/mgenre10.html"), min_date="2026-12-01")
        self.assertEqual(len(r), 6)
        b = r[0]
        self.assertEqual(b, {"isbn13": "9784408642710", "title_raw": "武闘派王女の育て方（１）", "author": "カラユミ / J・ターナー / 桑島黎音",
                             "publisher": "実業之日本社", "label": None, "release_date": "2027-03-18",
                             "source_url": "https://www.j-n.co.jp/books/978-4-408-64271-0/"})
        self.assertEqual(len(pp.parse_jn_list(fx("jitsugyo/mgenre9.html"))), 10)
        self.assertEqual(min(pp.jn_dates(fx("jitsugyo/mgenre9.html"))), "2026-10-15")
        with self.assertRaises(ValueError):
            pp.parse_jn_list("<html></html>")
        _k, v, disp, _f = pp.parse_title(pp.volume_hint("静かなるドン ― もうひとつの最終章 ―（１０）", pp.JN_PUB))
        self.assertEqual(v, 10)

    def test_urls(self):
        self.assertEqual(self.G9, "https://www.j-n.co.jp/books/genrelist/lgenre2/mgenre9/")
        self.assertEqual(pp.jn_list_url(10, 2), "https://www.j-n.co.jp/books/genrelist/lgenre2/mgenre10/page/2/")

    def test_run_one_page_each_and_dedup(self):
        m, o, rep, _ = self.run_({self.G9: fx("jitsugyo/mgenre9.html"), self.G10: fx("jitsugyo/mgenre10.html")}, today=datetime.date(2026, 12, 27))
        self.assertEqual([c for c in m.calls if "j-n.co.jp" in c], [self.G9, self.G10])
        self.assertEqual(len(o), 10)   # 6+6 のうち芭蕉の芽(1)(2)は両方の一覧にある
        self.assertNotIn("9784408642475", {b["id"] for b in o})   # ジュニア版（その他のコミック）は一覧に来ない

    def test_second_page_when_month_start_not_reached(self):
        m, o, rep, _ = self.run_({self.G9: fx("jitsugyo/mgenre9.html"), self.G10: fx("jitsugyo/mgenre10.html")}, today=datetime.date(2026, 10, 5))
        calls = [c for c in m.calls if "j-n.co.jp" in c]
        self.assertEqual(calls, [self.G9, pp.jn_list_url(9, 2)])   # 9の2ページ目が失敗 → 全体を失敗にして10は読まない
        self.assertFalse(rep["publishers"][self.PUB]["ok"])

    def test_any_failure_keeps_everything(self):
        prev = [self.old(1, "2027-01-20", "978440864")]
        m, o, rep, _ = self.run_({self.G9: fx("jitsugyo/mgenre9.html")}, prev=prev, today=datetime.date(2026, 12, 27))
        self.assertEqual({b["id"] for b in o}, {isbn("978440864", 1)})


# ---------- 共通 ----------
class HostsAndAmazonTest(RunBase):
    PUB = "TOブックス"

    def test_only_expected_hosts_and_no_kodansha(self):
        m, _o, _r, _ = self.run_({})
        allowed = {"tobooks.jp", "www.leed.co.jp", "www.nihonbungeisha.co.jp", "www.j-n.co.jp"}
        new = [c for c in m.calls if any(h in c for h in allowed)]
        self.assertTrue(new)
        for c in m.calls:
            self.assertNotIn("kodansha", c)
        self.assertEqual(len(new), 2 + 2 + 2 + 1)   # 失敗時: TO 各月1・リイド2・文芸社カレンダー2・実業之日本社は最初の失敗で止まる

    def test_host_gap_is_8s_for_new_hosts(self):
        for h in ("tobooks.jp", "www.leed.co.jp", "www.nihonbungeisha.co.jp", "www.j-n.co.jp"):
            self.assertGreaterEqual(pubfetch.HOST_GAP[h], 8.0)

    def test_amazon_budget_unchanged(self):
        import amazon
        import update
        self.assertEqual(amazon.DAILY_CAP, 260)
        self.assertEqual(update.ENRICH_MAX_CALLS + update.SCAN_MAX_CALLS + update.SCAN_SHUEISHA_MAX_CALLS
                         + update.SCAN_COAMIX_MAX_CALLS + update.REFRESH_MAX_CALLS, 260)


class StopOnBlockTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(pubfetch, "LOG", Path(self.td.name) / "log.jsonl"),
                  mock.patch.object(pubfetch, "CACHE", Path(self.td.name) / "cache"),
                  mock.patch.object(pubfetch.time, "sleep", lambda s: None),
                  mock.patch.dict(pubfetch._blocked, clear=True)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.td.cleanup()

    def test_403_429_stop_the_host_for_this_run(self):
        calls = []

        def urlopen(req, timeout=30):
            calls.append(req.full_url)
            code = 429 if "tobooks" in req.full_url else 403
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b""))
        with mock.patch.object(pubfetch.urllib.request, "urlopen", urlopen):
            self.assertIsNone(pubfetch.fetch("https://tobooks.jp/contents?a=1", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://tobooks.jp/contents?a=2", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://www.nihonbungeisha.co.jp/calendar/", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://www.nihonbungeisha.co.jp/book/b1.html", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://www.shogakukan.co.jp/x", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://www.shogakukan.co.jp/y", use_cache=False))
        self.assertEqual(calls, ["https://tobooks.jp/contents?a=1", "https://www.nihonbungeisha.co.jp/calendar/",
                                 "https://www.shogakukan.co.jp/x", "https://www.shogakukan.co.jp/y"])   # 既存の社は従来どおり
        self.assertEqual(pubfetch._blocked, {"tobooks.jp": 429, "www.nihonbungeisha.co.jp": 403})


class EmbedTest(unittest.TestCase):
    RULES = es.load_rules()

    def book(self, publisher, label, title="作品 1"):
        return {"id": "9784537174649", "title": title, "series_key": "作品", "publisher": publisher, "label": label,
                "release_date": "2027-01-07", "author": "作者"}

    def test_general_labels_pass(self):
        for pub, label in (("日本文芸社", "ニチブンコミックス"), ("リイド社", "蒼天"), ("リイド社", "SPコミックス"),
                           ("TOブックス", "Celicaコミックス"), ("TOブックス", "LEVINコミックス"), ("実業之日本社", None)):
            self.assertTrue(es.judge(self.book(pub, label), None, self.RULES, NO_OV)[0], label)

    def test_bl_tl_labels_and_keyword_excluded(self):
        for label in ("urakoi", "meltybullet"):
            self.assertFalse(es.judge(self.book("日本文芸社", label), None, self.RULES, NO_OV)[0], label)
        self.assertFalse(es.judge(self.book("日本文芸社", "ニチブンコミックス", "異世界ソープランド輝夜 3"), None, self.RULES, NO_OV)[0])

    def test_existing_rules_kept(self):
        for ng in ("エストロ", "フェジュ", "クリエコミックス", "gateau"):
            self.assertIn(ng, self.RULES["ng_labels"])


class BuildSiteTest(unittest.TestCase):
    def test_publisher_table(self):
        for slug, name in (("tobooks", "TOブックス"), ("leed", "リイド社"), ("nihonbungeisha", "日本文芸社"), ("jitsugyo", "実業之日本社")):
            self.assertEqual(build.PUBLISHERS[slug][0], name)
            self.assertEqual(build.PUB_SLUG[name], slug)
            self.assertIn(name, build.DESCRIPTION)
        self.assertIn("25社", build.SOURCE_NOTE)

    def test_books_appear_in_build(self):
        recs = [build_backbone._process(b) for b in (
            pp.parse_tobooks_list(fx("tobooks/list_2027-01.html"))[:1] + pp.parse_leed_list(fx("leed/nextbooks.html"))[:1]
            + [pp.nbs_record("b10211489", pp.parse_nbs_detail(fx("nihonbungeisha/detail_b10211489_comic.html")), "2027-01-07")]
            + pp.parse_jn_list(fx("jitsugyo/mgenre9.html"))[:1])]
        with tempfile.TemporaryDirectory() as td:
            d, docs = Path(td) / "data", Path(td) / "docs"
            d.mkdir()
            docs.mkdir()
            (d / "books.json").write_text(json.dumps(recs, ensure_ascii=False), encoding="utf-8")
            old_docs = build.DOCS
            try:
                build.build(today=datetime.date(2027, 1, 5), data=d, docs=docs, write_lastmod=False)
            finally:
                build.DOCS = old_docs
            self.assertIn("江戸前の旬", (docs / "publisher/nihonbungeisha/index.html").read_text(encoding="utf-8"))
            self.assertIn("ニチブンコミックス", (docs / "publisher/nihonbungeisha/index.html").read_text(encoding="utf-8"))
            self.assertIn("ビジャの女王", (docs / "publisher/leed/index.html").read_text(encoding="utf-8"))
            self.assertIn("欠けた月のメルセデス", (docs / "publisher/tobooks/index.html").read_text(encoding="utf-8"))
            self.assertIn("異世界でテイムした", (docs / "publisher/jitsugyo/index.html").read_text(encoding="utf-8"))
            self.assertIn("https://www.j-n.co.jp/books/genrelist/lgenre2/", (docs / "publisher/jitsugyo/index.html").read_text(encoding="utf-8"))
            self.assertIn("25社", (docs / "month/2027-01/index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
