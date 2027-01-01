#!/usr/bin/env python3
"""出版社22社(小学館・秋田書店・白泉社・KADOKAWA・双葉社・竹書房・少年画報社・スクウェア・エニックス・芳文社・一迅社・マッグガーデン・新潮社・アース・スター エンターテイメント・幻冬舎コミックス・オーバーラップ・TOブックス・リイド社・日本文芸社・実業之日本社・一二三書房・文藝春秋・マイクロマガジン社)の発売予定から data/books.json を更新する。

  python3 scripts/build_backbone.py            # キャッシュのみ使う（ネットワークなし）
  python3 scripts/build_backbone.py --fetch    # 一覧ページを各1回取得して更新

毎日の実行は scripts/update.py から run() を呼ぶ。
取得するページ: 小学館 3 / 秋田書店 1 / 白泉社 月別3 + 詳細(今日〜30日先でISBN未取得のものだけ、最大40件)
/ KADOKAWA 今月・来月の2(Crawl-delay 20秒、ISBNは表紙画像URLのファイル名から) / 双葉社 公開JSON 今月・来月の2
/ 竹書房 コミック一覧(発売日の新しい順・100件/ページ。今月の月初より前が出るまで、最大3ページ)
  + 詳細(今日〜30日先でISBN未取得のものだけ、最大30件。ISBNは詳細ページにだけある)
/ 少年画報社 カレンダー今月・来月の2(区分「コミックス」だけ) + コミックス新着一覧1
  + 詳細(一覧の新着に載っていて書名が一致し、ISBN未取得のものだけ、最大20件。発売日が一致したときだけISBNを採る)。
  ※少年画報社のカレンダーには詳細へのリンクもISBNも無く、未発売の本は詳細ページ自体がまだ無い。そのぶんは ISBN 無し(仮ID sgh:…)で載せる。
/ スクウェア・エニックス 発売予定カレンダー1(約1か月先まで。ISBN無し。label は雑誌・ブランド名) + 新刊一覧1
  (発売済みの本。詳細URLの末尾がISBN-13なので詳細ページは取らない。書名(巻数つき)と発売日が一致した本にISBNを付ける)。
  ※未発売の本は ISBN 無し(仮ID sqex:…)で載せる。発売後に新刊一覧へ載ったらISBNが付く。
/ 芳文社 XMLフィード1(<Comics>だけ。約3か月分。ISBNは画像URLのファイル名から)
  + 詳細ページ(EUC-JP。画像が無くISBNが取れない本のうち、今日〜30日先のものだけ、最大10件。巻数と発売日が一致した巻のISBNを採る)。
  ※それでもISBNが取れない本は ISBN 無し(仮ID houbun:…)で載せる。
/ 一迅社 月別カレンダー今月・来月の2(ISBN・判型・レーベルは無い。label なし)
  + 詳細ページ(判型が未確認の本だけ、発売日が近い順に最大30件。判型とISBNを読む)。B6版だけ採用(小説=四六版・文庫版、画集は載せない)。
  ※判型が分かるまで(詳細未取得・失敗)は載せない(次回の実行でまた試す)。除外した本の判型は data/ichijinsha_formats.json に残して再取得しない。
/ マッグガーデン 月別カレンダー今月・来月の2(コミックス欄だけ。ISBN-13がカレンダーにあるので詳細ページは取らない。label なし)。
  ※電子専売の本はISBN無しなので載せない。
/ 新潮社(バンチコミックス) シリーズ一覧 /series/bunch/ を1回(発売日の新しい順・50件)。ISBN-13は書籍ページIDから作る(978-4-10-ID)ので詳細ページは取らない。
  今月初日以降の本だけ載せる(過去月は前回データが残る)。雑誌・記念号・編集部の「編」は除く。/search/ 系は robots 禁止なので使わない。
/ アース・スター エンターテイメント https://comic-earthstar.com/comics を1回だけ(今月・先月の約20点。Next.js の self.__next_f の Paperback)。
  ISBN-13は purchaseUrl(amazon.co.jp/dp/ISBN-10)から検証して作る。B0…などISBNでないものはスキップ(件数をログに出す)。label なし。詳細ページは取らない。
/ 幻冬舎コミックス コミックスの書籍検索 /search/?order=book_date_desc&search_genre=16321&amount=60 を1回だけ(新しい順・60件。札が「コミックス」の紙の本だけ。電子書籍のみは除く)。
  一覧にISBN・発売日は無いので、前回までに載せていない本だけ商品ページ /book/bNNNNNN.html を1回あたり最大10件取り、ISBN・発売日・著者・レーベルを読む(一覧の順)。
  載せた本は前回の記録をそのまま引き継ぐ(追加だけで、一覧から消えても消さない)。ISBNが読めない本は載せず次回また試す。小説のレーベル(文庫・ロマンス・ノベルス)は載せない。
/ オーバーラップ コミックの商品一覧 /Form/Product/ProductList.aspx?cat=COM&dpcnt=60 を1回だけ(発売前の本も並ぶ。60件。ISBNは商品URLにある)。
  一覧に発売日・レーベル・著者は無いので、前回までに載せていないISBNだけ商品ページ ProductDetail.aspx?shop=0&pid=ISBN を1回あたり最大10件取り、
  レーベル・発売日・著者を読む(一覧の順)。レーベルが「…コミックス」でない本は載せない。載せた本は引き継ぐ追加専用。
/ TOブックス コミックスの月指定の一覧 今月・来月(各月、次のページが無くなるまで最大3ページ。20件/ページ)。ISBN・発売日・レーベルが一覧にあるので詳細ページは取らない。
  電子書店限定版(【…限定…】。紙版と同じISBN)とスペシャルプライスパックは載せない。月の途中のページが失敗したらその月は前回データを保持。
/ リイド社 今月の新刊 /newbooks と近刊情報 /nextbooks の2回。ISBN・発売日・カテゴリーが一覧にある。雑誌・ムック・書籍は載せない。蒼天(まとめ再刊)は label「蒼天」で載せる。
/ 日本文芸社 新刊カレンダー今月・来月の2回([新刊: コミックス]だけ)。ISBN・巻数・レーベルは詳細ページにだけあるので、前回までに載せていない本だけ
  詳細ページを1回あたり最大5件(発売日が近い順)取る。前回までに載せた本は詳細を取り直さず、発売日はカレンダーに合わせる。詳細が未取得の本は載せず次回また試す。
/ 実業之日本社 コミックスのジャンル別一覧のうち青年コミック・少女コミックの2つ(新しい順・10件/ページ。今月の月初より前が出るまで、各最大2ページ)。
  コミックエッセイ・その他のコミック・書籍扱いコミックス・BL・セクシー系は読まない。ISBN・発売日が一覧にあるので詳細ページは取らない。1ページでも失敗したら全体を前回データのまま。
/ 一二三書房 刊行予定表 /release-list/ を1回だけ(今月・来月の予定作品)。レーベルに「コミックス」を含む本だけ。
  一覧に題名・著者・レーベル・発売日・ISBNが全部あるので詳細ページは取らない。電子版先行の注記があっても紙の発売日を採る。
/ 文藝春秋 コミック一覧3本(今月の新刊・発売前・前月分)を各1回。一覧に題名・著者・発売日がありISBNは詳細リンクURLにあるので詳細ページは取らない。label なし。
/ マイクロマガジン社 コミック検索一覧の1ページ目だけ(30件)。発売日・ISBNは詳細ページにだけあるので、
  前回までに載せていない本だけ詳細ページを1回あたり最大10件取る。載せた本は引き継ぐ追加専用。発売日が仮の日付(1年超先)の本は載せず次回また試す。

失敗に強くする:
- ページ単位（出版社×ページ）で成功・失敗を判定する。取得失敗・パース例外・0件は「失敗」。
- 失敗したページが担当する月は、前回のデータをそのまま残す（警告を出す）。
- 成功したページが扱う月は、その月の前回データを新しい内容で置き換える（過去日付の分は常に残す）。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import common  # noqa: E402
import isbnlib  # noqa: E402
import parse_pub as pp  # noqa: E402
import pubfetch  # noqa: E402

MAX_HAKU_DETAILS = 40
MAX_TAKE_DETAILS = 30
MAX_SGH_DETAILS = 20
MAX_HOUBUN_DETAILS = 10
MAX_ICHI_DETAILS = 30
MAX_GEN_DETAILS = 10
MAX_OVL_DETAILS = 10
MAX_NBS_DETAILS = 5   # 日本文芸社はAI・SEO系ボットを全面拒否する方針がはっきりしているので、ほかの社より少なくする
MAX_MICRO_DETAILS = 10
SQEX_PUB = "スクウェア・エニックス"
SQEX_DETAIL = "https://magazine.jp.square-enix.com/top/comics/detail/{}/"   # 新刊一覧の詳細URL(末尾がISBN-13)
MAX_TAKE_PAGES = 3
HOUBUN_PUB = "芳文社"
ICHI_PUB = pp.ICHI_PUB
MAG_PUB = pp.MAG_PUB
SHINCHO_PUB = pp.SHINCHO_PUB
ES_PUB = pp.ES_PUB
GEN_PUB = pp.GEN_PUB
OVL_PUB = pp.OVL_PUB
TOB_PUB = pp.TOB_PUB
LEED_PUB = pp.LEED_PUB
NBS_PUB = pp.NBS_PUB
JN_PUB = pp.JN_PUB
HIFUMI_PUB = pp.HIFUMI_PUB
BUNSHUN_PUB = pp.BUNSHUN_PUB
MICRO_PUB = pp.MICRO_PUB
BOOKS = ROOT / "data" / "books.json"
ICHI_FORMATS = ROOT / "data" / "ichijinsha_formats.json"   # 更新スクリプトが書く状態。手で編集しない


def load_ichi_formats(path):
    import json
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def dump_ichi_formats(path, fmts):
    """{詳細コード: 判型} をコード順・1件1行で書く。中身が変わらなければ書き直さない。"""
    import json
    body = ",\n".join(f"{json.dumps(k)}:{json.dumps(v, ensure_ascii=False)}" for k, v in sorted(fmts.items()))
    text = "{\n" + body + "\n}\n" if fmts else "{}\n"
    p = Path(path)
    if (p.exists() and p.read_text(encoding="utf-8") == text) or (not fmts and not p.exists()):
        return
    p.write_text(text, encoding="utf-8")


def _process(b):
    key, vol, display, flags = pp.parse_title(pp.volume_hint(b["title_raw"], b["publisher"]))
    uid = b["isbn13"]
    if not uid:
        for k, pre in (("haku_id", "haku:"), ("take_id", "take:"), ("sgh_id", "sgh:"), ("sqex_id", "sqex:"), ("houbun_id", "houbun:"), ("ichi_code", "ichi:"), ("kadokawa_id", "kadokawa:")):
            if b.get(k):
                uid = pre + b[k]
                break
    return {
        "id": uid, "isbn13": b["isbn13"],
        "isbn10": isbnlib.isbn13_to_isbn10(b["isbn13"]) if b["isbn13"] and b["isbn13"].startswith("978") else None,
        "title": b["title_raw"], "volume": vol, "series_key": key, "series_title": display,
        "author": b["author"], "publisher": b["publisher"], "label": b["label"],
        "release_date": b["release_date"], "source_url": b["source_url"], "editions": flags,
        **({"haku_id": b["haku_id"]} if b.get("haku_id") else {}),
        **({"kadokawa_id": b["kadokawa_id"]} if b.get("kadokawa_id") else {}),
        **({"author_roles": b["roles"]} if b.get("roles") else {}),  # 著者欄の役割（noncomic.py が非作品の判定に使う）
        **({"take_id": b["take_id"]} if b.get("take_id") else {}),
        **({"sgh_id": b["sgh_id"]} if b.get("sgh_id") else {}),
        **({"sqex_id": b["sqex_id"]} if b.get("sqex_id") else {}),
        **({"houbun_id": b["houbun_id"]} if b.get("houbun_id") else {}),
        **({"ichi_code": b["ichi_code"]} if b.get("ichi_code") else {}),
    }


def _haku_id(rec):
    if rec.get("haku_id"):
        return rec["haku_id"]
    m = re.search(r"/comicslist/(\d+)/", rec.get("source_url") or "")
    return m.group(1) if m else None


def _alt_ids(rec):
    """ISBNが分かる前後で id が変わる本を同じ本とみなすための、出版社内の別キー。"""
    s = set()
    for k in ("take_id", "sgh_id", "sqex_id", "houbun_id", "ichi_code", "kadokawa_id"):
        if rec.get(k):
            s.add((k, rec[k]))
    return s


# 出版社の月ごとの激減ガード。ページが「0件ではないが激減」を返した月は、新データで置き換えず前回を残す。
# 比べるのは「今日以降（SQEXは明日以降）の本」だけ。過去分は常に保持され、日が進んでの自然な減少（発売日を過ぎる）は
# 新旧とも同じ基準で数えるので影響しない。2026-11-20〜12-06 の実データ14回分の日次更新で、前回6件以上の月の最小比は 0.94。
DROP_GUARD_MIN_PREV = 6      # 前回の今日以降の本がこの件数以上の月だけ判定する（少ない月の揺れで誤作動しない）
DROP_GUARD_RATIO = 0.5       # 新しい件数が前回のこの割合より少なければ激減とみなす


def dropped_months(old, new, today_iso, label="", warn=None):
    """new に含まれる月のうち、今日以降の件数が前回から激減した月の集合を返す。warn(msg) で警告を渡す。"""
    def count(recs):
        c = {}
        for b in recs:
            if b["release_date"] >= today_iso:
                m = b["release_date"][:7]
                c[m] = c.get(m, 0) + 1
        return c
    co, cn = count(old), count(new)
    out = set()
    for m in sorted({b["release_date"][:7] for b in new}):
        o, n = co.get(m, 0), cn.get(m, 0)
        if o >= DROP_GUARD_MIN_PREV and n < o * DROP_GUARD_RATIO:
            out.add(m)
            if warn:
                warn(f"{label}: {m} の今日以降の本が前回 {o} 件から {n} 件に激減しています。その月は前回のデータを保持します")
    return out


def merge_publisher(old, new, today_iso, label="", warn=None):
    """old/new は同一出版社の処理済みレコード。new は成功したページ由来の全件。
    激減した月（dropped_months）は置き換えず、前回の本を残す（新しく取れた本は追加される）。"""
    months = {b["release_date"][:7] for b in new}
    months -= dropped_months(old, new, today_iso, label, warn)
    new_ids = {b["id"] for b in new}
    new_haku = {h for h in (_haku_id(b) for b in new) if h}
    new_alt = set().union(*(_alt_ids(b) for b in new)) if new else set()
    keep = []
    for o in old:
        if o["id"] in new_ids:
            continue
        if _haku_id(o) and _haku_id(o) in new_haku:
            continue
        if _alt_ids(o) & new_alt:
            continue
        if o["release_date"] < today_iso or o["release_date"][:7] not in months:
            keep.append(o)
    return keep + new


def run(today, prev_books, net=True, use_cache=False, log=print, ichi_formats=None):
    """ichi_formats: 一迅社の「詳細で判型を確認したが採用しない本」の {詳細コード: 判型}（data/ichijinsha_formats.json）。呼び出し側が読み書きし、ここでは追記だけする。
    戻り値: (books, report)。report は {出版社: {"ok":bool,"new":n,"kept":n}} と warnings のリスト。"""
    today_iso = today.isoformat()
    warnings = []
    units = {"小学館": [], "秋田書店": [], "白泉社": [], "KADOKAWA": [], "双葉社": [], "竹書房": [], "少年画報社": [], SQEX_PUB: [], HOUBUN_PUB: [], ICHI_PUB: [], MAG_PUB: [], SHINCHO_PUB: [], ES_PUB: [], GEN_PUB: [], OVL_PUB: [], TOB_PUB: [], LEED_PUB: [], NBS_PUB: [], JN_PUB: [], HIFUMI_PUB: [], BUNSHUN_PUB: [], MICRO_PUB: []}  # 出版社 -> ページ結果のリスト(None=失敗)

    def page(pub, url, parser, **kw):
        try:
            h = pubfetch.fetch(url, net, use_cache=use_cache)
            items = parser(h, **kw) if h else None
        except Exception as e:  # レイアウト変更などのパース例外
            warnings.append(f"{pub}: {url} の解析に失敗 ({type(e).__name__})")
            return None
        if not items:
            warnings.append(f"{pub}: {url} が0件または取得失敗")
            return None
        return items

    for u in pp.SHOGAKUKAN_URLS:
        units["小学館"].append(page("小学館", u, pp.parse_shogakukan))
    units["秋田書店"].append(page("秋田書店", pp.AKITA_URL, pp.parse_akita, today=today))
    haku = []
    for y, m in pp.haku_months(today):
        r = page("白泉社", pp.haku_url(y, m), pp.parse_haku_month)
        units["白泉社"].append(r)
        haku += r or []

    for target, _y, _m in pp.kadokawa_months(today):
        units["KADOKAWA"].append(page("KADOKAWA", pp.kadokawa_url(target), pp.parse_kadokawa))
    for ym in pp.futaba_months(today):
        units["双葉社"].append(page("双葉社", pp.futaba_url(ym), pp.parse_futabasha, ym=ym))

    # 竹書房: 発売日の新しい順の一覧を、今月の月初より前が出るまで(最大3ページ)読む。1ページでも失敗したら全体を失敗扱い(前回データを保持)
    take, take_ok = [], True
    month_start = today.replace(day=1).isoformat()
    for pg in range(1, MAX_TAKE_PAGES + 1):
        url = pp.take_url(pg)
        try:
            h = pubfetch.fetch(url, net, use_cache=use_cache)
            dates = pp.take_dates(h) if h else []
            items = pp.parse_takeshobo(h, min_date=month_start) if h else []
        except Exception as e:
            warnings.append(f"竹書房: {url} の解析に失敗 ({type(e).__name__})")
            take_ok = False
            break
        if not dates:
            warnings.append(f"竹書房: {url} が0件または取得失敗")
            take_ok = False
            break
        take += items
        if min(dates) < month_start:
            break
        if pg == MAX_TAKE_PAGES:   # 月初まで届かなかった: いちばん古い月は途中までかもしれないので使わない
            oldest = min(b["release_date"][:7] for b in take) if take else None
            take = [b for b in take if b["release_date"][:7] != oldest]
            warnings.append("竹書房: 月初まで届かないまま最大ページ数に達しました。最も古い月は反映しません")
    units["竹書房"].append(take if take_ok and take else None)
    if take_ok and not take:
        warnings.append("竹書房: 今月以降の本が0件")

    sgh = []
    for ym in pp.sgh_months(today):
        r = page("少年画報社", pp.sgh_url(ym), pp.parse_shonengahosha, ym=ym)
        units["少年画報社"].append(r)
        sgh += r or []

    sqex = page(SQEX_PUB, pp.SQEX_CALENDAR_URL, pp.parse_sqex_calendar)
    units[SQEX_PUB].append(sqex)
    sqex = sqex or []

    houbun = page(HOUBUN_PUB, pp.HOUBUN_FEED_URL, pp.parse_houbun_feed)
    units[HOUBUN_PUB].append(houbun)
    houbun = houbun or []

    ichi_pages = []
    for ym in pp.ichi_months(today):
        r = page(ICHI_PUB, pp.ichi_month_url(ym), pp.parse_ichijinsha_calendar, ym=ym)
        units[ICHI_PUB].append(r)
        ichi_pages.append(r)
    for ym in pp.mag_months(today):
        units[MAG_PUB].append(page(MAG_PUB, pp.mag_month_url(ym), pp.parse_maggarden_calendar, ym=ym))
    units[SHINCHO_PUB].append(page(SHINCHO_PUB, pp.SHINCHO_LIST_URL, pp.parse_shinchosha_series, today=today))
    es_stats = {}
    units[ES_PUB].append(page(ES_PUB, pp.ES_URL, pp.parse_earthstar_comics, stats=es_stats))   # 今月・先月の2か月分が載る1ページだけ
    if es_stats.get("skipped"):
        log(f"{ES_PUB}: ISBN-10が無い（B0…）か検証に失敗した本 {es_stats['skipped']} 件（全 {es_stats['total']} 点中）をスキップ")
    # 幻冬舎コミックス: 一覧(1回)で紙のコミックスを見つけ、前回までに載せていない本だけ商品ページを取る(最大 MAX_GEN_DETAILS 件・一覧の順)。
    # 載せた本は前回の記録を引き継ぐだけで、一覧から消えても消さない(一覧は60件で月の途中で切れ、そこから先の月が欠けて見えるため)。
    n_gen = 0
    gen_items = page(GEN_PUB, pp.GEN_LIST_URL, pp.parse_gentosha_list)
    if gen_items:
        gen_prev = [o for o in prev_books if o["publisher"] == GEN_PUB]
        gen_known = {pp.gen_book_id(o.get("source_url")) for o in gen_prev} - {None}
        gen_recs = [{"isbn13": o["isbn13"], "title_raw": o["title"], "author": o["author"], "publisher": GEN_PUB, "label": o["label"],
                     "release_date": o["release_date"], "source_url": o["source_url"]} for o in gen_prev if o.get("isbn13")]
        for it in [x for x in gen_items if x["gen_id"] not in gen_known][:MAX_GEN_DETAILS]:
            url = pp.gen_book_url(it["gen_id"])
            try:
                h = pubfetch.fetch(url, net, use_cache=use_cache)
            except Exception:
                h = None
            if not h:
                continue
            n_gen += 1
            try:
                d = pp.parse_gentosha_detail(h)
            except Exception as e:   # レイアウト変更。その本は載せず次回また試す
                warnings.append(f"{GEN_PUB}: {url} の解析に失敗 ({type(e).__name__})")
                continue
            if pp.gen_is_comic(d):
                gen_recs.append(pp.gen_record(it["gen_id"], d))
            else:
                warnings.append(f"{GEN_PUB}: {url} はISBN・発売日が読めないか小説のため載せません（{d['title']}）")
        units[GEN_PUB].append(gen_recs or None)
    else:
        units[GEN_PUB].append(None)
    # オーバーラップ: 一覧(1回)のISBNのうち前回までに載せていない本だけ商品ページを取る(最大 MAX_OVL_DETAILS 件・一覧の順)。幻冬舎コミックスと同じ追加専用
    # (発売日が公式で変わっても、載せた本は取り直さない)。レーベルが「…コミックス」でない本・一覧とISBNが食い違う本は載せない。
    n_ovl = 0
    ovl_items = page(OVL_PUB, pp.OVL_LIST_URL, pp.parse_overlap_list)
    if ovl_items:
        ovl_prev = [o for o in prev_books if o["publisher"] == OVL_PUB]
        ovl_known = {o["isbn13"] for o in ovl_prev if o.get("isbn13")}
        ovl_recs = [{"isbn13": o["isbn13"], "title_raw": o["title"], "author": o["author"], "publisher": OVL_PUB, "label": o["label"],
                     "release_date": o["release_date"], "source_url": o["source_url"]} for o in ovl_prev if o.get("isbn13")]
        for it in [x for x in ovl_items if x["isbn13"] not in ovl_known][:MAX_OVL_DETAILS]:
            url = pp.ovl_fetch_url(it["isbn13"], it["cat"])
            try:
                h = pubfetch.fetch(url, net, use_cache=use_cache)
            except Exception:
                h = None
            if not h:
                continue
            n_ovl += 1
            try:
                d = pp.parse_overlap_detail(h)
            except Exception as e:   # レイアウト変更。その本は載せず次回また試す
                warnings.append(f"{OVL_PUB}: {url} の解析に失敗 ({type(e).__name__})")
                continue
            if pp.ovl_is_comic(d, it["isbn13"]):
                ovl_recs.append(pp.ovl_record(d))
            else:
                warnings.append(f"{OVL_PUB}: {url} はコミックスのレーベルでないかISBN・発売日が読めないため載せません（{it['title']}）")
        units[OVL_PUB].append(ovl_recs or None)
    else:
        units[OVL_PUB].append(None)
    # TOブックス: 月指定の一覧(今月・来月)を、次のページが無くなるまで最大 TOB_MAX_PAGES ページ。1ページでも失敗したらその月は失敗(前回データを保持)
    for ym in pp.tob_months(today):
        recs, ok = [], True
        for pg in range(1, pp.TOB_MAX_PAGES + 1):
            url = pp.tob_month_url(ym, pg)
            try:
                h = pubfetch.fetch(url, net, use_cache=use_cache)
                items = pp.parse_tobooks_list(h, ym=ym) if h else None
            except Exception as e:
                warnings.append(f"{TOB_PUB}: {url} の解析に失敗 ({type(e).__name__})")
                ok = False
                break
            if items is None:
                warnings.append(f"{TOB_PUB}: {url} が取得失敗")
                ok = False
                break
            recs += items
            if not pp.tob_has_next(h):
                break
            if pg == pp.TOB_MAX_PAGES:
                warnings.append(f"{TOB_PUB}: {ym} が最大ページ数({pp.TOB_MAX_PAGES})を超えています。その月は前回のデータを保持します")
                ok = False
        if ok and not recs:
            warnings.append(f"{TOB_PUB}: {ym} のコミックスが0件")
        units[TOB_PUB].append(recs if ok and recs else None)
    # リイド社: 今月の新刊・近刊情報(来月)の2ページだけ。一覧に全項目があるので詳細ページは取らない
    for url in pp.LEED_URLS:
        units[LEED_PUB].append(page(LEED_PUB, url, pp.parse_leed_list))
    # 日本文芸社: カレンダー(今月・来月)の[新刊: コミックス]。前回までに載せた本(出典URLの bNNNNNNNN で判定)は詳細を取り直さず、
    # 書名・ISBN・レーベルを引き継いで発売日だけカレンダーに合わせる。未取得の本だけ詳細ページを最大 MAX_NBS_DETAILS 件(発売日が近い順)取る。
    nbs_pages = [page(NBS_PUB, pp.nbs_month_url(ym), pp.parse_nbs_calendar, ym=ym) for ym in pp.nbs_months(today)]
    nbs_prev = {pp.nbs_book_id(o.get("source_url")): o for o in prev_books if o["publisher"] == NBS_PUB and o.get("isbn13")}
    nbs_prev.pop(None, None)
    nbs_todo = sorted((it for r in nbs_pages for it in (r or []) if it["nbs_id"] not in nbs_prev),
                      key=lambda it: (it["release_date"] < today_iso, it["release_date"], it["nbs_id"]))
    nbs_got, n_nbs = {}, 0
    for it in nbs_todo[:MAX_NBS_DETAILS]:
        url = pp.nbs_book_url(it["nbs_id"])
        try:
            h = pubfetch.fetch(url, net, use_cache=use_cache)
        except Exception:
            h = None
        if not h:
            continue
        n_nbs += 1
        try:
            d = pp.parse_nbs_detail(h)
        except Exception as e:   # レイアウト変更。その本は載せず次回また試す
            warnings.append(f"{NBS_PUB}: {url} の解析に失敗 ({type(e).__name__})")
            continue
        if pp.nbs_is_comic(d):
            nbs_got[it["nbs_id"]] = d
        else:
            warnings.append(f"{NBS_PUB}: {url} はコミックスでないかISBNが読めないため載せません（{it['title']}）")
    nbs_pending = 0
    for r in nbs_pages:
        if r is None:
            units[NBS_PUB].append(None)
            continue
        recs = []
        for it in r:
            o = nbs_prev.get(it["nbs_id"])
            if o:
                recs.append({"isbn13": o["isbn13"], "title_raw": o["title"], "author": o["author"], "publisher": NBS_PUB, "label": o["label"],
                             "release_date": it["release_date"], "source_url": o["source_url"]})
            elif it["nbs_id"] in nbs_got:
                recs.append(pp.nbs_record(it["nbs_id"], nbs_got[it["nbs_id"]], it["release_date"]))
            else:
                nbs_pending += 1
        units[NBS_PUB].append(recs)
    if nbs_pending:
        warnings.append(f"{NBS_PUB}: 詳細ページが未取得の本が {nbs_pending} 件あります。載せずに次回また試します")
    # 実業之日本社: 青年コミック・少女コミックの一覧を、今月の月初より前が出るまで(各最大 JN_MAX_PAGES ページ)。
    # 2つの一覧は同じ月を受け持つので、1ページでも失敗したら全体を失敗にする(片方だけで月を置き換えると、もう片方の本が消えるため)
    jn, jn_ok = [], True
    for mg in pp.JN_GENRES:
        got = []
        for pg in range(1, pp.JN_MAX_PAGES + 1):
            url = pp.jn_list_url(mg, pg)
            try:
                h = pubfetch.fetch(url, net, use_cache=use_cache)
                dates = pp.jn_dates(h) if h else []
                items = pp.parse_jn_list(h, min_date=month_start) if h else []
            except Exception as e:
                warnings.append(f"{JN_PUB}: {url} の解析に失敗 ({type(e).__name__})")
                jn_ok = False
                break
            if not dates:
                warnings.append(f"{JN_PUB}: {url} が0件または取得失敗")
                jn_ok = False
                break
            got += items
            if min(dates) < month_start:
                break
            if pg == pp.JN_MAX_PAGES:   # 月初まで届かなかった: いちばん古い月は途中までかもしれないので使わない
                oldest = min(b["release_date"][:7] for b in got) if got else None
                got = [b for b in got if b["release_date"][:7] != oldest]
                warnings.append(f"{JN_PUB}: {url} で月初まで届かないまま最大ページ数に達しました。最も古い月は反映しません")
        if not jn_ok:
            break
        jn += got
    units[JN_PUB].append(jn if jn_ok and jn else None)
    # 一二三書房: 刊行予定表1ページだけ。一覧に全項目があるので詳細ページは取らない
    units[HIFUMI_PUB].append(page(HIFUMI_PUB, pp.HIFUMI_URL, pp.parse_hifumi_list))
    # 文藝春秋: コミック一覧3本（今月・発売前・前月分）。一覧に全項目があるので詳細ページは取らない
    for url in pp.BUNSHUN_URLS:
        units[BUNSHUN_PUB].append(page(BUNSHUN_PUB, url, pp.parse_bunshun_list))
    # マイクロマガジン社: 一覧1ページ目のうち前回までに載せていない本だけ詳細ページを取る(最大 MAX_MICRO_DETAILS 件・一覧の順)。
    # 幻冬舎コミックス・オーバーラップと同じ追加専用。発売日が仮の日付の本・ISBNが読めない本は載せず次回また試す。
    n_micro = 0
    micro_items = page(MICRO_PUB, pp.MICRO_LIST_URL, pp.parse_micro_list)
    if micro_items:
        micro_prev = [o for o in prev_books if o["publisher"] == MICRO_PUB]
        micro_known = {pp.micro_book_id(o.get("source_url")) for o in micro_prev} - {None}
        micro_recs = [{"isbn13": o["isbn13"], "title_raw": o["title"], "author": o["author"], "publisher": MICRO_PUB, "label": o["label"],
                       "release_date": o["release_date"], "source_url": o["source_url"]} for o in micro_prev if o.get("isbn13")]
        for it in [x for x in micro_items if x["micro_id"] not in micro_known][:MAX_MICRO_DETAILS]:
            url = pp.micro_book_url(it["micro_id"])
            try:
                h = pubfetch.fetch(url, net, use_cache=use_cache)
            except Exception:
                h = None
            if not h:
                continue
            n_micro += 1
            try:
                d = pp.parse_micro_detail(h)
            except Exception as e:   # レイアウト変更。その本は載せず次回また試す
                warnings.append(f"{MICRO_PUB}: {url} の解析に失敗 ({type(e).__name__})")
                continue
            if pp.micro_is_comic(d, today_iso):
                micro_recs.append(pp.micro_record(it["micro_id"], d))
            else:
                warnings.append(f"{MICRO_PUB}: {url} はISBN・発売日が読めないか発売日が仮の日付のため載せません（{d['title']}）")
        units[MICRO_PUB].append(micro_recs or None)
    else:
        units[MICRO_PUB].append(None)
    for code in sorted({b["label_code"] for b in houbun if b["label"] is None}):
        n = sum(1 for b in houbun if b["label_code"] == code and b["label"] is None)
        warnings.append(f"{HOUBUN_PUB}: 未知のレーベルコード「{code}」({n}件)。レーベルなしで載せます")

    # 白泉社: ISBNは詳細ページにしかない。前回までに分かったものは再利用し、今日〜30日先の未取得分だけ取りに行く
    prev_isbn = {}
    for o in prev_books:
        hid = _haku_id(o)
        if hid and o.get("isbn13"):
            prev_isbn[hid] = o["isbn13"]
    horizon = (today.fromordinal(today.toordinal() + 30)).isoformat()
    for b in haku:
        if b["haku_id"] in prev_isbn:
            b["isbn13"] = prev_isbn[b["haku_id"]]
    near = sorted((b for b in haku if not b["isbn13"] and today_iso <= b["release_date"] <= horizon),
                  key=lambda b: b["release_date"])
    n_detail = 0
    for b in near[:MAX_HAKU_DETAILS]:
        try:
            h = pubfetch.fetch(b["source_url"], net)
        except Exception:
            h = None
        if h:
            b["isbn13"] = pp.parse_haku_detail_isbn(h)
            n_detail += 1

    # 竹書房: 白泉社と同じ。前回までに分かったISBNは再利用し、今日〜30日先の未取得分だけ詳細を取りに行く(近い順)
    take_isbn = {o["take_id"]: o["isbn13"] for o in prev_books if o.get("take_id") and o.get("isbn13")}
    for b in take:
        if b["take_id"] in take_isbn:
            b["isbn13"] = take_isbn[b["take_id"]]
    near = sorted((b for b in take if not b["isbn13"] and today_iso <= b["release_date"] <= horizon),
                  key=lambda b: b["release_date"])
    n_take = 0
    for b in near[:MAX_TAKE_DETAILS]:
        try:
            h = pubfetch.fetch(b["source_url"], net)
        except Exception:
            h = None
        if h:
            b["isbn13"] = pp.parse_take_detail_isbn(h)
            n_take += 1

    # 少年画報社: カレンダーに詳細リンクもISBNも無い。コミックス新着一覧に載っている本(発売済み)だけ、書名が一致し
    # 詳細ページの発売日も一致したときにISBNを採る。前回までに分かったISBNは再利用する
    sgh_prev = {o["sgh_id"]: o for o in prev_books if o.get("sgh_id") and o.get("isbn13")}
    for b in sgh:
        if b["sgh_id"] in sgh_prev:
            b["isbn13"] = sgh_prev[b["sgh_id"]]["isbn13"]
            b["source_url"] = sgh_prev[b["sgh_id"]]["source_url"]
    n_sgh = 0
    todo = [b for b in sgh if not b["isbn13"]]
    if todo:
        try:
            lh = pubfetch.fetch(pp.SGH_COMICS_LIST_URL, net)
            listing = pp.parse_sgh_comics_list(lh) if lh else []
        except Exception:
            listing = []
        by_title = {}
        for i, t in listing:
            by_title.setdefault(pp.sgh_norm_title(t), i)
        match = sorted((b for b in todo if pp.sgh_norm_title(b["title_raw"]) in by_title),
                       key=lambda b: b["release_date"], reverse=True)
        for b in match[:MAX_SGH_DETAILS]:
            url = f"{pp.SGH_BASE}/book_Info.php?id={by_title[pp.sgh_norm_title(b['title_raw'])]}"
            try:
                h = pubfetch.fetch(url, net)
            except Exception:
                h = None
            if h:
                n_sgh += 1
                isbn, rd = pp.parse_sgh_detail(h)
                if isbn and rd == b["release_date"]:
                    b["isbn13"] = isbn
                    b["source_url"] = url

    # スクウェア・エニックス: カレンダーにISBNが無い。新刊一覧(発売済み)に載った本へ、書名(巻数つき)と発売日が一致したときだけ
    # ISBNを付ける（詳細ページは取らない）。前回までに分かったISBNは再利用する。
    # カレンダーから消えた(発売済みの)前回分でISBN未取得のものも、新刊一覧に載っていれば付ける。
    sqex_prev = {o["sqex_id"]: o for o in prev_books if o.get("sqex_id") and o.get("isbn13")}
    for b in sqex:
        if b["sqex_id"] in sqex_prev:
            b["isbn13"] = sqex_prev[b["sqex_id"]]["isbn13"]
            b["source_url"] = sqex_prev[b["sqex_id"]]["source_url"]
    prev_books = list(prev_books)
    prev_todo = [i for i, o in enumerate(prev_books) if o.get("sqex_id") and not o.get("isbn13") and o["release_date"] <= today_iso]
    n_sqex = 0
    if any(not b["isbn13"] for b in sqex) or prev_todo:
        try:
            lh = pubfetch.fetch(pp.SQEX_COMICS_LIST_URL, net, use_cache=use_cache)
            listing = pp.parse_sqex_comics_list(lh) if lh else []
        except Exception:
            listing = []
        by_key = {}
        for isbn, t, d in listing:
            by_key.setdefault((pp.sqex_norm_title(t), d), isbn)
        for b in sqex:
            isbn = None if b["isbn13"] else by_key.get((pp.sqex_norm_title(b["title_raw"]), b["release_date"]))
            if isbn:
                b["isbn13"] = isbn
                b["source_url"] = SQEX_DETAIL.format(isbn)
                n_sqex += 1
        for i in prev_todo:
            o = prev_books[i]
            isbn = by_key.get((pp.sqex_norm_title(o["title"]), o["release_date"]))
            if isbn:
                prev_books[i] = {**o, "id": isbn, "isbn13": isbn,
                                 "isbn10": isbnlib.isbn13_to_isbn10(isbn) if isbn.startswith("978") else None,
                                 "source_url": SQEX_DETAIL.format(isbn)}
                n_sqex += 1

    # 芳文社: ISBNは画像URLのファイル名から取る。画像が無い本は、前回までに分かったISBNを再利用し、
    # それでも無い今日〜30日先の本だけ詳細ページ(作品ごと。同じURLは1回)を取る。巻数と発売日が一致した巻のISBNだけ採る
    # (巻数のない本は発売日だけで照合。同じ発売日に複数あって決められないときは付けない)。詳細に書かれたレーベルがあればそれを使う
    hb_prev = {o["houbun_id"]: o["isbn13"] for o in prev_books if o.get("houbun_id") and o.get("isbn13")}
    for b in houbun:
        if not b["isbn13"] and b["houbun_id"] in hb_prev:
            b["isbn13"] = hb_prev[b["houbun_id"]]
    hb_near = sorted((b for b in houbun if not b["isbn13"] and today_iso <= b["release_date"] <= horizon),
                     key=lambda b: b["release_date"])
    n_houbun, hb_urls = 0, []
    for b in hb_near:
        if b["source_url"] not in hb_urls and b["source_url"] != pp.HOUBUN_COMICS_BASE:
            hb_urls.append(b["source_url"])
    for url in hb_urls[:MAX_HOUBUN_DETAILS]:
        try:
            h = pubfetch.fetch(url, net, use_cache=use_cache)
        except Exception:
            h = None
        if not h:
            continue
        n_houbun += 1
        try:
            entries = pp.parse_houbun_detail(h)
        except Exception as e:   # レイアウト変更。その本はISBN無しのまま載せる
            warnings.append(f"{HOUBUN_PUB}: {url} の解析に失敗 ({type(e).__name__})")
            continue
        for b in houbun:
            if b["isbn13"] or b["source_url"] != url:
                continue
            cands = [e for e in entries if e["release_date"] == b["release_date"]
                     and (b["volume_no"] is None or e["volume"] == b["volume_no"])]
            if len(cands) == 1:
                b["isbn13"] = cands[0]["isbn13"]
                if cands[0]["label"]:
                    b["label"] = cands[0]["label"]

    # 一迅社: カレンダー(今月・来月)にはISBNも判型も無い。判型が未確認の本だけ詳細ページを取る(発売日が近い順・最大30件)。
    # 判型が分かった本: B6版→採用(前回までに採用した本は再利用して取り直さない)、それ以外→採用せず ichi_formats に残す。
    # 判型が分からない本(詳細が未取得・失敗)は載せない。次回の実行でまた試す。
    if ichi_formats is None:
        ichi_formats = {}
    ichi_prev = {o["ichi_code"]: o for o in prev_books if o.get("ichi_code")}
    ichi_all = [b for r in ichi_pages for b in (r or [])]
    for b in ichi_all:
        o = ichi_prev.get(b["ichi_code"])
        if o and o.get("isbn13"):   # ISBNが付かないまま載った本(仮ID)は、また詳細を取ってISBNを試す
            b["format"] = pp.ICHI_COMIC_FORMAT   # 前回までに採用した本は B6版
            b["isbn13"] = o.get("isbn13")
        elif b["ichi_code"] in ichi_formats:
            b["format"] = ichi_formats[b["ichi_code"]]
    todo = sorted((b for b in ichi_all if not b.get("format")),
                  key=lambda b: (b["release_date"] < today_iso, b["release_date"], b["ichi_code"]))
    n_ichi = 0
    for b in todo[:MAX_ICHI_DETAILS]:
        try:
            h = pubfetch.fetch(b["source_url"], net, use_cache=use_cache)
        except Exception:
            h = None
        if not h:
            continue
        n_ichi += 1
        try:
            d = pp.parse_ichijinsha_detail(h)
        except Exception as e:
            warnings.append(f"{ICHI_PUB}: {b['source_url']} の解析に失敗 ({type(e).__name__})")
            continue
        if not d["format"]:
            warnings.append(f"{ICHI_PUB}: {b['source_url']} から判型が読めません。載せずに次回また試します")
            continue
        b["format"] = d["format"]
        b["isbn13"] = d["isbn13"]
        if d["isbn13"] and d["isbn13"][4:12] != b["ichi_code"]:
            warnings.append(f"{ICHI_PUB}: 詳細コード {b['ichi_code']} とISBN {d['isbn13']} が対応しません")
        if d["format"] != pp.ICHI_COMIC_FORMAT:
            ichi_formats[b["ichi_code"]] = d["format"]
    n_pending = 0
    for i, r in enumerate(ichi_pages):
        if not r:
            continue
        keep = []
        for b in r:
            if not b.get("format"):
                n_pending += 1
                continue
            ok, conflict = pp.ichi_is_comic(b["format"], b.get("roles"))
            if conflict:
                warnings.append(f"{ICHI_PUB}: 判型はB6版だが著者欄が作+絵のため小説とみなして除外 ({b['title_raw']})")
                ichi_formats.setdefault(b["ichi_code"], b["format"])
            if ok:
                keep.append(b)
        units[ICHI_PUB][i] = keep
    if n_pending:
        warnings.append(f"{ICHI_PUB}: 判型が未確認の本が {n_pending} 件あります。載せずに次回また試します")

    out, report = [], {}
    for pub, results in units.items():
        ok = [r for r in results if r]
        prev = [o for o in prev_books if o["publisher"] == pub]
        if not ok:
            warnings.append(f"{pub}: 取得できたページがありません。前回のデータ {len(prev)} 件を保持します")
            out += prev
            report[pub] = {"ok": False, "new": 0, "kept": len(prev)}
            continue
        if any(r is None for r in results):
            warnings.append(f"{pub}: 一部のページが失敗。その月は前回のデータを保持します")
        new, seen = [], set()
        for items in ok:
            for b in items:
                rec = _process(b)
                if rec["id"] not in seen:
                    seen.add(rec["id"])
                    new.append(rec)
        # スクウェア・エニックスのカレンダーは月単位ではなく「今日から先」を出す形なので、発売日当日に消えることがある。
        # 当日の本も前回分を残す（他社は月単位の一覧なので従来どおり）
        keep_before = today.fromordinal(today.toordinal() + 1).isoformat() if pub == SQEX_PUB else today_iso
        merged = merge_publisher(prev, new, keep_before, label=pub, warn=warnings.append)
        out += merged
        report[pub] = {"ok": True, "new": len(new), "kept": len(merged) - len(new)}
    out.sort(key=lambda x: (x["release_date"], x["publisher"], x["title"]))
    for w in warnings:
        log("WARNING: " + w)
    return out, {"publishers": report, "warnings": warnings, "haku_details": n_detail, "take_details": n_take, "sgh_details": n_sgh, "sqex_isbns": n_sqex, "houbun_details": n_houbun, "ichi_details": n_ichi, "gen_details": n_gen, "ovl_details": n_ovl, "nbs_details": n_nbs, "micro_details": n_micro}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args()
    import json
    prev = json.loads(BOOKS.read_text(encoding="utf-8")) if BOOKS.exists() else []
    fmts = load_ichi_formats(ICHI_FORMATS)
    books, rep = run(common.today(), prev, net=args.fetch, use_cache=not args.fetch, ichi_formats=fmts)
    common.dump_records(BOOKS, books)
    dump_ichi_formats(ICHI_FORMATS, fmts)
    print(f"books={len(books)}", rep["publishers"], f"haku_details={rep['haku_details']} take_details={rep['take_details']} sgh_details={rep['sgh_details']} sqex_isbns={rep['sqex_isbns']} houbun_details={rep['houbun_details']} ichi_details={rep['ichi_details']} gen_details={rep['gen_details']} ovl_details={rep['ovl_details']} nbs_details={rep['nbs_details']} micro_details={rep['micro_details']}")


if __name__ == "__main__":
    main()
