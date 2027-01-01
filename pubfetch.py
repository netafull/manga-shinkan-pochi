"""出版社ページの礼儀正しい取得。1URLにつき1回・リクエスト間隔を守る・正直なUA。
講談社(kodansha.co.jp)には一切アクセスしない。

- 毎日の更新(update.py)は一覧ページを use_cache=False で取りに行く（各1回）。
- cache/pub/ は手元での再実行用（gitignore）。GitHub Actions では空から始まる。
- 失敗（HTTPエラー・通信エラー）は None を返す。呼び出し側が「前回データを残す」判断をする。
"""
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import common

UA = "MangaShinkanPochi/1.0 (+https://shinkan.netaful.jp/)"
ROOT = common.ROOT
CACHE = ROOT / "cache" / "pub"
LOG = ROOT / "logs" / "publisher_requests.jsonl"
MIN_GAP = 3.0
HOST_GAP = {"www.shogakukan.co.jp": 10.0,   # Crawl-delay に合わせる
            "www.kadokawa.co.jp": 20.0,    # robots.txt の Crawl-delay: 20
            # 2026-12-27 追加の4社と2027-01-01 追加の3社は同じホストへ8秒以上あける（オーナー承認時の条件）
            "tobooks.jp": 8.0, "www.leed.co.jp": 8.0, "www.nihonbungeisha.co.jp": 8.0, "www.j-n.co.jp": 8.0,
            "hifumi.co.jp": 8.0, "books.bunshun.jp": 8.0, "micromagazine.co.jp": 8.0}
# 403/429 を返したら、その実行のあいだは二度とアクセスしないホスト（2026-12-27 追加の4社と2027-01-01 追加の3社だけ。既存の社の挙動は変えない）
STOP_ON_BLOCK_HOSTS = {"tobooks.jp", "www.leed.co.jp", "www.nihonbungeisha.co.jp", "www.j-n.co.jp",
                       "hifumi.co.jp", "books.bunshun.jp", "micromagazine.co.jp"}
_blocked = {}   # host -> status
_last = {"any": 0.0}
_last_host = {}


def _charset(url: str) -> str:
    """ページの文字コード。芳文社の作品詳細ページ(/comics/detail.php)だけ EUC-JP、ほかは UTF-8。"""
    u = urlparse(url)
    return "euc-jp" if u.netloc == "houbunsha.co.jp" and u.path.startswith("/comics/") else "utf-8"


def cache_path(url: str) -> Path:
    return CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".html")


def fetch(url: str, allow_network: bool = True, use_cache: bool = True):
    """use_cache=True ならキャッシュ優先。なければ(許可されていれば)取得して保存。"""
    host = urlparse(url).netloc
    if "kodansha" in host:
        raise RuntimeError("kodansha.co.jp へはアクセスしない")
    p = cache_path(url)
    if use_cache and p.exists():
        return p.read_text(encoding="utf-8")
    if not allow_network:
        return None
    if host in _blocked:   # 403/429 を返したホストには、この実行ではもう行かない
        return None
    wait = max(MIN_GAP - (time.time() - _last["any"]),
               HOST_GAP.get(host, 0) - (time.time() - _last_host.get(host, 0)))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    body, status = None, None
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode(_charset(url), "replace")
            status = r.status
    except urllib.error.HTTPError as e:
        status = e.code
    except Exception as e:
        status = f"error:{type(e).__name__}"
    _last["any"] = _last_host[host] = time.time()
    if status in (403, 429) and host in STOP_ON_BLOCK_HOSTS:
        _blocked[host] = status
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.strftime("%F %T"), "url": url, "status": status}, ensure_ascii=False) + "\n")
    if body is None:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return body
