"""一二三書房・文藝春秋・マイクロマガジン社（2027-01-01 追加）のパーサ、取得URLと回数、詳細ページの上限と引き継ぎ、
失敗時の保持、除外の規則、403/429 での停止、ビルドに出ることのテスト。
ネットワークには出ない。fixtures/{hifumi,bunshun,micromagazine}/ は実ページ（2027-01-01取得）から必要な部分だけを残した抜粋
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
import isbnlib
import parse_pub as pp
import pubfetch

FIX = ROOT / "fixtures"
TODAY = datetime.date(2027, 1, 5)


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


# ---------- 一二三書房 ----------
class HifumiParserTest(unittest.TestCase):
    def test_fixture(self):
        r = pp.parse_hifumi_list(fx("hifumi/release-list.html"))
        self.assertEqual(len(r), 15)   # 22件のうち、コミックスのレーベルだけ（小説7件を除く）
        self.assertTrue(all("コミックス" in b["label"] for b in r))
        b = [x for x in r if x["isbn13"] == "9784824208491"][0]
        self.assertEqual((b["release_date"], b["label"], b["author"], b["publisher"], b["source_url"]),
                         ("2027-01-06", "ラヴァーレコミックス", "富士とまと / 犬井わん太 / くにみつ", "一二三書房",
                          "https://hifumi.co.jp/lineup/9784824208491/"))
        self.assertEqual(set(b), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})

    def test_ebook_first_date_uses_paper_date(self):
        r = pp.parse_hifumi_list(fx("hifumi/release-list.html"))
        b = [x for x in r if x["isbn13"] == "9784824208477"][0]   # 「2027/01/06（電子版先行販売 2026/12/04）」
        self.assertEqual(b["release_date"], "2027-01-06")

    def test_structure_change_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_hifumi_list("<html>メンテナンス中</html>")


class HifumiRunTest(RunBase):
    PUB = "一二三書房"

    def test_one_request_and_books(self):
        m, o, rep, _ = self.run_({pp.HIFUMI_URL: fx("hifumi/release-list.html")})
        self.assertEqual([c for c in m.calls if "hifumi" in c], [pp.HIFUMI_URL])
        self.assertEqual(len(o), 15)
        self.assertTrue(rep["publishers"][self.PUB]["ok"])

    def test_failure_keeps_previous(self):
        prev = [self.old(1, "2027-01-10", "978482420")]
        _m, o, rep, _ = self.run_({}, prev=prev)
        self.assertEqual([b["id"] for b in o], [prev[0]["id"]])
        self.assertFalse(rep["publishers"][self.PUB]["ok"])


# ---------- 文藝春秋 ----------
class BunshunParserTest(unittest.TestCase):
    def test_fixtures(self):
        self.assertEqual(len(pp.parse_bunshun_list(fx("bunshun/latest.html"))), 4)
        self.assertEqual(len(pp.parse_bunshun_list(fx("bunshun/soon.html"))), 8)
        self.assertEqual(len(pp.parse_bunshun_list(fx("bunshun/monthly.html"))), 5)
        b = pp.parse_bunshun_list(fx("bunshun/monthly.html"))[0]
        self.assertEqual((b["isbn13"], b["title_raw"], b["release_date"], b["label"], b["publisher"], b["source_url"]),
                         ("9784160092297", "コミック 鬼平犯科帳129", "2026-12-16", None, "文藝春秋",
                          "https://books.bunshun.jp/ud/book/num/9784160092297"))
        self.assertEqual(set(b), {"isbn13", "title_raw", "author", "publisher", "label", "release_date", "source_url"})

    def test_structure_change_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_bunshun_list("<html>メンテナンス中</html>")


class BunshunRunTest(RunBase):
    PUB = "文藝春秋"

    def test_three_requests_and_dedup(self):
        pages = {u: fx(f"bunshun/{n}.html") for u, n in zip(pp.BUNSHUN_URLS, ("latest", "soon", "monthly"))}
        m, o, rep, _ = self.run_(pages)
        self.assertEqual([c for c in m.calls if "bunshun" in c], pp.BUNSHUN_URLS)
        self.assertEqual(len(o), 13)   # 4+8+5 のうち latest と soon の重複4件を除く
        self.assertTrue(rep["publishers"][self.PUB]["ok"])

    def test_failure_keeps_previous(self):
        prev = [self.old(1, "2027-01-10", "978416392")]
        _m, o, rep, _ = self.run_({}, prev=prev)
        self.assertEqual([b["id"] for b in o], [prev[0]["id"]])
        self.assertFalse(rep["publishers"][self.PUB]["ok"])


# ---------- マイクロマガジン社 ----------
def micro_detail(no, title, date, isbn13, label="ライドコミックス"):
    return (f'<section class="s-detail"><div class="d-image"><dl><dt>発売日</dt><dd>{date}</dd>'
            f'<dt>ISBN</dt><dd>{isbn13}</dd></dl><div class="d-label"><a href="/search/?search_label=9">'
            f'<h3><span>{label}</span></h3></a></div></div><div class="d-doc"><div class="d-head">'
            f'<h2 class="-title">{title}</h2><p class="-author"><span>漫画：<a href="/search/?authors[]=1">作者A</a></span></p>'
            f'</div></div></section>')


class MicroParserTest(unittest.TestCase):
    def test_list_fixture(self):
        r = pp.parse_micro_list(fx("micromagazine/list.html"))
        self.assertEqual(len(r), 30)
        self.assertEqual(r[0], {"micro_id": "2226", "title": "＃神奈川に住んでるエルフ 7"})

    def test_detail_fixtures(self):
        d = pp.parse_micro_detail(fx("micromagazine/detail_2295.html"))
        self.assertEqual((d["title"], d["author"], d["label"], d["isbn13"], d["release_date"]),
                         ("比翼は連理を望まない 3", "梁世いづる / 安崎依代 / 縞", "ライドコミックス", "9784825001398", "2027-02-26"))
        self.assertTrue(pp.micro_is_comic(d, "2027-01-05"))
        d2 = pp.parse_micro_detail(fx("micromagazine/detail_2226.html"))   # 発売日 2030-01-12 は仮の日付
        self.assertEqual(d2["release_date"], "2030-01-12")
        self.assertFalse(pp.micro_is_comic(d2, "2027-01-05"))

    def test_structure_change_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_micro_list("<html>メンテナンス中</html>")
        with self.assertRaises(ValueError):
            pp.parse_micro_detail("<html>メンテナンス中</html>")

    def test_book_id(self):
        self.assertEqual(pp.micro_book_id("https://micromagazine.co.jp/book/?book_no=2295"), "2295")
        self.assertIsNone(pp.micro_book_id("https://example.invalid/"))


class MicroRunTest(RunBase):
    PUB = "マイクロマガジン社"

    def pages(self, n_detail=30):
        items = pp.parse_micro_list(fx("micromagazine/list.html"))
        pages = {pp.MICRO_LIST_URL: fx("micromagazine/list.html")}
        for i, it in enumerate(items[:n_detail]):
            pages[pp.micro_book_url(it["micro_id"])] = micro_detail(
                it["micro_id"], it["title"], "2027年01月28日", isbn("978482500", i + 1))
        return pages

    def test_detail_cap_and_books(self):
        m, o, rep, _ = self.run_(self.pages())
        details = [c for c in m.calls if "micromagazine" in c and "book_no" in c]
        self.assertEqual(len(details), build_backbone.MAX_MICRO_DETAILS)
        self.assertEqual(len(o), build_backbone.MAX_MICRO_DETAILS)
        self.assertEqual(rep["micro_details"], build_backbone.MAX_MICRO_DETAILS)

    def test_known_books_not_refetched(self):
        pages = self.pages()
        items = pp.parse_micro_list(fx("micromagazine/list.html"))
        prev = [dict(self.old(1, "2027-01-28", "978482500"),
                     source_url=pp.micro_book_url(items[0]["micro_id"]))]
        m, o, _rep, _ = self.run_(pages, prev=prev)
        details = [c for c in m.calls if "micromagazine" in c and "book_no" in c]
        self.assertNotIn(pp.micro_book_url(items[0]["micro_id"]), details)
        self.assertEqual(len(o), build_backbone.MAX_MICRO_DETAILS + 1)   # 前回分を引き継ぐ

    def test_failure_keeps_previous(self):
        prev = [self.old(1, "2027-01-10", "978482500")]
        _m, o, rep, _ = self.run_({}, prev=prev)
        self.assertEqual([b["id"] for b in o], [prev[0]["id"]])
        self.assertFalse(rep["publishers"][self.PUB]["ok"])


class HostsAndAmazonTest(RunBase):
    PUB = "一二三書房"

    def test_only_expected_hosts_and_no_kodansha(self):
        m, _o, _r, _ = self.run_({})
        allowed = {"hifumi.co.jp", "books.bunshun.jp", "micromagazine.co.jp"}
        new = [c for c in m.calls if any(h in c for h in allowed)]
        self.assertTrue(new)
        for c in m.calls:
            self.assertNotIn("kodansha", c)
            self.assertNotIn("comicride", c)   # レーベル公式には触らない
        self.assertEqual(len(new), 1 + 3 + 1)   # 失敗時: 一二三1・文藝春秋3・マイクロ一覧1（詳細は取らない）

    def test_host_gap_is_8s_for_new_hosts(self):
        for h in ("hifumi.co.jp", "books.bunshun.jp", "micromagazine.co.jp"):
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
            code = 429 if "hifumi" in req.full_url else 403
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b""))
        with mock.patch.object(pubfetch.urllib.request, "urlopen", urlopen):
            self.assertIsNone(pubfetch.fetch("https://hifumi.co.jp/release-list/", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://hifumi.co.jp/lineup/9784824208491/", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://micromagazine.co.jp/search/?search_genre=4", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://micromagazine.co.jp/book/?book_no=2295", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://www.shogakukan.co.jp/x", use_cache=False))
            self.assertIsNone(pubfetch.fetch("https://www.shogakukan.co.jp/y", use_cache=False))
        self.assertEqual(calls, ["https://hifumi.co.jp/release-list/", "https://micromagazine.co.jp/search/?search_genre=4",
                                 "https://www.shogakukan.co.jp/x", "https://www.shogakukan.co.jp/y"])   # 既存の社は従来どおり
        self.assertEqual(pubfetch._blocked, {"hifumi.co.jp": 429, "micromagazine.co.jp": 403})


class BuildSiteTest(unittest.TestCase):
    def test_publisher_table(self):
        for slug, name in (("hifumi", "一二三書房"), ("bunshun", "文藝春秋"), ("micromagazine", "マイクロマガジン社")):
            self.assertEqual(build.PUBLISHERS[slug][0], name)
            self.assertEqual(build.PUB_SLUG[name], slug)
            self.assertIn(name, build.DESCRIPTION)
        self.assertIn("25社", build.SOURCE_NOTE)

    def test_books_appear_in_build(self):
        recs = [build_backbone._process(b) for b in (
            pp.parse_hifumi_list(fx("hifumi/release-list.html"))[:1]
            + pp.parse_bunshun_list(fx("bunshun/latest.html"))[:1]
            + [pp.micro_record("2295", pp.parse_micro_detail(fx("micromagazine/detail_2295.html")))])]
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
            self.assertIn("お局様", (docs / "publisher/hifumi/index.html").read_text(encoding="utf-8"))
            self.assertIn("ラヴァーレコミックス", (docs / "publisher/hifumi/index.html").read_text(encoding="utf-8"))
            self.assertIn("夜をまたいで", (docs / "publisher/bunshun/index.html").read_text(encoding="utf-8"))
            self.assertIn("比翼は連理を望まない", (docs / "publisher/micromagazine/index.html").read_text(encoding="utf-8"))
            self.assertIn("25社", (docs / "month/2027-01/index.html").read_text(encoding="utf-8"))


class GluedVolumeTest(unittest.TestCase):
    """一二三書房・文藝春秋は巻数が空白なしで題名に付く（2027-01-02の実データで巻数が読めていなかった）。"""
    def test_glued_volume(self):
        for raw, pub, exp in [("お局様！三十路OLの転職１", pp.HIFUMI_PUB, ("お局様!三十路OLの転職", 1)),
                              ("コミック 鬼平犯科帳129", pp.BUNSHUN_PUB, ("コミック 鬼平犯科帳", 129)),
                              ("たいていのことはめんどくさい 3", pp.BUNSHUN_PUB, ("たいていのことはめんどくさい", 3)),
                              ("夜をまたいで", pp.BUNSHUN_PUB, ("夜をまたいで", None))]:
            _k, vol, disp, _f = pp.parse_title(pp.volume_hint(raw, pub))
            self.assertEqual((disp, vol), exp)

    def test_other_publishers_unchanged(self):
        self.assertEqual(pp.volume_hint("物語2", "小学館"), "物語2")


if __name__ == "__main__":
    unittest.main()
