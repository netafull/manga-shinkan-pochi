# マンガ新刊ポチ

マンガ（コミック）の新刊を発売日順に並べるサイト。公開先は https://shinkan.netaful.jp/（GitHub Pages、`docs/` を配信）。標準ライブラリのみ（テスト・アイコン生成を除く）。

開発ルールは [AGENTS.md](AGENTS.md)（エージェント共通ルール＋このサイト固有の注意）。作業前に読むこと。

## 構成
- `common.py` 日付（日本時間。`SHINKAN_TODAY` で上書き）と JSON の書き出し。
- `isbnlib.py` ISBN13/10変換。小学館 `isbn8_cd` → ISBN13。
- `pubfetch.py` 出版社ページの取得（1URL1回・間隔厳守・正直なUA・講談社ホストは拒否）。
- `parse_pub.py` 小学館(Inertia JSON)・秋田書店(Next.js RSC)・白泉社(HTML表)のパーサとタイトル解析（巻数・series_key・版表記）。
- `amazon.py` Creators API クライアント。1日の上限 `DAILY_CAP`（260）、429で停止、`slim()` で保存項目をホワイトリスト化。
- `scripts/build_backbone.py` 出版社22社（小学館・秋田書店・白泉社・KADOKAWA・双葉社・竹書房・少年画報社・スクウェア・エニックス・芳文社・一迅社・マッグガーデン・新潮社・アース・スター エンターテイメント・幻冬舎コミックス・オーバーラップ・TOブックス・リイド社・日本文芸社・実業之日本社・一二三書房・文藝春秋・マイクロマガジン社） → `data/books.json`（失敗したページの月は前回データを保持）。
- `scripts/scan_kodansha.py` Amazon新着順検索で講談社・集英社・コアミックス（ゼノンコミックス）のコミックスを拾う（出版社サイトにはアクセスしない）。
- `scripts/enrich.py` getItems(ISBN-10)で画像・価格・URLを補う／価格を更新する。`data/amazon_items.json` に集約。
- `scripts/update.py` 毎日の更新のエントリ（上の3つ＋ビルド）。
- `scripts/make_pochi_titles.py` 漫画ポチの題名→catalogId 表 `data/manga_pochi_titles.json`（旧・題名のみの照合。build.py は使わない）。
- `scripts/verify_pochi_links.py` 漫画ポチの題名→候補（catalogId・サイト・著者）を `data/manga_pochi_candidates.json` に作る。手元でだけ実行（ネットワークなし、manga-rss-reader は読み取りのみ）。採否は build.py が build 時に `pochi_verify.pick_candidate`（著者の重なり・出版社の整合）で決めるので、新しい作品もリンクされる。判定の記録は `data/manga_pochi_verify_report.json`。
- `build.py` → `docs/`（`/`, `/date/YYYY-MM-DD/`, `/month/YYYY-MM/`, `/publisher/<slug>/`, `/label/<slug>/`（把握している本が5冊以上のレーベルだけ。表記ゆれは空白・全角半角をそろえてまとめる）, `/work/`, `/work/<slug>/`, `404.html`, `sitemap.xml`, `robots.txt`, `CNAME`）。
- `make_icons.py` ロゴ・favicon・apple-touch-icon・OGP を `static/assets/` に作る（pochi-branding の関数を流用。専用色 `BRAND_COLOR` = #5E35B1）。ヘッドレスChromeとネット接続（Googleフォント）が必要。画像は作り直さない限り `static/assets/` のものを `docs/` にコピーする。
- `test_build.py`（パーサ・サイト生成）、`test_pipeline.py`（上限・429・出版社の失敗・資格情報の扱い。すべてモックでネットワークなし）。

## データ（`data/`、コミットする）
| ファイル | 内容 |
|---|---|
| `books.json` | 出版社22社の書誌事実（発売日・書名・巻数・著者・出版社・レーベル・ISBN・出典URL） |
| `books_kodansha.json` | 講談社（Amazon新着スキャンの結果。蓄積する） |
| `books_shueisha.json` | 集英社（同上） |
| `books_coamix.json` | コアミックス（同上） |
| `amazon_items.json` | Amazon の応答から抜いた項目だけ（画像URL・価格・リンク・取得日 `updated`）。生応答は持たない |
| `api_usage.json` | 日付ごとのAmazon呼び出し回数（上限の判定に使う。直近30日） |
| `page_lastmod.json` | ページごとのHTMLハッシュと最終変更日（sitemap の lastmod 用） |
| `manga_pochi_candidates.json` | 漫画ポチの題名→候補（採否は build 時に裏取り） |
| `manga_pochi_verify_report.json` | 上の判定の記録（confirmed / publisher_consistent / mismatch） |

`cache/`（生HTML・生API応答）と `logs/`（呼び出しごとのログ）は gitignore。

## ローカルでの実行
```
python3 build.py                       # 今のデータから docs/ を作り直す（APIも出版社も叩かない）
GA4_ID=G-XXXXXXXXXX python3 build.py   # 計測タグ付き（GA4_ID が無ければタグは出ない）
SHINKAN_TODAY=2026-11-20 python3 build.py
python3 -m unittest test_build test_pipeline
cd docs && python3 -m http.server 8765
```
毎日の更新を手元で再現するときは（出版社へのアクセスとAmazonの枠を使うので、必要なときだけ）:
```
source ~/.secrets/env                  # CREATORSAPI_*（値は表示・ログ・コミットしない）
python3 scripts/update.py
```
認証情報が無ければ Amazon の段は飛ばして既存データでビルドする。

## 毎日の更新（GitHub Actions）
`.github/workflows/update.yml` は `workflow_dispatch` のみ。Cloud Scheduler のジョブ `shinkan-pochi-update`（毎日 5:50 JST）が起動する。時刻は 家電ポチ（毎時 :07）・電書ポチ（4時間ごと :37）と重ならないよう選んだ（Amazonの枠を共有）。`schedule:` は使わない。

`scripts/update.py` の流れ:
1. 出版社3社の一覧ページを各1回取得 → `books.json` を更新。1ページが失敗・0件・パース例外のときは、そのページが受け持つ月の前回データを残して警告を出す。
   さらに「0件ではないが激減」にも歯止めがある。出版社ごと・月ごとに「今日以降（スクウェア・エニックスは明日以降）の本」の件数を前回と比べ、前回が6件以上で新しい件数が前回の50%未満なら、その月は置き換えず前回を保持して警告を出す（新しく取れた本は追加。過去日付の本は常に残るので、発売日を過ぎての自然な減少では作動しない。定数は `build_backbone.DROP_GUARD_MIN_PREV` / `DROP_GUARD_RATIO`。実データの日次更新14回分で、前回5件以上の月の最小比は0.94）。出版社データ全体の件数が前回の50%未満になったときも、警告だけでなく書き込まず前回を保持する（`update.py`）。
2. Amazon（`DAILY_CAP` と 429 に従う。段ごとの枠: 新規ISBN 80 / 講談社スキャン 70 / 集英社スキャン 60 / コアミックススキャン 10 / 価格更新 40（合計260 ＝ DAILY_CAP 260。余裕なし））:
   新規ISBNの getItems → 講談社の新着スキャン → 集英社の新着スキャン → コアミックスの新着スキャン → 期間内の本の価格更新（取得日が古い順）。
   上限・429・通信エラーが出たら、その実行では以後呼ばずに既存データでビルドする。講談社・集英社・コアミックスのスキャンが0件でも前回分は消さない。
3. `build.py` で `docs/` を作る。最後に `[update] ... amazon_calls=N ...` の1行を出力する。
4. ワークフローの順序: コードのテスト（`python -m unittest discover`、更新の前。この時点ではキャッシュが無く CacheParseTest はスキップ）→ 更新 → 更新後のテスト（同じ全件。実ページのキャッシュ込み）→ `docs/` と `data/` に変更があればコミット・push。後段のテストや push で失敗しても、`data/api_usage.json`（Amazon の使用回数）だけは必ずコミット・pushする。壊れた api_usage.json は0扱いにせず「上限到達」として呼び出しを止める。発売日が不正（実在しない日付・年月のみ・今日の前後1年の範囲外）のレコードは build.load_all で捨てて警告を出す。

### 必要な設定（値はここに書かない）
- リポジトリのシークレット: `CREATORSAPI_CREDENTIAL_ID` / `CREATORSAPI_CREDENTIAL_SECRET` / `CREATORSAPI_PARTNER_TAG`
- リポジトリの変数: `GA4_ID`（GA4の測定ID。未設定なら計測タグなし）
- GitHub Pages: `docs/` を配信、カスタムドメイン `shinkan.netaful.jp`（`docs/CNAME`）
- Cloud Scheduler: ジョブ `shinkan-pochi-update`（`workflow_dispatch` を呼ぶ）

## 漫画ポチ向けAPI（`docs/api/pochi-latest.json`）
`build.py` が毎回書く（毎日の更新で `update.py` → `build.build` が走るので、毎日作り直される）。検証済みの漫画ポチリンク（confirmed / publisher_consistent）がある作品だけを、漫画ポチの catalogId をキーに載せる。

```
{"generated":"YYYY-MM-DD","site":"https://shinkan.netaful.jp/","works":{"<catalogId>":{"title":"…","work_url":"https://shinkan.netaful.jp/work/<slug>/","latest":{"volume":4,"release_date":"2026-11-12","title":"…"},"next":null}}}
```
`latest` は発売日が今日以前で最新の巻、`next` は今日より後で最も早い巻（どちらも無ければ null。巻数のない本は `volume` が null）。「今日」は `build.today()`（日本時間）。GitHub Pages では CORS ヘッダを付けられないため、利用側（漫画ポチ）はブラウザからではなくサーバー側で取得すること。

## ルール（要点。詳細は AGENTS.md）
- kodansha.co.jp・shueisha.co.jp・coamix.co.jp には一切アクセスしない（講談社は規約で自動収集禁止）。講談社・集英社・コアミックスの作品は「Amazon の商品情報より」と表示。
- 出版社ページは1日1回・各URL1回、小学館は10秒、その他は3秒以上の間隔、UA `MangaShinkanPochi/1.0 (+https://shinkan.netaful.jp/)`。
- 出版社から保存するのは書誌事実のみ。表紙・あらすじ・試し読みは使わない。画像・価格・リンクはAmazonのみ。
- Amazon の枠は家電ポチ・電書ポチと共有。`DAILY_CAP` はオーナーの確認なしに上げない。`minSavingPercent` は送らない。

## 既知の制約・未解決
- 作品一覧の五十音は、手動辞書 config/yomi_manual.json → openBD から取った読み（data/yomi.json）→ 題名の先頭文字、の順で分類する。読みが取れていない漢字ではじまる作品は「漢字ではじまる作品」にまとめ、題名の文字コード順に並べている。「英数字」は別枠。形態素解析などの重い依存は入れていない。
- Kindle版の有無は getItems の応答に含まれず取得できていない。
- 発売前の本はAmazon画像がプレースホルダー（幅<100pxは「No Image」扱い）。ISBN-10がAmazonに未登録の本は画像・リンクなし。価格更新で画像が付くことがある。
- NewestArrivals検索は1クエリ100件までで、未来日付から降順。講談社・集英社・コアミックスはレーベル名キーワードで分割して掘っている（コアミックスは「ゼノンコミックス」だけ。「コアミックス」は中古セット品ばかり返るので使わない）ため取りこぼしがあり得る。年明け以降は特に薄い。
- 白泉社のISBNは詳細ページが必要で、今日〜30日先の未取得分だけ取得（1日最大40ページ）。それ以外は仮ID(`haku:ID`)でAmazonリンクなし。分かったISBNは `books.json` に残して再取得しない。
- スクウェア・エニックスは発売予定カレンダー（ISBN無し）と新刊一覧（発売済み。詳細URL末尾がISBN）の2ページだけ取る。ISBNは発売後に一覧へ載ってから付くので、発売前は仮ID(`sqex:…`)でAmazonリンク・画像・価格なし。label はコミックスのレーベルではなく雑誌・ブランド名（マンガUP!・ガンガンONLINE 等。カレンダーにレーベルが無い）。SQEXノベル・ゲーム関連は除外、画集・ファンブック等は noncomic.py が読み込み時に除く。
- 芳文社は XMLフィード（houbunsha.co.jp/xml/。<Comics>だけ、約3か月分）を1回取る。ISBNは画像URLのファイル名（ISBN-13）から。画像が無い本（発売が先の本）は、今日〜30日先の分だけ作品の詳細ページ（EUC-JP。最大10件・同じURLは1回）から巻数と発売日が一致した巻のISBNを採り、取れなければ仮ID(`houbun:…`)でAmazonリンクなし。レーベルはフィードの数値コードを表（parse_pub.py の HOUBUN_LABELS。コード6は近似）で変換し、未知コードは label なし＋警告。「花音コミックス」(BL)は config/embed_rules.json の ng_labels で埋め込みから外す（サイト本体には出る）。
- 一迅社（data.ichijinsha.co.jp）は月別カレンダー（今月・来月の2回）を取る。カレンダーにISBN・判型・レーベルが無いので、判型が未確認の本だけ詳細ページ（発売日が近い順に最大30件/日）から判型とISBNを読み、B6版だけ載せる（四六版・文庫版=小説、B5横版=画集は載せない。著者欄が「作」+「絵」ならB6版でも小説とみなして外す）。判型が分かるまでの本は載せず、翌日以降また試す。採用しなかった本の判型は `data/ichijinsha_formats.json`（更新スクリプトが書く状態。手で編集しない）に残して取り直さない。label は無し。巻数は書名末尾に空白なしで付くことがあり（「…2」「…１４」）、volume_hint が一迅社だけそれを巻数にする。埋め込みは config/embed_rules.json の `require_label_publishers` により、レーベルが分からない（Amazonの商品名からも取れない）間は出さない。BLの「gateau」は ng_labels。
- マッグガーデン（www.mag-garden.co.jp）は月別カレンダー（`/calendar/?years=YYYY&month=MM`、今月・来月の2回）のコミックス欄だけを取る（サーバー描画のHTML。書籍=小説・雑誌の欄は読まない）。ISBN-13・書名・著者・発売日がカレンダーにあるので詳細ページは取らない。「電子専売」の本はISBN無しなので載せない。レーベルはページに無く label なし。表紙・価格・紹介文は使わない。robots.txt は /wp-admin/ のみ禁止。利用規約ページは無いが、フッターに「コンテンツの無断複写・転載を禁ず」とあるため書誌事実だけを保存する。埋め込みは config/embed_rules.json の ng_keywords に成人向けの題名の語（ヤリモク・貞操逆転）を足した。
- 新潮社（www.shinchosha.co.jp）はバンチコミックスのシリーズ一覧 `/series/bunch/index.html?query=&group=comic&sort=date_desc&count=50`（発売日の新しい順・50件）を1回だけ取る（サーバー描画のHTML）。**/search/・/detail_search/ は robots.txt で禁止なので使わない。** 一覧にISBNは無いが、書籍ページのID6桁がISBN-13の中身（`/book/773014/` → 978-4-10-773014-5。`978410`＋ID＋チェックディジット）なので詳細ページは取らない。今月初日以降の本だけ載せ（過去の月は前回データが残る）、一覧の最古の月が今月以降なら欠けている恐れがあるので捨てる。雑誌・記念号（題名が「…号」で終わる）・編集部の「編」だけの本は除く。label は「バンチコミックス」。「(上)(下)」は volume_hint が巻数1・2にする。表紙・価格・紹介文は使わない。利用規約（/help/howtouse.html）は個人利用を超える複製・転載・配布を無断で禁じるが、自動取得の名指し禁止は無く、オーナー判断（2026-12-06）で書誌事実＋出典リンクだけを保存している。規約が変わったら見直す。
- アース・スター エンターテイメント（comic-earthstar.com）はコミックス一覧 `/comics` を1日1回、この1ページだけ取る（Next.js。`self.__next_f`（2026年12月中旬より前は `<script id="__NEXT_DATA__">`）のJSONから `__typename` が `Paperback` の項目を再帰的に集める。今月・先月の約20点）。書名・著者（`authorName`）・発売日（`publicationDate` はUTCなので +9時間して日本の日付に）・`purchaseUrl` だけを読み、coverImageUrl などの画像・紹介文・価格は使わない。ISBN-13は `purchaseUrl` の `amazon.co.jp/dp/<10桁>` がISBN-10のときチェックディジットを検証して作る（`/dp/B0…` などは載せず、スキップ件数をログに出す。実ページでは20点中6点）。巻数は題名末尾の丸数字（①㉑など）を volume_hint がアース・スター限定で数字にし、丸数字の後ろの巻副題は捨てる。label なし。Paperback が無い・どちらのデータも無いときはページ失敗で前回データを保持。ページは今月・先月だけなので、それより前の月の過去データは前回のまま残り、来月分がまだ無い間もそのまま。robots.txt は無し(404)。利用規約はコンテンツの使用・複製を広く禁じる（第7条）が自動取得の名指し禁止は無く、オーナー判断（2026-12-06）で書誌事実＋出典リンクだけを保存している。規約が変わったら見直す。
- 幻冬舎コミックス（www.gentosha-comics.net）はコミックスの書籍検索 `/search/?order=book_date_desc&search_genre=16321&amount=60`（出版年月日の新しい順・60件）を1日1回、この1ページだけ取る（`page=2` 以降は読まない）。札が「コミックス」の紙の本だけを対象にし、「電子書籍のみ」（札・題名横の「（電子書籍）」）は商品ページも取らない。一覧にISBN・発売日が無いので、前回までに載せていない本（出典URLの `bNNNNNN` で判定）だけ商品ページ `/book/bNNNNNN.html` を1回あたり最大10件（一覧の順）取り、題名・著者・レーベル・サイズ・ISBN・発売日を読む（内容紹介・表紙・定価は読まない・保存しない）。サイズ（B6など）では絞らず、レーベルが小説（文庫・ロマンス・ノベルス）の本とISBN・発売日が読めない本だけ載せない（警告を出し、次回また試す）。載せた本は前回の記録を引き継ぐ追加専用で、一覧から落ちても消さない（一覧は60件で月の途中で切れるため。そのぶん発売日の変更は反映されない）。一覧が失敗・0件・構造変更のときは前回データを保持。robots.txt は /cart/・/cgi-bin/・/api/・/contact/・`changeview=`・`action=netshop&` を禁止しているので使わない（/search/ と /book/ は許可）。利用規約の自動取得への扱いは未確認だが、オーナー判断（2026-12-11）で書誌事実＋出典リンクだけを保存する。label はレーベル名（バーズコミックスなど）。埋め込みは config/embed_rules.json の ng_labels にBL・TL系のレーベル（ルチル・リンクス・ラブキスボーイズ・フェジュ・エメリナ・エストロ）を足した（エストロ・フェジュは内容を未確認で「迷ったら外す」）。
- オーバーラップ（over-lap.co.jp）はコミックの商品一覧 `/Form/Product/ProductList.aspx?cat=COM&dpcnt=60`（発売前の本も並ぶ・60件）を1日1回、この1ページだけ取る（`pno=2` 以降は読まない。ガルド・クリエ・LiQulle・ラブパルフェのコミックスだけで、小説は別カテゴリなので含まれない）。ISBN-13 は一覧の商品URL（`/題名/product/0/<13桁>/`）にあるが、発売日・レーベル・著者は無いので、前回までに載せていないISBNだけ商品ページ `ProductDetail.aspx?shop=0&pid=<ISBN>&vid=&cat=<CGB|CQB|LIQ|LPB>&swrd=` を1回あたり最大10件（一覧の順）取る（カテゴリは一覧のバッジから決める。付けないと転送が1回入る）。商品概要の判型・レーベル・ISBN・発売日と、題名・著者だけを読む（価格・あらすじ・書影は読まない・保存しない）。レーベルが「…コミックス」でない本・一覧とISBNが食い違う本・発売日が読めない本は載せず（警告）、次回また試す。載せた本は前回の記録を引き継ぐ追加専用なので、公式の発売日が後から変わっても反映されない。出典URLは `ProductDetail.aspx?shop=0&pid=<ISBN>`（サイトが正しいカテゴリへ転送する）。robots.txt は無い（エラーページへ転送されるので制限なしとみなす）。利用規約ページは開けず未確認だが、オーナー判断（2026-12-11）で書誌事実＋出典リンクだけを保存する。label はレーベル名（ガルドコミックス・クリエコミックス・リキューレコミックス・ラブパルフェコミックス）。埋め込みは config/embed_rules.json の ng_labels に「ラブパルフェ」「リキューレ」「クリエコミックス」を足した（クリエは内容を未確認で「迷ったら外す」）。
- TOブックス（tobooks.jp）はコミックスの月指定の一覧 `/contents?sp[comic]=1&release_date_from=…&release_date_to=…&status[preorder]=1&status[available]=1` を今月・来月の2か月分、次のページ（`rel="next"`）が無くなるまで各月最大3ページ取る（20件/ページ）。一覧に題名（巻数つき）・著者・レーベル（タグのうち「…コミックス」）・発売日・ISBN-13があるので詳細ページは取らない（価格は詳細にしか無いが使わない）。電子書店限定版（題名末尾の【シーモア限定…】【Renta!限定…】。紙版と同じISBNで判型が空）とスペシャルプライスパック（既刊のまとめ）は載せない。月の途中のページが失敗したらその月は前回データを保持。「…@COMIC 第3巻～副題～」は volume_hint がTOブックス限定で「… 3」にする。robots.txt は `*` に allow: /（AI系ボット名にだけ /contents/*/ を禁止）。利用規約ページは無い。間隔8秒。
- リイド社（www.leed.co.jp）は「今月の新刊」`/newbooks` と「近刊情報」`/nextbooks` の2ページだけ取る（一般コミックの既定タブ。アダルトコミックのタブ `?is_adult=true` は使わない）。一覧に題名・著者・カテゴリー・ISBN・発売日が全部あるので詳細ページは取らない（定価は読まない）。カテゴリーが雑誌・ムック・書籍の本は載せない。label はカテゴリーのうち総称（コミックス・書籍（コミックス））と著者名を除いた最初のもの（SPコミックス・torch comics・リイドカフェコミックス・ボーダーコミックス・蒼天）。蒼天は既刊作品を巻ごとにまとめて出し直すレーベル（他社既刊の再刊とみられる）で、新しいISBNの紙の本として載せ、label「蒼天」で区別する（2026-12-27 ミル判断。報告に理由）。「（上）（下）」は巻数1・2。robots.txt は実質無い（トップへ転送）。サイトポリシーに収集の禁止は無い。間隔8秒。
- 日本文芸社（www.nihonbungeisha.co.jp）は新刊カレンダー `/calendar/?year=YYYY&month=MM`（今月・来月の2回）の `[新刊: コミックス]` だけを読む。カレンダーの題名に巻数が無く、ISBN・レーベルも無いので、前回までに載せていない本（出典URLの `bNNNNNNNN` で判定）だけ詳細ページ `/book/bNNNNNNNN.html` を1回あたり最大5件（今日以降の発売日が近い順）取り、題名（末尾の（単行本）は外す）・著者・ジャンル（先頭が「コミックス」の本だけ。2つ目をレーベルに）・ISBNを読む（定価・表紙・内容紹介は読まない）。載せた本は詳細を取り直さず、発売日はカレンダーに合わせる。詳細が未取得の本は載せず次回また試す。robots.txt は ClaudeBot・GPTBot などAI・SEO系24種を全面禁止（このUAは当たらない）、「ご利用上の注意」は無断の複製・転記・販売を禁じるため、書誌事実＋出典リンクだけを保存し、間隔8秒・詳細は最大5件と他社より控えめにしている。埋め込みは ng_labels に urakoi・meltybullet、ng_keywords に「ソープランド」を足した。
- 実業之日本社（www.j-n.co.jp）はコミックスのジャンル別一覧のうち青年コミック `/books/genrelist/lgenre2/mgenre9/` と少女コミック `/books/genrelist/lgenre2/mgenre10/` だけを、今月の月初より前の本が出るまで各最大2ページ取る（新しい順・10件/ページ。発売前の本も先頭に並ぶ。たいてい各1ページ）。コミックエッセイ・その他のコミック（学習まんがのジュニア版など）・書籍扱いコミックス・BL・セクシー系の一覧は読まない（2026-12-27 ミル判断。報告に理由）。一覧に題名・著者・発売日・ISBNが全部あるので詳細ページは取らない（価格は読まない）。label なし。2つの一覧は同じ月を受け持つので、1ページでも失敗したら全体を前回データのままにする。robots.txt は管理画面などだけ禁止。利用規約ページは無い。間隔8秒。
- 一二三書房（hifumi.co.jp）は刊行予定表 `/release-list/` を1日1回、この1ページだけ取る（今月・来月の予定作品。小説レーベルも混ざる）。レーベル名に「コミックス」を含む本だけ載せる（ノヴァコミックス・ラヴァーレコミックス・ポルカコミックス等。サーガフォレスト・メルティアブックス・ブレイブ文庫は小説なので読まない。ひふコミ・その他は未確認のため載せない）。一覧に題名・著者・レーベル・発売日・ISBNが全部あるので詳細ページは取らない（定価は読まない）。発売日欄の「（電子版先行販売 …）」は紙の発売日（先頭の日付）を採る。ISBNが無い本は載せない。robots.txt は /wp-admin/ のみ禁止。利用規約ページは見つからず未確認（2027-01-01確認）。間隔8秒。
- 文藝春秋（books.bunshun.jp）はコミック一覧3本（今月の新刊 `/list/comic/latest`・発売前 `/list/comic/soon`・前月分 `/list/comic/monthly`）を各1回取る。一覧に題名・著者・発売日があり、ISBN-13は詳細リンクURLにあるので詳細ページは取らない（詳細ページには発売日の記載が無く、発売日の正本は一覧側。価格・紹介文は読まない）。ジャンルは「コミック・コミックエッセイ」でエッセイも混ざるが、公式のコミック一覧としてそのまま載せる。label なし。robots.txt は対象パス可。専用の利用規約は見つからず未確認（2027-01-01確認。関連文書にスクレイピング名指し禁止なし）。間隔8秒。
- マイクロマガジン社（micromagazine.co.jp）はコミック検索一覧 `/search/?search_genre=4…` の1ページ目だけを1日1回取る（全665件・30件/ページ）。一覧に発売日・ISBNが無いので、前回までに載せていない本だけ詳細ページ `/book/?book_no=N` を1回あたり最大10件（一覧の順）取り、題名・著者・レーベル・発売日・ISBNを読む（価格・表紙・紹介文は読まない）。載せた本は前回の記録を引き継ぐ追加専用（一覧1ページで月の途中で切れるため。そのぶん発売日の変更は反映されない）。発売日が仮の日付（今日から1年超先。実例 2030-01-12）の本とISBNが読めない本は載せず次回また試す。レーベル公式（release.comicride.jp）は robots.txt 取得時に403だったため触らない。robots.txt は /wp-admin/ のみ禁止で対象パス可。利用規約ページは見つからず未確認（2027-01-01確認）。間隔8秒。
- 2026-12-27 追加の4社（TOブックス・リイド社・日本文芸社・実業之日本社）と2027-01-01 追加の3社（一二三書房・文藝春秋・マイクロマガジン社）のホストは、`pubfetch.py` で403/429を受けたらその実行のあいだ二度とアクセスしない（既存の社の挙動は変えていない）。
- 秋田書店は電子版を除外。月から年を推定（今月以降は今年、それより前の月は来年）。
- 愛蔵版・新装版・完全版などは別作品として扱う（series_key統一は未対応）。
- 漫画ポチ照合は題名一致＋著者の重なり／出版社の整合（`verify_pochi_links.py`）。著者の証拠が漫画ポチ側に無い作品は出版社の整合だけで通すため、同じ出版社内の同名別作品は防げない。リンクは `https://manga.netaful.jp/manga/{catalogId}`。
- 出版社データは過去分も残す（作品ページの履歴のため）。データ量は日々増えるので、将来古いものの整理が必要になる。
- sitemap の lastmod は「ページのHTMLが前回から変わった日」（`data/page_lastmod.json`）。トップページは毎日変わる。
