"""芳文社のパーサ（XMLフィード・詳細ページ）、ISBNの付与（画像名・詳細ページ・前回分の再利用）、仮IDの置き換え、失敗時の保持のテスト。
ネットワークには出ない。手書きの小さな断片だけを使う（実ページ・実フィードは持たない）。"""
import datetime
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_backbone
import isbnlib
import noncomic
import parse_pub as pp
import pubfetch

TODAY = datetime.date(2026, 11, 30)
PUB = "芳文社"


def make_isbn(n):
    body = "978483" + "%06d" % n
    return body + isbnlib.isbn13_check(body)


def url_of(series):
    return pp.HOUBUN_COMICS_BASE + "detail.php?p=" + "".join("%%%02X" % b for b in series.encode("euc-jp"))


def item(title, author, vol, label, ymd, isbn=None, series=None):
    img = f"items/comic/h280/{isbn}.jpg" if isbn else ""
    dp = "detail.php?p=" + "".join("%%%02X" % b for b in (series or title).encode("euc-jp"))
    return (f"<Item>\n<Title>{title}</Title><Author>{author}</Author><VolumeNo>{vol}</VolumeNo><Label>{label}</Label>"
            f"<PublicationDate>{ymd}</PublicationDate><ImgURL>{img}</ImgURL><DetailPageURL>{dp}</DetailPageURL></Item>\n")


def feed(*items, magazines=""):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<BibliographicalData>\n<Comics>\n' + "".join(items)
            + f"</Comics>\n<Magazines>{magazines}</Magazines>\n</BibliographicalData>")


MAG = ("<Item><Title>まんがタイムきらら</Title><SubTitle>2027年1月号</SubTitle><Label>3</Label>"
       "<PublicationDate>261128</PublicationDate><ImgURL></ImgURL><DetailPageURL>x</DetailPageURL></Item>")
ISBN_1, ISBN_2, ISBN_3, ISBN_4 = make_isbn(1), make_isbn(2), make_isbn(3), make_isbn(4)


def fmt(isbn):
    return f"{isbn[:3]}-{isbn[3]}-{isbn[4:8]}-{isbn[8:12]}-{isbn[12]}"


def dentry(title, vol, ymd, label, isbn, who="原作:<a href=\"x\">甲</a> 作画:<a href=\"y\">乙</a>"):
    no = f"<span>{vol}巻</span>" if vol else "<span></span>"
    return f'''<div class="entryarea clearfix">
<p class="imagearea"><img src="../items/comic/w214/{isbn}.jpg" alt="" /></p>
<dl class="txtarea">
<dt>{title}</dt>
<dd class="comicsno">{no}（{ymd}発売）</dd>
<dd class="labeltype"><a href="../search/labeldetail.php?p=fuz" class="fuz">{label}</a></dd>
<dd class="writer">{who}</dd>
<dd class="isbn">ISBN：{fmt(isbn)}</dd>
<dd class="price">定価：968円(10%税込)</dd>
<dd class="story">あらすじ（保存しない）。</dd>
</dl></div>'''


def dpage(*entries):
    return '<html><head><meta http-equiv="Content-Type" content="text/html; charset=EUC-JP" /></head><body>' + "".join(entries) + "</body></html>"


FEED = feed(
    item("囚人転生", "原作:いとまん;作画:ホリエリュウ", 5, 18, "261001", ISBN_1),
    item("幌田の本", "幌田", 3, 18, "261001", make_isbn(9)),
    item("トーキョーＳＥＯＵＬラヴ", "作画:鳥梅丸;原作:ねこじたうどん", "", 1, "261005", make_isbn(10)),
    item("アクトアウト　新装版（上）", "冬房承", "", 1, "261214", make_isbn(11)),
    item("アクトアウト　新装版（下）", "冬房承", "", 1, "261214", make_isbn(12)),
    item("新作A", "著者A", 2, 8, "261214"),
    magazines=MAG,
)


class HoubunParserTest(unittest.TestCase):
    def setUp(self):
        self.r = pp.parse_houbun_feed(FEED)

    def by(self, frag):
        return [b for b in self.r if frag in b["title_raw"]][0]

    def test_magazines_ignored_and_count(self):
        self.assertEqual(len(self.r), 6)
        self.assertNotIn("きらら", " ".join(b["title_raw"] for b in self.r))

    def test_basic_fields(self):
        b = self.by("囚人転生")
        self.assertEqual((b["publisher"], b["release_date"], b["isbn13"]), (PUB, "2026-10-01", ISBN_1))   # 261001 → 2026-10-01、ISBNは画像名から
        self.assertEqual(b["title_raw"], "囚人転生　5")
        self.assertEqual(b["label"], "芳文社コミックス/FUZコミックス")   # コード18、NFKC
        self.assertEqual(b["author"], "いとまん / ホリエリュウ")
        self.assertEqual(b["roles"], ["原作", "作画"])
        self.assertEqual(b["source_url"], url_of("囚人転生"))
        self.assertRegex(b["houbun_id"], r"^20261001-[0-9a-f]{8}$")

    def test_plain_author_has_no_roles(self):
        b = self.by("幌田の本")
        self.assertEqual(b["author"], "幌田")
        self.assertNotIn("roles", b)

    def test_label_table(self):
        self.assertEqual(self.by("トーキョー")["label"], "花音コミックス")
        self.assertEqual(self.by("新作A")["label"], "芳文社コミックス")
        self.assertEqual(set(pp.HOUBUN_LABELS), {"1", "4", "5", "6", "8", "18"})

    def test_no_image_means_no_isbn(self):
        self.assertIsNone(self.by("新作A")["isbn13"])

    def test_bad_image_isbn_ignored(self):
        t = feed(item("悪い本", "著", 1, 8, "261201", "9784832206565"))     # チェックディジットが違う
        self.assertIsNone(pp.parse_houbun_feed(t)[0]["isbn13"])

    def test_unknown_label_code(self):
        t = feed(item("謎レーベル", "著", 1, 99, "261201"))
        b = pp.parse_houbun_feed(t)[0]
        self.assertIsNone(b["label"])
        self.assertEqual(b["label_code"], "99")

    def test_volume_through_process(self):
        v = {b["title_raw"]: build_backbone._process(b) for b in self.r}
        a = v["囚人転生　5"]
        self.assertEqual((a["volume"], a["series_title"], a["id"]), (5, "囚人転生", ISBN_1))
        self.assertEqual(a["author_roles"], ["原作", "作画"])
        self.assertIsNone(v["トーキョーＳＥＯＵＬラヴ"]["volume"])          # 巻数なしの単巻
        up, down = v["アクトアウト　新装版　上"], v["アクトアウト　新装版　下"]
        self.assertEqual((up["volume"], down["volume"]), (1, 2))             # （上）（下）→ 1・2
        self.assertEqual(up["series_key"], down["series_key"])
        p = v["新作A　2"]
        self.assertTrue(p["id"].startswith("houbun:"))
        self.assertEqual(p["houbun_id"], p["id"][len("houbun:"):])

    def test_noncomic_keeps_all(self):
        keep, dropped = noncomic.split([build_backbone._process(b) for b in self.r])
        self.assertEqual((len(keep), dropped), (6, []))

    def test_provisional_id_stable_and_unique(self):
        again = pp.parse_houbun_feed(FEED)
        self.assertEqual([b["houbun_id"] for b in self.r], [b["houbun_id"] for b in again])
        self.assertEqual(len({b["houbun_id"] for b in self.r}), len(self.r))

    def test_invalid_date_skipped_and_structure_change_raises(self):
        t = feed(item("日付が変", "著", 1, 8, "261340"), item("良い本", "著", 1, 8, "261201"))
        self.assertEqual([b["title_raw"] for b in pp.parse_houbun_feed(t)], ["良い本　1"])
        for bad in ("<html></html>", "<BibliographicalData><Magazines/></BibliographicalData>", "これはXMLではない"):
            with self.assertRaises(ValueError):
                pp.parse_houbun_feed(bad)

    def test_detail_parser(self):
        h = dpage(dentry("囚人転生", 5, "2026/10/01", "芳文社コミックス/ＦＵＺコミックス", ISBN_1),
                  dentry("囚人転生", 4, "2026/04/28", "芳文社コミックス/ＦＵＺコミックス", ISBN_2),
                  dentry("単巻", None, "2026/10/05", "花音コミックス", ISBN_3))
        r = pp.parse_houbun_detail(h)
        self.assertEqual(r[0], {"volume": 5, "release_date": "2026-10-01", "label": "芳文社コミックス/FUZコミックス", "isbn13": ISBN_1})
        self.assertEqual((r[1]["volume"], r[1]["isbn13"]), (4, ISBN_2))
        self.assertEqual((r[2]["volume"], r[2]["release_date"], r[2]["label"]), (None, "2026-10-05", "花音コミックス"))
        self.assertNotIn("あらすじ", str(r))
        with self.assertRaises(ValueError):
            pp.parse_houbun_detail("<html>変わった</html>")

    def test_euc_jp_charset_only_for_comics_pages(self):
        self.assertEqual(pubfetch._charset(url_of("囚人転生")), "euc-jp")
        self.assertEqual(pubfetch._charset(pp.HOUBUN_FEED_URL), "utf-8")
        self.assertEqual(pubfetch._charset("https://www.hakusensha.co.jp/shinkan/"), "utf-8")
        h = dpage(dentry("囚人転生", 5, "2026/10/01", "芳文社コミックス", ISBN_1))
        self.assertEqual(pp.parse_houbun_detail(h.encode("euc-jp", "replace").decode(pubfetch._charset(url_of("囚人転生"))))[0]["isbn13"], ISBN_1)


def old(i, date, **kw):
    return {"id": i, "isbn13": None, "isbn10": None, "title": "t" + i, "volume": 1, "series_key": "k" + i, "series_title": "t" + i,
            "author": "", "publisher": PUB, "label": "", "release_date": date, "source_url": "u", "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class HoubunBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch
        self._max = build_backbone.MAX_HOUBUN_DETAILS

    def tearDown(self):
        pubfetch.fetch = self._fetch
        build_backbone.MAX_HOUBUN_DETAILS = self._max

    def hb(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def run_(self, pages, prev=(), today=TODAY):
        m = FetchMock(pages)
        pubfetch.fetch = m
        out, rep = build_backbone.run(today, list(prev), log=lambda s: None)
        return m, out, rep

    def test_isbn_from_detail_by_volume_and_date(self):
        f = feed(item("新作A", "著者A", 2, 8, "261214", series="新作A"), item("新作B", "著者B", "", 1, "261220", series="新作B"))
        pages = {pp.HOUBUN_FEED_URL: f,
                 url_of("新作A"): dpage(dentry("新作A", 2, "2026/12/14", "芳文社コミックス", ISBN_1), dentry("新作A", 1, "2026/12/14", "芳文社コミックス", ISBN_2)),
                 url_of("新作B"): dpage(dentry("新作B", None, "2026/12/20", "花音コミックス", ISBN_3))}
        m, out, rep = self.run_(pages)
        s = {b["title"]: b for b in self.hb(out)}
        self.assertEqual(s["新作A　2"]["id"], ISBN_1)                       # 巻数・発売日が一致した2巻のISBN（1巻ではない）
        self.assertEqual(s["新作A　2"]["isbn10"], isbnlib.isbn13_to_isbn10(ISBN_1))
        self.assertEqual(s["新作B"]["isbn13"], ISBN_3)                           # 巻数なしは発売日で照合
        self.assertEqual(s["新作A　2"]["source_url"], url_of("新作A"))
        self.assertEqual(rep["houbun_details"], 2)
        self.assertEqual(m.calls.count(pp.HOUBUN_FEED_URL), 1)
        self.assertEqual(sorted(c for c in m.calls if c.startswith(pp.HOUBUN_COMICS_BASE)), sorted([url_of("新作A"), url_of("新作B")]))

    def test_detail_label_preferred(self):
        f = feed(item("新作A", "著者A", 2, 6, "261214", series="新作A"))
        pages = {pp.HOUBUN_FEED_URL: f, url_of("新作A"): dpage(dentry("新作A", 2, "2026/12/14", "まんがタイムＫＲコミックス", ISBN_1))}
        _, out, _ = self.run_(pages)
        self.assertEqual(self.hb(out)[0]["label"], "まんがタイムKRコミックス")

    def test_detail_date_or_volume_mismatch_not_attached(self):
        f = feed(item("新作A", "著者A", 2, 8, "261214", series="新作A"), item("新作C", "著者C", 3, 8, "261215", series="新作C"))
        pages = {pp.HOUBUN_FEED_URL: f,
                 url_of("新作A"): dpage(dentry("新作A", 2, "2026/12/21", "芳文社コミックス", ISBN_1)),          # 発売日が違う
                 url_of("新作C"): dpage(dentry("新作C", 2, "2026/12/15", "芳文社コミックス", ISBN_2))}          # 巻数が違う
        _, out, _ = self.run_(pages)
        self.assertTrue(all(b["id"].startswith("houbun:") for b in self.hb(out)))

    def test_ambiguous_same_date_volumeless_not_attached(self):
        f = feed(item("新装版（上）", "著", "", 1, "261214", series="新装版"))
        pages = {pp.HOUBUN_FEED_URL: f,
                 url_of("新装版"): dpage(dentry("新装版", None, "2026/12/14", "花音コミックス", ISBN_1), dentry("新装版", None, "2026/12/14", "花音コミックス", ISBN_2))}
        _, out, _ = self.run_(pages)
        self.assertTrue(self.hb(out)[0]["id"].startswith("houbun:"))

    def test_cap_and_window(self):
        build_backbone.MAX_HOUBUN_DETAILS = 2
        rows = [item(f"作品{i}", "著", 1, 8, f"2612{10 + i:02d}", series=f"作品{i}") for i in range(4)]           # 12/10〜13
        rows.append(item("遠い本", "著", 1, 8, "270115", series="遠い本"))                                         # 30日より先
        rows.append(item("過去の本", "著", 1, 8, "261120", series="過去の本"))                                     # 発売済み
        pages = {pp.HOUBUN_FEED_URL: feed(*rows)}
        m, out, rep = self.run_(pages)
        fetched = [c for c in m.calls if c.startswith(pp.HOUBUN_COMICS_BASE)]
        self.assertEqual(fetched, [url_of("作品0"), url_of("作品1")])           # 近い順に最大2件。窓の外は取らない
        self.assertEqual(rep["houbun_details"], 2)
        self.assertEqual(len(self.hb(out)), 6)                                  # ISBNが取れなくても本は残る

    def test_same_series_url_fetched_once(self):
        f = feed(item("連作", "著", 1, 8, "261210", series="連作"), item("連作", "著", 2, 8, "261211", series="連作"))
        pages = {pp.HOUBUN_FEED_URL: f,
                 url_of("連作"): dpage(dentry("連作", 1, "2026/12/10", "芳文社コミックス", ISBN_1), dentry("連作", 2, "2026/12/11", "芳文社コミックス", ISBN_2))}
        m, out, _ = self.run_(pages)
        self.assertEqual(m.calls.count(url_of("連作")), 1)
        self.assertEqual({b["id"] for b in self.hb(out)}, {ISBN_1, ISBN_2})

    def test_no_detail_when_all_isbn_known(self):
        m, out, rep = self.run_({pp.HOUBUN_FEED_URL: feed(item("囚人転生", "著", 5, 18, "261201", ISBN_1))})
        self.assertEqual([c for c in m.calls if c.startswith(pp.HOUBUN_COMICS_BASE)], [])
        self.assertEqual(rep["houbun_details"], 0)

    def test_previous_isbn_reused_without_fetch(self):
        f = feed(item("新作A", "著者A", 2, 8, "261214", series="新作A"))
        pages = {pp.HOUBUN_FEED_URL: f, url_of("新作A"): dpage(dentry("新作A", 2, "2026/12/14", "芳文社コミックス", ISBN_1))}
        _, out1, _ = self.run_(pages)
        m, out2, rep = self.run_({pp.HOUBUN_FEED_URL: f}, prev=out1)             # 詳細ページは今回出ない
        self.assertEqual([c for c in m.calls if c.startswith(pp.HOUBUN_COMICS_BASE)], [])
        self.assertEqual([b["id"] for b in self.hb(out2)], [ISBN_1])

    def test_provisional_replaced_when_isbn_arrives(self):
        no_img = feed(item("新作A", "著者A", 2, 8, "261214", series="新作A"))
        _, out1, _ = self.run_({pp.HOUBUN_FEED_URL: no_img})                     # 詳細ページも空 → 仮ID
        self.assertTrue(self.hb(out1)[0]["id"].startswith("houbun:"))
        with_img = feed(item("新作A", "著者A", 2, 8, "261214", ISBN_4, series="新作A"))   # 画像が付いた
        _, out2, _ = self.run_({pp.HOUBUN_FEED_URL: with_img}, prev=out1)
        self.assertEqual([b["id"] for b in self.hb(out2)], [ISBN_4])             # 仮IDの記録は残らず置き換わる
        self.assertTrue(self.hb(out2)[0]["houbun_id"])

    def test_unknown_label_warns_but_keeps_book(self):
        _, out, rep = self.run_({pp.HOUBUN_FEED_URL: feed(item("謎", "著", 1, 77, "261201", ISBN_1))})
        self.assertIsNone(self.hb(out)[0]["label"])
        self.assertTrue(any("77" in w and PUB in w for w in rep["warnings"]))

    def test_feed_failure_keeps_previous(self):
        prev = [old("houbun:a", "2026-12-14", houbun_id="a"), old("houbun:p", "2026-11-02", houbun_id="p")]
        for page in (None, "<html></html>"):
            _, out, rep = self.run_({pp.HOUBUN_FEED_URL: page}, prev=prev)
            self.assertEqual({b["id"] for b in self.hb(out)}, {"houbun:a", "houbun:p"})
            self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_month_window_merge(self):
        prev = [old("p1", "2026-11-02"), old("f1", "2026-12-05"), old("f2", "2027-01-10")]
        _, out, rep = self.run_({pp.HOUBUN_FEED_URL: feed(item("囚人転生", "著", 5, 18, "261201", ISBN_1))}, prev=prev)
        ids = {b["id"] for b in self.hb(out)}
        self.assertEqual(ids, {"p1", "f2", ISBN_1})          # 過去分と、フィードが扱わない月は残り、フィードが扱う12月は置き換わる
        self.assertTrue(rep["publishers"][PUB]["ok"])

    def test_other_publisher_untouched(self):
        _, out, _ = self.run_({pp.HOUBUN_FEED_URL: FEED}, prev=[old("x", "2026-12-10", publisher="小学館")])
        self.assertIn("x", {b["id"] for b in out})
        self.assertEqual(len(self.hb(out)), 6)


if __name__ == "__main__":
    unittest.main()
