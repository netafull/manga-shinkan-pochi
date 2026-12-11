"""オーバーラップ（over-lap.co.jp）のパーサ（コミック商品一覧・商品ページの表型とdl型）、取得URL、商品ページの上限と引き継ぎ、
失敗時の保持、レーベルによる絞り込み、著者の役割の除去、埋め込みのNGレーベル、ビルドに出ることのテスト。
ネットワークには出ない。fixtures/overlap/ は実ページから必要な部分だけを残した小さな抜粋（書影・あらすじ・価格は入れていない）。"""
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

FIX = ROOT / "fixtures" / "overlap"
TODAY = datetime.date(2026, 12, 11)
PUB = "オーバーラップ"
LIST_URL = pp.OVL_LIST_URL


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


def isbn(i):
    first12 = f"978482401{i:03d}"
    return first12 + isbnlib.isbn13_check(first12)


def old(i, date, **kw):
    return {"id": isbn(i), "isbn13": isbn(i), "isbn10": None, "title": "旧 1", "volume": 1, "series_key": "旧", "series_title": "旧",
            "author": "", "publisher": PUB, "label": "ガルドコミックス", "release_date": date, "source_url": pp.ovl_book_url(isbn(i)),
            "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


def list_page(*items):
    """items: (ISBN-13, 題名, バッジのクラス接頭辞)。"""
    cards = "".join(
        f'<li class="product-card"><a href="/x/product/0/{i}/?cat=COM&swrd="><div class="product-card__info">'
        f'<span class="goods-card__category {b}__badge">レーベル</span><p class="product-card__title">{t}</p></div></a></li>'
        for i, t, b in items)
    return f'<main><ul class="product-cards">{cards}</ul></main>'


def detail_page(title, isbn13, date="2026年12月20日", label="ガルドコミックス", author="青色まろ　原作／転", layout="table"):
    if layout == "table":
        return (f'<h4>{author}</h4><div class="overview"><h3>商品概要</h3><div><h2>{title}</h2><table>'
                f'<tr><td>判型</td><td>B6判</td></tr><tr><td>レーベル</td><td>{label}</td></tr><tr><td>ISBN</td><td>{isbn13}</td></tr>'
                f'<tr><td>発売日</td><td>{date}</td></tr><tr><td>価格</td><td>770円（税込）</td></tr></table></div></div>')
    return (f'<h2>{title}</h2><h4 class="outher">{author}</h4><dl><dt>判型</dt><dd>B6判</dd><dt>レーベル</dt><dd>{label}</dd>'
            f'<dt>ISBN</dt><dd>{isbn13}</dd><dt>発売日</dt><dd>{date}</dd><dt>価格</dt><dd>770円（税込）</dd></dl>')


class OverlapParserTest(unittest.TestCase):
    def test_list_isbn_from_url_in_page_order(self):
        r = pp.parse_overlap_list(fx("list.html"))
        self.assertEqual([x["isbn13"] for x in r], ["9784824020222", "9784824019974", "9784824020000", "9784824019622",
                                                     "9784824019462", "9784824019899", "9784824019158"])
        self.assertEqual([x["cat"] for x in r], ["CGB", "LIQ", "LPB", "CQB", "CGB", "CGB", "LIQ"])
        self.assertEqual(r[4]["title"], "お気楽領主の楽しい領地防衛 9 特装版")
        self.assertEqual(set(r[0]), {"isbn13", "title", "cat"})
        self.assertTrue(all(isbnlib.valid_isbn13(x["isbn13"]) for x in r))

    def test_list_skips_invalid_and_duplicates_and_structure_change_raises(self):
        r = pp.parse_overlap_list(list_page((isbn(1), "A 1", "cgb"), (isbn(1), "A 1 重複", "cgb"), ("9784824019463", "検証失敗", "cgb"),
                                              ("LQT0045", "ISBNでない", "liq"), (isbn(2), "B 2", "xyz")))
        self.assertEqual([(x["isbn13"], x["cat"]) for x in r], [(isbn(1), "CGB"), (isbn(2), None)])
        with self.assertRaises(ValueError):
            pp.parse_overlap_list("<html></html>")
        self.assertEqual(pp.parse_overlap_list(list_page(("LQT0045", "x", "liq"))), [])

    def test_detail_table_layout(self):
        d = pp.parse_overlap_detail(fx("detail_9784824019462_gardo_tokusou.html"))
        self.assertEqual(d, {"title": "お気楽領主の楽しい領地防衛 9 特装版", "author": "青色まろ / 赤池 宗 / 転", "label": "ガルドコミックス",
                             "format": "B6判", "isbn13": "9784824019462", "release_date": "2026-11-20"})
        self.assertTrue(pp.ovl_is_comic(d, "9784824019462"))

    def test_detail_unreleased_and_other_labels(self):
        d = pp.parse_overlap_detail(fx("detail_9784824020222_gardo_unreleased.html"))
        self.assertEqual((d["title"], d["author"], d["release_date"], d["isbn13"]), ("女騎士塾に入学したら、弟スキルで無限甘やかされ！？ 1", "長谷良えりあ", "2027-01-20", "9784824020222"))
        d = pp.parse_overlap_detail(fx("detail_9784824019622_crie.html"))
        self.assertEqual((d["label"], d["author"], d["release_date"]), ("クリエコミックス", "むしろ", "2026-12-15"))

    def test_detail_dl_layout(self):
        d = pp.parse_overlap_detail(fx("detail_9784824019974_liqulle.html"))
        self.assertEqual((d["title"], d["author"], d["label"], d["release_date"]), ("アイラブユーは恋の沼", "汐にがり", "リキューレコミックス", "2027-01-15"))
        d = pp.parse_overlap_detail(fx("detail_9784824020000_loveparfait.html"))
        self.assertEqual((d["author"], d["label"], d["isbn13"]), ("赤井七味 / 七原みさ", "ラブパルフェコミックス", "9784824020000"))

    def test_record_has_only_bibliographic_facts(self):
        d = pp.parse_overlap_detail(fx("detail_9784824019462_gardo_tokusou.html"))
        rec = pp.ovl_record(d)
        self.assertEqual(set(rec), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})
        self.assertEqual(rec["source_url"], "https://over-lap.co.jp/Form/Product/ProductDetail.aspx?shop=0&pid=9784824019462")
        self.assertNotIn("770", json.dumps(rec))      # 価格は持たない

    def test_detail_bad_values(self):
        self.assertIsNone(pp.parse_overlap_detail(detail_page("X 1", "9784824019463"))["isbn13"])      # チェックディジット違い
        self.assertIsNone(pp.parse_overlap_detail(detail_page("X 1", isbn(1), date="未定"))["release_date"])
        self.assertEqual(pp.parse_overlap_detail(detail_page("X 1", isbn(1), date="2027年02月05日"))["release_date"], "2027-02-05")
        with self.assertRaises(ValueError):
            pp.parse_overlap_detail("<html>メンテナンス中</html>")

    def test_is_comic_by_label_and_isbn_match(self):
        base = pp.parse_overlap_detail(detail_page("X 1", isbn(1)))
        for label, ok in (("ガルドコミックス", True), ("クリエコミックス", True), ("リキューレコミックス", True), ("ラブパルフェコミックス", True),
                          ("オーバーラップコミックス", True), ("オーバーラップ文庫", False), ("オーバーラップノベルス", False), (None, False)):
            self.assertEqual(pp.ovl_is_comic({**base, "label": label}, isbn(1)), ok, label)
        self.assertFalse(pp.ovl_is_comic(base, isbn(2)))      # 一覧のISBNと食い違う
        self.assertFalse(pp.ovl_is_comic({**base, "release_date": None}, isbn(1)))

    def test_authors(self):
        self.assertEqual(pp._ovl_authors("青色まろ　原作／赤池 宗　原作イラスト／転"), ["青色まろ", "赤池 宗", "転"])
        self.assertEqual(pp._ovl_authors("甲　漫画／乙　原作"), ["甲", "乙"])
        self.assertEqual(pp._ovl_authors("汐にがり "), ["汐にがり"])
        self.assertEqual(pp._ovl_authors(""), [])

    def test_urls(self):
        self.assertEqual(LIST_URL, "https://over-lap.co.jp/Form/Product/ProductList.aspx?cat=COM&dpcnt=60")
        self.assertNotIn("pno=", LIST_URL)
        self.assertEqual(pp.ovl_fetch_url("9784824019462", "CGB"), "https://over-lap.co.jp/Form/Product/ProductDetail.aspx?shop=0&pid=9784824019462&vid=&cat=CGB&swrd=")
        self.assertIn("cat=COM", pp.ovl_fetch_url("9784824019462"))
        self.assertEqual(pp.ovl_isbn_of(pp.ovl_book_url("9784824019462")), "9784824019462")

    def test_volumes(self):
        cases = {"お気楽領主の楽しい領地防衛 9　特装版": ("お気楽領主の楽しい領地防衛", 9),
                 "異種族恋愛相談所！ 1　～人間と魔族の恋愛お手伝いします～": ("異種族恋愛相談所!", 1),
                 "バズれアリス 3　【追放聖女】応援（いいね）や祈り（スパチャ）が力になるので動画配信やってみます！【異世界⇒日本】": ("バズれアリス", 3),
                 "地雷系ヘビー級ラバー 2　特装版": ("地雷系ヘビー級ラバー", 2),
                 "アイラブユーは恋の沼": ("アイラブユーは恋の沼", None)}
        for raw, (title, vol) in cases.items():
            _k, v, disp, _f = pp.parse_title(pp.volume_hint(raw, PUB))
            self.assertEqual((disp, v), (title, vol), raw)
        self.assertEqual(pp.parse_title(pp.volume_hint("お気楽領主の楽しい領地防衛 9　特装版", PUB))[3], ["特装版"])

    def test_noncomic_keeps_comics(self):
        rec = build_backbone._process(pp.ovl_record(pp.parse_overlap_detail(fx("detail_9784824019462_gardo_tokusou.html"))))
        self.assertFalse(noncomic.judge(rec)[0])
        self.assertEqual((rec["volume"], rec["series_title"], rec["label"], rec["publisher"], rec["editions"]), (9, "お気楽領主の楽しい領地防衛", "ガルドコミックス", PUB, ["特装版"]))


class OverlapBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def ovl(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), today=TODAY, log=None):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=log or (lambda s: None))
        return m, out, rep

    def pages(self, n=3, label="ガルドコミックス", layout="table"):
        pg = {LIST_URL: list_page(*[(isbn(i), f"作品{i} {i}", "cgb") for i in range(1, n + 1)])}
        for i in range(1, n + 1):
            pg[pp.ovl_fetch_url(isbn(i), "CGB")] = detail_page(f"作品{i} {i}", isbn(i), date=f"2026年12月{10 + i}日", label=label, layout=layout)
        return pg

    def test_first_run_fetches_list_once_and_details_in_list_order(self):
        m, out, rep = self.run_(self.pages(3))
        o = self.ovl(out)
        self.assertEqual(sorted(b["id"] for b in o), sorted(isbn(i) for i in (1, 2, 3)))
        self.assertEqual(m.calls.count(LIST_URL), 1)
        self.assertEqual([c for c in m.calls if "ProductDetail" in c], [pp.ovl_fetch_url(isbn(i), "CGB") for i in (1, 2, 3)])
        self.assertEqual(rep["ovl_details"], 3)
        self.assertTrue(rep["publishers"][PUB]["ok"])
        b = [x for x in o if x["id"] == isbn(2)][0]
        self.assertEqual((b["volume"], b["series_title"], b["label"], b["release_date"], b["author"], b["publisher"]),
                         (2, "作品2", "ガルドコミックス", "2026-12-12", "青色まろ / 転", PUB))
        self.assertEqual(b["source_url"], pp.ovl_book_url(isbn(2)))
        self.assertEqual(b["isbn10"], isbnlib.isbn13_to_isbn10(isbn(2)))

    def test_dl_layout_works_in_run(self):
        _, out, _ = self.run_(self.pages(2, label="リキューレコミックス", layout="dl"))
        self.assertEqual([b["label"] for b in self.ovl(out)], ["リキューレコミックス"] * 2)

    def test_detail_cap_and_carry_over(self):
        n = build_backbone.MAX_OVL_DETAILS + 4
        pg = self.pages(n)
        m, out, rep = self.run_(pg)
        cap = build_backbone.MAX_OVL_DETAILS
        self.assertEqual(rep["ovl_details"], cap)
        self.assertEqual([c for c in m.calls if "ProductDetail" in c], [pp.ovl_fetch_url(isbn(i), "CGB") for i in range(1, cap + 1)])
        m2, out2, _ = self.run_(pg, prev=out, today=TODAY + datetime.timedelta(days=1))
        self.assertEqual([c for c in m2.calls if "ProductDetail" in c], [pp.ovl_fetch_url(isbn(i), "CGB") for i in range(cap + 1, n + 1)])   # 載せた本は取り直さない
        self.assertEqual(len(self.ovl(out2)), n)

    def test_known_books_kept_even_if_off_the_list(self):
        prev = [old(1, "2026-12-20"), old(50, "2027-01-20")]
        m, out, _ = self.run_({LIST_URL: list_page((isbn(1), "旧 1", "cgb"))}, prev=prev)
        self.assertEqual([c for c in m.calls if "ProductDetail" in c], [])
        self.assertEqual({b["id"] for b in self.ovl(out)}, {isbn(1), isbn(50)})

    def test_non_comic_label_mismatch_and_broken_pages_are_not_listed(self):
        pg = {LIST_URL: list_page((isbn(1), "A 1", "cgb"), (isbn(2), "B 1", "cgb"), (isbn(3), "C 1", "cgb"), (isbn(4), "D 1", "cgb"), (isbn(5), "E 1", "cgb")),
              pp.ovl_fetch_url(isbn(1), "CGB"): detail_page("A 1", isbn(1), label="オーバーラップ文庫"),     # 小説のレーベル
              pp.ovl_fetch_url(isbn(2), "CGB"): detail_page("B 1", isbn(9)),                                   # 一覧とISBNが食い違う
              pp.ovl_fetch_url(isbn(3), "CGB"): "<html>メンテナンス中</html>",                              # 構造が違う
              pp.ovl_fetch_url(isbn(4), "CGB"): None,                                                          # 取得失敗
              pp.ovl_fetch_url(isbn(5), "CGB"): detail_page("E 1", isbn(5))}
        m, out, rep = self.run_(pg)
        self.assertEqual([b["id"] for b in self.ovl(out)], [isbn(5)])
        self.assertEqual(sum(1 for w in rep["warnings"] if PUB in w and "載せません" in w), 2)
        self.assertTrue(any(PUB in w and "解析に失敗" in w for w in rep["warnings"]))

    def test_list_failure_keeps_previous(self):
        prev = [old(1, "2026-12-20"), old(2, "2026-11-05")]
        for pg in ("<html></html>", list_page(("LQT0045", "x", "liq")), None):
            m, out, rep = self.run_({LIST_URL: pg}, prev=prev)
            self.assertEqual({b["id"] for b in self.ovl(out)}, {isbn(1), isbn(2)})
            self.assertFalse(rep["publishers"][PUB]["ok"])
            self.assertEqual([c for c in m.calls if "ProductDetail" in c], [])

    def test_add_only_so_drop_guard_never_removes(self):
        prev = [old(100 + i, f"2026-12-{12 + i:02d}") for i in range(8)]
        _, out, rep = self.run_(self.pages(1), prev=prev)
        self.assertEqual(len(self.ovl(out)), 9)
        self.assertFalse(any("激減" in w for w in rep["warnings"]))

    def test_other_publishers_untouched(self):
        prev = [old(1, "2026-12-20", publisher="小学館", id="x")]
        _, out, rep = self.run_({LIST_URL: "<html></html>"}, prev=prev)
        self.assertIn("x", {b["id"] for b in out})
        self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_only_overlap_host_is_used(self):
        m, _, _ = self.run_(self.pages(3))
        for c in m.calls:
            if "over-lap" in c:
                self.assertTrue(c.startswith("https://over-lap.co.jp/"), c)
            self.assertNotIn("kodansha", c)


class OverlapEmbedTest(unittest.TestCase):
    RULES = es.load_rules()
    NO_OV = {"exclude": [], "exclude_series": [], "include": []}

    def book(self, label):
        return {"id": "9784824019462", "title": "お気楽領主の楽しい領地防衛 9", "series_key": "お気楽領主の楽しい領地防衛", "publisher": PUB,
                "label": label, "release_date": "2026-11-20", "author": "青色まろ"}

    def test_gardo_passes(self):
        self.assertTrue(es.judge(self.book("ガルドコミックス"), None, self.RULES, self.NO_OV)[0])

    def test_adult_oriented_labels_are_excluded(self):
        for label in ("ラブパルフェコミックス", "リキューレコミックス", "クリエコミックス"):
            ok, _, why = es.judge(self.book(label), None, self.RULES, self.NO_OV)
            self.assertFalse(ok, label)
            self.assertIn("NGレーベル", why)


class OverlapBuildSiteTest(unittest.TestCase):
    def test_publisher_table(self):
        self.assertEqual(build.PUBLISHERS["overlap"][0], PUB)
        self.assertEqual(build.PUBLISHERS["overlap"][1], "https://over-lap.co.jp/Form/Product/ProductList.aspx?cat=COM")
        self.assertEqual(build.PUB_SLUG[PUB], "overlap")
        self.assertIn(PUB, build.DESCRIPTION)
        self.assertIn("18社", build.SOURCE_NOTE)

    def test_book_appears_in_build(self):
        rec = build_backbone._process(pp.ovl_record(pp.parse_overlap_detail(fx("detail_9784824019462_gardo_tokusou.html"))))
        with tempfile.TemporaryDirectory() as td:
            d, docs = Path(td) / "data", Path(td) / "docs"
            d.mkdir()
            docs.mkdir()
            (d / "books.json").write_text(json.dumps([rec], ensure_ascii=False), encoding="utf-8")
            old_docs = build.DOCS
            try:
                build.build(today=datetime.date(2026, 11, 15), data=d, docs=docs, write_lastmod=False)
            finally:
                build.DOCS = old_docs
            h = (docs / "publisher/overlap/index.html").read_text(encoding="utf-8")
            self.assertIn("お気楽領主の楽しい領地防衛", h)
            self.assertIn("ガルドコミックス", h)
            self.assertIn("https://over-lap.co.jp/Form/Product/ProductList.aspx?cat=COM", h)
            self.assertIn("オーバーラップ", (docs / "index.html").read_text(encoding="utf-8"))
            self.assertIn("お気楽領主の楽しい領地防衛", (docs / "date/2026-11-20/index.html").read_text(encoding="utf-8"))
            self.assertIn("18社", (docs / "month/2026-11/index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
