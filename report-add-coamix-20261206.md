# コアミックスの追加（2026-12-06）

マンガ新刊ポチの収集元に、15社目としてコアミックス（ゼノンコミックス）を足した。講談社・集英社と同じ「Amazon 新着順スキャン」方式で、コアミックスのサイト（coamix.co.jp 等）には一切アクセスしない。

## 取り方
- `search_items(keywords="ゼノンコミックス", browse_node_id="466280", sort_by="NewestArrivals")` を、窓（今日−7日〜+60日）の下端に届くまでページ送りする。結果のうち manufacturer が「コアミックス」で窓内のものだけ保存する（`scripts/scan_kodansha.py` の `scan_coamix`。中身は既存の `scan_publisher`）。
- キーワードは `COAMIX_IMPRINTS = ["ゼノンコミックス"]` だけ。「コアミックス」で検索すると manufacturer が「株式会社」の中古セット品ばかり返って役に立たないため、キーワードに使わない（事前調査の結果）。
- 事前調査（Amazon で2回のみ）では、1ページ目は 2027-07〜2027-03 発売の予約品で、窓に届くまで数ページ要る。
- 電子専売は紙のコミックのノード（466280）に出ないため、検索結果に入らず自然に除外される。万一 ISBN（ean）の無い版が混ざっても `enrich.kodansha_book` が落とす。
- 保存先は `data/books_coamix.json`（蓄積する。スキャンが0件・Stop のときも前回分は消さない）。

## 変更したファイル
- scripts/scan_kodansha.py：`COAMIX_IMPRINTS`、`scan_coamix`、docstring
- scripts/update.py：`SCAN_COAMIX_MAX_CALLS = 10`、coamix の段（shueisha の直後・refresh の前）、`books_coamix.json` の読み書き、0件警告、enrich/refresh/yomi/store 絞り込みの対象、ログ行と戻り値に coamix
- build.py：`PUBLISHERS` に `coamix`（公式ページ None）、`AMAZON_SOURCED` に追加、`load_all` が `books_coamix.json` を読む、サイト説明文・トップの文に「コアミックス」、出典の「14社」→「15社」
- AGENTS.md・README.md：禁止サイトに coamix.co.jp、方式の説明、Amazon 段の枠の表、ファイル一覧、既知の制約
- test_pipeline.py・test_build.py：テスト追加（下記）
- data/・docs/ は更新していない（次の定期実行で反映）。`amazon.DAILY_CAP`（260）も変えていない

## 判断したこと
- 公式ページのリンクは出さない（`PUBLISHERS` で None）。集英社も None で、None だと出版社ページの説明文が「Amazonの商品情報から拾っています（網羅はしていません）」になり、カードの出典も「Amazon の商品情報より」になる。URL を入れると「公式の発売予定ページをもとに」という事実と違う文言に変わり、「公式」リンクも出てしまう。コアミックスのサイトを見ていない以上、講談社・集英社と同じ None が正しいと判断した。トップURL（https://www.coamix.co.jp/）を置くのは、公式扱いの文言を直す必要があるため見送り。必要なら別途。
- 社数は `SOURCE_NOTE` の「14社」を「15社」にした（出版社表の項目数と一致：12社＋講談社・集英社・コアミックス＝15）。README の `build_backbone.py` の「出版社14社」は、出版社サイトから取る社数（Amazon 方式を含まない）の記述であり、今回は増えないので触っていない（元の数え方に誤りがあるかもしれないが依頼範囲外）。
- 枠は 80（新規ISBN）+70+60+10+40 = 260 ＝ `DAILY_CAP`。余裕はゼロになった。今後 Amazon の段を増やすときは他を削る必要がある（AGENTS.md に明記）。
- `enrich.merge_kodansha` / `kodansha_book` は出版社名を引数で受けるだけで、コアミックス用の分岐は不要だった。`parse_pub.parse_book` の出版社名による特別扱いも見当たらない（レーベル語の正規表現に講談社・集英社があるだけ）。ゼノンコミックスの題名・括弧の整形が正しいかは実データで未確認（テストは「題名(3) (ゼノンコミックス)」型のみ）。
- 過去のワンショット移行スクリプト（`migrate_volume_fix_20261122.py` 等）は対象外のため触っていない。

## テスト
- 全体で 361件成功（スキップ3）。`python3 -m unittest discover`（pytest 未導入）。
- 追加分：
  - `CoamixScanTest`（4件）：キーワードがゼノンコミックスだけ・ノード指定／manufacturer 不一致（講談社・「株式会社」）と窓の外の破棄／窓に届いたら止まる・枠で止まる／レコード化（出典メモ・電子専売の除外）
  - `CoamixUpdateTest`（3件）：coamix 段の呼び出し数の記録・保存・ログ・他社ファイルに混ざらない／0件で前回保持＋警告／429 の Stop で前回データ保持
  - `BudgetSplitTest`：コアミックスの枠10と合計 ≦ DAILY_CAP
  - `BuildSmokeTest.test_coamix_in_build`：一時コピーの data に books_coamix.json を足してビルドし、`/publisher/coamix/`・日付ページ・トップに出ること、Amazon 出典表記、coamix.co.jp のリンクが無いこと、「15社」
- すべてモック。Amazon API・出版社サイトには一切アクセスしていない。

## Amazon への影響（推定）
- スキャンは1日最大10回（枠で固定）。窓の下端（今日−7日）に届くまでのページ数は、事前調査の1ページ目が 2027-03〜07 であることから、おそらく4〜6回。コアミックスの予約品がもっと多い時期はページ数が増えて枠の10回で止まる（その場合は窓の古い側の取りこぼしが出うる）。年明け後は未来分が減り、回数はさらに下がる見込み。
- 新規ISBN の getItems（枠80）：窓（今日−7日〜+30日）に発売の未取得だけが対象。初回は十数〜数十件で約2〜3回、以後は日に1回前後。価格更新（枠40）は対象が数十冊増えるだけで、回数は変わらず一巡の日数が少し延びる。
- 合計の増加は、初日で最大約13回（スキャン最大10＋getItems数回）、以後は日に約5〜8回。ただし全体は各段の枠の和＝260 に収まる（枠は取り合いになる）。

## やっていないこと・未確認
- 本番の `update.py`・Amazon API の実呼び出し・GitHub Actions・push は実行していない。
- 実際に何ページで窓に届くか、1日の取りこぼしが出ないかは本番の初回実行まで未確認（上の「4〜6回」は推定）。
- ゼノンコミックス以外のレーベル（例：コアミックス発行の他レーベル）の本は、キーワードに無いため拾えない可能性がある。
- 埋め込み（docs/embed/）の成人向け判定ルールは見直していない。
