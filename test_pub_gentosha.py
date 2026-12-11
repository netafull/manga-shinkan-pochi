"""幻冬舎コミックス（gentosha-comics.net）のパーサ（コミックス検索の一覧・商品ページ）、取得URL、商品ページの上限と引き継ぎ、
失敗時の保持、激減ガード、巻数、埋め込みのNGレーベル、ビルドに出ることのテスト。
ネットワークには出ない。fixtures/gentosha/ は実ページから必要な行だけを残した小さな抜粋（表紙画像・内容紹介・定価は入れていない）。"""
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
import noncomic
import parse_pub as pp
import pubfetch

FIX = ROOT / "fixtures" / "gentosha"
TODAY = datetime.date(2026, 12, 11)
PUB = "幻冬舎コミックス"
LIST_URL = pp.GEN_LIST_URL


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


def old(rid, date, **kw):
    return {"id": rid, "isbn13": rid, "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧", "series_title": "旧",
            "author": "", "publisher": PUB, "label": None, "release_date": date, "source_url": f"{pp.GEN_BASE}/book/b{rid[-6:]}.html",
            "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


def detail_page(title, isbn="9784344858398", date="2026年11月24日", label="バーズコミックス", author="若木未生", size="B6"):
    rows = f"<tr><th>著者</th><td><a href='x'>{author}</a><br /></td></tr><tr><th>レーベル</th><td><a href='y'>{label}</a><br /></td></tr>"
    if size:
        rows += f"<tr><th>サイズ</th><td>{size}</td></tr>"
    if isbn:
        rows += f"<tr><th>ISBN</th><td>{isbn}</td></tr>"
    rows += f"<tr><th>発売日</th><td>{date}</td></tr>"
    return f'<h1 class="titleType1">{title}</h1><table><tbody>{rows}</tbody></table>'


def list_page(*items):
    """items: (book_id, 題名, 札)。札が「電子書籍のみ」なら題名横に（電子書籍）が付く。"""
    lis = "".join(
        f'<li><div class="tag">{tag}</div><div class="txt"><div class="ttl"><a href="../book/{b}.html">{t}</a>'
        + ('<span class="formatname">（電子書籍）</span>' if tag == "電子書籍のみ" else "") + "</div></div></li>"
        for b, t, tag in items)
    return f'<div class="bookWrap"><ul class="ro">{lis}</ul></div>'


def book_url(b):
    return pp.gen_book_url(b)


class GentoshaParserTest(unittest.TestCase):
    def test_list_keeps_only_paper_comics_in_page_order(self):
        r = pp.parse_gentosha_list(fx("list.html"))
        self.assertEqual([x["gen_id"] for x in r],
                         ["b682643", "b682379", "b682555", "b682556", "b681683", "b681689", "b681690", "b681070"])   # 電子書籍のみ(b682642・b681418・b682004)は除く
        self.assertEqual(r[0]["title"], "どうやら誰かの回帰に巻き込まれたようです (2)")
        self.assertEqual(set(r[0]), {"gen_id", "title"})

    def test_list_structure_change_raises_and_no_paper_is_empty(self):
        with self.assertRaises(ValueError):
            pp.parse_gentosha_list("<html></html>")
        self.assertEqual(pp.parse_gentosha_list(list_page(("b1", "電子だけ", "電子書籍のみ"))), [])

    def test_list_duplicates_and_odd_tags(self):
        r = pp.parse_gentosha_list(list_page(("b1", "A", "コミックス"), ("b1", "A", "コミックス"), ("b2", "B", "小説"), ("b3", "C", "コミックス")))
        self.assertEqual([x["gen_id"] for x in r], ["b1", "b3"])

    def test_detail_fields(self):
        d = pp.parse_gentosha_detail(fx("detail_b681070.html"))
        self.assertEqual(d, {"title": "グラスハート (2)", "author": "若木未生 / 田口囁一", "label": "バーズコミックス", "size": "B6",
                             "isbn13": "9784344858398", "release_date": "2026-11-24"})
        self.assertTrue(pp.gen_is_comic(d))

    def test_detail_unreleased_and_label_with_space(self):
        d = pp.parse_gentosha_detail(fx("detail_b682379.html"))
        self.assertEqual((d["title"], d["release_date"], d["isbn13"], d["author"]), ("無用の人", "2027-01-29", "9784344858572", "原田マハ / 川野 倫"))
        rec = pp.gen_record("b682379", d)
        self.assertEqual(rec["label"], "バーズコミックス スペシャル")
        self.assertEqual(rec["source_url"], "https://www.gentosha-comics.net/book/b682379.html")
        self.assertEqual(set(rec), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})   # 表紙・内容紹介・定価は持たない

    def test_detail_ebook_has_no_isbn_and_is_not_comic(self):
        d = pp.parse_gentosha_detail(fx("detail_b682642_ebook.html"))
        self.assertIsNone(d["isbn13"])
        self.assertIsNone(d["size"])
        self.assertEqual(d["release_date"], "2027-02-24")        # 「02月24日」のゼロ埋めも読む
        self.assertFalse(pp.gen_is_comic(d))

    def test_detail_bad_isbn_and_date(self):
        self.assertIsNone(pp.parse_gentosha_detail(detail_page("X", isbn="9784344858399"))["isbn13"])     # チェックディジット違い
        self.assertIsNone(pp.parse_gentosha_detail(detail_page("X", date="未定"))["release_date"])
        self.assertEqual(pp.parse_gentosha_detail(detail_page("X", isbn="978-4-344-85839-8"))["isbn13"], "9784344858398")

    def test_detail_structure_change_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_gentosha_detail("<html><body>メンテナンス中</body></html>")

    def test_is_comic_excludes_novel_labels_but_not_size(self):
        base = pp.parse_gentosha_detail(detail_page("X (1)"))
        for label, ok in (("バーズコミックス", True), ("リンクスコレクション", True), ("幻冬舎コミックス漫画文庫", True),
                          ("幻冬舎ルチル文庫", False), ("リンクスロマンス", False), ("バーズノベルス", False)):
            self.assertEqual(pp.gen_is_comic({**base, "label": label}), ok, label)
        self.assertTrue(pp.gen_is_comic(pp.parse_gentosha_detail(detail_page("X (1)", size="A5"))))      # サイズでは絞らない
        self.assertFalse(pp.gen_is_comic({**base, "isbn13": None}))
        self.assertFalse(pp.gen_is_comic({**base, "release_date": None}))

    def test_urls(self):
        self.assertEqual(LIST_URL, "https://www.gentosha-comics.net/search/?order=book_date_desc&search_genre=16321&amount=60")
        self.assertNotIn("changeview", LIST_URL)                  # robots.txt が禁止する語は使わない
        self.assertNotIn("page=", LIST_URL)
        self.assertEqual(pp.gen_book_id("https://www.gentosha-comics.net/book/b681070.html"), "b681070")
        self.assertIsNone(pp.gen_book_id("https://example.com/"))
        self.assertIsNone(pp.gen_book_id(None))

    def test_volumes(self):
        cases = {"グラスハート (2)": ("グラスハート", 2),
                 "異世界に来たみたいだけど如何すれば良いのだろう (7) ～社畜ＳＥのマイペース冒険記～": ("異世界に来たみたいだけど如何すれば良いのだろう", 7),
                 "贈呪は禁止されています  (2)": ("贈呪は禁止されています", 2),
                 "月に獣 (上)": ("月に獣", 1), "月に獣 (下)": ("月に獣", 2),
                 "ツンリゼ (2) ～ツンデレ悪役令嬢リーゼロッテと実況の遠藤くんと解説の小林さん～": ("ツンリゼ", 2),
                 "無用の人": ("無用の人", None)}
        for raw, (title, vol) in cases.items():
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, PUB))
            self.assertEqual((disp, v), (title, vol), raw)
        # 「(上)(下)」の規則は新潮社と幻冬舎コミックスだけ（他社の挙動は変えない）
        self.assertEqual(pp.parse_title(pp.volume_hint("月に獣 (上)", "小学館"))[1], None)

    def test_noncomic_keeps_comics(self):
        rec = build_backbone._process(pp.gen_record("b681070", pp.parse_gentosha_detail(fx("detail_b681070.html"))))
        self.assertFalse(noncomic.judge(rec)[0])
        self.assertEqual((rec["volume"], rec["series_title"], rec["label"], rec["publisher"]), (2, "グラスハート", "バーズコミックス", PUB))


class GentoshaBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def gen(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), today=TODAY, log=None, net=True):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), net=net, log=log or (lambda s: None))
        return m, out, rep

    def pages(self, n=3, **kw):
        items = [(f"b68100{i}", f"作品{i} ({i})", "コミックス") for i in range(1, n + 1)]
        pg = {LIST_URL: list_page(*items)}
        for i in range(1, n + 1):
            pg[book_url(f"b68100{i}")] = detail_page(f"作品{i} ({i})", isbn=_isbn(i), date=f"2026年12月{10 + i}日", **kw)
        return pg

    def test_first_run_fetches_list_once_and_details_of_paper_comics_only(self):
        pg = self.pages(3)
        pg[LIST_URL] = list_page(("b681001", "作品1 (1)", "コミックス"), ("b682000", "電子の本", "電子書籍のみ"),
                                  ("b681002", "作品2 (2)", "コミックス"), ("b681003", "作品3 (3)", "コミックス"))
        m, out, rep = self.run_(pg)
        g = self.gen(out)
        self.assertEqual(sorted(b["source_url"] for b in g), [book_url("b681001"), book_url("b681002"), book_url("b681003")])
        self.assertEqual([c for c in m.calls if "gentosha" in c].count(LIST_URL), 1)         # 一覧は1回だけ
        self.assertNotIn(book_url("b682000"), m.calls)                                      # 電子書籍のみの商品ページは取らない
        self.assertEqual(rep["gen_details"], 3)
        self.assertTrue(rep["publishers"][PUB]["ok"])
        b = [x for x in g if x["source_url"] == book_url("b681002")][0]
        self.assertEqual((b["volume"], b["series_title"], b["publisher"], b["label"], b["release_date"], b["author"]),
                         (2, "作品2", PUB, "バーズコミックス", "2026-12-12", "若木未生"))
        self.assertEqual(b["isbn10"], b["isbn13"] and build_backbone.isbnlib.isbn13_to_isbn10(b["isbn13"]))

    def test_detail_cap_and_list_order_and_carry_over(self):
        n = build_backbone.MAX_GEN_DETAILS + 5
        pg = self.pages(n)
        m, out, rep = self.run_(pg)
        self.assertEqual(rep["gen_details"], build_backbone.MAX_GEN_DETAILS)
        first = [c for c in m.calls if "/book/b" in c]
        self.assertEqual(first, [book_url(f"b68100{i}") for i in range(1, build_backbone.MAX_GEN_DETAILS + 1)])   # 一覧の順
        self.assertEqual(len(self.gen(out)), build_backbone.MAX_GEN_DETAILS)
        # 次の日: 載せた本は商品ページを取り直さず、残りを取る
        m2, out2, rep2 = self.run_(pg, prev=out, today=TODAY + datetime.timedelta(days=1))
        self.assertEqual([c for c in m2.calls if "/book/b" in c], [book_url(f"b68100{i}") for i in range(build_backbone.MAX_GEN_DETAILS + 1, n + 1)])
        self.assertEqual(len(self.gen(out2)), n)

    def test_known_books_are_not_refetched_and_kept_even_if_off_the_list(self):
        prev = [old("9784344858398", "2026-12-23"), old("9784344857810", "2027-01-23")]
        pg = {LIST_URL: list_page(("b858398", "旧 1", "コミックス"))}       # 一覧には1冊だけ(もう1冊は一覧から落ちた)
        m, out, _ = self.run_(pg, prev=prev)
        self.assertEqual([c for c in m.calls if "/book/b" in c], [])
        self.assertEqual({b["id"] for b in self.gen(out)}, {"9784344858398", "9784344857810"})

    def test_bad_detail_is_not_listed_and_retried_next_time(self):
        pg = {LIST_URL: list_page(("b681001", "A (1)", "コミックス"), ("b681002", "B (1)", "コミックス"), ("b681003", "C (1)", "コミックス"),
                                  ("b681004", "D (1)", "コミックス")),
              book_url("b681001"): detail_page("A (1)", isbn=None),                              # ISBNなし
              book_url("b681002"): "<html>メンテナンス中</html>",                              # 構造が違う
              book_url("b681003"): detail_page("C (1)", label="幻冬舎ルチル文庫"),                # 小説のレーベル
              book_url("b681004"): detail_page("D (1)")}
        logs = []
        m, out, rep = self.run_(pg, log=logs.append)
        self.assertEqual([b["title"] for b in self.gen(out)], ["D (1)"])
        self.assertTrue(any(PUB in w and "解析に失敗" in w for w in rep["warnings"]))
        self.assertEqual(sum(1 for w in rep["warnings"] if PUB in w and "載せません" in w), 2)

    def test_detail_fetch_failure_is_skipped(self):
        pg = {LIST_URL: list_page(("b681001", "A (1)", "コミックス"), ("b681002", "B (1)", "コミックス")), book_url("b681001"): None,
              book_url("b681002"): detail_page("B (1)")}
        m = FetchMock(pg)
        pubfetch.fetch = lambda url, net=True, use_cache=True: pg.get(url, "<html></html>") if url in pg else "<html></html>"
        out, rep = build_backbone.run(TODAY, [], log=lambda s: None)
        self.assertEqual([b["title"] for b in self.gen(out)], ["B (1)"])

    def test_list_failure_keeps_previous(self):
        prev = [old("9784344858398", "2026-12-23"), old("9784344857810", "2026-11-05")]
        for pg in ("<html></html>", list_page(("b1", "電子だけ", "電子書籍のみ")), None):
            m, out, rep = self.run_({LIST_URL: pg}, prev=prev)
            self.assertEqual({b["id"] for b in self.gen(out)}, {"9784344858398", "9784344857810"})
            self.assertFalse(rep["publishers"][PUB]["ok"])
            self.assertEqual([c for c in m.calls if "/book/b" in c], [])

    def test_never_touches_disallowed_urls(self):
        m, _, _ = self.run_(self.pages(3))
        for c in m.calls:
            if "gentosha" in c:
                for bad in ("changeview=", "action=netshop", "/cart/", "/cgi-bin/", "/api/", "/contact/", "page="):
                    self.assertNotIn(bad, c)

    def test_add_only_so_drop_guard_never_removes(self):
        prev = [old(_isbn(100 + i), f"2026-12-{12 + i:02d}") for i in range(8)]
        _, out, rep = self.run_(self.pages(1), prev=prev)
        self.assertEqual(len(self.gen(out)), 9)       # 前回の8冊は消えず、新しい1冊が加わる
        self.assertFalse(any("激減" in w for w in rep["warnings"]))

    def test_other_publisher_untouched_and_gentosha_failing_does_not_remove_them(self):
        prev = [old("x", "2026-12-10", publisher="小学館")]
        _, out, rep = self.run_({LIST_URL: "<html></html>"}, prev=prev)
        self.assertIn("x", {b["id"] for b in out})
        self.assertFalse(rep["publishers"][PUB]["ok"])


def _isbn(i):
    import isbnlib
    first12 = f"978434485{i:03d}"
    return first12 + isbnlib.isbn13_check(first12)


class GentoshaEmbedTest(unittest.TestCase):
    RULES = es.load_rules()
    NO_OV = {"exclude": [], "exclude_series": [], "include": []}

    def book(self, label):
        return {"id": "9784344858398", "title": "グラスハート 2", "series_key": "グラスハート", "publisher": PUB, "label": label,
                "release_date": "2026-11-24", "author": "若木未生"}

    def test_general_label_passes(self):
        self.assertTrue(es.judge(self.book("バーズコミックス"), None, self.RULES, self.NO_OV)[0])
        self.assertTrue(es.judge(self.book("バーズコミックス スペシャル"), None, self.RULES, self.NO_OV)[0])

    def test_bl_and_tl_labels_are_excluded(self):
        for label in ("リンクスコレクション", "ルチルコレクション", "ルチルコレクション リュクス", "ラブキスボーイズコレクション",
                      "エメリナコレクション", "フェジュコレクション", "エストロコレクション"):
            ok, _, why = es.judge(self.book(label), None, self.RULES, self.NO_OV)
            self.assertFalse(ok, label)
            self.assertIn("NGレーベル", why)


class GentoshaBuildSiteTest(unittest.TestCase):
    def test_publisher_table(self):
        self.assertEqual(build.PUBLISHERS["gentosha"][0], PUB)
        self.assertEqual(build.PUBLISHERS["gentosha"][1], "https://www.gentosha-comics.net/search/g16321.html")
        self.assertEqual(build.PUB_SLUG[PUB], "gentosha")
        self.assertIn(PUB, build.DESCRIPTION)
        self.assertIn("17社", build.SOURCE_NOTE)

    def test_book_appears_in_build(self):
        rec = build_backbone._process(pp.gen_record("b681070", pp.parse_gentosha_detail(fx("detail_b681070.html"))))
        with tempfile.TemporaryDirectory() as td:
            d, docs = Path(td) / "data", Path(td) / "docs"
            d.mkdir()
            docs.mkdir()
            (d / "books.json").write_text(json.dumps([rec], ensure_ascii=False), encoding="utf-8")
            old_docs = build.DOCS
            try:
                build.build(today=datetime.date(2026, 11, 20), data=d, docs=docs, write_lastmod=False)
            finally:
                build.DOCS = old_docs
            h = (docs / "publisher/gentosha/index.html").read_text(encoding="utf-8")
            self.assertIn("グラスハート", h)
            self.assertIn("バーズコミックス", h)
            self.assertIn("https://www.gentosha-comics.net/search/g16321.html", h)
            self.assertIn("幻冬舎コミックス", (docs / "index.html").read_text(encoding="utf-8"))
            self.assertIn("グラスハート", (docs / "date/2026-11-24/index.html").read_text(encoding="utf-8"))
            self.assertIn("17社", (docs / "month/2026-11/index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
