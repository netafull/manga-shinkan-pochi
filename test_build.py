import datetime
import os
import re
import tempfile
import unittest
from pathlib import Path

import build
import isbnlib
import parse_pub as pp

ROOT = Path(__file__).parent


class IsbnTest(unittest.TestCase):
    def test_wikipedia_example(self):
        # 978-0-306-40615-7 <-> 0-306-40615-2（Wikipediaの例）
        self.assertEqual(isbnlib.isbn13_to_isbn10("9780306406157"), "0306406152")
        self.assertEqual(isbnlib.isbn10_to_isbn13("0306406152"), "9780306406157")

    def test_x_check_digit(self):
        self.assertEqual(isbnlib.isbn10_to_isbn13("080442957X"), "9780804429573")
        self.assertEqual(isbnlib.isbn13_to_isbn10("9780804429573"), "080442957X")

    def test_shogakukan_isbn8(self):
        # Amazon getItemsで実在確認した 4098736225 (されど、ふたりはくされ恋 1)
        self.assertEqual(isbnlib.isbn13_from_isbn8("09873622"), "9784098736225")
        self.assertEqual(isbnlib.isbn13_to_isbn10("9784098736225"), "4098736225")

    def test_valid(self):
        self.assertTrue(isbnlib.valid_isbn13("9784098736225"))
        self.assertFalse(isbnlib.valid_isbn13("9784098736226"))


class TitleTest(unittest.TestCase):
    def test_plain_volume(self):
        self.assertEqual(pp.parse_title("青のオーケストラ　１６")[:2], ("青のオーケストラ", 16))

    def test_dai_kan(self):
        key, vol, _d, _f = pp.parse_title("氷結系こそ最強です！ 〜小さくて可愛い師匠〜 第5巻")
        self.assertEqual(vol, 5)
        self.assertTrue(key.startswith("氷結系こそ最強です!"))

    def test_edition(self):
        key, vol, _d, flags = pp.parse_title("薬屋のひとりごと～猫猫の後宮謎解き手帳～　２３　ポストカードブック付特装版")
        self.assertEqual(vol, 23)
        self.assertIn("特装版", flags)
        self.assertNotIn("特装版", key)
        self.assertNotIn("付", key)

    def test_leading_number_kept(self):
        key, vol, _d, _f = pp.parse_title("１００年の恋もさめなくて 2")
        self.assertEqual(vol, 2)
        self.assertTrue(key.startswith("100年"))

    def test_no_volume(self):
        self.assertIsNone(pp.parse_title("あくまでてんしです")[1])


class CacheParseTest(unittest.TestCase):
    """キャッシュ済みの実ページに対するパーサ検証（キャッシュが無ければスキップ）。"""

    def _page(self, url):
        import pubfetch
        h = pubfetch.fetch(url, allow_network=False)
        if h is None:
            self.skipTest("cache missing")
        return h

    def test_shogakukan(self):
        # キャッシュは毎日の取得で入れ替わる（/next は「翌月」）。月の頭は件数が少ないので、
        # 件数の下限や特定の月は決め打ちせず、1件以上・ISBN が正しい・全件が同じ月であることだけ見る。
        # （2026-12-01、/next が1月分の31件になり「>50」「2026-12」で定期実行が止まった）
        r = pp.parse_shogakukan(self._page(pp.SHOGAKUKAN_URLS[1]))
        self.assertGreater(len(r), 0)
        self.assertTrue(all(isbnlib.valid_isbn13(b["isbn13"]) for b in r))
        self.assertEqual(len({b["release_date"][:7] for b in r}), 1)

    def test_akita(self):
        r = pp.parse_akita(self._page(pp.AKITA_URL), today=datetime.date(2026, 11, 20))
        self.assertGreater(len(r), 30)
        self.assertTrue(all(isbnlib.valid_isbn13(b["isbn13"]) for b in r))

    def test_hakusensha_url_month_is_two_digits(self):
        self.assertTrue(pp.haku_url(2027, 1).endswith("?shinkan_year=2027&shinkan_month=01"))   # 「1」だと0件のページが返る
        self.assertTrue(pp.haku_url(2026, 12).endswith("&shinkan_month=12"))

    def test_hakusensha(self):
        r = pp.parse_haku_month(self._page(pp.haku_url(2026, 12)))
        self.assertGreater(len(r), 10)
        self.assertNotIn("電子版のみ", {b["label"] for b in r})


class CrumbsHelperTest(unittest.TestCase):
    def test_crumbs(self):
        html, ld = build.crumbs([("トップ", "/"), ("A&B", "/x/"), ("現在", None)])
        self.assertEqual(html, '<p class="crumbs"><a href="/">トップ</a> › <a href="/x/">A&amp;B</a> › 現在</p>')
        els = ld["itemListElement"]
        self.assertEqual(ld["@type"], "BreadcrumbList")
        self.assertEqual(els[0]["item"], build.SITE_URL + "/")
        self.assertEqual(els[1]["item"], build.SITE_URL + "/x/")
        self.assertEqual(els[2], {"@type": "ListItem", "position": 3, "name": "現在"})


class BuildSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["SHINKAN_TODAY"] = "2026-11-20"
        os.environ.pop("GA4_ID", None)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.docs = Path(cls._tmp.name) / "docs"
        old = build.DOCS
        cls.books, cls.works = build.build(docs=cls.docs, write_lastmod=False)
        build.DOCS = old

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_pages_exist(self):
        for p in ["index.html", "404.html", "month/2026-12/index.html", "publisher/shogakukan/index.html",
                  "publisher/kodansha/index.html", "static/style.css"]:
            self.assertTrue((self.docs / p).exists(), p)
        d = self.books[0]["release_date"]
        self.assertTrue((self.docs / "date" / d / "index.html").exists())

    def test_top_has_affiliate_notice_and_sections(self):
        h = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertIn("アソシエイト", h)
        for s in ["今日発売", "今週", "来週"]:
            self.assertIn(s, h)

    def test_coamix_in_build(self):
        """books_coamix.json の本が出版社ページ・日付ページに出て、Amazon出典表記になり、coamix.co.jp へのリンクは出ない。"""
        import json
        import shutil
        d = Path(self._tmp.name) / "data_coamix"
        shutil.copytree(build.DATA, d)
        rec = {"id": "9784800900005", "isbn13": "9784800900005", "isbn10": "4800900001", "title": "ゼノン試験作品 1",
               "volume": 1, "series_key": "ゼノン試験作品", "series_title": "ゼノン試験作品", "author": "著者", "publisher": "コアミックス",
               "label": "ゼノンコミックス", "release_date": "2026-11-27", "source_url": None, "editions": [],
               "source_note": "Amazon の商品情報より"}
        (d / "books_coamix.json").write_text(json.dumps([rec], ensure_ascii=False), encoding="utf-8")
        docs = Path(self._tmp.name) / "docs_coamix"
        old = build.DOCS
        try:
            build.build(data=d, docs=docs, write_lastmod=False)
        finally:
            build.DOCS = old
        h = (docs / "publisher/coamix/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>コアミックスのコミック新刊 発売日一覧｜マンガ新刊ポチ</title>", h)
        self.assertIn("ゼノン試験作品", h)
        self.assertIn("Amazon の商品情報より", h)
        self.assertNotIn("coamix.co.jp", h)
        self.assertIn("ゼノン試験作品", (docs / "date/2026-11-27/index.html").read_text(encoding="utf-8"))
        self.assertIn("コアミックス", (docs / "index.html").read_text(encoding="utf-8"))
        self.assertIn("25社", (docs / "month/2026-11/index.html").read_text(encoding="utf-8"))

    def test_kodansha_source_wording(self):
        h = (self.docs / "publisher/kodansha/index.html").read_text(encoding="utf-8")
        self.assertIn("Amazon の商品情報より", h)
        self.assertNotIn("kodansha.co.jp", h)

    def test_feed_file_built(self):
        import json
        f = json.loads((self.docs / "feed.json").read_text(encoding="utf-8"))
        self.assertEqual(f["version"], 1)
        self.assertEqual(f["site"], "shinkan")
        self.assertLessEqual(len(f["items"]), 20)

    def test_pochi_latest_file_compact(self):
        import json
        h = (self.docs / "api" / "pochi-latest.json").read_text(encoding="utf-8")
        self.assertNotIn("\n", h)
        self.assertEqual(json.loads(h)["generated"], "2026-11-20")

    def test_work_page(self):
        w = next(iter(self.works.values()))
        h = (self.docs / "work" / w["slug"] / "index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>", h)

    def test_nav_groups_and_h1(self):
        h = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertIn("発売日で探す", h)
        self.assertIn("出版社で探す", h)
        for a in ['href="/#today"', 'href="/#week"', 'href="/#nextweek"', 'href="/work/"']:
            self.assertIn(a, h)
        for i in ['id="today"', 'id="week"', 'id="nextweek"']:
            self.assertIn(i, h)
        self.assertEqual(h.count("<h1"), 1)
        self.assertIn('<h1 class="site-title"><a data-google-vignette="false" href="/">', h)  # トップの h1 はサイト名（他のポチと同じ）
        self.assertIn("<h2>マンガ・コミック新刊の発売日一覧</h2>", h)
        self.assertIn("<title>マンガ新刊ポチ｜コミック新刊の発売日一覧（今日・今週・来週）</title>", h)

    def test_work_index_counts(self):
        h = (self.docs / "work/index.html").read_text(encoding="utf-8")
        self.assertEqual(h.count('<li><a data-google-vignette="false" href="/work/'), len(self.works))
        self.assertIn("作品一覧（%d作品）" % len(self.works), h)
        self.assertIn("漢字ではじまる作品", h)
        w = next(iter(self.works.values()))
        wp = (self.docs / "work" / w["slug"] / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/work/">作品一覧', wp)

    def test_kana_row(self):
        self.assertEqual(build.kana_row("ブルーロック"), "は")
        self.assertEqual(build.kana_row("ゴッドマザー"), "か")
        self.assertEqual(build.kana_row("ぁ"), "あ")
        self.assertEqual(build.kana_row("100年の恋"), build.ALNUM)
        self.assertEqual(build.kana_row("ONE PIECE"), build.ALNUM)
        self.assertEqual(build.kana_row("薬屋のひとりごと"), build.KANJI)
        self.assertEqual(build.kana_row("『薬屋』"), build.KANJI)
        self.assertEqual(build.kana_row("★☆"), build.OTHER)

    def test_search_index(self):
        import json
        idx = json.loads((self.docs / "static/search.json").read_text(encoding="utf-8"))
        self.assertEqual(len(idx), len(self.works))
        self.assertEqual({x["s"] for x in idx}, set(self.works))
        for k in ("t", "a", "p", "s", "v", "d"):
            self.assertIn(k, idx[0])
        self.assertTrue((self.docs / "static/search.js").exists())
        h = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertIn('/static/search.js', h)
        self.assertIn('action="/work/"', h)

    def test_sitemap_robots_cname_404(self):
        sm = (self.docs / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("<loc>https://shinkan.netaful.jp/</loc>", sm)
        self.assertIn("<loc>https://shinkan.netaful.jp/month/2026-12/</loc>", sm)
        w = next(iter(self.works.values()))
        self.assertIn(f"<loc>https://shinkan.netaful.jp/work/{w['slug']}/</loc>", sm)
        self.assertIn("<lastmod>", sm)
        self.assertNotIn("404.html", sm)
        n_pages = len([p for p in self.docs.rglob("index.html") if "embed" not in p.relative_to(self.docs).parts])  # embed/ は noindex で sitemap 外
        self.assertEqual(sm.count("<url>"), n_pages)
        rb = (self.docs / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Sitemap: https://shinkan.netaful.jp/sitemap.xml", rb)
        self.assertEqual((self.docs / "CNAME").read_text(encoding="utf-8").strip(), "shinkan.netaful.jp")
        h404 = (self.docs / "404.html").read_text(encoding="utf-8")
        self.assertIn("ページが見つかりません", h404)

    def test_canonical_and_no_noindex(self):
        for p in self.docs.rglob("*.html"):
            if "embed" in p.relative_to(self.docs).parts:  # embed/ は noindex が正
                continue
            h = p.read_text(encoding="utf-8")
            self.assertNotIn("noindex", h, p)
            if p.name == "404.html":
                continue
            rel = str(p.relative_to(self.docs))
            self.assertIn('<link rel="canonical" href="%s">' % build.canonical_of(rel), h, rel)
            self.assertIn('property="og:image"', h)
            self.assertIn('name="twitter:card"', h)

    def test_titles(self):
        h = (self.docs / "month/2026-12/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>2026年12月発売のコミック新刊（マンガ）一覧｜マンガ新刊ポチ</title>", h)
        h = (self.docs / "date/2026-11-20/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>11月20日発売のマンガ・コミック新刊｜マンガ新刊ポチ</title>", h)
        h = (self.docs / "publisher/kodansha/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>講談社のコミック新刊 発売日一覧｜マンガ新刊ポチ</title>", h)
        w = next(w for w in self.works.values() if build.latest_book(w).get("volume"))
        h = (self.docs / "work" / w["slug"] / "index.html").read_text(encoding="utf-8")
        self.assertIn("最新刊%d巻の発売日" % build.latest_book(w)["volume"], h)
        self.assertIn('"@type":"ItemList"', h)
        self.assertIn('"@type":"Book"', h)

    def test_label_pages(self):
        labels = build.group_labels(self.books)
        self.assertGreaterEqual(len(labels), 50)
        jump = next(g for g in labels.values() if g["label"] == "ジャンプコミックス")
        h = (self.docs / "label" / jump["slug"] / "index.html").read_text(encoding="utf-8")
        self.assertIn("<title>ジャンプコミックスのコミック新刊 発売日一覧｜マンガ新刊ポチ</title>", h)
        self.assertIn("<h1>ジャンプコミックスのコミック新刊 発売日一覧</h1>", h)
        self.assertIn("集英社のレーベル「ジャンプコミックス」", h)
        self.assertIn('href="/publisher/shueisha/"', h)  # パンくず
        self.assertIn('"@type":"ItemList"', h)
        # カードと出版社ページ・トップからレーベルページへ辿れる
        pub = (self.docs / "publisher/shueisha/index.html").read_text(encoding="utf-8")
        self.assertIn(f'href="/label/{jump["slug"]}/"', pub)
        top = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="labels"', top)
        # sitemap にも入る
        sm = (self.docs / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn(f"<loc>https://shinkan.netaful.jp/label/{jump['slug']}/</loc>", sm)
        # 号そのものの情報は持っていないので、号別ページのような断定はしない
        self.assertNotIn("合併号", h)

    def test_label_descriptions_stay_short(self):
        # 同じ日に何十冊も出るレーベルでも、説明文に全作品を並べない
        for f in (self.docs / "label").glob("*/index.html"):
            desc = re.search(r'<meta name="description" content="([^"]*)"', f.read_text(encoding="utf-8")).group(1)
            self.assertLess(len(desc), 330, f)

    def test_group_labels_merges_variants_and_threshold(self):
        def b(label, i):
            return {"publisher": "講談社", "label": label, "release_date": "2026-12-01",
                    "series_title": f"作品{i}", "volume": 1, "title": f"作品{i} 1"}
        books = [b("モーニングKC", i) for i in range(3)] + [b("モーニング KC", i) for i in range(3, 6)]
        books += [b("小さいレーベル", i) for i in range(4)]  # 5冊未満は作らない
        books += [dict(b("", 99)), dict(b(None, 98))]
        labels = build.group_labels(books)
        self.assertEqual(len(labels), 1)
        g = next(iter(labels.values()))
        self.assertEqual(len(g["books"]), 6)
        self.assertIn(g["label"], ("モーニングKC", "モーニング KC"))
        self.assertEqual(build.norm_label("モーニング KC"), build.norm_label("モーニングＫＣ"))

    def test_website_jsonld_on_top(self):
        h = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertIn('"@type":"WebSite"', h)

    def test_footer_series_and_notes(self):
        h = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertIn("関連サイト", h)
        self.assertIn("https://manga.netaful.jp/", h)
        self.assertIn("https://shinhatsubai.netaful.jp/", h)
        self.assertIn("ポチシリーズ一覧：", h)
        self.assertIn('href="https://pochi.netaful.jp/"', h)
        self.assertIn("非公式サイト", h)
        self.assertNotIn("試作", h)
        self.assertIn('/static/assets/logo.png', h)

    def test_assets(self):
        for n in ("logo.png", "favicon.png", "favicon.ico", "apple-touch-icon.png", "ogp.jpg"):
            self.assertTrue((self.docs / "static/assets" / n).exists(), n)

    def test_ga4_only_with_env(self):
        h = (self.docs / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("googletagmanager", h)
        os.environ["GA4_ID"] = "G-TEST123456"
        try:
            with tempfile.TemporaryDirectory() as t:
                old = build.DOCS
                try:
                    build.build(docs=Path(t) / "d", write_lastmod=False)
                    h2 = (Path(t) / "d/index.html").read_text(encoding="utf-8")
                finally:
                    build.DOCS = old
        finally:
            os.environ.pop("GA4_ID", None)
        self.assertIn("googletagmanager.com/gtag/js?id=G-TEST123456", h2)
        self.assertIn("gtag('config', 'G-TEST123456')", h2)

    def _breadcrumb_ld(self, rel):
        import json
        import re
        h = (self.docs / rel).read_text(encoding="utf-8")
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', h):
            o = json.loads(m.group(1))
            if o.get("@type") == "BreadcrumbList":
                return h, o
        self.fail("BreadcrumbList がない: " + rel)

    def test_date_page_breadcrumb_has_month(self):
        d = self.books[0]["release_date"]
        h, o = self._breadcrumb_ld(f"date/{d}/index.html")
        self.assertIn(f'<a data-google-vignette="false" href="/month/{d[:7]}/">', h)
        self.assertIn('<p class="crumbs"><a data-google-vignette="false" href="/">トップ</a> › <a data-google-vignette="false" href="/month/', h)
        els = o["itemListElement"]
        self.assertEqual([e["position"] for e in els], [1, 2, 3])
        self.assertEqual(els[1]["item"], f"{build.SITE_URL}/month/{d[:7]}/")
        self.assertNotIn("item", els[2])

    def test_work_page_keeps_itemlist_and_breadcrumb(self):
        w = next(iter(self.works.values()))
        h, o = self._breadcrumb_ld(f"work/{w['slug']}/index.html")
        self.assertIn('"@type":"ItemList"', h)
        self.assertEqual([e["name"] for e in o["itemListElement"]][:3], ["トップ", "作品一覧", w["publisher"]])
        self.assertEqual(len(o["itemListElement"]), 4)

    def test_other_pages_have_breadcrumb_and_top_does_not(self):
        for rel in ("work/index.html", "publisher/shogakukan/index.html", "month/2026-12/index.html"):
            self._breadcrumb_ld(rel)
        self.assertNotIn("BreadcrumbList", (self.docs / "index.html").read_text(encoding="utf-8"))

    def test_no_credentials_in_docs(self):
        for var in ("CREATORSAPI_CREDENTIAL_SECRET", "CREATORSAPI_CREDENTIAL_ID"):
            v = os.environ.get(var)
            if v:
                for p in self.docs.rglob("*.html"):
                    self.assertNotIn(v, p.read_text(encoding="utf-8"))


class AdsTest(unittest.TestCase):
    """AdSense（手動ユニットのみ）。通常ページにだけ出し、埋め込みには出さない。"""

    @classmethod
    def setUpClass(cls):
        os.environ["SHINKAN_TODAY"] = "2026-11-20"
        os.environ.pop("GA4_ID", None)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.docs = Path(cls._tmp.name) / "docs"
        old = build.DOCS
        cls.books, cls.works = build.build(docs=cls.docs, write_lastmod=False)
        build.DOCS = old

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def read(self, rel):
        return (self.docs / rel).read_text(encoding="utf-8")

    def test_loader_and_slot_markup(self):
        h = self.read("index.html")
        self.assertIn('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
                      '?client=ca-pub-2195959398357532" crossorigin="anonymous"></script>', h)
        self.assertIn('data-ad-slot="1215675017"', h)
        self.assertIn('data-ad-format="rectangle"', h)
        self.assertIn("syncAds()", h)
        self.assertNotIn("data-ad-client", h.split("</header>")[0])  # <header>内に広告枠は無い

    SLOT = 'class="ad-slot"'

    def header_slots(self, h):
        """</header> と <main> の間の広告枠の数。"""
        return h.split("</header>", 1)[1].split("<main>", 1)[0].count(self.SLOT)

    def list_slots(self, h):
        return h.count('<li class="ad-slot">')

    def pages(self):
        d = self.books[0]["release_date"]
        return {"top": "index.html", "date": f"date/{d}/index.html", "month": "month/2026-12/index.html",
                "publisher": "publisher/shogakukan/index.html", "workindex": "work/index.html"}

    def test_header_ad_per_page_type(self):
        for kind, rel in self.pages().items():
            h = self.read(rel)
            self.assertEqual(self.header_slots(h), 1, rel)
            self.assertIn("syncAds()", h, rel)
            self.assertLessEqual(self.list_slots(h), 3, rel)
        w = next(iter(self.works.values()))
        wp = self.read(f"work/{w['slug']}/index.html")
        self.assertEqual(self.header_slots(wp), 0)
        self.assertEqual(wp.count(self.SLOT), 1)  # 作品ページは一覧の後に1枠だけ
        self.assertGreater(wp.index(self.SLOT), wp.index('<ul class="cards">'))
        self.assertNotIn(self.SLOT, self.read("404.html"))
        wi = self.read("work/index.html")
        self.assertEqual(wi.count(self.SLOT), 1)  # 五十音はヘッダー広告のみ

    def test_old_between_section_slots_gone(self):
        import re
        h = self.read("index.html")
        # 区画(section)の直後に広告が来る配置は無い
        self.assertNotRegex(h, r"</section>\s*<div class=\"ad-slot\">")
        m = self.read("month/2026-12/index.html")
        self.assertNotRegex(m, r"</section>\s*<div class=\"ad-slot\">")

    def test_li_slots_only_inside_ul_cards(self):
        import re
        for rel in self.pages().values():
            h = self.read(rel)
            body = h.split("<main>", 1)[1]
            n_li = body.count('<li class="ad-slot">')
            # ul.cards の内側にある li.ad-slot の数
            inside = 0
            for ul in re.findall(r'<ul class="cards">.*?</ul>', body, flags=re.S):
                inside += ul.count('<li class="ad-slot">')
            self.assertEqual(n_li, inside, rel)

    def test_in_list_ads_follow_plan(self):
        import re
        for rel in self.pages().values():
            h = self.read(rel)
            uls = re.findall(r'<ul class="cards">.*?</ul>', h.split("<main>", 1)[1], flags=re.S)
            counts = [u.count('<li class="card">') for u in uls]
            plan = build.compute_ad_plan(counts)
            for u, c, p in zip(uls, counts, plan):
                items = re.findall(r'<li class="(card|ad-slot)">', u)
                got = [i for i, k in enumerate(items) if k == "ad-slot"]
                # 広告は「i枚のカードの後」= 要素列の位置 i + (それまでの広告数)
                self.assertEqual([g - n for n, g in enumerate(got)], p, rel)

    def test_compute_ad_plan(self):
        self.assertEqual(build.compute_ad_plan([5, 30, 13]), [[], [12], [12]])

    def test_compute_ad_plan_more_cases(self):
        f = build.compute_ad_plan
        self.assertEqual(f([5, 12, 3]), [[], [], []])                # 12は「超える」でない
        self.assertEqual(f([30]), [[12, 24]])                          # i < 30 まで（36は届かない）
        self.assertEqual(f([50]), [[12, 24, 36]])
        self.assertEqual(f([13]), [[12]])
        self.assertEqual(f([20, 20]), [[12], [12]])
        self.assertEqual(f([20, 20, 20]), [[12], [12], [12]])
        # 対象が4つ → 等間隔に3つ（eligible[floor(k*4/3)] = 0,1,2 → 0,1,2）
        self.assertEqual(f([20, 20, 20, 20]), [[12], [12], [12], []])
        # 対象が6つ → 0,2,4
        self.assertEqual(f([13] * 6), [[12], [], [12], [], [12], []])
        # 合計は3を超えない
        for counts in ([100, 100], [100, 100, 100, 100, 100], [13, 5, 100, 40, 13, 13, 99], [], [0]):
            self.assertLessEqual(sum(len(p) for p in f(counts)), 3, counts)
        self.assertEqual(f([]), [])

    def test_embed_pages_have_no_ads(self):
        files = [p for p in (self.docs / "embed").rglob("*") if p.is_file() and p.suffix in (".html", ".json")]
        self.assertTrue(files)
        for p in files:
            t = p.read_text(encoding="utf-8")
            for s in ("adsbygoogle", "ad-slot", "data-google-vignette"):
                self.assertNotIn(s, t, str(p))

    def test_footer_disclosure(self):
        h = self.read("index.html")
        self.assertIn("当サイトはGoogle AdSenseを掲載し、Googleアナリティクスを使っています。いずれもCookieを使うことがあります。", h)
        self.assertNotIn("Googleアナリティクス（Cookie）を利用しています。", h)
        self.assertIn("適格販売により収入を得ています", h)
        self.assertIn("非公式サイト", h)

    def test_vignette_off_on_every_link(self):
        import re
        for rel in ("index.html", "work/index.html", "404.html"):
            h = self.read(rel)
            anchors = re.findall(r"<a\b[^>]*>", h)
            self.assertTrue(anchors)
            for a in anchors:
                self.assertIn('data-google-vignette="false"', a, rel)
        self.assertIn('<a data-google-vignette="false" href="/work/">', self.read("index.html"))

    def test_nothing_when_client_empty(self):
        old = build.ADSENSE_CLIENT, build.DOCS
        build.ADSENSE_CLIENT = ""
        try:
            with tempfile.TemporaryDirectory() as t:
                build.build(docs=Path(t) / "d", write_lastmod=False)
                for rel in ("index.html", "work/index.html", "month/2026-12/index.html"):
                    h = (Path(t) / "d" / rel).read_text(encoding="utf-8")
                    for s in ("adsbygoogle", "ad-slot", "data-google-vignette", "AdSense"):
                        self.assertNotIn(s, h, rel)
                self.assertIn("Googleアナリティクス（Cookie）を利用しています。", (Path(t) / "d/index.html").read_text(encoding="utf-8"))
        finally:
            build.ADSENSE_CLIENT, build.DOCS = old


if __name__ == "__main__":
    unittest.main()


class PochiVerifyTest(unittest.TestCase):
    def c(self, author, pub, pa, site):
        import pochi_verify as pv
        return pv.classify(author, pub, pa, site)[0]

    def test_same_title_different_author_is_mismatch(self):
        self.assertEqual(self.c("甲野 乙男", "講談社", ["丙川丁子"], "マガポケ"), "mismatch")

    def test_author_overlap_confirmed(self):
        self.assertEqual(self.c("原作:山田 太郎 作画:鈴木 花子", "小学館", ["鈴木花子"], "サンデーうぇぶり"), "confirmed")
        self.assertEqual(self.c("ツジトモ / 綱本 将也", "講談社", ["綱本将也"], "マガポケ"), "confirmed")

    def test_publisher_only(self):
        self.assertEqual(self.c("誰か", "講談社", [], "コミックDAYS"), "publisher_consistent")

    def test_publisher_contradiction_is_mismatch(self):
        self.assertEqual(self.c("誰か", "白泉社", [], "マガポケ"), "mismatch")

    def test_unknown_site_without_authors(self):
        self.assertEqual(self.c("誰か", "講談社", [], "くらげバンチ"), "unknown")

    def test_authors_confirm_even_on_other_publisher_site(self):
        self.assertEqual(self.c("江口夏実", "講談社", ["江口夏実"], "くらげバンチ"), "confirmed")

    def test_build_links_unseen_work_by_candidates(self):
        def bk(pub, author):
            return {"series_key": "新作", "series_title": "新作", "publisher": pub, "author": author,
                    "title": "新作 1", "release_date": "2026-12-01"}
        cands = {"新作": [{"catalogId": "9", "site": "マガポケ", "authors": ["山田太郎"]}]}
        ok = build.group_works([bk("講談社", "山田 太郎")], cands)
        self.assertEqual([w["pochi"] for w in ok.values()], ["9"])
        other_author = build.group_works([bk("講談社", "鈴木 花子")], cands)
        self.assertEqual([w["pochi"] for w in other_author.values()], [None])
        other_pub = build.group_works([bk("小学館", "鈴木 花子")], cands)
        self.assertEqual([w["pochi"] for w in other_pub.values()], [None])

    def test_pick_prefers_confirmed_then_wikidata(self):
        import pochi_verify as pv
        cs = [{"catalogId": "5", "site": "コミックDAYS", "authors": []},
              {"catalogId": "7", "site": "マガポケ", "authors": [], "wikidata": True},
              {"catalogId": "9", "site": "マガポケ", "authors": ["山田太郎"]}]
        self.assertEqual(pv.pick_candidate("山田太郎", "講談社", cs)[0]["catalogId"], "9")
        self.assertEqual(pv.pick_candidate("誰か", "講談社", cs[:2])[0]["catalogId"], "7")

    def test_fuzzy_key(self):
        import pochi_verify as pv
        self.assertEqual(pv.fuzzy_key("土竜(モグラ)の唄"), pv.fuzzy_key("土竜の唄"))
        self.assertEqual(pv.fuzzy_key("作品~副題"), pv.fuzzy_key("作品〜副題〜"))
        self.assertEqual(pv.fuzzy_key("作品 新装版"), pv.fuzzy_key("作品"))
        self.assertNotEqual(pv.fuzzy_key("作品+"), pv.fuzzy_key("作品"))  # 続編は別作品
        self.assertNotEqual(pv.fuzzy_key("作品"), pv.fuzzy_key("作品外伝"))

    def test_latin_accent_folded_in_author(self):
        self.assertEqual(self.c("OYSTER", "双葉社", ["ÖYSTER"], "webアクション"), "confirmed")
        self.assertEqual(self.c("かき", "双葉社", ["かぎ"], "webアクション"), "mismatch")  # 濁点は外さない

    def test_fuzzy_title_uses_same_rule_as_exact(self):
        def bk(author, title="作品~副題", pub="小学館"):
            return {"series_key": title, "series_title": title, "publisher": pub, "author": author,
                    "title": title + " 1", "release_date": "2026-12-01"}
        cands = {"作品~副題~": [{"catalogId": "9", "site": "サンデーうぇぶり", "authors": ["山田太郎"]}]}
        self.assertEqual([w["pochi"] for w in build.group_works([bk("山田 太郎")], cands).values()], ["9"])
        self.assertEqual([w["pochi"] for w in build.group_works([bk("鈴木 花子")], cands).values()], [None])
        # 著者データが無くても出版社が整合すれば付ける（一段目と同じ基準。オーナー決定 2026-11-22）
        nauth = {"作品~副題~": [{"catalogId": "9", "site": "サンデーうぇぶり", "authors": []}]}
        self.assertEqual([w["pochi"] for w in build.group_works([bk("山田 太郎")], nauth).values()], ["9"])
        # 出版社が食い違う（講談社のサイトに小学館の本）なら付けない
        other = {"作品~副題~": [{"catalogId": "9", "site": "マガポケ", "authors": []}]}
        self.assertEqual([w["pochi"] for w in build.group_works([bk("山田 太郎")], other).values()], [None])
        # 続編(+)・外伝は本編に寄せない
        seq = {"作品": [{"catalogId": "9", "site": "サンデーうぇぶり", "authors": ["山田太郎"]}]}
        self.assertEqual([w["pochi"] for w in build.group_works([bk("山田 太郎", "作品+")], seq).values()], [None])
        self.assertEqual([w["pochi"] for w in build.group_works([bk("山田 太郎", "作品外伝")], seq).values()], [None])

    def test_exact_match_unchanged_by_fuzzy_stage(self):
        # 完全一致で付くものは二段目の影響を受けない
        cands = {"作品": [{"catalogId": "1", "site": "マガポケ", "authors": []}],
                 "作品~副題~": [{"catalogId": "2", "site": "マガポケ", "authors": ["山田太郎"]}]}
        b = {"series_key": "作品", "series_title": "作品", "publisher": "講談社", "author": "山田太郎",
             "title": "作品 1", "release_date": "2026-12-01"}
        self.assertEqual([w["pochi"] for w in build.group_works([b], cands).values()], ["1"])


class CardCoverTest(unittest.TestCase):
    B = {"id": "9784000000001", "title": "テスト 1", "volume": 1, "series_title": "テスト", "publisher": "小学館",
         "release_date": "2026-11-25", "author": "作者", "work_slug": "x", "source_url": "https://example.com/", "editions": []}

    def test_no_image_uses_placeholder(self):
        h = build.card(dict(self.B))
        self.assertIn('src="/static/noimage.png" alt="書影なし"', h)
        self.assertNotIn("Amazonで見る", h)  # Amazon のリンクは付けない

    def test_amazon_image_unchanged(self):
        h = build.card(dict(self.B, amazon={"image": "https://m.media-amazon.com/x.jpg", "url": "https://www.amazon.co.jp/dp/1"}))
        self.assertIn("m.media-amazon.com/x.jpg", h)
        self.assertNotIn("noimage", h)


class FeedTest(unittest.TestCase):
    def test_feed_file_and_window(self):
        t = datetime.date(2026, 11, 20)
        bk = lambda d, v=1, **k: dict({"release_date": d, "series_title": "作品", "title": "作品", "volume": v,
                                       "publisher": "小学館", "work_slug": "abc", "isbn13": "978" + d.replace("-", "") + str(v),
                                       "amazon": None}, **k)
        books = [bk("2026-11-16"), bk("2026-11-17"), bk("2026-11-20"), bk("2026-11-21"), bk("2026-11-22")]
        books[2]["amazon"] = {"image": "https://m.media-amazon.com/images/I/x.jpg", "url": "https://www.amazon.co.jp/dp/x?tag=t"}
        items = build.feed_items(books, t)
        self.assertEqual([i["date"] for i in items], ["2026-11-21", "2026-11-20", "2026-11-17"])
        self.assertEqual([i["note"] for i in items], ["明日発売", "今日発売", "11月17日発売"])
        self.assertEqual(items[0]["title"], "作品 1巻")
        self.assertEqual(items[0]["url"], "https://shinkan.netaful.jp/work/abc/")
        self.assertNotIn("image", items[0])
        self.assertEqual(items[1]["image_link"], "https://www.amazon.co.jp/dp/x?tag=t")
        self.assertEqual(items[0]["source"], "shinkan")

    def test_max_20(self):
        t = datetime.date(2026, 11, 20)
        books = [dict({"release_date": "2026-11-20", "series_title": f"s{i}", "title": "t", "volume": 1,
                       "publisher": "小学館", "work_slug": "w", "isbn13": str(i), "amazon": None}) for i in range(30)]
        self.assertEqual(len(build.feed_items(books, t)), 20)


class PochiLatestTest(unittest.TestCase):
    def work(self, pochi, books):
        return {"slug": "abc", "title": "作品", "publisher": "小学館", "author": "著者", "pochi": pochi, "books": books}

    def bk(self, vol, date):
        return {"volume": vol, "release_date": date, "title": f"作品 {vol}" if vol else "作品"}

    def test_split_around_today(self):
        w = self.work("42", [self.bk(1, "2026-10-01"), self.bk(2, "2026-11-20"), self.bk(3, "2026-12-01"), self.bk(4, "2027-01-01")])
        r = build.pochi_latest({"abc": w}, datetime.date(2026, 11, 20))
        e = r["works"]["42"]
        self.assertEqual(r["generated"], "2026-11-20")
        self.assertEqual(e["latest"]["volume"], 2)          # 今日発売は latest 側
        self.assertEqual(e["next"]["volume"], 3)
        self.assertEqual(e["work_url"], "https://shinkan.netaful.jp/work/abc/")

    def test_only_linked_works_and_null_cases(self):
        w1 = self.work(None, [self.bk(1, "2026-10-01")])
        w2 = self.work("7", [self.bk(None, "2026-12-01")])
        w3 = dict(self.work("8", [self.bk(5, "2026-10-01")]), slug="zzz")
        r = build.pochi_latest({"a": w1, "b": w2, "c": w3}, datetime.date(2026, 11, 20))
        self.assertEqual(set(r["works"]), {"7", "8"})
        self.assertIsNone(r["works"]["7"]["latest"])
        self.assertIsNone(r["works"]["7"]["next"]["volume"])   # 巻数なしは null のまま
        self.assertIsNone(r["works"]["8"]["next"])
