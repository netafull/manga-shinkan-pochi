# 開発ルール（エージェント共通）

このリポジトリは、複数のAIエージェント（Claude Code／マル）と所有者（マサト）が触る。作業前に必ずこのファイルを読むこと。

## 同時作業の禁止
- 同じリポジトリを複数のエージェントが同時に編集しない。作業を始める前に、作業中ブランチや未マージのPRがないか確認する。
- 作業前に必ず最新の main を取り込む。

## ブランチとマージ
- 作業は必ずブランチで行う。main へ直接 push しない。
- マージとデプロイは所有者（マサト）の確認後。勝手にマージしない。
- 作業が終わったら、変更内容・検証結果・見送ったことを PR の説明かレポートファイル（Markdown）に残す。

## 変更の作法
- 依頼された範囲だけを変更する。ついでのリファクタリングや無関係な整形をしない。
- URL・canonical・広告まわり・外部APIの契約や課金まわりは、明示の依頼がない限り変更しない。
- 既存ページ・既存機能の挙動を変える変更は、変更前後で差分を確認して報告する。

## 報告
- 完了報告には「何を変えたか」「どう検証したか」「やらなかったこと・未確認のこと」を含める。
- 事実と推測を分けて書く。確認できていないことは未確認と明記する。

## このリポジトリ固有の注意
対象サイト：https://shinkan.netaful.jp/（マンガ新刊ポチ。コミック新刊の発売日を発売日順にまとめる）。

- **講談社のサイト（kodansha.co.jp）には絶対にアクセスしない。** 規約で自動収集が禁止されている。講談社の作品はAmazonの新着順検索（scripts/scan_kodansha.py）の結果だけから作り、「Amazon の商品情報より」と表示する（集英社も公式サイトのメンテ中は同じ方式、scan_shueisha）。コアミックスも同じ方式（scan_coamix。キーワードは「ゼノンコミックス」のみ。coamix.co.jp にもアクセスしない）。pubfetch.py は kodansha を含むホストを拒否する。この拒否を外さない。
- 出版社ページ（小学館・秋田書店・白泉社・KADOKAWA・双葉社・竹書房・少年画報社・スクウェア・エニックス・芳文社・一迅社・マッグガーデン・新潮社・アース・スター エンターテイメント・幻冬舎コミックス・オーバーラップ・TOブックス・リイド社・日本文芸社・実業之日本社）の取得は礼儀正しく。一覧は1日1回、各URL1回だけ。小学館は10秒、KADOKAWAは20秒（robots.txt の Crawl-delay: 20。今月・来月の2ページだけ）、その他は3秒以上の間隔（Crawl-delay）。双葉社は公開JSON（book-api.futabasha.co.jp の calendar_books、今月・来月の2回）、竹書房はコミック一覧（発売日の新しい順・100件/ページ、今月の月初より前が出るまで最大3ページ。ISBNは詳細ページにだけあるので、前回分は再利用し今日〜30日先の未取得分だけ最大30件）、少年画報社はカレンダー cal.php（今月・来月の2回、区分「コミックス」のみ）とコミックス新着一覧1回（ISBNは詳細ページ book_Info.php だけ。一覧に載っていて書名・発売日が一致する未取得分だけ最大20件。未発売の本は詳細ページが無くISBN無しで載せる）、スクウェア・エニックス（magazine.jp.square-enix.com。カレンダー1回＋新刊一覧1回、間隔3秒。カレンダーにISBNは無く、新刊一覧の詳細URL末尾がISBN。書名・発売日が一致した本にISBNを付ける。詳細ページは取らない。label は雑誌・ブランド名。SQEXノベル・ゲーム関連は除く）、芳文社（XMLフィード1回＋ISBNが画像名に無い本だけ詳細ページ最大10件、間隔3秒）、一迅社（カレンダー今月・来月の2回＋判型が未確認の本だけ詳細ページ最大30件、間隔3秒。B6版だけ採用）、マッグガーデン（月別カレンダー今月・来月の2回だけ、間隔3秒。コミックス欄だけ読み、ISBN-13はカレンダーにあるので詳細ページは取らない。電子専売はISBN無しなので載せない。利用規約ページは無いがフッターに無断転載禁止の記載があるため、書誌事実だけを保存し表紙・紹介文は使わない）、新潮社（バンチコミックス。シリーズ一覧 /series/bunch/ を1回だけ、発売日の新しい順・50件、間隔3秒。ISBN-13は書籍ページIDから作る（/book/773014/ → 978-4-10-773014-5）ので詳細ページは取らない。**/search/・/detail_search/ は robots.txt で禁止のため使わない**。利用規約は「個人的な利用を超える複製・転載・配布は無断で不可」だが自動取得の名指し禁止は無く、オーナー判断（2026-12-06）で書誌事実＋出典リンクだけを保存し、表紙・紹介文・価格は使わない。雑誌・記念号・編集部の「編」は除く）、アース・スター エンターテイメント（comic-earthstar.com。コミックス一覧 /comics を1日1回この1ページだけ、間隔3秒。Next.js の `__NEXT_DATA__` の JSON にある `__typename: Paperback`（今月・先月の約20点）から書名・著者・発売日（UTC→日本時間 +9時間）・purchaseUrl を読む。ISBN-13は purchaseUrl の `amazon.co.jp/dp/<ISBN-10>` を検証して作る（`/dp/B0…` などISBNでないものは載せない）。詳細ページ・エピソードページは取らない。label なし。robots.txt は無し(404)。利用規約 /article/terms_of_service に自動取得を名指しで禁じる文言は無いが、第7条にコンテンツの使用・複製を禁じる広い条文があるため、オーナー判断（2026-12-06）で新潮社と同じく書誌事実＋出典リンクだけを保存し、表紙・紹介文・価格は読まない・保存しない）、幻冬舎コミックス（gentosha-comics.net。コミックス検索 `/search/?order=book_date_desc&search_genre=16321&amount=60` を1日1回この1ページだけ、間隔3秒。札が「コミックス」の紙の本だけで電子書籍のみは除く。ISBN・発売日は商品ページ `/book/bNNNNNN.html` にだけあるので、前回までに載せていない本だけ最大10件取る。robots.txt は /cart/・/cgi-bin/・/api/・/contact/・`changeview=`・`action=netshop&` を禁止なので使わない。オーナー判断（2026-12-11）で書誌事実＋出典リンクだけを保存し、表紙・内容紹介・定価は読まない・保存しない）、オーバーラップ（over-lap.co.jp。コミックの商品一覧 `/Form/Product/ProductList.aspx?cat=COM&dpcnt=60` を1日1回この1ページだけ、間隔3秒。ISBNは一覧の商品URLにあり、発売日・レーベル・著者は商品ページ `ProductDetail.aspx?shop=0&pid=ISBN` にだけあるので、前回までに載せていないISBNだけ最大10件取る。レーベルが「…コミックス」の本だけ載せる。robots.txt は無い（エラーページへ転送）。オーナー判断（2026-12-11）で書誌事実＋出典リンクだけを保存し、書影・あらすじ・価格は読まない・保存しない）、TOブックス・リイド社・日本文芸社・実業之日本社（2026-12-27追加。同じホストへ8秒以上あけ、403/429が出たらその実行では以後アクセスしない。TOブックスは月指定の一覧を今月・来月・各最大3ページ、リイド社は /newbooks・/nextbooks の2回、日本文芸社はカレンダー今月・来月の2回＋未取得の本だけ詳細ページ最大5件（AI・SEO系ボットを全面拒否する方針なので、書誌事実だけ・低頻度を徹底）、実業之日本社は青年コミック・少女コミックの一覧を各最大2ページ。いずれも書誌事実＋出典リンクだけを保存し、表紙・紹介文・価格は読まない・保存しない。詳細は README）、正直なUA（`MangaShinkanPochi/1.0 (+https://shinkan.netaful.jp/)`）。UAを偽装しない・間隔を詰めない・取得頻度を上げない。
- 出版社から保存するのは書誌事実だけ（発売日・書名・巻数・著者・出版社・レーベル・ISBN・出典URL）。出版社の表紙画像・あらすじ・試し読みは保存も表示もしない。画像・価格・リンクはAmazonの商品情報のみ。生のAPI応答・生HTMLはコミットしない（cache/ は gitignore）。
- **Amazon Creators API の枠は家電ポチ・電書ポチと共有。** 1日の呼び出し上限は `amazon.py` の `DAILY_CAP`（260。2026-11-21に集英社の分としてオーナーが200→260を承認）。段ごとの枠は新規ISBN 80 / 講談社 70 / 集英社 60 / コアミックス 10 / 価格更新 40 で合計260（余裕なし。段を足すときは他を削る）。オーナーの確認なしに上げない。429が出たらその実行では以後呼ばない。ローカルでの確認でも、むやみにAPIを叩かない（テストはモックで書く）。`minSavingPercent` は送らない。
- 認証情報は環境変数 `CREATORSAPI_CREDENTIAL_ID` / `CREATORSAPI_CREDENTIAL_SECRET` / `CREATORSAPI_PARTNER_TAG` からだけ読む。値を表示・ログ・コミットしない。
- 更新は Cloud Scheduler のジョブ `shinkan-pochi-update` が毎日 5:50（JST）に `.github/workflows/update.yml` を `workflow_dispatch` で起動する。時刻は家電ポチ（毎時:07）・電書ポチ（4時間ごと:37）と重ならないように選んである。同じAmazon枠を共有するので、時刻や頻度を変えるときは先に確認する。`schedule:` は使わない。
- `docs/` は生成物。直接直さず `python3 build.py` で作り直す（`GA4_ID` を付けないと計測タグが消える）。`data/` の `books.json` / `ichijinsha_formats.json`（一迅社の採用しなかった本の判型。重複取得を避ける状態）/ `books_kodansha.json` / `amazon_items.json` / `api_usage.json` / `page_lastmod.json` は更新スクリプトが書く状態なので、手で編集しない。
- ロゴ・OGP は `make_icons.py`（pochi-branding の関数を流用。専用色 `BRAND_COLOR`）で作る。pochi-branding 側のファイルは変更しない。
- 埋め込み（docs/embed/）: ブログ記事に貼る「○月○日発売のマンガ」のコピー元ページ（noindex・sitemap外）。生成は embed_pages.py、判定は embed_safety.py、ルールは config/embed_rules.json、手動除外は config/embed_overrides.json。overrides の exclude は必ず優先。迷ったら外す。表紙はチェックを通った本に出す（Creators API は isAdultProduct をほぼ返さないため、未取得は成人向けでない扱い。2026-11-21オーナー判断）。
- 五十音の読み: 作品名の読みは openBD（販促・紹介目的に限り使用可）から作品ごとに取得し `data/yomi.json` に保存する（`yomi.py`、毎日の更新の出版社の段の後・ビルドの前）。手動辞書 `config/yomi_manual.json`（`{series_key: "カタカナの読み"}`）が最優先。間隔は1秒以上、ISBNはまとめて問い合わせ、エラー・429が出たらその実行では以後呼ばない。`data/yomi.json` は更新スクリプトが書く状態なので手で編集しない。NDLサーチ API は営利目的の申請が要るので使わない。
- 埋め込みの除外の更新手順: docs/embed/review/（目視確認ページ）のボタン → GitHub の新規 Issue（作成者が `netafull`、タイトルが `[embed-overrides]` で始まる）→ `.github/workflows/embed-overrides.yml` が `scripts/apply_embed_overrides.py` で config/embed_overrides.json を更新してビルド・push し、Issue にコメントして close する。Issue 本文はシェルに展開しない（GITHUB_EVENT_PATH から読む）。embed-overrides.yml は update.yml と同じ concurrency グループ（update）で、Amazon は呼ばない。embed_overrides.json を手で直してもよいが、通常はこの経路を使う。
- 仮の書影: Amazon の画像が無い本（サイト本体・埋め込み）には、自作の `static/noimage.png`（`make_noimage.py` で作る。BRAND_COLOR の本の形・書名なし）を出す。出版社の表紙は使わない。OGP・JSON-LD の image には使わない。
- コミック以外（画集・ガイド・DVD・小説など）は noncomic.py の判定と config/noncomic_overrides.json（exclude/include、id と title）で読み込み時（build.load_all）に除く。data は書き換えない。KADOKAWA は著者欄の役割を books.json の author_roles に保存し、判定に使う（キーが無くても動く）。
