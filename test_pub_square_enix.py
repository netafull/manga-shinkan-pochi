"""スクウェア・エニックスのパーサ、ISBN付与（新刊一覧との突き合わせ）、仮IDの安定性、前回ISBNの引き継ぎのテスト。
ネットワークには出ない。手書きの小さな断片だけを使う（実ページは持たない）。"""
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
PUB = "スクウェア・エニックス"


def make_isbn(n):
    body = "978430" + "%06d" % n
    return body + isbnlib.isbn13_check(body)


def crow(date, mag, title, roles="", price="定価\t\t：792円（税込）"):
    more = f'<div class="moreTxt"><p>\n\t{roles}\t</p></div>' if roles is not None else ""
    return f'''<li><span class="dates">{date}</span>
<div class="cont fo13">
<span class="tit01 fo11">{mag}</span>
<p class="tit02 fo15">{title}</p>
{more}
<p>\n\t{price}\n</p>
</div>
</li>'''


def cpage(*rows):
    return '<html><body><ul class="calendarList fo15">' + "".join(rows) + "</ul></body></html>"


CAL = cpage(
    crow("2026.12.7", "マンガＵＰ！", "皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～（コミック）　9",
         "原作：柊一葉　原作：硝音あや　漫画：吉村悠希"),
    crow("2026.12.7", "マンガＵＰ！", "育成スキルはもういらない　15",
         "原作：黒おーじ（GAノベル／ＳＢクリエイティブ刊）　漫画：たかはし慶行　キャラクター原案：teffish"),
    crow("2026.12.7", "マンガＵＰ！", "それゆけ!! 魔界学校　下巻(完)", "漫画・脚本：モロやん　原作：カバー株式会社"),
    crow("2026.12.7", "マンガＵＰ！", "英雄教室　24(完)", "著者：藤代健"),
    crow("2026.12.7", "SQEXノベル", "私、能力は平均値でって言ったよね！　22", "著者：ＦＵＮＡ　イラスト：亜方 逸樹"),
    crow("2026.12.9", "ビッグガンガン", "薬屋のひとりごと外伝 小蘭回想録　2　特装版　小冊子付き", "原作：日向夏　漫画：七緒一綺"),
    crow("2026.12.9", "ビッグガンガン", "薬屋のひとりごと外伝 小蘭回想録　2", "原作：日向夏　漫画：七緒一綺"),
    crow("2026.12.15", "ゲーム関連", "ドラゴンクエストウォーク 公式ファンブック 7th Anniversary　", "編集：スクウェア・エニックス"),
    crow("2026.12.15", "ゲーム関連", "アズールレーン　9th Anniversary Art Collection　", "企画・制作：スクウェア・エニックス"),
    crow("2026.12.4", "ヤングガンガン", "福井梨莉華 ヤングガンガンデジタル限定写真集「君といる日は、よく笑う。」　",
         "モデル：福井梨莉華　撮影：西條彰仁", price="価格\t\t：1,650円（税込）"),
    crow("2026.12.22", "ガンガンBLiss", "カメレオンはてのひらに恋をする。　5", "著者：厘てく"),
    crow("2026.12.25", "Gファンタジー", "『ディズニー ツイステッドワンダーランド』アンソロジーコミック　Vol.3", "原作・監修：ウォルト・ディズニー・ジャパン株式会社"),
)


def litem(isbn, mag, date, title, vol):
    col2 = f'<span class="numCol2">{vol}</span>' if vol is not None else ""
    return f'''<li class="comic_article">
<p class="tit fo11">{mag}</p>
<p class="img01"><a href="/top/comics/detail/{isbn}/"><img src="/top/shoei/{isbn}.jpg" alt="x" ></a></p>
<span class="dates fo15">{date}</span>
<p class="txt fo15"><span class="numCol">{title}</span>{col2}</p>
<p class="btn fo14"><a href="/top/comics/detail/{isbn}/">詳しく見る</a></p>
</li>'''


def lpage(*items):
    return '<html><body><ul class="listComics clearfix">' + "".join(items) + "</ul></body></html>"


ISBN_A, ISBN_B, ISBN_C = make_isbn(1), make_isbn(2), make_isbn(3)
LIST = lpage(
    litem(ISBN_A, "マンガＵＰ！", "2026.12.7", "皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～（コミック）", "9"),
    litem(ISBN_B, "ビッグガンガン", "2026.12.9", "薬屋のひとりごと外伝 小蘭回想録", "2 特装版 小冊子付き"),
    litem(ISBN_C, "ヤングガンガン", "2026.11.20", "山田あい ヤングガンガンデジタル限定写真集「 I のカタチ。」", None),
    litem("1000000000139", "ヤングガンガン", "2026.11.20", "管理番号だけの写真集", None),   # ISBNでないID→捨てる
    litem("9784301009999", "ガンガンONLINE", "2026.11.12", "ISBNのチェックディジットが違う本", "1"),   # 桁は合うが不正→捨てる
)


class SqexParserTest(unittest.TestCase):
    def setUp(self):
        self.r = pp.parse_sqex_calendar(CAL)

    def by(self, frag):
        return [b for b in self.r if frag in b["title_raw"]]

    def test_exclusions(self):
        titles = " ".join(b["title_raw"] for b in self.r)
        self.assertNotIn("私、能力は平均値", titles)       # SQEXノベル
        self.assertNotIn("アズールレーン", titles)          # ゲーム関連
        self.assertNotIn("ファンブック", titles)            # ゲーム関連
        self.assertEqual(len(self.r), 9)                    # 12行 - ノベル1 - ゲーム関連2（写真集はここでは残り、noncomic が読み込み時に除く）

    def test_noncomic_drops_photobook(self):
        recs = [build_backbone._process(b) for b in self.r]
        keep, dropped = noncomic.split(recs)
        self.assertEqual(len(keep), 8)
        self.assertEqual([b["title"][:5] for b, _ in dropped], ["福井梨莉華"])

    def test_basic_fields(self):
        b = self.by("皇帝陛下")[0]
        self.assertEqual((b["publisher"], b["release_date"]), (PUB, "2026-12-07"))
        self.assertEqual(b["title_raw"], "皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～ 9")   # 「（コミック）」を外し、巻数は空白で続ける
        self.assertEqual(b["label"], "マンガUP!")           # 雑誌・ブランド名（NFKC）。コミックスのレーベルではない
        self.assertIsNone(b["isbn13"])
        self.assertEqual(b["source_url"], pp.SQEX_CALENDAR_URL)
        self.assertEqual(b["author"], "柊一葉 / 硝音あや / 吉村悠希")
        self.assertEqual(b["roles"], ["原作", "原作", "漫画"])

    def test_authors_drop_publisher_note(self):
        b = self.by("育成スキル")[0]
        self.assertEqual(b["author"], "黒おーじ / たかはし慶行 / teffish")     # 「（GAノベル／ＳＢクリエイティブ刊）」は外す
        self.assertEqual(b["roles"], ["原作", "漫画", "キャラクター原案"])
        self.assertEqual(self.by("魔界学校")[0]["roles"], ["漫画・脚本", "原作"])

    def test_no_price_stored(self):
        for b in self.r:
            self.assertFalse(any("792" in str(v) or "1,650" in str(v) for v in b.values()))

    def test_volume_through_process(self):
        v = {b["title_raw"]: build_backbone._process(b) for b in self.r}
        a = v["皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～ 9"]
        self.assertEqual(a["volume"], 9)
        self.assertNotIn("コミック", a["series_title"])
        self.assertEqual(v["英雄教室 24"]["volume"], 24)                 # 「(完)」を外す
        self.assertEqual(v["それゆけ!! 魔界学校 下巻"]["volume"], 2)
        self.assertEqual(v["『ディズニー ツイステッドワンダーランド』アンソロジーコミック Vol.3"]["volume"], 3)
        sp = v["薬屋のひとりごと外伝 小蘭回想録 2 特装版 小冊子付き"]
        self.assertEqual((sp["volume"], sp["editions"], sp["series_title"]), (2, ["特装版"], "薬屋のひとりごと外伝 小蘭回想録"))
        self.assertEqual(sp["author_roles"], ["原作", "漫画"])
        self.assertTrue(sp["id"].startswith("sqex:"))
        self.assertEqual(sp["label"], "ビッグガンガン")

    def test_provisional_id_stable_and_unique(self):
        again = pp.parse_sqex_calendar(CAL)
        self.assertEqual([b["sqex_id"] for b in self.r], [b["sqex_id"] for b in again])
        self.assertEqual(len({b["sqex_id"] for b in self.r}), len(self.r))   # 通常版と特装版（同じ日・同じ作品）も別ID
        b = self.by("英雄教室")[0]
        self.assertRegex(b["sqex_id"], r"^20261207-[0-9a-f]{8}$")
        rec = build_backbone._process(b)
        self.assertEqual(rec["id"], "sqex:" + b["sqex_id"])

    def test_layout_change_raises(self):
        with self.assertRaises(ValueError):
            pp.parse_sqex_calendar("<html><body>変わった</body></html>")

    def test_comics_list(self):
        r = pp.parse_sqex_comics_list(LIST)
        self.assertEqual([x[0] for x in r], [ISBN_A, ISBN_B, ISBN_C])      # 1000000000139 と不正なチェックディジットは捨てる
        self.assertEqual(r[0], (ISBN_A, "皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～ 9", "2026-12-07"))
        self.assertEqual(r[1][1], "薬屋のひとりごと外伝 小蘭回想録 2 特装版 小冊子付き")
        self.assertEqual(r[2][2], "2026-11-20")

    def test_norm_matches_calendar_and_list(self):
        cal = self.by("薬屋のひとりごと外伝 小蘭回想録 2 特装版")[0]["title_raw"]
        lst = pp.parse_sqex_comics_list(LIST)[1][1]
        self.assertEqual(pp.sqex_norm_title(cal), pp.sqex_norm_title(lst))
        self.assertNotEqual(pp.sqex_norm_title(self.by("薬屋のひとりごと外伝 小蘭回想録 2")[1]["title_raw"]), pp.sqex_norm_title(lst))   # 通常版とは別


def old(i, date, **kw):
    return {"id": i, "isbn13": None, "isbn10": None, "title": "t" + i, "volume": 1, "series_key": "k" + i, "series_title": "t" + i,
            "author": "", "publisher": PUB, "label": "", "release_date": date, "source_url": "u", "editions": [], **kw}


class FetchMock:
    def __init__(self, pages=None, default="<html></html>"):
        self.pages, self.default, self.calls = pages or {}, default, []

    def __call__(self, url, net=True, use_cache=True):
        self.calls.append(url)
        return self.pages.get(url, self.default)


class SqexBuildTest(unittest.TestCase):
    def setUp(self):
        self._fetch = pubfetch.fetch

    def tearDown(self):
        pubfetch.fetch = self._fetch

    def sq(self, out):
        return [b for b in out if b["publisher"] == PUB]

    def pages(self, **kw):
        return {pp.SQEX_CALENDAR_URL: CAL, pp.SQEX_COMICS_LIST_URL: LIST, **kw}

    def test_isbn_attached_by_title_and_date(self):
        m = FetchMock(self.pages())
        pubfetch.fetch = m
        out, rep = build_backbone.run(TODAY, [], log=lambda s: None)
        s = {b["title"]: b for b in self.sq(out)}
        a = s["皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～ 9"]
        self.assertEqual((a["id"], a["isbn13"]), (ISBN_A, ISBN_A))
        self.assertEqual(a["isbn10"], isbnlib.isbn13_to_isbn10(ISBN_A))
        self.assertEqual(a["source_url"], f"https://magazine.jp.square-enix.com/top/comics/detail/{ISBN_A}/")
        self.assertTrue(a["sqex_id"])
        sp = s["薬屋のひとりごと外伝 小蘭回想録 2 特装版 小冊子付き"]
        self.assertEqual(sp["isbn13"], ISBN_B)
        normal = s["薬屋のひとりごと外伝 小蘭回想録 2"]               # 通常版は一覧に無い→仮IDのまま
        self.assertIsNone(normal["isbn13"])
        self.assertTrue(normal["id"].startswith("sqex:"))
        self.assertEqual(rep["sqex_isbns"], 2)
        self.assertEqual(m.calls.count(pp.SQEX_CALENDAR_URL), 1)    # 各URL1回。詳細ページは取らない
        self.assertEqual(m.calls.count(pp.SQEX_COMICS_LIST_URL), 1)
        self.assertEqual(len({b["id"] for b in self.sq(out)}), len(self.sq(out)))

    def test_date_mismatch_not_attached(self):
        lst = LIST.replace("2026.12.9", "2026.12.10")
        pubfetch.fetch = FetchMock(self.pages(**{pp.SQEX_COMICS_LIST_URL: lst}))
        out, _ = build_backbone.run(TODAY, [], log=lambda s: None)
        sp = [b for b in self.sq(out) if "特装版" in b["title"]][0]
        self.assertIsNone(sp["isbn13"])

    def test_merge_keeps_isbn_across_runs(self):
        pubfetch.fetch = FetchMock(self.pages())
        out1, _ = build_backbone.run(TODAY, [], log=lambda s: None)
        # 2回目: 新刊一覧が取れない。前回のISBNを引き継ぎ、一覧は取り直さなくても仮IDに戻らない
        m = FetchMock(self.pages(**{pp.SQEX_COMICS_LIST_URL: None}))
        pubfetch.fetch = m
        out2, _ = build_backbone.run(TODAY, out1, log=lambda s: None)
        a1 = {b["sqex_id"]: b for b in self.sq(out1)}
        a2 = {b["sqex_id"]: b for b in self.sq(out2)}
        self.assertEqual(set(a1), set(a2))
        self.assertEqual({k: v["id"] for k, v in a1.items()}, {k: v["id"] for k, v in a2.items()})
        self.assertEqual(sum(1 for b in a2.values() if b["isbn13"]), 2)
        self.assertEqual(len(self.sq(out2)), len(self.sq(out1)))   # 重複しない

    def test_isbn_found_replaces_provisional_record(self):
        pubfetch.fetch = FetchMock(self.pages(**{pp.SQEX_COMICS_LIST_URL: "<html></html>"}))
        out1, _ = build_backbone.run(TODAY, [], log=lambda s: None)
        self.assertTrue(all(b["id"].startswith("sqex:") for b in self.sq(out1)))
        pubfetch.fetch = FetchMock(self.pages())
        out2, _ = build_backbone.run(TODAY, out1, log=lambda s: None)
        self.assertEqual(len(self.sq(out2)), len(self.sq(out1)))
        self.assertIn(ISBN_A, {b["id"] for b in self.sq(out2)})

    def test_released_book_dropped_from_calendar_gets_isbn_later(self):
        # カレンダーから消えた発売済みの前回分（ISBN未取得）も、新刊一覧に載れば ISBN が付く
        title = "皇帝陛下のお世話係～女官暮らしが幸せすぎて後宮から出られません～ 9"
        prev = [old("sqex:x", "2026-12-07", title=title, sqex_id="x")]
        pubfetch.fetch = FetchMock(self.pages(**{pp.SQEX_CALENDAR_URL: cpage(crow("2026.12.25", "Gファンタジー", "別の本　1", "著者：甲"))}))
        out, _ = build_backbone.run(datetime.date(2026, 12, 10), prev, log=lambda s: None)
        self.assertIn(ISBN_A, {b["id"] for b in self.sq(out)})
        self.assertNotIn("sqex:x", {b["id"] for b in self.sq(out)})

    def test_release_day_book_kept_when_dropped_from_calendar(self):
        # 発売日当日にカレンダーから消えても、前回分は残す（月単位でない一覧のため）
        prev = [old("sqex:d", "2026-12-07", sqex_id="d")]
        pubfetch.fetch = FetchMock(self.pages(**{pp.SQEX_CALENDAR_URL: cpage(crow("2026.12.25", "Gファンタジー", "別の本　1", "著者：甲"))}))
        out, _ = build_backbone.run(datetime.date(2026, 12, 7), prev, log=lambda s: None)
        self.assertIn("sqex:d", {b["id"] for b in self.sq(out)})

    def test_calendar_failure_keeps_previous(self):
        prev = [old("sqex:a", "2026-12-08", sqex_id="a"), old("sqex:p", "2026-11-02", sqex_id="p")]
        pubfetch.fetch = FetchMock(self.pages(**{pp.SQEX_CALENDAR_URL: None}))
        out, rep = build_backbone.run(TODAY, prev, log=lambda s: None)
        self.assertEqual({b["id"] for b in self.sq(out)}, {"sqex:a", "sqex:p"})
        self.assertFalse(rep["publishers"][PUB]["ok"])

    def test_other_publisher_untouched(self):
        pubfetch.fetch = FetchMock(self.pages())
        out, _ = build_backbone.run(TODAY, [old("x", "2026-12-10", publisher="小学館")], log=lambda s: None)
        self.assertIn("x", {b["id"] for b in out})


if __name__ == "__main__":
    unittest.main()
