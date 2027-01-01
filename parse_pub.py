"""出版社ページ(キャッシュ)のパーサ。ネットワークには触らない。"""
import datetime
import html
import hashlib
import json
import re
import unicodedata

import isbnlib

SHOGAKUKAN_BASE = "https://www.shogakukan.co.jp/calendar/paper/comics"
SHOGAKUKAN_URLS = [SHOGAKUKAN_BASE, SHOGAKUKAN_BASE + "/next", SHOGAKUKAN_BASE + "/next2"]
AKITA_URL = "https://www.akitashoten.co.jp/books/upcoming"
KADOKAWA_BASE = "https://www.kadokawa.co.jp"
FUTABA_CALENDAR_URL = "https://www.futabasha.co.jp/new-release-calendar/"
TAKE_BASE = "https://www.takeshobo.co.jp"
SGH_BASE = "https://www.shonengahosha.co.jp"
SGH_COMICS_LIST_URL = SGH_BASE + "/comics.php?@ps@=none"   # コミックスの新着一覧(詳細ページ book_Info.php へのリンク元)
SQEX_CALENDAR_URL = "https://magazine.jp.square-enix.com/top/calendar/"   # 発売予定(約1か月先まで。ISBN・詳細リンク無し)
SQEX_COMICS_LIST_URL = "https://magazine.jp.square-enix.com/top/comics/"  # 新刊一覧(発売済み。詳細URLの末尾がISBN-13)


def haku_months(today):
    """白泉社の新刊ページで見る月: 今月と先2か月。"""
    out = []
    y, m = today.year, today.month
    for _ in range(3):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def haku_url(y, m):
    # 月は2けた（公式のリンクと同じ）。「1」だと公式は0件のページを返す
    return f"https://www.hakusensha.co.jp/shinkan/?shinkan_year={y}&shinkan_month={m:02d}"


# ---------- 小学館 ----------
def parse_shogakukan(page_html: str):
    m = re.search(r'data-page="([^"]*)"', page_html)
    d = json.loads(html.unescape(m.group(1)))
    cd = d["props"]["calendar_data"]
    y, mo = int(cd["year"]), int(cd["month"])
    out = []
    for day in cd["data"]:
        for b in day.get("books") or []:
            try:
                isbn13 = isbnlib.isbn13_from_isbn8(b["isbn8_cd"])
            except ValueError:
                continue
            authors = " / ".join(a["auth_name"] for a in b.get("auth_notations") or [])
            out.append({
                "isbn13": isbn13, "title_raw": b["title"], "author": authors,
                "publisher": "小学館", "label": "",
                "release_date": f"{y:04d}-{mo:02d}-{int(day['day']):02d}",
                "source_url": SHOGAKUKAN_BASE,
            })
    return out


# ---------- 秋田書店 ----------
def parse_akita(page_html: str, today=None):
    """秋田書店は年が書かれていないので、今月以降の月は今年、それより前の月は来年と推定する。"""
    if today is None:
        import common
        today = common.today()
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', page_html, re.S)
    txt = "".join(json.loads('"' + c + '"') for c in chunks)
    dec = json.JSONDecoder()
    out = []
    for m in re.finditer(r'\{"id":"(\d{1,2})","label":', txt):
        mo = int(m.group(1))
        j = txt.find('"releaseData":', m.end())
        if j < 0:
            continue
        rd, _ = dec.raw_decode(txt[j + len('"releaseData":'):])
        y = today.year if mo >= today.month else today.year + 1
        for g in rd["dateGroups"]:
            for b in g["books"]:
                link = b["link"]
                mm = re.fullmatch(r"/books/(97[89]\d{10})", link)
                if not mm:
                    continue  # 電子版などは対象外(紙のみ)
                out.append({
                    "isbn13": mm.group(1), "title_raw": b["title"], "author": b.get("author", ""),
                    "publisher": "秋田書店", "label": "",
                    "release_date": f"{y:04d}-{mo:02d}-{int(g['date']):02d}",
                    "source_url": "https://www.akitashoten.co.jp" + link,
                })
    return out


# ---------- 白泉社 ----------
def parse_haku_month(page_html: str):
    out = []
    parts = re.split(r'<h3 class="headingLine1 break"><span class="headingItem1[^"]*">', page_html)
    for part in parts[1:]:
        label = part.split("<", 1)[0].strip()
        if label in ("書籍", "電子版のみ"):
            continue
        for tr in re.findall(r"<tr>(.*?)</tr>", part, re.S):
            mm = re.search(r'<a href="(https://www\.hakusensha\.co\.jp/comicslist/(\d+)/)">(.*?)</a>', tr, re.S)
            dm = re.search(r'releaseDate">(\d{4})\.(\d{2})\.(\d{2})<', tr)
            if not mm or not dm:
                continue
            authors = re.findall(r's=[^"]*">([^<]+)</a>', tr)
            out.append({
                "isbn13": None, "title_raw": html.unescape(mm.group(3)).strip(),
                "author": " / ".join(html.unescape(a) for a in authors),
                "publisher": "白泉社", "label": label,
                "release_date": "-".join(dm.groups()), "source_url": mm.group(1),
                "haku_id": mm.group(2),
            })
    return out


def parse_haku_detail_isbn(page_html: str):
    m = re.search(r"ISBN[^0-9]{0,60}(97[89][-0-9]{10,16})", page_html)
    cands = [m.group(1)] if m else []
    cands += re.findall(r"97[89]-?\d-?\d{2,7}-?\d{1,7}-?\d", page_html)
    for v in cands:
        v = v.replace("-", "")
        if len(v) == 13 and isbnlib.valid_isbn13(v):
            return v
    return None


# ---------- KADOKAWA ----------
def kadokawa_months(today):
    """KADOKAWAの新刊カレンダーで見る (target, 年, 月): 今月(target=0)と来月(target=2)。"""
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return [(0, today.year, today.month), (2, y, m)]


def kadokawa_url(target):
    return f"{KADOKAWA_BASE}/calendar/?target={target}&largeGenre=13"


def parse_kadokawa(page_html: str, paper_only=True):
    """KADOKAWA 新刊カレンダー(コミック)の1か月分。ISBNは表紙画像URLのファイル名からだけ取る(画像自体は保存しない)。
    ISBNが取れない本は電子専用(分冊版・単話・デジタル限定など)なので、既定(paper_only=True)では除く。
    paper_only=False なら kadokawa_id を持った ISBN 無しの本も返す。"""
    tm = re.search(r"<title>[^<]*?(\d{4})年(\d{1,2})月発売", page_html)
    if not tm:
        raise ValueError("年月が読み取れない")
    y, mo = int(tm.group(1)), int(tm.group(2))
    out = []
    parts = re.split(r'<div id="date-(\d+)"', page_html)
    for k in range(1, len(parts) - 1, 2):
        day = int(parts[k])
        for blk in parts[k + 1].split('<div class="calendar-result-list ')[1:]:
            pm = re.search(r'href="/product/(\w+)/', blk)
            tt = re.search(r'<h2 class="book-title">(.*?)</h2>', blk, re.S)
            if not pm or not tt:
                continue
            um = re.search(r'unique="[^"]*/(97[89]\d{10})\.\w+"', blk)
            isbn = um.group(1) if um and isbnlib.valid_isbn13(um.group(1)) else None
            if isbn is None and paper_only:
                continue
            names = []
            roles = []
            for li in re.findall(r"<li>(.*?)</li>", (re.search(r'<ul class="book-auther">(.*?)</ul>', blk, re.S) or [None, ""])[1], re.S):
                li = html.unescape(re.sub(r"<[^>]+>", "", li)).replace("\xa0", " ").strip()
                names.append(li.split(" ", 1)[1].strip() if " " in li else li)  # 先頭は役割(漫画/原作など)
                if " " in li:
                    roles.append(li.split(" ", 1)[0].strip())
            lm = re.search(r"レーベル：([^<]+)", blk)
            out.append({
                "isbn13": isbn, "title_raw": html.unescape(re.sub(r"<[^>]+>", "", tt.group(1))).strip(),
                "author": " / ".join(n for n in names if n), "publisher": "KADOKAWA",
                **({"roles": roles} if roles else {}),
                "label": html.unescape(lm.group(1)).strip() if lm else "",
                "release_date": f"{y:04d}-{mo:02d}-{day:02d}",
                "source_url": f"{KADOKAWA_BASE}/product/{pm.group(1)}/", "kadokawa_id": pm.group(1),
            })
    return out


# ---------- 双葉社 ----------
def futaba_months(today):
    """双葉社の公開JSONで見る年月 (YYYYMM): 今月と来月。"""
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return [f"{today.year:04d}{today.month:02d}", f"{y:04d}{m:02d}"]


def futaba_url(ym):
    return f"https://book-api.futabasha.co.jp/calendar_books?request_ym={ym}&display_order=1&age_verification=3&image_size=330"


def futaba_clean_title(name: str) -> str:
    """「X ： 29」「X 9 【コミック】」「X 2 完」を「X 29」の形にそろえる(parse_title が巻数を取れるように)。"""
    t = name.replace("\u3000", " ").strip()
    t = re.sub(r"\s*[(（【\[]\s*コミック\s*[)）】\]]", "", t)
    t = re.sub(r"\s*[：:]\s*(?=[0-9０-９]+\s*$)", " ", t)       # 「X ： 29」
    t = re.sub(r"(\s[0-9０-９]{1,4})\s*完\s*$", r"\1", t)       # 「X 2 完」
    return re.sub(r"\s+", " ", t).strip()


def parse_futabasha(text: str, ym=None):
    """双葉社の公開JSON(calendar_books)から、紙のコミック(release_dt あり)だけを取る。
    release_dt が空で start_dt だけのものは電子先行なので除く。ym(YYYYMM)を渡すと、その月以外の発売日は捨てる。"""
    d = json.loads(text)
    out = []
    for b in d["books"]["book_informations"]:
        if b.get("publication_form_value") != "コミック" or not b.get("release_dt"):
            continue
        isbn = (b.get("isbn_code") or "").replace("-", "")
        if not isbnlib.valid_isbn13(isbn):
            continue
        rd = b["release_dt"][:10]
        if ym and rd[:4] + rd[5:7] != ym:
            continue
        names = []
        for a in b.get("book_authors") or []:
            if a.get("author_name") and a["author_name"] not in names:
                names.append(a["author_name"])
        out.append({
            "isbn13": isbn, "title_raw": futaba_clean_title(b["book_name"]), "author": " / ".join(names),
            "publisher": "双葉社", "label": (b.get("label_name") or "").strip() or None,
            "release_date": rd, "source_url": f"https://www.futabasha.co.jp/book/{isbn}",
        })
    return out


# ---------- 竹書房 ----------
def take_url(page=1):
    """竹書房の書籍検索(ジャンル=コミック)。発売日の新しい順、100件/ページ。"""
    q = "amount=100&order=book_date_desc" if page <= 1 else f"page={page}&amount=100&order=book_date_desc"
    return f"{TAKE_BASE}/search/g106010.html?{q}"


def _take_items(page_html: str):
    body = page_html.split('<div class="booklist">', 1)
    if len(body) < 2:
        raise ValueError("一覧が見つからない")
    return body[1].split('<div class="item">')[1:]


def take_dates(page_html: str):
    """一覧ページ(除外前の全件)に出てくる発売日。ページ送りをやめる判断に使う。"""
    out = []
    for it in _take_items(page_html):
        dm = re.search(r"\[ (\d{4})/(\d{2})/(\d{2}) 発売", it)
        if dm:
            out.append("-".join(dm.groups()))
    return out


def parse_takeshobo(page_html: str, min_date=None):
    """竹書房の一覧1ページから、紙のコミックの書誌事実だけを取る。ISBNは詳細ページにしかない(isbn13=None, take_id を持たせる)。
    書名末尾が「（電子書籍）」のものは電子版なので除く。「（コミック）」は外す。判型の付かない廉価版コミックなどは残す。
    min_date(YYYY-MM-DD)を渡すと、それより前の発売日は捨てる。"""
    out = []
    for it in _take_items(page_html):
        tm = re.search(r'<div class="ttl">\s*<a href="/book/b(\d+)\.html">\s*(.*?)\s*</a>', it, re.S)
        dm = re.search(r"\[ (\d{4})/(\d{2})/(\d{2}) 発売", it)
        if not tm or not dm:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", tm.group(2)))
        title = re.sub(r"[\s\u3000]+", " ", title).strip()
        fm = re.search(r"[（(](コミック|電子書籍)[)）]$", title)
        if fm:
            if fm.group(1) == "電子書籍":
                continue
            title = title[:fm.start()].strip()
        rd = "-".join(dm.groups())
        if min_date and rd < min_date:
            continue
        am = re.search(r'<div class="author">(.*?)</div>', it, re.S)
        names = []
        for n in re.findall(r'<a href="/author/[^"]*">([^<]+)</a>', am.group(1) if am else ""):
            n = html.unescape(n).strip()
            if n and n not in names:
                names.append(n)
        tags = [html.unescape(t).strip() for t in re.findall(r'<div class="tag"><a href="/search/g\d+\.html"><span>([^<]*)</span>', it)]
        specific = [t for t in tags if t != "バンブーコミックス"]   # 「バンブーコミックス」は全体の総称。あれば細かいレーベルを優先
        out.append({
            "isbn13": None, "title_raw": title, "author": " / ".join(names),
            "publisher": "竹書房", "label": (specific or tags or [None])[0],
            "release_date": rd, "source_url": f"{TAKE_BASE}/book/b{tm.group(1)}.html", "take_id": tm.group(1),
        })
    return out


def parse_take_detail_isbn(page_html: str):
    m = re.search(r"<th>ISBN</th>\s*<td>\s*([0-9-]{13,17})\s*</td>", page_html)
    if m:
        v = m.group(1).replace("-", "")
        if len(v) == 13 and isbnlib.valid_isbn13(v):
            return v
    return None


# ---------- 少年画報社 ----------
def sgh_months(today):
    """少年画報社のカレンダーで見る年月 (YYYY-MM): 今月と来月。"""
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return [f"{today.year:04d}-{today.month:02d}", f"{y:04d}-{m:02d}"]


def sgh_url(ym):
    return f"{SGH_BASE}/cal.php?release={ym}"


def sgh_norm_title(s: str) -> str:
    return "".join(unicodedata.normalize("NFKC", html.unescape(s)).lower().split())


def parse_shonengahosha(page_html: str, ym=None):
    """少年画報社のカレンダー1か月分。区分が「コミックス」のものだけ取る(雑誌・コンビニコミックスは除く)。
    一覧には詳細ページへのリンクもISBNも無いので isbn13=None。sgh_id は「発売日-書名のハッシュ」で作る。"""
    hm = re.search(r"<h2>\s*(\d{4})年\s*(\d{1,2})月\s*</h2>", page_html)
    if not hm:
        raise ValueError("年月が読み取れない")
    y, mo = int(hm.group(1)), int(hm.group(2))
    if ym and ym != f"{y:04d}-{mo:02d}":
        raise ValueError("取得した月が違う")
    out = []
    for blk in page_html.split('<tr class="border1">')[1:]:
        blk = blk.split("</tr>")[0]
        km = re.search(r'<span class="ico-\w+">([^<]*)</span>', blk)
        dm = re.search(r"<th>\s*(\d{1,2})（", blk)
        tt = re.search(r"<b>(.*?)</b>(.*?)<br>", blk, re.S)
        if not km or km.group(1).strip() != "コミックス" or not dm or not tt:
            continue
        title = re.sub(r"[\s\u3000]+", " ", html.unescape(re.sub(r"<[^>]+>", "", tt.group(1)))).strip()
        am = re.sub(r"<[^>]+>", "", tt.group(2))
        names = [n.strip() for n in re.split(r"[/／]", html.unescape(am)) if n.strip()]
        rd = f"{y:04d}-{mo:02d}-{int(dm.group(1)):02d}"
        sid = rd.replace("-", "") + "-" + hashlib.sha1(sgh_norm_title(title).encode()).hexdigest()[:8]
        out.append({
            "isbn13": None, "title_raw": title, "author": " / ".join(names),
            "publisher": "少年画報社", "label": None,
            "release_date": rd, "source_url": sgh_url(f"{y:04d}-{mo:02d}"), "sgh_id": sid,
        })
    return out


def parse_sgh_comics_list(page_html: str):
    """少年画報社コミックス一覧(新着順)から [(詳細ID, 書名)]。"""
    return [(i, re.sub(r"[\s\u3000]+", " ", html.unescape(t)).strip()) for i, t in re.findall(
        r'href="book_Info\.php\?id=(\d+)"[^>]*>.*?<span class="itemText">(.*?)</span>', page_html, re.S)]


def parse_sgh_detail(page_html: str):
    """少年画報社の詳細ページから (isbn13 or None, 発売日 or None)。"""
    m = re.search(r"\[ISBN\]\s*([0-9-]{13,17})", page_html)
    isbn = None
    if m:
        v = m.group(1).replace("-", "")
        isbn = v if len(v) == 13 and isbnlib.valid_isbn13(v) else None
    d = re.search(r"\[発売日\]\s*(\d{4}-\d{2}-\d{2})", page_html)
    return isbn, (d.group(1) if d else None)


# ---------- スクウェア・エニックス ----------
# カレンダーに載るのは雑誌・ブランド名（マンガUP!・ガンガンONLINE など）で、コミックスのレーベル名は載らない。
# そのため label には雑誌・ブランド名を入れる。小説・ゲーム関連は区分ごと除く。
SQEX_SKIP_MAGAZINES = {"SQEXノベル", "ゲーム関連"}


def sqex_clean_title(s: str) -> str:
    """書名（巻数つき）の整形。「（コミック）」と末尾の「(完)」を外し、空白をそろえる。
    カレンダーと新刊一覧で同じ形になるので、突き合わせにも使う。"""
    t = re.sub(r"\s*[(（]\s*コミック\s*[)）]", "", html.unescape(s))
    t = re.sub(r"[\s　]+", " ", t).strip()
    return re.sub(r"\s*[(（]\s*完\s*[)）]$", "", t).strip()


def sqex_norm_title(s: str) -> str:
    return "".join(unicodedata.normalize("NFKC", sqex_clean_title(s)).lower().split())


def _sqex_authors(text: str):
    """「原作：A　原作：B　漫画：C」→ (名前のリスト, 役割のリスト)。出版社注記「（…刊）」は外し、同じ名前は1回だけ。"""
    items = []
    for tok in re.split(r"　+", html.unescape(text).strip()):
        tok = tok.strip()
        if not tok:
            continue
        if "：" in tok:
            role, name = tok.split("：", 1)
            items.append([role.strip(), name])
        elif items:
            items[-1][1] += " " + tok
    names, roles = [], []
    for role, name in items:
        name = re.sub(r"\s*[(（][^()（）]*刊[)）]", "", name)
        name = re.sub(r"\s+", " ", name).strip()
        if name and name not in names:
            names.append(name)
            roles.append(role)
    return names, roles


def parse_sqex_calendar(page_html: str):
    """スクウェア・エニックスの発売予定カレンダー。ISBN・詳細リンクが無いので isbn13=None、sqex_id は「発売日-書名(巻数つき)のハッシュ」。
    雑誌・ブランド名が「SQEXノベル」「ゲーム関連」のものは除く（そのほかの非コミックは noncomic.py が読み込み時に除く）。
    価格は載っていても保存しない（価格はAmazonの商品情報だけ）。"""
    if "calendarList" not in page_html:
        raise ValueError("カレンダーが見つからない")
    out = []
    for blk in re.findall(r'<li><span class="dates">(.*?)</li>', page_html, re.S):
        dm = re.match(r"\s*(\d{4})\.(\d{1,2})\.(\d{1,2})", blk)
        mm = re.search(r'<span class="tit01[^"]*">(.*?)</span>', blk, re.S)
        tt = re.search(r'<p class="tit02[^"]*">(.*?)</p>', blk, re.S)
        if not dm or not mm or not tt:
            continue
        magazine = unicodedata.normalize("NFKC", re.sub(r"<[^>]+>", "", html.unescape(mm.group(1)))).strip()
        if magazine in SQEX_SKIP_MAGAZINES:
            continue
        title = sqex_clean_title(re.sub(r"<[^>]+>", "", tt.group(1)))
        if not title:
            continue
        rm = re.search(r'<div class="moreTxt"><p>(.*?)</p>', blk, re.S)
        names, roles = _sqex_authors(re.sub(r"<[^>]+>", "", rm.group(1)) if rm else "")
        rd = f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
        sid = rd.replace("-", "") + "-" + hashlib.sha1(sqex_norm_title(title).encode()).hexdigest()[:8]
        out.append({
            "isbn13": None, "title_raw": title, "author": " / ".join(names),
            "publisher": "スクウェア・エニックス", "label": magazine or None,
            **({"roles": roles} if roles else {}),
            "release_date": rd, "source_url": SQEX_CALENDAR_URL, "sqex_id": sid,
        })
    return out


def parse_sqex_comics_list(page_html: str):
    """スクウェア・エニックスの新刊一覧(発売済み)から [(ISBN-13, 書名(巻数つき), 発売日)]。
    詳細URLの末尾が ISBN-13。ISBN として正しくない ID（写真集などの管理番号）は捨てる。"""
    out = []
    for blk in page_html.split('<li class="comic_article">')[1:]:
        blk = blk.split("</li>")[0]
        im = re.search(r'href="/top/comics/detail/(97[89]\d{10})/"', blk)   # 978/979始まり（1000000000139 のような管理番号は除く）
        dm = re.search(r'class="dates[^"]*">\s*(\d{4})\.(\d{1,2})\.(\d{1,2})', blk)
        if not im or not dm or not isbnlib.valid_isbn13(im.group(1)):
            continue
        cols = [re.sub(r"<[^>]+>", "", c) for c in re.findall(r'<span class="numCol2?">(.*?)</span>', blk, re.S)]
        title = sqex_clean_title(" ".join(c for c in cols if c.strip()))
        if not title:
            continue
        out.append((im.group(1), title, f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"))
    return out


# ---------- 芳文社 ----------
# XMLフィード(UTF-8。<Comics>だけ使う。約3か月分)と、ISBNが画像名に無い本だけ取る詳細ページ(EUC-JP)から。
HOUBUN_FEED_URL = "https://houbunsha.co.jp/xml/"
HOUBUN_COMICS_BASE = "https://houbunsha.co.jp/comics/"
# フィードの Label(数値コード) → レーベル名。2026-11-30 に各コード1作品ずつ詳細ページの表記と照らして作った表。
# コード6は「まんがタイムＫＲコミックスフォワードシリーズ」と確認できたが、同じコードに別のレーベルが混じる可能性は未確認（近似）。
# 表に無いコードは label=None（本は落とさず、run の警告に出す）。
HOUBUN_LABELS = {
    "1": "花音コミックス",
    "4": "まんがタイムＫＲコミックス",
    "5": "まんがタイムコミックス",
    "6": "まんがタイムＫＲコミックスフォワードシリーズ",
    "8": "芳文社コミックス",
    "18": "芳文社コミックス/ＦＵＺコミックス",
}


def houbun_norm_title(s: str) -> str:
    return "".join(unicodedata.normalize("NFKC", s).lower().split())


def _houbun_authors(text: str):
    """「原作:A;作画:B」「幌田」→ (名前のリスト, 役割のリスト)。役割が書いてあるものだけ roles に入れる。同じ名前は1回だけ。"""
    names, roles = [], []
    for tok in re.split(r"[;；]", text or ""):
        tok = tok.strip()
        if not tok:
            continue
        role, name = "", tok
        m = re.match(r"([^:：]+)[:：](.*)$", tok)
        if m:
            role, name = m.group(1).strip(), m.group(2).strip()
        name = re.sub(r"\s+", " ", name)
        if name and name not in names:
            names.append(name)
            if role:
                roles.append(role)
    return names, roles


def parse_houbun_feed(text: str):
    """芳文社のXMLフィードの <Comics>/<Item>。<Magazines> は使わない。
    ISBNは ImgURL のファイル名(ISBN-13)からだけ取る(画像自体は保存しない)。画像が無い本は isbn13=None で、houbun_id(発売日-書名のハッシュ)を持つ。
    構造が違うときは ValueError。label_code は run が未知コードの警告に使う。"""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError as e:
        raise ValueError("XMLが読めない") from e
    comics = root.find("Comics") if root.tag == "BibliographicalData" else None
    if comics is None:
        raise ValueError("Comics が見つからない")
    out = []
    for it in comics.findall("Item"):
        g = lambda t: (it.findtext(t) or "").strip()
        title, vol, pd = g("Title"), g("VolumeNo"), g("PublicationDate")
        if not title or not re.fullmatch(r"\d{6}", pd):
            continue
        try:
            rd = datetime.date(2000 + int(pd[:2]), int(pd[2:4]), int(pd[4:])).isoformat()
        except ValueError:
            continue
        if re.fullmatch(r"\d{1,4}", vol):
            title_raw = f"{title}　{int(vol)}"
        else:
            # 巻数欄が空の「新装版（上）」型: parse_title が読める「 上」の形にして、上=1・下=2 とする
            title_raw = re.sub(r"\s*[（(]([上中下])[）)]\s*$", r"　\1", title)
        im = re.search(r"(97[89]\d{10})\.\w+$", g("ImgURL"))
        isbn = im.group(1) if im and isbnlib.valid_isbn13(im.group(1)) else None
        dp = g("DetailPageURL")
        src = HOUBUN_COMICS_BASE + dp if re.fullmatch(r"detail\.php\?p=[A-Za-z0-9%._~-]+", dp) else HOUBUN_COMICS_BASE
        code = g("Label")
        label = HOUBUN_LABELS.get(code)
        names, roles = _houbun_authors(g("Author"))
        hid = rd.replace("-", "") + "-" + hashlib.sha1(houbun_norm_title(title_raw).encode()).hexdigest()[:8]
        out.append({
            "isbn13": isbn, "title_raw": title_raw, "author": " / ".join(names), "publisher": "芳文社",
            "label": unicodedata.normalize("NFKC", label) if label else None, "label_code": code,
            **({"roles": roles} if roles else {}),
            "release_date": rd, "source_url": src, "houbun_id": hid,
            "volume_no": int(vol) if re.fullmatch(r"\d{1,4}", vol) else None,
        })
    return out


def parse_houbun_detail(page_html: str):
    """芳文社の作品詳細ページ(1作品の全巻)。[{volume, release_date, label, isbn13}]。
    巻数のない本は volume=None。構造が違うときは ValueError。あらすじ・価格は読まない。"""
    blocks = re.findall(r'<dl class="txtarea">(.*?)</dl>', page_html, re.S)
    if not blocks:
        raise ValueError("詳細ページの構造が違う")
    out = []
    for blk in blocks:
        blk = re.sub(r'<dd class="story">.*?</dd>', "", blk, flags=re.S)
        txt = unicodedata.normalize("NFKC", html.unescape(re.sub(r"<[^>]+>", "", blk)))
        dm = re.search(r"[（(]\s*(\d{4})/(\d{1,2})/(\d{1,2})\s*発売\s*[）)]", txt)
        im = re.search(r"ISBN\s*[：:]\s*([\d-]{13,17})", txt)
        if not dm or not im:
            continue
        isbn = im.group(1).replace("-", "")
        if not isbnlib.valid_isbn13(isbn):
            continue
        cm = re.search(r'<dd class="comicsno">\s*<span>(.*?)</span>', blk, re.S)
        vm = re.match(r"\s*(\d{1,4})\s*巻", unicodedata.normalize("NFKC", cm.group(1))) if cm else None
        lm = re.search(r'<dd class="labeltype">(.*?)</dd>', blk, re.S)
        label = unicodedata.normalize("NFKC", html.unescape(re.sub(r"<[^>]+>", "", lm.group(1)))).strip() if lm else None
        out.append({"volume": int(vm.group(1)) if vm else None,
                    "release_date": f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}",
                    "label": label or None, "isbn13": isbn})
    return out


# ---------- 一迅社 ----------
# 月別の発売カレンダー(今月・来月)と、判型が未確認の本だけ取る詳細ページ。どちらも UTF-8・サーバー描画のHTML。
# カレンダーにはISBN・判型・レーベルが無い。判型とISBNは詳細ページにだけある。レーベルはどこにも載らない(label=None)。
ICHI_BASE = "https://data.ichijinsha.co.jp"
ICHI_PUB = "一迅社"
ICHI_COMIC_FORMAT = "B6版"   # マルが12月の47冊で確認: B6版=コミックス全部、四六版・文庫版=小説、B5横版=画集


def ichi_months(today):
    """一迅社のカレンダーで見る年月 (YYYY-MM): 今月と来月。"""
    return sgh_months(today)


def ichi_month_url(ym):
    return f"{ICHI_BASE}/month/{ym}"


def ichi_detail_url(code):
    return f"{ICHI_BASE}/detail/{code}"


def _ichi_authors(text: str):
    """「月神 サキ：作　アオイ 冬子：絵」「嶋二」→ (名前のリスト, 役割のリスト)。名前は全角空白で区切られ、役割は「：」の後ろ。
    役割が書いてあるものだけ roles に入れる。同じ名前は1回だけ。"""
    names, roles = [], []
    for tok in re.split(r"　+", html.unescape(text or "").strip()):
        tok = tok.strip()
        if not tok:
            continue
        role, name = "", tok
        if re.search(r"[：:]", tok):
            name, role = re.split(r"[：:](?=[^：:]*$)", tok, maxsplit=1)   # 半角の「:」が混ざることがある
        name = re.sub(r"\s+", " ", name).strip()
        if name and name not in names:
            names.append(name)
            if role.strip():
                roles.append(role.strip())
    return names, roles


def parse_ichijinsha_calendar(page_html: str, ym=None):
    """一迅社の月別カレンダー。isbn13=None、ichi_code=詳細ページのコード、title_raw=一覧の書名(巻数は末尾に空白なしで付くことがある)。
    ym を渡したら、その月の発売日の本だけ取る。構造が違うとき(月の見出しが無い)は ValueError。"""
    if 'class="month"' not in page_html:
        raise ValueError("カレンダーが見つからない")
    out, date = [], None
    for m in re.finditer(r'<div class="month" id="month_(\d{4}-\d{2}-\d{2})">|<li class="link">(.*?)</li>', page_html, re.S):
        if m.group(1):
            date = m.group(1)
            continue
        blk = m.group(2)
        am = re.search(r'<h3><a href="/detail/(\d+)">(.*?)</a></h3>', blk, re.S)
        if not am or not date:
            continue
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", am.group(2)))).strip()
        if not title or (ym and not date.startswith(ym)):
            continue
        au = re.search(r'<a [^>]*class="author"[^>]*>(.*?)</a>', blk, re.S)
        names, roles = _ichi_authors(re.sub(r"<[^>]+>", "", au.group(1)) if au else "")
        out.append({
            "isbn13": None, "title_raw": title, "author": " / ".join(names), "publisher": ICHI_PUB, "label": None,
            **({"roles": roles} if roles else {}),
            "release_date": date, "source_url": ichi_detail_url(am.group(1)), "ichi_code": am.group(1),
        })
    return out


def parse_ichijinsha_detail(page_html: str):
    """一迅社の詳細ページ → {"isbn13": ISBN-13またはNone, "format": 判型(「B6版」など)またはNone}。
    「ISBN 9784825102811 ／ B6版 定価：…　発売日 …」の行から読む。価格・あらすじは読まない。"""
    txt = unicodedata.normalize("NFKC", html.unescape(re.sub(r"<[^>]+>", " ", page_html)))
    m = re.search(r"ISBN\s*([\d-]{10,17})\s*[／/]\s*([^\s／/]+?版)", txt)
    if m:
        isbn, fmt = m.group(1).replace("-", ""), m.group(2)
    else:
        m2 = re.search(r"ISBN\s*([\d-]{13,17})", txt)
        isbn, fmt = (m2.group(1).replace("-", "") if m2 else None), None
    return {"isbn13": isbn if isbn and isbnlib.valid_isbn13(isbn) else None, "format": fmt}


def ichi_is_comic(fmt, roles):
    """(採用するか, 食い違いか)。判型が B6版 ならコミックス。ただし著者欄に「作」と「絵」の両方があれば小説とみなして外す
    (コミックスは「原作・漫画・作画」)。B6版なのに作+絵のときは食い違いとして True を返し、呼び出し側が警告する。"""
    roles = roles or []
    novel_roles = "作" in roles and "絵" in roles
    is_b6 = fmt == ICHI_COMIC_FORMAT
    return (is_b6 and not novel_roles), (is_b6 and novel_roles)


# ---------- マッグガーデン ----------
# 月別の発売カレンダー(今月・来月)。UTF-8・サーバー描画のHTML。詳細ページは取らない（カレンダーにISBN-13がある）。
# 「全て・コミックス・書籍・雑誌」のタブがあり、コミックスのタブ(tabBox2)だけを読む。書籍(小説)・雑誌は読まない。
# 電子専売の本はISBNが無いので載せない。レーベルはページに無い(label=None)。表紙・価格・判型は読まない。
MAG_BASE = "https://www.mag-garden.co.jp"
MAG_PUB = "マッグガーデン"


def mag_months(today):
    """マッグガーデンのカレンダーで見る年月 (YYYY-MM): 今月と来月。"""
    return sgh_months(today)


def mag_month_url(ym):
    return f"{MAG_BASE}/calendar/?years={int(ym[:4])}&month={int(ym[5:7]):02d}"


def parse_maggarden_calendar(page_html: str, ym=None):
    """マッグガーデンの月別カレンダーのコミックス欄 → レコード。ISBN-13が読めない本(電子専売)は除く。
    ym を渡したら、その月の発売日の本だけ取る。構造が違うとき(コミックス欄が無い)は ValueError。
    コミックス欄に本が無いとき(「該当作品はございません」)は空リスト。"""
    m0 = re.search(r'<div id="tabBox2"[^>]*>', page_html)
    if not m0:
        raise ValueError("コミックス欄が見つからない")
    m1 = re.search(r'<div id="tabBox\d+"', page_html[m0.end():])
    seg = page_html[m0.end(): m0.end() + m1.start()] if m1 else page_html[m0.end():]
    out, date = [], None
    for m in re.finditer(r'<h2 class="calendartitle">\s*(\d{4})\.(\d{1,2})\.(\d{1,2})|<article\b(.*?)</article>', seg, re.S):
        if m.group(1):
            date = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            continue
        blk = m.group(4)
        tm = re.search(r'<h3 class="name">(.*?)</h3>', blk, re.S)
        im = re.search(r"ISBNコード13[：:]\s*([\d-]{13,17})", blk)
        if not tm or not im or not date:
            continue
        isbn = im.group(1).replace("-", "")
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", tm.group(1)))).strip()
        if not title or not isbnlib.valid_isbn13(isbn) or (ym and not date.startswith(ym)):
            continue
        wm = re.search(r'<p class="writer">(.*?)</p>', blk, re.S)
        names = []
        for n in re.split(r"[／/]", html.unescape(re.sub(r"<[^>]+>", "", wm.group(1))) if wm else ""):
            n = re.sub(r"\s+", " ", n).strip()
            if n and n not in names:
                names.append(n)
        hm = re.search(r'<a class="textlink" href="([^"]+)"', blk)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(names), "publisher": MAG_PUB, "label": None,
            "release_date": date, "source_url": html.unescape(hm.group(1)) if hm else mag_month_url(date[:7]),
        })
    return out


# ---------- 新潮社（BUNCH COMICS / バンチコミックス） ----------
# シリーズ一覧 /series/bunch/ を1回取る（発売日の新しい順・50件。count=50・group=comic・sort=date_desc）。UTF-8・サーバー描画のHTML。
# robots.txt は /search/・/detail_search/ などを禁止しているので使わない（/series/ は禁止されていない）。
# 一覧にISBNは無いが、書籍ページのIDがISBN-13の中身そのもの（/book/773014/ → 978-4-10-773014-5）。出版社コード「10」＋ID6桁。
# 詳細ページは取らない。表紙・価格・紹介文は読まない（一覧にあっても使わない）。
SHINCHO_BASE = "https://www.shinchosha.co.jp"
SHINCHO_PUB = "新潮社"
SHINCHO_LABEL = "バンチコミックス"
SHINCHO_LIST_URL = f"{SHINCHO_BASE}/series/bunch/index.html?query=&group=comic&sort=date_desc&count=50"


def shincho_isbn13(book_id: str):
    """書籍ページのID(6桁) → ISBN-13（978-4-10-ID-チェック）。6桁でなければ None。"""
    if not re.fullmatch(r"\d{6}", book_id or ""):
        return None
    body = "978410" + book_id
    return body + isbnlib.isbn13_check(body)


def _shincho_authors(text: str):
    """「甲／原作、乙／漫画」「甲／著」→ (名前の並び, 役割の並び)。"""
    names, roles = [], []
    for part in re.split(r"[、,]", html.unescape(text)):
        bits = [x.strip() for x in re.split(r"[／/]", part)]
        if not bits or not bits[0]:
            continue
        if bits[0] not in names:
            names.append(bits[0])
        roles.append(bits[1] if len(bits) > 1 else "")
    return names, roles


def shincho_is_comic(title: str, names, roles) -> bool:
    """雑誌・記念号・アンソロジーは載せない。題名が「…号」で終わる／著者に「編集部」を含む／役割が「編」だけ、のどれかなら除く。"""
    if re.search(r"号\s*$", title) or any("編集部" in n for n in names):
        return False
    return not (roles and all(r == "編" for r in roles))


def parse_shinchosha_series(page_html: str, today=None):
    """新潮社のシリーズ一覧 → レコード。ISBN-13は書籍ページIDから作る。
    today を渡したら、今月初日以降の発売日の本だけ取る（過去の月は前回データが残る）。
    一覧の最古の月は途中で切れている恐れがあるので、その月が今月以降なら（＝50件で今月の頭まで届かない）捨てる。
    構造が違うとき（本が1冊も読めない）は ValueError。雑誌・記念号などだけで0冊になるときは空リスト。"""
    items = re.findall(r'<div class="mod-itemA"><a href="[^"]*/book/(\d+)/?">(.*?)<!-- /\.mod-itemA -->', page_html, re.S)
    if not items:
        raise ValueError("書籍の一覧が見つからない")
    rows = []
    for bid, blk in items:
        tm = re.search(r'<h3 class="mod-itemA__title">(.*?)</h3>', blk, re.S)
        dm = re.search(r'<p class="mod-date">\s*(\d{4})/(\d{1,2})/(\d{1,2})\s*</p>', blk)
        if not tm or not dm:
            continue
        date = f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", tm.group(1)))).strip()
        am = re.search(r'<p class="mod-itemA__name">(.*?)</p>', blk, re.S)
        names, roles = _shincho_authors(re.sub(r"<[^>]+>", "", am.group(1)) if am else "")
        rows.append((bid, date, title, names, roles))
    if not rows:
        raise ValueError("書籍の発売日が読めない")
    start = None
    if today is not None:
        start = f"{today.year:04d}-{today.month:02d}-01"
        oldest = min(r[1] for r in rows)
        if oldest >= start:   # 一覧が今月の頭まで届いていない: いちばん古い月は欠けている恐れがある
            rows = [r for r in rows if r[1][:7] != oldest[:7]]
    out = []
    for bid, date, title, names, roles in rows:
        isbn = shincho_isbn13(bid)
        if not isbn or not title or (start and date < start) or not shincho_is_comic(title, names, roles):
            continue
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(names), "publisher": SHINCHO_PUB, "label": SHINCHO_LABEL,
            "release_date": date, "source_url": f"{SHINCHO_BASE}/book/{bid}/",
        })
    return out


# ---------- アース・スター エンターテイメント（コミック アース・スター） ----------
# 公式の「コミックス」一覧 https://comic-earthstar.com/comics を1日1回、この1ページだけ取る（詳細ページ・エピソードページは取らない）。
# Next.js のページで、self.__next_f.push(…)（2026年12月中旬より前は <script id="__NEXT_DATA__" type="application/json">）のJSONの中に "__typename": "Paperback" の項目が並ぶ
# （今月発売・先月発売の計20点ほど）。JSONをたどって Paperback の dict を集めるので、入れ物の構造が変わっても動く。
# 使うのは title・authorName・publicationDate・purchaseUrl だけ。coverImageUrl などの画像・紹介文・価格は読まない・保存しない。
# purchaseUrl は https://www.amazon.co.jp/dp/<10桁>。10桁がISBN-10ならチェックディジットを検証してISBN-13にする。
# /dp/B0… のようにISBNでないもの・検証に失敗したものは載せない（ISBN無しでは Amazon 側と結べない）。
# 発売日は UTC（2026-12-10T15:00:00Z）なので、日本時間に +9時間して日付にする（→ 2026-12-11）。
ES_BASE = "https://comic-earthstar.com"
ES_PUB = "アース・スター エンターテイメント"
ES_URL = f"{ES_BASE}/comics"
_ES_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳㉑㉒㉓㉔㉕㉖㉗㉘㉙㉚㉛㉜㉝㉞㉟㊱㊲㊳㊴㊵㊶㊷㊸㊹㊺㊻㊼㊽㊾㊿"
_JST = datetime.timezone(datetime.timedelta(hours=9))


def _es_paperbacks(o):
    """JSONを再帰的にたどり、__typename が Paperback の dict を順に返す（Paperback の中は見ない）。"""
    if isinstance(o, dict):
        if o.get("__typename") == "Paperback":
            yield o
            return
        for v in o.values():
            yield from _es_paperbacks(v)
    elif isinstance(o, list):
        for v in o:
            yield from _es_paperbacks(v)


def es_release_date(s):
    """'2026-12-10T15:00:00Z'（UTC）→ 日本時間の日付 '2026-12-11'。読めなければ None。"""
    try:
        d = datetime.datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(_JST).date().isoformat()


def es_isbn13(purchase_url):
    """purchaseUrl（https://www.amazon.co.jp/dp/<ISBN-10>）→ ISBN-13。ISBN-10でない（B0…）・チェックが合わないときは None。"""
    m = re.fullmatch(r"https?://www\.amazon\.co\.jp/dp/([0-9]{9}[0-9X])/?(?:[?#].*)?", (purchase_url or "").strip())
    if not m or not isbnlib.valid_isbn10(m.group(1)):
        return None
    return isbnlib.isbn10_to_isbn13(m.group(1))


def _es_authors(text):
    """「原作：甲・乙 漫画：丙 キャラクター原案：丁」「しろ」→ 名前の並び（役割は外す。「・」「/」で区切る）。"""
    names = []
    for part in re.split(r"[^\s：:]+[：:]", html.unescape(text or "")):
        for n in re.split(r"[・/／]", part):
            n = re.sub(r"\s+", " ", n).strip()
            if n and n not in names:
                names.append(n)
    return names


def _es_flight_paperbacks(page_html):
    """Next.js（App Router）が self.__next_f.push([1,"…"]) に分けて埋め込むデータをつなぎ、Paperback の dict を順に返す。"""
    chunks = []
    for s in re.findall(r"<script[^>]*>\s*self\.__next_f\.push\((.*?)\)\s*;?\s*</script>", page_html, re.S):
        try:
            c = json.loads(s)
        except ValueError:
            continue
        if isinstance(c, list) and len(c) > 1 and isinstance(c[1], str):
            chunks.append(c[1])
    text, dec, out = "".join(chunks), json.JSONDecoder(), []
    for m in re.finditer(r'"__typename"\s*:\s*"Paperback"', text):
        i = m.start()
        while (i := text.rfind("{", 0, i)) >= 0:      # この項目を囲む { までさかのぼる（キーの並び順に頼らない）
            try:
                o, end = dec.raw_decode(text, i)
            except ValueError:
                continue
            if end > m.start():
                if isinstance(o, dict) and o.get("__typename") == "Paperback":
                    out.append(o)
                break
    return out


def parse_earthstar_comics(page_html: str, stats=None):
    """アース・スターのコミックス一覧 → レコード。ISBN-13にできない本（B0…・検証失敗）は除く（stats["skipped"] に件数を入れる）。
    データは self.__next_f（2026年12月中旬から）と __NEXT_DATA__（それ以前）のどちらでも読む。
    どちらも無い・JSONが読めない・Paperback が1点も無いときは構造変更とみて ValueError。
    Paperback はあるがISBNが取れる本が0のときは空リスト。どちらも呼び出し側が「失敗」として前回データを保持する。"""
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page_html or "", re.S)
    if m:
        try:
            data = json.loads(m.group(1))
        except ValueError:
            raise ValueError("__NEXT_DATA__ のJSONが読めない")
        items = list(_es_paperbacks(data))
    elif "self.__next_f" in (page_html or ""):
        items = _es_flight_paperbacks(page_html)
    else:
        raise ValueError("__NEXT_DATA__ も self.__next_f も見つからない")
    if not items:
        raise ValueError("Paperback が見つからない")
    out, seen, skipped = [], set(), 0
    for it in items:
        title = re.sub(r"\s+", " ", html.unescape(str(it.get("title") or ""))).strip()
        isbn = es_isbn13(it.get("purchaseUrl"))
        date = es_release_date(it.get("publicationDate"))
        if not title or not isbn or not date:
            skipped += 1
            continue
        if isbn in seen:
            continue
        seen.add(isbn)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(_es_authors(it.get("authorName"))), "publisher": ES_PUB,
            "label": None, "release_date": date, "source_url": ES_URL,
        })
    if stats is not None:
        stats["skipped"] = skipped
        stats["total"] = len(items)
    return out


# ---------- 幻冬舎コミックス ----------
# コミックスの書籍検索 /search/g16321.html（ジャンル「コミックス」・出版年月日の新しい順）を1日1回、この1ページだけ取る。
# 取得は「?order=book_date_desc&search_genre=16321&amount=60」（並び順と表示件数を明示。robots.txt が許す /search/ の下。page=2 以降は読まない）。
# 一覧にISBN・発売日は無い。商品ページ /book/bNNNNNN.html（robots.txt が許す /book/）にだけ、著者・レーベル・サイズ・ISBN・発売日・定価がある。
# 一覧で札が「コミックス」（紙の本）のものだけ対象にし、「電子書籍のみ」（札・題名横の「（電子書籍）」）は商品ページも取らない。
# 商品ページは、前回までに載せた本（出典URLの bNNNNNN）に無い本だけ、1回の実行で最大 MAX_GEN_DETAILS 件取る。
# 保存するのは書名・巻数・著者・レーベル・ISBN・発売日・出典URLだけ。表紙・内容紹介・定価は読まない・保存しない。
GEN_BASE = "https://www.gentosha-comics.net"
GEN_PUB = "幻冬舎コミックス"
GEN_LIST_URL = f"{GEN_BASE}/search/?order=book_date_desc&search_genre=16321&amount=60"
_GEN_NOT_COMIC_LABEL = re.compile(r"ロマンス|ノベルス|ノベル")   # 小説のレーベル（リンクスロマンス・バーズノベルス等）。コミックス欄には来ないはずだが念のため


def gen_book_id(url):
    """出典URL（https://www.gentosha-comics.net/book/b681070.html）→ 'b681070'。違えば None。"""
    m = re.search(r"/book/(b\d+)\.html", url or "")
    return m.group(1) if m else None


def gen_book_url(book_id):
    return f"{GEN_BASE}/book/{book_id}.html"


def parse_gentosha_list(page_html: str):
    """幻冬舎コミックスの書籍検索（コミックス）→ [{"gen_id": "b681070", "title": 一覧の題名}]。札が「コミックス」の紙の本だけ（一覧の順）。
    「電子書籍のみ」の札や題名横の「（電子書籍）」の本は除く。構造が違うとき（本の一覧が無い）は ValueError。紙の本が1冊も無ければ空リスト。"""
    if 'class="bookWrap"' not in (page_html or ""):
        raise ValueError("本の一覧が見つからない")
    out, seen = [], set()
    for blk in re.findall(r'<li>\s*(<div class="tag">.*?)</li>', page_html, re.S):
        tag = re.search(r'<div class="tag">(.*?)</div>', blk, re.S)
        am = re.search(r'<div class="ttl">\s*<a href="[^"]*?/book/(b\d+)\.html">(.*?)</a>(.*?)</div>', blk, re.S)
        if not tag or not am:
            continue
        if re.sub(r"<[^>]+>", "", tag.group(1)).strip() != "コミックス" or "電子書籍" in am.group(3):
            continue
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", am.group(2)))).strip()
        if title and am.group(1) not in seen:
            seen.add(am.group(1))
            out.append({"gen_id": am.group(1), "title": title})
    return out


def parse_gentosha_detail(page_html: str):
    """幻冬舎コミックスの商品ページ → {"title","author","label","size","isbn13","release_date"}。ISBN・発売日が読めない項目は None。
    表の行（著者・レーベル・サイズ・ISBN・発売日）と題名 <h1> だけを読む（内容紹介・定価・表紙は読まない）。題名が読めない（構造が違う）ときは ValueError。"""
    hm = re.search(r'<h1 class="titleType1">(.*?)</h1>', page_html or "", re.S)
    if not hm:
        raise ValueError("題名が見つからない")
    title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", hm.group(1)))).strip()
    rows = {}
    for th, td in re.findall(r"<tr[^>]*>\s*<th>(.*?)</th>\s*<td>(.*?)</td>\s*</tr>", page_html[hm.end():], re.S):
        key = re.sub(r"<[^>]+>", "", th).strip()
        if key in ("著者", "レーベル", "サイズ", "ISBN", "発売日") and key not in rows:
            rows[key] = td
    names = []
    for a in re.split(r"<br\s*/?>", rows.get("著者", "")):
        n = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", a))).strip()
        if n and n not in names:
            names.append(n)

    def flat(k):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", rows.get(k, "")))).strip()

    isbn = flat("ISBN").replace("-", "").replace(" ", "")
    dm = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", unicodedata.normalize("NFKC", flat("発売日")))
    return {
        "title": title, "author": " / ".join(names), "label": flat("レーベル") or None, "size": flat("サイズ") or None,
        "isbn13": isbn if isbnlib.valid_isbn13(isbn) else None,
        "release_date": f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm else None,
    }


def gen_is_comic(d):
    """商品ページの内容が紙のコミックスとして載せられるか。ISBN-13と発売日があり、題名があり、小説のレーベル（文庫・ロマンス・ノベルス）でないこと。
    サイズ（B6など）では絞らない（コミックスのジャンルに来た本はサイズが違っても漫画文庫などコミックスなので）。"""
    label = d.get("label") or ""
    return bool(d.get("isbn13") and d.get("release_date") and d.get("title")
                and not is_novel_label(label, d["title"]) and not _GEN_NOT_COMIC_LABEL.search(label))


def gen_record(book_id, d):
    """商品ページの解析結果 → build_backbone の処理前レコード。"""
    return {
        "isbn13": d["isbn13"], "title_raw": d["title"], "author": d["author"], "publisher": GEN_PUB,
        "label": re.sub(r"\s+", " ", unicodedata.normalize("NFKC", d["label"])).strip() if d.get("label") else None,
        "release_date": d["release_date"], "source_url": gen_book_url(book_id),
    }


# ---------- オーバーラップ ----------
# コミックの商品一覧 /Form/Product/ProductList.aspx?cat=COM（発売日の新しい順。ガルド・クリエ・LiQulle・ラブパルフェなどコミックスだけ。小説は別カテゴリ）を
# 「dpcnt=60」（60件表示）で1日1回この1ページだけ取る。発売前の本（書影が NowPrinting のもの）も並ぶ。page=2 以降は読まない。
# robots.txt は無い（エラーページへ転送されるので制限なしとみなす）。利用規約のページは開けない。オーナー判断（2026-12-11）で書誌事実＋出典リンクだけを保存する。
# 一覧にISBNは商品URL（/題名/product/0/<ISBN-13>/）にあるが、発売日・レーベル・著者は無い。商品ページ（ProductDetail.aspx?shop=0&pid=<ISBN-13>）の
# 商品概要（判型・レーベル・ISBN・発売日・価格）と題名・著者から読む。商品ページは前回までに載せていないISBNだけ、1回あたり最大 MAX_OVL_DETAILS 件取る。
# 保存するのは書名・巻数・著者・レーベル・ISBN・発売日・出典URLだけ。表紙・あらすじ・価格は読まない・保存しない。
OVL_BASE = "https://over-lap.co.jp"
OVL_PUB = "オーバーラップ"
OVL_LIST_URL = f"{OVL_BASE}/Form/Product/ProductList.aspx?cat=COM&dpcnt=60"
OVL_CATS = {"cgb": "CGB", "cqb": "CQB", "liq": "LIQ", "lpb": "LPB"}   # 一覧のバッジ(cgb__badge など)→商品ページのカテゴリ。これを付けると転送されずに開ける


def ovl_book_url(isbn13):
    """出典URL。サイトが正しいカテゴリへ転送してくれる。"""
    return f"{OVL_BASE}/Form/Product/ProductDetail.aspx?shop=0&pid={isbn13}"


def ovl_fetch_url(isbn13, cat=None):
    return f"{OVL_BASE}/Form/Product/ProductDetail.aspx?shop=0&pid={isbn13}&vid=&cat={cat or 'COM'}&swrd="


def ovl_isbn_of(url):
    m = re.search(r"pid=(\d{13})(?:&|$)", url or "")
    return m.group(1) if m else None


def parse_overlap_list(page_html: str):
    """オーバーラップのコミック一覧 → [{"isbn13", "title", "cat"}]（一覧の順）。ISBNは商品URLの /product/0/<13桁>/ から読み、検証に通らないものは除く。
    構造が違うとき（商品カードが無い）は ValueError。カードはあるがISBNが取れる本が0なら空リスト。"""
    cards = re.findall(r'<li class="product-card">\s*<a href="([^"]+)">(.*?)</li>', page_html or "", re.S)
    if not cards:
        raise ValueError("商品カードが見つからない")
    out, seen = [], set()
    for href, blk in cards:
        im = re.search(r"/product/0/(\d{13})/", href)
        tm = re.search(r'<p class="product-card__title">(.*?)</p>', blk, re.S)
        if not im or not tm or not isbnlib.valid_isbn13(im.group(1)) or im.group(1) in seen:
            continue
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", tm.group(1)))).strip()
        bm = re.search(r'class="goods-card__category (\w+?)__badge"', blk)
        if title:
            seen.add(im.group(1))
            out.append({"isbn13": im.group(1), "title": title, "cat": OVL_CATS.get(bm.group(1)) if bm else None})
    return out


_OVL_ROLE = re.compile(r"(?:原作|原案|漫画|作画|イラスト|デザイン|構成|脚本|シナリオ|監修|協力|[著作画])$")


def _ovl_authors(text: str):
    """「青色まろ　原作／赤池 宗　原作イラスト／転」「赤井七味　原作／七原みさ」「むしろ」→ 名前の並び（役割は外す）。"""
    names = []
    for seg in re.split(r"[／/]", text):
        parts = [x for x in re.split(r"[\s　 ]+", html.unescape(seg).strip()) if x]
        if len(parts) >= 2 and _OVL_ROLE.search(parts[-1]):
            parts = parts[:-1]
        n = " ".join(parts).strip()
        if n and n not in names:
            names.append(n)
    return names


def parse_overlap_detail(page_html: str):
    """オーバーラップの商品ページ → {"title","author","label","format","isbn13","release_date"}（読めない項目は None）。
    商品概要の行（判型・レーベル・ISBN・発売日。表型と dl 型の2つの作りがある）と、その直前の題名 <h2>・著者 <h4> だけを読む（価格・あらすじ・書影は読まない）。
    商品概要が無い（構造が違う）ときは ValueError。"""
    page_html = re.sub(r"<!--.*?-->", "", page_html or "", flags=re.S)
    m = re.search(r"<td>判型</td>|<dt>判型</dt>", page_html)
    if not m:
        raise ValueError("商品概要が見つからない")
    pre, post = page_html[:m.start()], page_html[m.start():m.start() + 3000]

    def row(key):
        rm = re.search(r"(?:<td>|<dt>)\s*" + key + r"\s*(?:</td>|</dt>)\s*(?:<td>|<dd>)(.*?)(?:</td>|</dd>)", post, re.S)
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", rm.group(1)))).strip() if rm else ""

    def last_plain(tag):
        found = [x.group(1) for x in re.finditer(rf"<{tag}[^>]*>(.*?)</{tag}>", pre, re.S) if not re.search(r"<(?:a|img)\b", x.group(1))]
        found = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "　", x))).strip() for x in found]
        found = [x for x in found if x]
        return found[-1] if found else ""

    isbn = row("ISBN").replace("-", "").replace(" ", "")
    dm = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", unicodedata.normalize("NFKC", row("発売日")))
    return {
        "title": last_plain("h2"), "author": " / ".join(_ovl_authors(last_plain("h4"))), "label": row("レーベル") or None,
        "format": row("判型") or None, "isbn13": isbn if isbnlib.valid_isbn13(isbn) else None,
        "release_date": f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm else None,
    }


def ovl_is_comic(d, list_isbn=None):
    """商品ページの内容が載せられるか。題名・ISBN-13・発売日があり、レーベルが「…コミックス」で、一覧のISBNと一致すること。"""
    return bool(d.get("title") and d.get("isbn13") and d.get("release_date") and "コミック" in (d.get("label") or "")
                and (list_isbn is None or d["isbn13"] == list_isbn))


def ovl_record(d):
    return {
        "isbn13": d["isbn13"], "title_raw": d["title"], "author": d["author"], "publisher": OVL_PUB,
        "label": re.sub(r"\s+", " ", unicodedata.normalize("NFKC", d["label"])).strip(),
        "release_date": d["release_date"], "source_url": ovl_book_url(d["isbn13"]),
    }


def _flat(s):
    """HTML断片 → 空白をそろえた素のテキスト。"""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _jp_date(s):
    """「2027年01月15日」「2027/01/07」→ '2027-01-15'。読めなければ None。"""
    m = re.search(r"(\d{4})\s*[年/]\s*(\d{1,2})\s*[月/]\s*(\d{1,2})", unicodedata.normalize("NFKC", s or ""))
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None


# ---------- TOブックス ----------
# コミックスの月指定の一覧 /contents?sp[comic]=1&release_date_from=…&release_date_to=…（今月・来月。各月最大 TOB_MAX_PAGES ページ、20件/ページ）。
# 一覧に題名（巻数つき）・著者・レーベル（タグ）・発売日・ISBN-13・判型があるので詳細ページは取らない。価格は詳細ページにしか無いが使わない。
# 電子書店限定版（題名末尾の【シーモア限定…】【Renta!限定…】）は紙版と同じISBNで判型が空なので載せない。
# 既刊をまとめた「スペシャルプライスパック（1～3巻）」も新しい巻ではないので載せない。表紙・紹介文・価格は読まない・保存しない。
# robots.txt は `*` に allow: / 。AI系ボット名にだけ /contents/*/ を禁止（このUAは当たらない）。サイト利用規約のページは無い。
TOB_BASE = "https://tobooks.jp"
TOB_PUB = "TOブックス"
TOB_MAX_PAGES = 3
_TOB_EBOOK_ONLY = re.compile(r"【[^】]*限定[^】]*】")
_TOB_PACK = re.compile(r"プライスパック|パック\s*[（(]\s*\d")


def tob_months(today):
    """TOブックスの一覧で見る年月 (YYYY-MM): 今月と来月。"""
    return sgh_months(today)


def tob_month_url(ym, page=1):
    import calendar
    y, m = int(ym[:4]), int(ym[5:7])
    last = calendar.monthrange(y, m)[1]
    q = (f"sp%5Bcomic%5D=1&release_date_from={ym}-01&release_date_to={ym}-{last:02d}"
         "&status%5Bpreorder%5D=1&status%5Bavailable%5D=1")
    return f"{TOB_BASE}/contents?{q}" + (f"&page={page}" if page > 1 else "")


def tob_has_next(page_html: str) -> bool:
    """ページ送りに「次のページ」があるか。"""
    return bool(re.search(r'<a [^>]*rel="next"', page_html or ""))


def parse_tobooks_list(page_html: str, ym=None):
    """TOブックスのコミックス一覧1ページ → レコード（一覧の順・ISBN重複は最初の1件）。ym を渡したらその月の発売日の本だけ。
    構造が違うとき（一覧 search_ul が無い）は ValueError。本が無ければ空リスト。"""
    if 'id="search_ul"' not in (page_html or ""):
        raise ValueError("一覧が見つからない")
    seg = page_html.split('id="search_ul"', 1)[1]
    out, seen = [], set()
    for href, blk in re.findall(r'<a class="search_ul_a[^"]*" href="([^"]+)">(.*?)</a>\s*</li>', seg, re.S):
        cm = re.search(r"/contents/(\d+)$", href.strip())
        tm = re.search(r'<h2 class="search_ul_ttl">(.*?)</h2>', blk, re.S)
        im = re.search(r"ISBN：</b>\s*([\d-]{10,17})", blk)
        rd = _jp_date((re.search(r"発売日：</b>\s*([^<]+)", blk) or [None, ""])[1])
        if not cm or not tm or not im or not rd:
            continue
        title = _flat(tm.group(1))
        isbn = im.group(1).replace("-", "")
        if (not title or _TOB_EBOOK_ONLY.search(title) or _TOB_PACK.search(title) or not isbnlib.valid_isbn13(isbn)
                or isbn in seen or (ym and not rd.startswith(ym))):
            continue
        seen.add(isbn)
        tags = [_flat(t) for t in re.findall(r'<p class="search_ul_tag\d[^"]*">(.*?)</p>', blk, re.S)]
        am = re.search(r'<div class="search_ul_author">(.*?)</div>', blk, re.S)
        names = []
        for n in re.findall(r"<p>(.*?)</p>", am.group(1) if am else "", re.S):
            n = _flat(n)
            if n and n not in names:
                names.append(n)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(names), "publisher": TOB_PUB,
            "label": next((t for t in tags if "コミックス" in t), None),
            "release_date": rd, "source_url": f"{TOB_BASE}/contents/{cm.group(1)}",
        })
    return out


# ---------- リイド社 ----------
# 「今月の新刊」/newbooks と「近刊情報（来月の発行予定）」/nextbooks の2ページだけ（一般コミックの既定タブ。アダルトコミックのタブ ?is_adult=true は使わない）。
# 一覧に題名（巻数つき）・著者・カテゴリー・ISBN・発売日が全部あるので詳細ページは取らない（定価も一覧にあるが読まない）。
# カテゴリーが「雑誌」「ムック」「書籍」（コミックスでない書籍）の本は載せない。label はカテゴリーのうち総称（コミックス・書籍（コミックス））と著者名を除いた最初のもの
# （SPコミックス・torch comics・リイドカフェコミックス・ボーダーコミックス・蒼天）。
# 蒼天は既刊の作品を巻ごとにまとめて出し直すレーベル（他社既刊の再刊とみられる。推測）。新しいISBNの紙の本として載せ、label「蒼天」で区別する。
# robots.txt は実質無い（/robots.txt はトップページへ転送される）。サイトポリシーは無断の複製・転用を禁じるが、収集の禁止は無い。書誌事実＋出典リンクだけを保存する。
LEED_BASE = "https://www.leed.co.jp"
LEED_PUB = "リイド社"
LEED_URLS = [f"{LEED_BASE}/newbooks", f"{LEED_BASE}/nextbooks"]
_LEED_GENERIC = {"コミックス", "書籍(コミックス)"}
_LEED_NOT_COMIC = {"雑誌", "ムック", "書籍"}


def parse_leed_list(page_html: str):
    """リイド社の今月の新刊・近刊情報 → レコード。構造が違うとき（見出し books-monthly-list が無い）は ValueError。本が無ければ空リスト。"""
    if 'class="books-monthly-list"' not in (page_html or ""):
        raise ValueError("新刊一覧が見つからない")
    out = []
    for blk in re.findall(r'<div class="new-next-books-R">(.*?)</dl>', page_html, re.S):
        tm = re.search(r'<h3>\s*<a href="([^"]+)">(.*?)</a>\s*</h3>', blk, re.S)
        if not tm:
            continue
        rows = {}
        for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", blk, re.S):
            rows.setdefault(_flat(dt), dd)
        cats = [unicodedata.normalize("NFKC", _flat(c)) for c in re.findall(r"<a [^>]*>(.*?)</a>", rows.get("カテゴリー", ""), re.S)]
        isbn = _flat(rows.get("ISBN")).replace("-", "")
        rd = _jp_date(_flat(rows.get("発売日")))
        title = _flat(tm.group(2))
        if not title or not rd or not isbnlib.valid_isbn13(isbn) or not isbn.startswith("978") or set(cats) & _LEED_NOT_COMIC:
            continue
        names = []
        for li in re.findall(r"<li>(.*?)</li>", rows.get("著者", ""), re.S):
            for n in re.split(r"[［\[][^］\]]*[］\]]", _flat(li)):
                n = n.strip()
                if n and n not in names:
                    names.append(n)
        norm_names = {unicodedata.normalize("NFKC", n) for n in names}
        label = next((c for c in cats if c and c not in _LEED_GENERIC and c not in norm_names), None)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(names), "publisher": LEED_PUB, "label": label,
            "release_date": rd, "source_url": html.unescape(tm.group(1)).strip(),
        })
    return out


# ---------- 日本文芸社 ----------
# 新刊カレンダー /calendar/?year=YYYY&month=MM（今月・来月の2回）の「[新刊: コミックス]」だけを読む（[新刊: 書籍]・お知らせは読まない）。
# カレンダーの題名には巻数が無く、ISBN・レーベルも無いので、前回までに載せていない本だけ詳細ページ /book/bNNNNNNNN.html を
# 1回あたり最大 MAX_NBS_DETAILS 件取る（題名（巻数つき）・著者・ジャンル（コミックス＞レーベル）・ISBNを読む。定価・表紙・内容紹介は読まない）。
# 発売日はカレンダーの日付を正とする（発売日が動いたらカレンダーに合わせて直る）。詳細が未取得の本は載せず、次回また試す。
# robots.txt は `*` に /author/api/ だけ禁止。ClaudeBot・GPTBot などAI・SEO系の24種のボット名は全面禁止（このUAは当たらないが、AI学習・SEO系の収集を嫌う方針ははっきりしている）。
# 「ご利用上の注意」はコンテンツの無断の複製・転記・販売を禁じる。書誌事実＋出典リンクだけを保存し、取得は低頻度（間隔8秒・詳細は最大5件）にする。
NBS_BASE = "https://www.nihonbungeisha.co.jp"
NBS_PUB = "日本文芸社"


def nbs_months(today):
    """日本文芸社のカレンダーで見る年月 (YYYY-MM): 今月と来月。"""
    return sgh_months(today)


def nbs_month_url(ym):
    return f"{NBS_BASE}/calendar/?year={int(ym[:4])}&month={int(ym[5:7]):02d}"


def nbs_book_id(url):
    """出典URL（https://www.nihonbungeisha.co.jp/book/b10211489.html）→ 'b10211489'。違えば None。"""
    m = re.search(r"nihonbungeisha\.co\.jp/book/(b\d+)\.html", url or "")
    return m.group(1) if m else None


def nbs_book_url(book_id):
    return f"{NBS_BASE}/book/{book_id}.html"


def parse_nbs_calendar(page_html: str, ym=None):
    """日本文芸社の月別カレンダー → [{"nbs_id","title","release_date"}]（[新刊: コミックス] だけ）。
    構造が違うとき（日の欄 <dd id="dNN"> が無い、ym を渡したのに別の月のページ）は ValueError。コミックスが無い月は空リスト。"""
    page_html = page_html or ""
    if not re.search(r'<dd id="d\d{2}">', page_html):
        raise ValueError("カレンダーが見つからない")
    if ym:
        shown = {f"{int(y):04d}-{int(m):02d}" for y, m in re.findall(r"(\d{4})年\s*(\d{1,2})月", page_html)}
        if ym not in shown:
            raise ValueError(f"{ym} のカレンダーではない")
    out = []
    for dm in re.finditer(r'<dd id="d(\d{2})">(.*?)</dd>', page_html, re.S):
        for li in re.findall(r"<li>(.*?)</li>", dm.group(2), re.S):
            km = re.search(r"\[新刊:\s*([^\]]+)\]", li)
            am = re.search(r'<a href="/book/(b\d+)\.html">(.*?)</a>', li, re.S)
            if not km or not am or km.group(1).strip() != "コミックス":
                continue
            out.append({"nbs_id": am.group(1), "title": _flat(am.group(2)),
                        "release_date": f"{ym}-{dm.group(1)}" if ym else None})
    return out


def parse_nbs_detail(page_html: str):
    """日本文芸社の詳細ページ → {"title","kind","author","genre","label","isbn13","release_date"}。
    題名 <h1>（末尾の（単行本）などは kind に分ける）と書誌表（著者・ジャンル・出版年月日・ISBN）だけを読む。題名が無い（構造が違う）ときは ValueError。"""
    hm = re.search(r'<div class="titleWrap">\s*<h1>(.*?)</h1>', page_html or "", re.S)
    if not hm:
        raise ValueError("題名が見つからない")
    title = _flat(hm.group(1))
    km = re.search(r"\s*[（(](単行本|書籍|ムック|雑誌|電子書籍)[)）]$", title)
    kind = km.group(1) if km else None
    if km:
        title = title[:km.start()].strip()
    tbl = re.search(r'<table class="detail">(.*?)</table>', page_html[hm.end():], re.S)
    rows = {}
    for th, td in re.findall(r"<th>(.*?)</th>\s*<td>(.*?)</td>", tbl.group(1) if tbl else "", re.S):
        rows.setdefault(_flat(th), td)
    names = []
    for a in re.findall(r"<a [^>]*>(.*?)</a>", rows.get("著者", ""), re.S):
        n = _flat(a)
        if n and n not in names:
            names.append(n)
    genre = [_flat(a) for a in re.findall(r"<a [^>]*>(.*?)</a>", rows.get("ジャンル", ""), re.S)]
    isbn = _flat(rows.get("ISBN")).replace("-", "")
    return {
        "title": title, "kind": kind, "author": " / ".join(names), "genre": genre[0] if genre else None,
        "label": genre[1] if len(genre) > 1 else None,
        "isbn13": isbn if isbnlib.valid_isbn13(isbn) else None, "release_date": _jp_date(_flat(rows.get("出版年月日"))),
    }


def nbs_is_comic(d):
    """詳細ページの内容が紙のコミックスとして載せられるか。ジャンルの先頭が「コミックス」、ISBN-13と題名があり、電子書籍でないこと。"""
    return bool(d.get("title") and d.get("isbn13") and d.get("genre") == "コミックス" and d.get("kind") != "電子書籍")


def nbs_record(book_id, d, release_date):
    """詳細の解析結果＋カレンダーの発売日 → build_backbone の処理前レコード。"""
    return {
        "isbn13": d["isbn13"], "title_raw": d["title"], "author": d["author"], "publisher": NBS_PUB,
        "label": re.sub(r"\s+", " ", unicodedata.normalize("NFKC", d["label"])).strip() if d.get("label") else None,
        "release_date": release_date, "source_url": nbs_book_url(book_id),
    }


# ---------- 実業之日本社 ----------
# コミックスのジャンル別一覧のうち「青年コミック」(mgenre9)と「少女コミック」(mgenre10)だけを読む（新しい順・10件/ページ、発売前の本も先頭に並ぶ）。
# 各一覧は今月の月初より前の本が出るまで、最大 JN_MAX_PAGES ページ（たいてい1ページで足りる）。
# コミックエッセイ(13)・その他のコミック(14。学習まんがのジュニア版など)・書籍扱いコミックス(76)・BL(11)・セクシー系(12)は読まない（載せない）。
# 一覧に題名（巻数つき）・著者・判型・発売日・ISBNが全部あるので詳細ページは取らない（価格も一覧にあるが読まない）。レーベルはページに無く label なし。
# robots.txt は WordPress の管理画面などだけ禁止。サイト利用規約のページは無い。書誌事実＋出典リンクだけを保存する。
JN_BASE = "https://www.j-n.co.jp"
JN_PUB = "実業之日本社"
JN_GENRES = (9, 10)   # 青年コミック・少女コミック
JN_MAX_PAGES = 2


def jn_list_url(mgenre, page=1):
    return f"{JN_BASE}/books/genrelist/lgenre2/mgenre{mgenre}/" + (f"page/{page}/" if page > 1 else "")


def _jn_items(page_html: str):
    if '<ul class="lists">' not in (page_html or ""):
        raise ValueError("一覧が見つからない")
    seg = page_html.split('<ul class="lists">', 1)[1]
    return re.split(r'<li>\s*(?=<a href="https://www\.j-n\.co\.jp/books/)', seg)[1:]


def jn_dates(page_html: str):
    """一覧ページ（絞り込み前の全件）の発売日。ページ送りをやめる判断に使う。"""
    out = []
    for blk in _jn_items(page_html):
        d = _jp_date((re.search(r'<p class="date">(.*?)</p>', blk, re.S) or [None, ""])[1])
        if d:
            out.append(d)
    return out


def parse_jn_list(page_html: str, min_date=None):
    """実業之日本社のジャンル別一覧1ページ → レコード。min_date(YYYY-MM-DD)より前の発売日は捨てる。構造が違うときは ValueError。"""
    out = []
    for blk in _jn_items(page_html):
        tm = re.search(r'<p class="title">\s*<a href="([^"]+)">(.*?)</a>', blk, re.S)
        im = re.search(r'<p class="isbn">\s*ISBN\s*([\d-]{13,17})', blk)
        rd = _jp_date((re.search(r'<p class="date">(.*?)</p>', blk, re.S) or [None, ""])[1])
        if not tm or not im or not rd:
            continue
        isbn = im.group(1).replace("-", "")
        title = _flat(tm.group(2))
        if not title or not isbnlib.valid_isbn13(isbn) or (min_date and rd < min_date):
            continue
        names = []
        for w in re.findall(r'<p class="writer">\s*<a [^>]*>(.*?)</a>', blk, re.S):
            n = _flat(w)
            if n and n not in names:
                names.append(n)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(names), "publisher": JN_PUB, "label": None,
            "release_date": rd, "source_url": html.unescape(tm.group(1)).strip(),
        })
    return out


# ---------- 一二三書房 ----------
# 刊行予定表 /release-list/ の1ページだけ（今月・来月の予定作品。小説レーベルも混ざる）。
# レーベル名に「コミックス」を含む本だけ載せる（ノヴァコミックス・ラヴァーレコミックス・ポルカコミックス等。
# サーガフォレスト・メルティアブックス・ブレイブ文庫は小説なので読まない。ひふコミ・その他は未確認のため載せない）。
# 一覧に題名（巻数つき）・著者（役割つき）・レーベル・発売日・ISBNが全部あるので詳細ページは取らない（定価は読まない）。
# 発売日欄に「（電子版先行販売 YYYY/MM/DD）」が付くことがある。紙の発売日は先頭の日付を採る。
# ISBNが無い本（電子書籍のみ）は載せない。robots.txt は /wp-admin/ のみ禁止。利用規約ページは見つからず未確認（2027-01-01確認）。
# 書誌事実＋出典リンクだけを保存し、表紙・紹介文・価格は読まない・保存しない。
HIFUMI_BASE = "https://hifumi.co.jp"
HIFUMI_PUB = "一二三書房"
HIFUMI_URL = f"{HIFUMI_BASE}/release-list/"


def parse_hifumi_list(page_html: str):
    """一二三書房の刊行予定表 → レコード（レーベルに「コミックス」を含む本だけ）。
    構造が違うとき（予定作品の見出しが無い）は ValueError。コミックスが無ければ空リスト。"""
    if "予定作品" not in (page_html or "") or 'class="col-md-list"' not in page_html:
        raise ValueError("刊行予定表が見つからない")
    out, seen = [], set()
    for blk in re.split(r'<div class="col-md-list">', page_html)[1:]:
        lm = re.search(r'<span class="label-badge[^"]*">(.*?)</span>', blk, re.S)
        label = _flat(lm.group(1)) if lm else ""
        if "コミックス" not in label:
            continue
        tm = re.search(r'<h3 class="book-title-mini">(.*?)</h3>', blk, re.S)
        rows = {}
        for lab, val in re.findall(r'<span class="biblio-label">(.*?)</span>：([^<]*)</p>', blk, re.S):
            rows.setdefault(_flat(lab), _flat(val))
        isbn = rows.get("ISBN", "").replace("-", "")
        rd = _jp_date(rows.get("発売日", ""))   # 先頭が紙の発売日（電子版先行の注記は後ろ）
        title = _flat(tm.group(1)) if tm else ""
        if not title or not rd or not isbnlib.valid_isbn13(isbn) or isbn in seen:
            continue
        seen.add(isbn)
        names = []
        for role, name in re.findall(r'<p class="author-item"><span class="role-label">(.*?)</span>([^<]*)</p>', blk, re.S):
            n = _flat(name)
            if n and n not in names:
                names.append(n)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": " / ".join(names), "publisher": HIFUMI_PUB,
            "label": re.sub(r"\s+", " ", unicodedata.normalize("NFKC", label)).strip(),
            "release_date": rd, "source_url": f"{HIFUMI_BASE}/lineup/{isbn}/",
        })
    return out


# ---------- 文藝春秋 ----------
# コミック専用一覧3本（今月の新刊 /list/comic/latest・発売前 /list/comic/soon・前月分 /list/comic/monthly）を各1回。
# 一覧に題名・著者・発売日があり、詳細リンクURLにISBN-13が含まれるので詳細ページは取らない
# （詳細ページには発売日の記載が無く、発売日の正本は一覧側。価格・紹介文は読まない）。
# ジャンルは「コミック・コミックエッセイ」でエッセイも混ざるが、公式のコミック一覧としてそのまま載せる。label なし。
# robots.txt は対象パス可。専用の利用規約は見つからず未確認（2027-01-01確認。関連文書にスクレイピング名指し禁止なし）。
# 書誌事実＋出典リンクだけを保存する。
BUNSHUN_BASE = "https://books.bunshun.jp"
BUNSHUN_PUB = "文藝春秋"
BUNSHUN_URLS = [f"{BUNSHUN_BASE}/list/comic/latest", f"{BUNSHUN_BASE}/list/comic/soon", f"{BUNSHUN_BASE}/list/comic/monthly"]


def parse_bunshun_list(page_html: str):
    """文藝春秋のコミック一覧1ページ → レコード。構造が違うとき（一覧の項目が無い）は ValueError。本が無ければ空リスト。"""
    if 'class="books-list-text__item"' not in (page_html or ""):
        raise ValueError("コミック一覧が見つからない")
    out, seen = [], set()
    for blk in re.split(r'<div class="books-list-text__item">', page_html)[1:]:
        am = re.search(r'<a href="/ud/book/num/(\d{13})"', blk)
        tm = re.search(r'<h4 class="books-list-text__title[^"]*">(.*?)</h4>', blk, re.S)
        dm = re.search(r'<span class="books-list-text__date">(.*?)</span>', blk, re.S)
        if not am or not tm or not dm:
            continue
        isbn = am.group(1)
        title = _flat(tm.group(1))
        rd = _jp_date(_flat(dm.group(1)))
        if not title or not rd or not isbnlib.valid_isbn13(isbn) or isbn in seen:
            continue
        seen.add(isbn)
        au = re.search(r'<div class="books-list-text__author">(.*?)</div>', blk, re.S)
        out.append({
            "isbn13": isbn, "title_raw": title, "author": _flat(au.group(1)) if au else "",
            "publisher": BUNSHUN_PUB, "label": None,
            "release_date": rd, "source_url": f"{BUNSHUN_BASE}/ud/book/num/{isbn}",
        })
    return out


# ---------- マイクロマガジン社 ----------
# コミック検索一覧 /search/?search_genre=4… の1ページ目だけ（全665件・30件/ページ。発売日の新しい順に概ね並ぶが厳密ではない）。
# 一覧に題名・著者・レーベルはあるが発売日・ISBNは無いので、前回までに載せていない本だけ詳細ページ /book/?book_no=N を
# 1回あたり最大 MAX_MICRO_DETAILS 件（build_backbone。一覧の順）取り、発売日・ISBN・レーベル・著者を読む
# （価格・表紙・紹介文は読まない・保存しない）。載せた本は前回の記録を引き継ぐ追加専用（一覧1ページで月の途中で切れるため。
# そのぶん発売日の変更は反映されない）。発売日が仮の日付（2030年など今日から1年超先）の本は載せず、次回また試す。
# レーベル公式（release.comicride.jp）は robots.txt 取得時に403だったため触らない。出版社公式1ドメインに閉じる。
# robots.txt は /wp-admin/ のみ禁止で対象パス可。利用規約ページは見つからず未確認（2027-01-01確認）。
# 書誌事実＋出典リンクだけを保存する。
MICRO_BASE = "https://micromagazine.co.jp"
MICRO_PUB = "マイクロマガジン社"
MICRO_LIST_URL = f"{MICRO_BASE}/search/?search_genre=4&search_label=&search_series=&search_freeword="


def micro_book_id(url):
    """出典URL（https://micromagazine.co.jp/book/?book_no=2295）→ '2295'。違えば None。"""
    m = re.search(r"micromagazine\.co\.jp/book/\?book_no=(\d+)", url or "")
    return m.group(1) if m else None


def micro_book_url(book_id):
    return f"{MICRO_BASE}/book/?book_no={book_id}"


def parse_micro_list(page_html: str):
    """マイクロマガジン社のコミック一覧1ページ → [{"micro_id","title"}]（一覧の順・重複は最初の1件）。
    構造が違うとき（商品一覧 thumb-list が無い）は ValueError。本が無ければ空リスト。"""
    if 'class="thumb-list' not in (page_html or ""):
        raise ValueError("コミック一覧が見つからない")
    out, seen = [], set()
    for blk in re.split(r'<div class="thumb">', page_html)[1:]:
        tm = re.search(r'<div class="tn-title"><span><a href="https://micromagazine\.co\.jp/book/\?book_no=(\d+)">(.*?)</a>', blk, re.S)
        if not tm or tm.group(1) in seen:
            continue
        seen.add(tm.group(1))
        out.append({"micro_id": tm.group(1), "title": _flat(tm.group(2))})
    return out


def parse_micro_detail(page_html: str):
    """マイクロマガジン社の詳細ページ → {"title","author","label","isbn13","release_date"}。
    題名・著者・レーベルと書誌表（発売日・ISBN）だけを読む。題名が無い（構造が違う）ときは ValueError。"""
    hm = re.search(r'<h2 class="-title">(.*?)</h2>', page_html or "", re.S)
    if not hm:
        raise ValueError("題名が見つからない")
    rows = {}
    for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", page_html, re.S):
        rows.setdefault(_flat(dt), dd)
    isbn = _flat(rows.get("ISBN")).replace("-", "")
    names = []
    am = re.search(r'<p class="-author">(.*?)</p>', page_html, re.S)
    for a in re.findall(r"<a [^>]*>(.*?)</a>", am.group(1) if am else "", re.S):
        n = _flat(a)
        if n and n not in names:
            names.append(n)
    lm = re.search(r'<div class="d-label">.*?<h3><span>(.*?)</span></h3>', page_html, re.S)
    return {
        "title": _flat(hm.group(1)), "author": " / ".join(names),
        "label": _flat(lm.group(1)) if lm else None,
        "isbn13": isbn if isbnlib.valid_isbn13(isbn) else None,
        "release_date": _jp_date(_flat(rows.get("発売日"))),
    }


def micro_is_comic(d, today_iso=None):
    """詳細の内容が紙のコミックスとして載せられるか。ISBN・発売日・題名があり、発売日が仮の日付（今日から1年超先）でないこと。"""
    if not (d.get("title") and d.get("isbn13") and d.get("release_date")):
        return False
    if today_iso:
        limit = (datetime.date.fromisoformat(today_iso) + datetime.timedelta(days=366)).isoformat()
        if d["release_date"] > limit:
            return False
    return True


def micro_record(book_id, d):
    """詳細の解析結果 → build_backbone の処理前レコード。"""
    return {
        "isbn13": d["isbn13"], "title_raw": d["title"], "author": d["author"], "publisher": MICRO_PUB,
        "label": re.sub(r"\s+", " ", unicodedata.normalize("NFKC", d["label"])).strip() if d.get("label") else None,
        "release_date": d["release_date"], "source_url": micro_book_url(book_id),
    }


# ---------- 巻数表記の整形（volume_hint） ----------
_LABEL_WORDS = r"KC|コミックス|コミック|COMICS|Comics|文庫|デラックス|リミックス|キャラクターズ|講談社|集英社"
LABEL_RE = re.compile(r"\s*[(（]([^()（）]*(?:" + _LABEL_WORDS + r")[^()（）]*)[)）]\s*$")
_NOT_WORK_WORDS = re.compile(r"画集|図鑑|図かん|ずかん|ガイド|ファンブック|設定資料集|アートワークス|ポスターコレクション")
_ED_TAIL = re.compile(r"\S*?(?:特装版|限定版|特別版|同梱版|通常版)")
_KAN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
            "壱": 1, "弐": 2, "参": 3}
_ROM_NUM = {"II": 2, "III": 3, "IV": 4, "VI": 6, "VII": 7, "VIII": 8, "IX": 9}   # I・V・X 単独は題名の一部のことが多いので取らない
_JOUGE = {"上": 1, "中": 2, "下": 2}   # 上・下の2冊が基本（上=1、下=2）。「中」もある3部作は個別に判断する
_UNIT_AFTER = re.compile(r"^(?:章|話|部|期|人|年|月|日|周年|回|時|歳|冊|本|個|つ|次元|nd|rd|th|st)")


def _norm(raw: str) -> str:
    t = unicodedata.normalize("NFKC", raw).replace("\u3000", " ")
    t = re.sub(r"(?<=[Vv])\u043e(?=l)", "o", t)   # 「Vоl.1」のキリル文字の о
    return re.sub(r"\s+", " ", t).strip()


def split_label(raw: str):
    """題名末尾のレーベル括弧（「(ヤングジャンプコミックス)」「(講談社文庫 ふ 96-3)」）を外す。(題名, レーベル) を返す。"""
    t = _norm(raw)
    m = LABEL_RE.search(t)
    if m:
        return t[:m.start()].strip(), m.group(1).strip()
    return t, ""


def is_novel_label(label: str, title: str = "") -> bool:
    """文庫系のレーベル（ダッシュエックス文庫など）か。コミック版の文庫（講談社文庫の「文庫版」）は含めない。"""
    return bool(label) and "文庫" in label and "コミック" not in label and "文庫版" not in title


def _tail_has_volume(t: str) -> bool:
    return bool(re.search(r"(?:\s\d{1,4}|\d{1,4}\s*巻)\s*$", t))


def volume_hint(raw: str, publisher: str) -> str:
    """parse_title に渡す前の巻数表記の整形（全出版社共通）。
    末尾のレーベル括弧・全集の番号を外し、「…（12）」「…vol.02」「…[2]」「VOLUME 2 TWO」「上・下」「二・VII」
    「N ～副題～」「（N） 副題」などを「… N」の形にそろえる。
    KADOKAWA・一迅社・一二三書房・文藝春秋だけ「物語2」（空白なしで付く数字）も巻数とみなす。少年画報社の「全１巻」は「１巻」にする。
    すでに末尾から巻数が取れる題名は、中途の数字を見ずにそのまま返す。"""
    if publisher == ES_PUB:   # 「…運命を覆す～①」「戦国小町苦労譚㉑　北近江の愁嘆」→「… 1」「戦国小町苦労譚 21」（丸数字の後ろの巻副題は捨てる）
        m = re.fullmatch(r"(.*?)([" + _ES_CIRCLED + r"])(?:[\s　].*)?", raw, re.S)
        if m:
            raw = f"{m.group(1).rstrip()} {unicodedata.normalize('NFKC', m.group(2))}"
    t, _label = split_label(raw)
    t = re.sub(r"(?<=\s)\S*全集\d{2,4}$", "", t).strip()   # 「本宮ひろ志漫画大全集030」の番号は巻数ではない
    if publisher == "少年画報社":
        t = re.sub(r"\s*全\s*(\d{1,4})\s*巻\s*$", r" \1巻", t)
    t = re.sub(r"\s*[(（\[](\d{1,4})[)）\]]$", r" \1", t)
    if publisher == TOB_PUB:   # 「…@COMIC 第3巻～聖女の力を…～」→「…@COMIC 3」（巻数の後ろの巻副題は捨てる）
        t = re.sub(r"\s*第\s*(\d{1,4})\s*巻\s*[～~〜].*$", lambda m: f" {int(m.group(1))}", t)
    if publisher in ("新潮社", GEN_PUB, LEED_PUB):   # 「…の話　(上)」「(下)」→「… 上」（上・下は下の規則で巻数にする）
        t = re.sub(r"\s*[(（]([上中下])[)）]$", r" \1", t)
    # 「X(5) キラキラスリーブケース付き特装版」「X(14)限定版」型: 括弧の巻数を取り、特典名は捨てて版表記だけ残す
    m = re.search(r"\s*[(（](\d{1,4})[)）]\s*([^()（）]*?(特装版|限定版|特別版|同梱版|通常版))$", t)
    if m:
        return re.sub(r"^\S*付き?\s+(?=\S)", "", t[:m.start()]).strip() + f" {int(m.group(1))} {m.group(3)}"
    t = re.sub(r"\s*[Vv]ol\.?\s*(\d{1,4})$", lambda m: " " + str(int(m.group(1))), t)
    t = re.sub(r"\s*\[VOLUME\]\s*(\d{1,4})$", lambda m: " " + str(int(m.group(1))), t)
    t = re.sub(r"\s*VOLUME\s*(\d{1,4})(?:\s+[A-Za-z]+)?$", lambda m: " " + str(int(m.group(1))), t)
    if publisher == "一迅社":   # 「…ですよ？４ 小冊子付特装版」: 巻数のあとに版表記が続く型は「… 4 特装版」にする
        t = re.sub(r"(?<=[^\d\s])(\d{1,3})\s+\S*?(特装版|限定版|特別版|同梱版|通常版)$", r" \1 \2", t)
    if publisher in ("KADOKAWA", "一迅社", HIFUMI_PUB, BUNSHUN_PUB):
        t = re.sub(r"(?<=[^\d\s])(\d{1,3})$", r" \1", t)   # 「物語2」→「物語 2」（一迅社の「…。１４」も。NFKCで半角になっている）
    if _tail_has_volume(t):
        return t
    m = re.search(r"\s([上中下])巻?$", t)
    if m:
        return t[:m.start()] + f" {_JOUGE[m.group(1)]}"
    m = re.search(r"\s([一二三四五六七八九十壱弐参]|[IVX]{2,4})$", t)
    if m and (m.group(1) in _KAN_NUM or m.group(1) in _ROM_NUM):
        return t[:m.start()] + f" {_KAN_NUM.get(m.group(1)) or _ROM_NUM[m.group(1)]}"
    return _mid_volume(t, publisher)


def _mid_volume(t: str, publisher: str) -> str:
    """題名の途中に巻数があり副題が続く型。巻数より後ろを捨てて「… N」にする（版表記だけは残す）。"""
    cands = []
    for m in re.finditer(r"\s*[(（\[](\d{1,3})[)）\]]\s+(?=\S)", t):                  # 「（3） 副題」「[2] ~副題~」
        cands.append((m.start(), m.end(), m.group(1)))
    for m in re.finditer(r"(?<=\S)\s(\d{1,3})\s+(?=[～~‐\-ー―－])", t):               # 「5 ～副題～」
        cands.append((m.start(), m.end(), m.group(1)))
    for m in re.finditer(r"(?<=[!?。」』])(\d{1,3})\s+(?=\S)", t):                        # 「！1 副題」
        cands.append((m.start(), m.end(), m.group(1)))
    for m in re.finditer(r"(?<=\S)\s(\d{1,3})\s+(?=\S)", t):                            # 「14 魔物の力を…」
        if not re.search(r"(?:第|[Pp]art|No\.?|#)$", t[:m.start()]) and not _UNIT_AFTER.match(t[m.end():]):
            cands.append((m.start(), m.end(), m.group(1)))
    if publisher == "KADOKAWA" and not _NOT_WORK_WORDS.search(t):
        for m in re.finditer(r"(?<=[^\d\s!?。」』])(\d{1,3})\s+(?=\S)", t):                 # 「ブレイズ1 副題」（KADOKAWAの空白なし巻数）
            if not _UNIT_AFTER.match(t[m.end():]):
                cands.append((m.start(), m.end(), m.group(1)))
    if not cands:
        return t
    start, end, n = min(cands)
    rest = t[end:]
    if _ED_TAIL.fullmatch(rest.strip()):
        return t                       # 「12 シャカシャカアクキー付き特装版」型。parse_title が版表記として処理する
    ed = re.search(r"特装版|限定版|特別版|同梱版|通常版|(?:フル)?カラー版", rest)
    return t[:start] + f" {int(n)}" + (f" {ed.group(0)}" if ed else "")


def parse_book(raw: str, publisher: str):
    """(series_key, volume, display_title, edition_flags, label) を返す。レーベル括弧は題名から外し label に入れる。
    文庫系（ライトノベル）のレーベルは、同名の漫画とまとまらないよう series_key / 表示名の末尾にレーベルを付ける。"""
    title, label = split_label(raw)
    key, vol, display, flags = parse_title(volume_hint(raw, publisher))
    if is_novel_label(label, title):
        display = f"{display} ({label})"
        key = re.sub(r"\s+", "", display)
    return key, vol, display, flags, label


# ---------- タイトル解析 ----------
EDITION_WORDS = [("特装版", "特装版"), ("限定版", "限定版"), ("特別版", "限定版"), ("同梱版", "特装版"),
                 ("小冊子付き", "特装版"), ("特典付き", "特装版"), ("通常版", "通常版")]
_COLOR_ED = re.compile(r"(?<=\S)\s+((?:公式)?(?:フル)?カラー版)(?:『[^』]*』)?(?=\s*$)")
_EDWORDS = "特装版|限定版|特別版|同梱版|通常版|小冊子付き|特典付き|フィギュア付き|DVD付き|Blu-ray付き"


def parse_title(raw: str):
    """(series_key, volume, display_title, edition_flags) を返す。"""
    t = unicodedata.normalize("NFKC", raw).replace("　", " ").strip()
    flags = []
    t = re.sub(r"\S*(?:付き?|つき)(?=特装版|限定版|特別版)", " ", t) if re.search(r"\S(?:付き?|つき)(?:特装版|限定版|特別版)", t) else t
    for w, f in EDITION_WORDS:
        if w in t and f not in flags:
            flags.append(f)
    base = re.sub(r"[【\[(〈<][^】\])〉>]*?(?:" + _EDWORDS + r")[^】\])〉>]*?[】\])〉>]", " ", t)
    vol = None
    m = re.search(r"(?:第\s*)?(\d{1,4})\s*巻\s*$", base)
    if m:
        vol = int(m.group(1))
        base = base[:m.start()]
    else:
        m = re.search(r"\s(\d{1,4})\s*$", base)
        if m:
            vol = int(m.group(1))
            base = base[:m.start()]
    for w, _f in EDITION_WORDS:
        base = base.replace(w, " ")
    # カラー版（「公式フルカラー版『副題』」を含む）は同じ作品の版表記。題名の先頭にある場合は作品名の一部とみて外さない
    cm = _COLOR_ED.search(base)
    if cm:
        flags.append("フルカラー版" if "フル" in cm.group(1) else "カラー版")
        base = base[:cm.start()]
    # 版表記を除いたあとの末尾の巻数（「3 特装版」型）
    if vol is None:
        m = re.search(r"(?:第\s*)?(\d{1,4})\s*巻\s*$", base) or re.search(r"\s(\d{1,4})\s*$", base)
        if m:
            vol = int(m.group(1))
            base = base[:m.start()]
    base = re.sub(r"\s+", " ", base).strip(" -~・")
    display = base or t
    key = re.sub(r"\s+", "", display)
    return key, vol, display, flags
