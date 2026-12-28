"""アース・スター エンターテイメントのコミックス一覧（Next.js の __NEXT_DATA__）のパーサ（Paperback の再帰収集・ISBN-10→13の検証変換・B0のスキップ・
日本時間への日付変換・丸数字の巻数）、取得URL、失敗時の保持、過去の月・来月分への影響、激減ガード、ビルドに出ることのテスト。
ネットワークには出ない。実ページの構造を真似た手書きの小さな断片だけを使う（実ページのHTMLはリポジトリに入れない）。"""
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "scripts"))
import build
import build_backbone
import embed_safety as es
import isbnlib
import noncomic
import parse_pub as pp
import pubfetch

TODAY = datetime.date(2026, 12, 6)
PUB = "アース・スター エンターテイメント"
URL = pp.ES_URL


def paper(title, isbn10="4803024359", date="2026-12-10T15:00:00Z", author="しろ", url=None):
    return {"__typename": "Paperback", "title": title, "authorName": author, "publicationDate": date,
            "purchaseUrl": url or f"https://www.amazon.co.jp/dp/{isbn10}",
            "coverImageUrl": "https://example.invalid/cover.jpg", "firstEpisodeUrl": "https://example.invalid/ep/1"}


def page(*items, wrap=True):
    """実ページと同じく、Paperback が入れ物の奥に入れ子で並ぶ __NEXT_DATA__ の断片。"""
    data = {"props": {"pageProps": {"data": {"thisMonth": {"edges": [{"node": p} for p in items[:len(items) // 2 + 1]]},
                                             "lastMonth": [{"x": {"node": p}} for p in items[len(items) // 2 + 1:]],
                                             "banner": {"__typename": "Banner", "title": "広告"}}}}} if wrap else {"a": list(items)}
    return ('<html><head></head><body><div id="__next"></div><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps(data, ensure_ascii=False) + "</script></body></html>")


def flight_page(*items, cut=97):
    """2026年12月中旬からの形。データが self.__next_f.push([1,"…"]) に、項目の途中でも切れて分かれている。"""
    row = "6:" + json.dumps(["$", "div", None, {"tabs": [{"label": "{今月}", "items": list(items)}]}], ensure_ascii=False, separators=(",", ":")) + "\n"
    text = '1:"$Sreact.fragment"\n5:T5,{"a"}' + row
    parts = [text[i:i + cut] for i in range(0, len(text), cut)]
    return ("<html><body><script>(self.__next_f=self.__next_f||[]).push([0])</script>"
            + "".join(f"<script>self.__next_f.push({json.dumps([1, p], ensure_ascii=False)})</script>" for p in parts) + "</body></html>")


def isbn_of(isbn10):
    return isbnlib.isbn10_to_isbn13(isbn10)


def old(rid, date, **kw):
    return {"id": rid, "isbn13": None, "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧", "series_title": "旧",
            "author": "", "publisher": PUB, "label": None, "release_date": date, "source_url": "u", "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class EarthStarParserTest(unittest.TestCase):
    def test_isbn10_validation_and_conversion(self):
        self.assertTrue(isbnlib.valid_isbn10("4803024359"))
        self.assertTrue(isbnlib.valid_isbn10("480302412X"))      # 末尾 X
        self.assertFalse(isbnlib.valid_isbn10("4803024358"))     # チェックディジット違い
        self.assertFalse(isbnlib.valid_isbn10("B0H8PLMHCH"))
        self.assertFalse(isbnlib.valid_isbn10(""))
        self.assertEqual(pp.es_isbn13("https://www.amazon.co.jp/dp/4803024359"), "9784803024357")
        self.assertEqual(pp.es_isbn13("https://www.amazon.co.jp/dp/480302412X"), "9784803024128")
        self.assertTrue(isbnlib.valid_isbn13(pp.es_isbn13("https://www.amazon.co.jp/dp/480302412X")))

    def test_non_isbn_urls_are_none(self):
        for u in ("https://www.amazon.co.jp/dp/B0H8PLMHCH", "https://www.amazon.co.jp/dp/4803024358",   # B0…・検証失敗
                  "https://example.com/dp/4803024359", "https://www.amazon.co.jp/", "", None):
            self.assertIsNone(pp.es_isbn13(u), u)

    def test_jst_date_conversion(self):
        self.assertEqual(pp.es_release_date("2026-12-10T15:00:00Z"), "2026-12-11")     # UTC 15:00 = 日本時間 翌0:00
        self.assertEqual(pp.es_release_date("2026-11-11T15:00:00Z"), "2026-11-12")
        self.assertEqual(pp.es_release_date("2026-12-31T15:00:00Z"), "2027-01-01")     # 月・年またぎ
        self.assertEqual(pp.es_release_date("2026-12-10T14:59:59Z"), "2026-12-10")
        self.assertEqual(pp.es_release_date("2026-12-11T00:00:00+09:00"), "2026-12-11")
        self.assertIsNone(pp.es_release_date("昨日"))
        self.assertIsNone(pp.es_release_date(None))

    def test_fields_and_only_needed_keys(self):
        r = pp.parse_earthstar_comics(page(paper("戦国小町苦労譚㉑　北近江の愁嘆", "4803024405", author="原作：夾竹桃・平沢下戸 漫画：沢田一")))
        self.assertEqual(len(r), 1)
        b = r[0]
        self.assertEqual((b["isbn13"], b["release_date"], b["publisher"], b["label"], b["source_url"]),
                         (isbn_of("4803024405"), "2026-12-11", PUB, None, "https://comic-earthstar.com/comics"))
        self.assertEqual(b["author"], "夾竹桃 / 平沢下戸 / 沢田一")                  # 役割（原作・漫画）は名前から外す
        self.assertEqual(set(b), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})   # 表紙・紹介文・価格は持たない
        self.assertNotIn("example.invalid", json.dumps(r))

    def test_authors(self):
        self.assertEqual(pp._es_authors("しろ"), ["しろ"])
        self.assertEqual(pp._es_authors("原作：三上康明/キンタ 漫画：熊谷綾人"), ["三上康明", "キンタ", "熊谷綾人"])
        self.assertEqual(pp._es_authors("漫画：かじきすい 原作：雪 キャラクター原案：フルーツパンチ "), ["かじきすい", "雪", "フルーツパンチ"])
        self.assertEqual(pp._es_authors(None), [])

    def test_b0_and_bad_check_skipped_with_count(self):
        st = {}
        r = pp.parse_earthstar_comics(page(paper("A①", "4803024359"), paper("神使の番人③", url="https://www.amazon.co.jp/dp/B0H8PLMHCH"),
                                           paper("B②", url="https://www.amazon.co.jp/dp/4803024358"), paper("C③", "4803024367")), st)
        self.assertEqual([b["isbn13"] for b in r], [isbn_of("4803024359"), isbn_of("4803024367")])
        self.assertEqual(st, {"skipped": 2, "total": 4})

    def test_missing_title_or_date_skipped_duplicates_merged(self):
        r = pp.parse_earthstar_comics(page(paper(""), paper("D①", date="未定"), paper("E①", "4803024367"), paper("E① 重複", "4803024367")))
        self.assertEqual([b["title_raw"] for b in r], ["E①"])

    def test_paperbacks_collected_recursively_and_other_typenames_ignored(self):
        h = page(paper("A①", "4803024359"), paper("B②", "4803024367"), paper("C③", "4803024375"), paper("D④", "4803024383"), wrap=False)
        self.assertEqual(len(pp.parse_earthstar_comics(h)), 4)
        data = {"x": [{"y": {"__typename": "Episode", "title": "第1話", "purchaseUrl": "https://www.amazon.co.jp/dp/4803024359"}},
                      {"z": {"__typename": "Paperback", "title": "F①", "authorName": "g", "publicationDate": "2026-12-10T15:00:00Z",
                             "purchaseUrl": "https://www.amazon.co.jp/dp/4803024367"}}]}
        h2 = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps(data) + "</script>"
        self.assertEqual([b["title_raw"] for b in pp.parse_earthstar_comics(h2)], ["F①"])     # Paperback 以外は読まない

    def test_flight_data_same_result_as_next_data(self):
        items = [paper("貴婦人{たち}の噂話①", "4803024359", author="原作：甲 漫画：乙"), paper('"引用"の本②', "4803024367"),
                 dict(reversed(list(paper("C③", "4803024375").items()))),          # キーの並び順に頼らない
                 paper("神使の番人③", url="https://www.amazon.co.jp/dp/B0H8PLMHCH")]
        st = {}
        r = pp.parse_earthstar_comics(flight_page(*items), st)
        self.assertEqual(r, pp.parse_earthstar_comics(page(*items)))
        self.assertEqual((len(r), st), (3, {"skipped": 1, "total": 4}))

    def test_flight_data_without_paperback_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_earthstar_comics(flight_page({"__typename": "Episode", "title": "第1話"}))

    def test_structure_change_raises_and_all_skipped_is_empty(self):
        for h in ("<html></html>", '<script id="__NEXT_DATA__" type="application/json">{broken</script>',
                  '<script id="__NEXT_DATA__" type="application/json">{"props": {"items": []}}</script>'):
            with self.assertRaises(ValueError):
                pp.parse_earthstar_comics(h)
        self.assertEqual(pp.parse_earthstar_comics(page(paper("X①", url="https://www.amazon.co.jp/dp/B0H8PLMHCH"))), [])

    def test_url(self):
        self.assertEqual(URL, "https://comic-earthstar.com/comics")

    def test_circled_volumes(self):
        cases = {"貴婦人たちの噂話は今日も楽しい～　伯爵令嬢は華麗に運命を覆す～①": 1,
                 "魔物（マンドラゴラ）ってバレたら討伐ですか？　～花の魔女のほほえみは勘違いの種を蒔く～②": 2,
                 "神使の番人③": 3,
                 "メイドなら当然です。　～万能メイド、濡れ衣かぶって旅に出る。～⑧": 8,
                 "戦国小町苦労譚㉑　北近江の愁嘆": 21,        # 丸数字の後ろの巻副題は捨てる
                 "ヤマノススメ㉘": 28,
                 "ヘルモード ～やり込み好きのゲーマーは廃設定の異世界で無双する～ はじまりの召喚士⑮": 15}
        for raw, vol in cases.items():
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, PUB))
            self.assertEqual(v, vol, raw)
            self.assertNotIn("北近江", disp)
        self.assertEqual(pp.parse_title(pp.volume_hint("戦国小町苦労譚㉑　北近江の愁嘆", PUB))[2], "戦国小町苦労譚")
        self.assertEqual(pp.parse_title(pp.volume_hint("ヤマノススメ㉘", PUB))[0], "ヤマノススメ")
        # 同じ作品の1巻と2巻は同じ series_key になる
        self.assertEqual(pp.parse_title(pp.volume_hint("二度目はタの付く自由業　～逆行社畜は持ち越しチートでリスタート～①", PUB))[0],
                         pp.parse_title(pp.volume_hint("二度目はタの付く自由業　～逆行社畜は持ち越しチートでリスタート～②", PUB))[0])

    def test_circled_digits_only_for_earthstar(self):
        # 他社の挙動は変えない（NFKC で「ヤマノススメ28」になるだけで、特別扱いはしない）
        self.assertEqual(pp.volume_hint("ヤマノススメ㉘", "小学館"), "ヤマノススメ28")
        self.assertEqual(pp.volume_hint("ヤマノススメ㉘", PUB), "ヤマノススメ 28")

    def test_plain_numbers_still_work(self):
        _k, v, d, _f = pp.parse_title(pp.volume_hint("どこかの作品 3", PUB))
        self.assertEqual((v, d), (3, "どこかの作品"))

    def test_noncomic_keeps_comics(self):
        r = pp.parse_earthstar_comics(page(paper("ヤマノススメ㉘", "4803024413")))
        self.assertFalse(noncomic.judge(build_backbone._process(r[0]))[0])


class EarthStarBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def es(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), today=TODAY, log=None):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=log or (lambda s: None))
        return m, out, rep

    def good(self):
        return page(paper("A①", "4803024359"), paper("B②", "4803024367", date="2026-12-10T15:00:00Z"),
                    paper("神使の番人③", url="https://www.amazon.co.jp/dp/B0H8PLMHCH"),
                    paper("C⑤", "4803024162", date="2026-11-11T15:00:00Z"), paper("D⑦", "480302412X", date="2026-11-11T15:00:00Z"))

    def test_records_single_request_and_skip_log(self):
        logs = []
        m, out, rep = self.run_({URL: self.good()}, log=logs.append)
        r = self.es(out)
        self.assertEqual({b["id"] for b in r}, {isbn_of(x) for x in ("4803024359", "4803024367", "4803024162", "480302412X")})
        b = [x for x in r if x["id"] == isbn_of("4803024367")][0]
        self.assertEqual((b["series_title"], b["volume"], b["release_date"], b["isbn10"], b["publisher"], b["label"]),
                         ("B", 2, "2026-12-11", "4803024367", PUB, None))
        self.assertEqual([c for c in m.calls if "earthstar" in c], [URL])      # 一覧1回だけ
        self.assertTrue(rep["publishers"][PUB]["ok"])
        self.assertTrue(any("スキップ" in s and "1 件" in s for s in logs), logs)   # B0 の件数をログに出す

    def test_months_before_window_are_kept_and_next_month_is_unaffected(self):
        # ページは今月・先月だけ。それより前の月（10月）の過去データと、まだ載っていない来月（1月）の前回データは消えない
        prev = [old("p10", "2026-10-09"), old("p1", "2027-01-08")]
        _, out, _ = self.run_({URL: self.good()}, prev=prev)
        ids = {b["id"] for b in self.es(out)}
        self.assertTrue({"p10", "p1"} <= ids)
        self.assertEqual(len(ids), 6)

    def test_past_book_of_window_month_is_kept(self):
        prev = [old("past", "2026-11-05")]      # 先月の過去の本は、ページの先月分に載っていなくても残る
        _, out, _ = self.run_({URL: self.good()}, prev=prev)
        self.assertIn("past", {b["id"] for b in self.es(out)})

    def test_future_book_of_listed_month_is_replaced(self):
        prev = [old("gone", "2026-12-18")]      # 12月の今日以降の本は新データで置き換え（ページに無ければ消える。件数が少なければ激減ガードの対象外）
        _, out, _ = self.run_({URL: self.good()}, prev=prev)
        self.assertNotIn("gone", {b["id"] for b in self.es(out)})

    def test_page_failure_keeps_previous(self):
        prev = [old("a", "2026-12-14"), old("p", "2026-11-02")]
        bad = ("<html></html>", page(paper("X①", url="https://www.amazon.co.jp/dp/B0H8PLMHCH")), None)
        for pg in bad:
            _, out, rep = self.run_({URL: pg}, prev=prev)
            self.assertEqual({b["id"] for b in self.es(out)}, {"a", "p"})
            self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_drop_guard_applies(self):
        prev = [old(f"p{i}", f"2026-12-{10 + i:02d}") for i in range(10)]
        _, out, rep = self.run_({URL: self.good()}, prev=prev)
        ids = {b["id"] for b in self.es(out)}
        self.assertTrue({f"p{i}" for i in range(10)} <= ids)      # 12月は 10 → 2 件に激減: 前回を保持
        self.assertIn(isbn_of("4803024359"), ids)                  # 新しく取れた本は追加
        self.assertTrue(any(PUB in w and "激減" in w for w in rep["warnings"]))

    def test_other_publisher_untouched(self):
        _, out, _ = self.run_({URL: self.good()}, prev=[old("x", "2026-12-10", publisher="小学館")])
        self.assertIn("x", {b["id"] for b in out})
        self.assertEqual(len(self.es(out)), 4)

    def test_other_publishers_failing_does_not_remove_es(self):
        _, out, rep = self.run_({URL: self.good()})
        self.assertTrue(rep["publishers"][PUB]["ok"])
        self.assertFalse(rep["publishers"]["新潮社"]["ok"])      # 空ページ（FetchMock の既定）は失敗扱いだが、アース・スターには影響しない


class EarthStarEmbedTest(unittest.TestCase):
    RULES = es.load_rules()
    NO_OV = {"exclude": [], "exclude_series": [], "include": []}

    def test_label_less_book_passes_embed_rules(self):
        b = {"id": isbn_of("4803024413"), "title": "ヤマノススメ 28", "series_key": "ヤマノススメ", "publisher": PUB,
             "label": None, "release_date": "2026-12-11", "author": "しろ"}
        self.assertTrue(es.judge(b, None, self.RULES, self.NO_OV)[0])


class EarthStarBuildSiteTest(unittest.TestCase):
    def test_publisher_table(self):
        self.assertEqual(build.PUBLISHERS["earthstar"][0], PUB)
        self.assertEqual(build.PUBLISHERS["earthstar"][1], "https://comic-earthstar.com/comics")
        self.assertEqual(build.PUB_SLUG[PUB], "earthstar")
        self.assertIn(PUB, build.DESCRIPTION)
        self.assertIn("22社", build.SOURCE_NOTE)

    def test_book_appears_in_build(self):
        r = pp.parse_earthstar_comics(page(paper("ヤマノススメ㉘", "4803024413"), paper("戦国小町苦労譚㉑　北近江の愁嘆", "4803024405")))
        books = [build_backbone._process(b) for b in r]
        with tempfile.TemporaryDirectory() as td:
            d, docs = Path(td) / "data", Path(td) / "docs"
            d.mkdir()
            docs.mkdir()
            (d / "books.json").write_text(json.dumps(books, ensure_ascii=False), encoding="utf-8")
            old_docs = build.DOCS
            try:
                build.build(today=datetime.date(2026, 12, 6), data=d, docs=docs, write_lastmod=False)
            finally:
                build.DOCS = old_docs
            h = (docs / "publisher/earthstar/index.html").read_text(encoding="utf-8")
            self.assertIn("ヤマノススメ", h)
            self.assertIn("戦国小町苦労譚", h)
            self.assertIn("アース・スター エンターテイメント", (docs / "index.html").read_text(encoding="utf-8"))
            self.assertIn("ヤマノススメ", (docs / "date/2026-12-11/index.html").read_text(encoding="utf-8"))
            self.assertIn("22社", (docs / "month/2026-12/index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
