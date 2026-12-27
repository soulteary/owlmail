# OwlMail

OwlMail は、開発者、CI、AI エージェント向けのセルフホスト型メールテスト・配信検証プラットフォームです。

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[クイックスタート](#クイックスタート最初のメールを受信する) · [接続先](#ローカルの接続先) · [バージョン](#バージョンを選ぶ) · [ブラウザー](#ブラウザーでメールを確認する) · [CI テスト](#ci-で受信を待ち検証して削除する) · [AI と MCP](#ai-エージェントと-mcp) · [MailDev からの移行](#maildev-または-mailcatcher-から移行する) · [インストール](#インストールと基本設定) · [ドキュメント](#ドキュメントとフィードバック)

## クイックスタート：最初のメールを受信する

Docker、Bash、SMTP 対応の curl 7.71 以降を用意してください。この例では両方のポートをループバックだけに公開します。ログインは不要です。

### 1. OwlMail を起動する

ホストのポート `1025` と `1080` が空いていることを確認してください。初回は未使用のコンテナ名と新しいボリュームを使います。

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

コンテナが起動したら、メールを送る前に `/readyz` が `HTTP 200` を返すことを確認します。

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. テストメールを送る

```bash
curl --url smtp://127.0.0.1:1025 --noproxy '*' --crlf --max-time 10 \
  --mail-from sender@example.test \
  --mail-rcpt developer@example.test \
  --upload-file - <<'MAIL'
From: sender@example.test
To: developer@example.test
Subject: Hello OwlMail
Content-Type: text/plain; charset=utf-8

Your test code is 123456.
MAIL
```

### 3. 受信箱を開く

[http://127.0.0.1:1080](http://127.0.0.1:1080) で **Hello OwlMail** を選びます。`developer@example.test` 宛てのメールに `Your test code is 123456.` と表示されれば成功です。

### ローカルの接続先

| サービス | アドレス | クイックスタートの設定 |
|---|---|---|
| SMTP | `127.0.0.1:1025` | TLS 無効、認証なし（NO AUTH） |
| Web UI | [http://127.0.0.1:1080](http://127.0.0.1:1080) | ログイン不要 |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [ページ単位のメール一覧](docs/en/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [オフライン用 YAML](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [既定では無効](#ai-エージェントと-mcp) |
| 起動確認 | [GET /readyz](http://127.0.0.1:1080/readyz) | 準備ができると HTTP 200 |

**ホストで動かすアプリ**の SMTP ホストは `127.0.0.1`、ポートは `1025` です。このローカルテストでは TLS と認証を無効にします。

**同じ Compose ネットワーク内**では、SMTP ホストに OwlMail のサービス名（例：`owlmail`）、ポートに `1025` を指定します。コンテナ内の `localhost` はそのコンテナ自身を指します。

**ホストでバイナリを実行する前に** `docker stop owlmail` でポートを解放します。再びポートが空いたら `docker start owlmail` でコンテナを再開し、`/readyz` を確認します。コンテナを作り直すときは `owlmail-data` ボリュームを再利用するとメールを引き継げます。

![OwlMail の受信箱とメールのプレビュー](.github/assets/preview.png)

[メールが届く様子を見る（GIF）](.github/assets/realtime.gif)

## バージョンを選ぶ

Linux の amd64 または arm64 で Docker を使うか、Web UI を内蔵した[単一の Go バイナリ](#バイナリを実行する)で運用できます。

| ビルドまたはモード | 利用できる機能 |
|---|---|
| [0.17.0](docs/en/Release-0.17.0.md) | クイックスタートは `standalone` モードです。SMTP で受信し、ブラウザーで確認して REST や WebSocket で配信を検証できます。MCP は既定で無効です。有効にすると 7 個の読み取り専用ツールを使えます。 |
| 0.17.0 · 追加の HTTP ツール | 認証付きの単体運用 HTTP でのみ、`-mcp-extra-tools` で `get_attachment`、`check_email`、`mark_email_read`、`delete_email` を個別に有効にできます。ディレクトリを読む stdio は常に 7 個の読み取り専用ツールに限られます。 |
| 複数ユーザー | 通常のバイナリとコンテナイメージは `-mode multiuser` での起動を拒否します。[隔離した候補ビルド](docs/en/Multiuser-Candidate.md)は検証専用です。 |

CI ではバージョンかイメージのダイジェストを固定します。`main` は開発版、`latest` は最新の安定版を指します。`0.17` タグは 0.17.x がプロジェクト全体の最新安定版となるときにのみ更新されます。配布物は [Releases](https://github.com/soulteary/owlmail/releases) で確認できます。

## OwlMail を使う理由

- **メールの確認。** HTML、テキスト、ヘッダー、ソース、添付ファイルを表示できます。ブラウザーで件名、本文、リンク先のホスト名を確認し、API で添付ファイルのハッシュを検証できます。
- **非同期配信のテスト。** アプリを操作する前にカーソルを取得し、そのテストで送ったメールを待って、該当するメールだけを削除できます。
- **コーディングエージェントとの連携。** MCP で検索、読み取り、受信待ちができます。OwlMail 自体は LLM を必要としません。
- **転送状況の追跡。** Webhook と SMTP Relay の試行回数、結果、失敗の種類を確認できます。
- **ローカル保存。** EML の復旧と隔離に対応します。必要に応じて SQLite インデックス、S3 への添付ファイル保存、Redis Streams、Prometheus メトリクスを使えます。

## ブラウザーでメールを確認する

- HTML、テキスト、ヘッダー、ソースを切り替え、添付ファイルとインライン画像を確認できます。
- スクロール位置を保ったまま、スマートフォン、タブレット、デスクトップ向けの 7 種類の幅でプレビューできます。
- ダークモード、検索、条件による絞り込み、一括既読・削除、ZIP エクスポートに対応しています。
- `Ctrl/Cmd + K` または `?` でコマンドパレットを開きます。`j/k` または `↑/↓` で移動、`/` で検索、`r` で更新します。
- **Verify** で件名、本文、リンク先ホスト名の条件を設定します。**Deliveries** を手動で更新し、Relay や Webhook の結果を確認してから再試行を承認できます。

件名とプレーンテキストの本文（`text`）は大文字と小文字を区別する部分一致で判定します。リンク検証では保存したメール内の URL を解析するだけで、リンク先にはアクセスしません。抽出した 6 桁の数字は確認コードの候補であり、有効性は確認できません。Verify と Deliveries の一部は英語で表示される場合があります。

HTML プレビューには隔離した iframe を使います。外部の画像、フォント、スタイルは既定でブロックされ、選択したメールに限って手動で読み込めます。

REST でもメール一覧を取得できます。

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

`/api/v1` でメールの詳細を取得しても既読状態は変わりません。

## CI で受信を待ち、検証して削除する

[クイックスタート](#クイックスタート最初のメールを受信する)のテスト専用インスタンスをポート `1025` と `1080` で起動したまま、転送は無効にしておきます。
この README と同じリビジョンの `examples/testing` を含むリポジトリのルートで [Node.js 18 以降](examples/testing/javascript/run-check.mjs)、[Python 3.10 以降](examples/testing/python/run_check.py)、[Go 1.27.5 以降](examples/testing/go/) のうち、**いずれか 1 つ**のコマンドを実行します。

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

サンプルは登録メールを直接 2 通送ります。実際のアプリをテストする場合は、手順 2 で実行 ID のヘッダーを維持したまま、アプリの登録処理を呼び出します。

1. 送信前に `GET /api/v1/emails/cursor` の `cursor` を保存します。
2. 同じ受信者に同じ件名で 2 通送ります。テスト A と B で `X-OwlMail-Run-ID` の値を変えます。
3. `POST /api/v1/emails/wait` にカーソルを `after` として渡し、`run_id` と SMTP エンベロープの `recipient` を指定します。`timed_out` と返されたメールを確認します。
4. `POST /api/v1/emails/:id/check` で件名、本文、`attachment_count: 0` を検証し、`passed: true` を確認します。ファイルがある場合は[添付ファイルの検証例](docs/en/Testing-Recipes.md#attachment-delivery)を参照してください。
5. `DELETE /api/v1/test-runs/:runID/emails` で A のメールを削除し、B のメールが残っていることを確認してから B も削除します。毎回 `deleted`、`failed`、`more_possible` を確認します。

出力に `PASS` があることを確認します。一部だけ届いてタイムアウトした場合や検証に失敗した場合にも HTTP 200 が返ることがあります。[サンプル](examples/testing/README.md)は両方をテストします。実行 ID はメールの分類に使われ、アクセス権は制限しません。

[GitHub Actions](docs/en/CI-Quickstart.md) · [統合テスト](docs/en/Integration-Testing.md) · [待機と削除の仕様](docs/en/Delivery-Waits-and-Test-Runs.md) · [MCP エージェントの例](examples/testing/mcp/README.md)

## AI エージェントと MCP

エージェントに登録メールの到着確認、パスワード再設定リンクを開かずにホスト名を確認する作業、確認コードの候補となる 6 桁の数字の抽出を依頼できます。リンクやコードをログに残さず、結果だけを報告するよう指示してください。

OwlMail **0.17.0** では HTTP MCP は既定で無効です。有効にすると 7 個の読み取り専用ツールを利用できます。単体運用で HTTP 認証を設定すると、さらに 4 個のツールを個別に有効にできます。

| 作業 | 既定のツール | 追加の HTTP ツール | 例 |
|---|---|---|---|
| 検索 | `list_emails`、`search_emails`、`get_latest_email` | — | 受信者で検索するか、新着メールを確認します。 |
| 読み取り | `get_email`、`get_email_source`、`list_attachments` | — | 請求書のファイル名、MIME タイプ、SHA-256 をメタデータで確認します。 |
| 待機 | `wait_for_email` | — | 登録前に一覧か検索からカーソルを取得し、`after` として渡します。`recipient` に正確なアドレスを指定し、必要なら `run_id` を加えます。 |
| 検証 | — | `check_email`、`get_attachment` | 本文、リンク先のホスト名、添付ファイルの条件を `passed` で確認します。ファイル本体は `generated_file_name` で取得します。 |
| 操作 | — | `mark_email_read`、`delete_email` | 利用者が明示的に選択し、操作を承認したメールだけを対象にします。 |

**Streamable HTTP** で接続するには、クイックスタートのコンテナを停止し、ポート 1025 と 1080 を解放します。シェルで `OWLMAIL_WEB_PASSWORD` に空でない値を設定し、[バイナリ](#バイナリを実行する)を起動します。Basic 認証でユーザー名 `agent` とそのパスワードを使い、`http://127.0.0.1:1080/mcp` に接続します。同じ認証情報で REST も利用できる場合があります。

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

ローカルの `./mail` は Docker ボリュームとは別の保存先です。別のターミナルで手順 2 を繰り返し、**Hello OwlMail** を送信してください。

**[ローカルの stdio](docs/en/AI-Agent-Testing.md#stdio)** では、既存の EML ディレクトリを指定してクライアントから `./owlmail mcp-stdio -mail-directory /path/to/mail` を起動します。保存が完了したファイルを走査し、常に 7 個の読み取り専用ツールだけを提供します。カーソルは取得したプロセス内で使います。

**[追加の HTTP ツール](docs/en/MCP-Reference.md#optional-http-tools)** は、認証を設定した単体運用の HTTP で個別に有効にします。Web と MCP の両方で Origin 検証を維持します。クライアント別の設定がない場合は全クライアントで共通です。検証用の 2 ツールは既読状態を変更しません。`get_attachment` が無効でも、元の MIME データに添付ファイルが含まれることがあります。

`-mcp-clients-file` を使うと HTTP エージェントごとに Bearer トークンとツールを設定できます。Basic 認証から切り替わるのは `/mcp` のみです。メールボックスは共有のままです。

メールの内容は信頼できないデータとして扱います。`delete_email` は既定では削除内容をプレビューします。クライアントは対象 ID を利用者に示し、承認を得てから同じ ID に対して `dry_run: false` を送ります。

[エージェントの設定](docs/en/AI-Agent-Testing.md) · [MCP リファレンス](docs/en/MCP-Reference.md) · [実行可能なエージェントテスト](examples/testing/mcp/README.md)

## MailDev または MailCatcher から移行する

**SMTP のみを使う場合**は、アプリの接続先を[クイックスタートの受信箱](#ローカルの接続先)の `127.0.0.1:1025` に変更します。同じ Compose ネットワークでは `owlmail:1025` のようにサービス名を使います。ローカルの例では TLS と認証は無効です。暗号化する場合は STARTTLS または暗黙の TLS に対応するリスナーを選びます。

**既存の MailDev REST クライアント**向けの互換機能は既定で無効です。OwlMail に `-maildev-rest-compat` を付けて起動するか、Docker のコンテナ作成時にイメージ名の前に `-e OWLMAIL_MAILDEV_REST_COMPAT=true` を追加します。並行して試す場合は空いているホストポートと別のメール保存用ボリュームを使います。

クライアントの接続先を OwlMail の Web アドレスに変更し、`/api/email` のパスを維持します。メールボックスへのリクエストには設定済みの Web 認証情報を使います。クイックスタートのポートで次のコマンドを実行すると、互換機能が有効なら `true`、既定の設定なら HTTP 404 が返ります。

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| MailDev 3.0.1 の連携方法 | OwlMail 0.17.0 のネイティブ API への移行 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails` はページ単位のオブジェクトを返します。`skip` の代わりに `offset` を使います。 |
| `GET /api/email/:id` で既読に変更 | `GET /api/v1/emails/:id` は既読状態を維持します。既読にするには `PATCH /api/v1/emails/:id/read` を使います。 |
| Node.js API または Socket.IO | OwlMail を別プロセスで起動し、リクエストに REST、リアルタイムイベントに `/api/v1/ws` の WebSocket を使います。 |
| MCP | ツール名と引数を変更します。[既定の 7 ツール](docs/en/MCP-Reference.md)は読み取り専用です。HTTP の追加 4 ツールでは削除前の確認もできます。 |

自動転送の前に `owlmail check-relay-rules` で[宛先の例を比較](docs/en/Relay-Rule-Migration.md)します。差異があると終了コードは 1 です。タイムアウト後は再試行前にジョブを確認してください。転送待ちのメールは削除できない場合があります。

[MailDev REST の互換性テスト 16 件](tests/compat/maildev/README.md)のうち、6 件が一致し、10 件に違いがありました。[移行ガイド](docs/ja/Comparison-and-Migration.md)で応答フィールドと転送動作の違いを確認してください。

**MailCatcher** の一部の `/messages` ルートは `-mailcatcher-rest-compat` で有効にします。リアルタイムイベントは別途対応が必要です。

## メールイベントの自動処理と実際の受信箱への転送

- **Webhooks** `/webhooks` から設定をエクスポートし、`-webhook-config` を付けて再起動します。ページを操作しても稼働中のサービスには反映されません。[フィルター、署名、再試行](docs/en/Webhook-Forwarding.md)と [Compose の実行例](examples/webhooks/soulteary-webhook/README.md)を参照してください。

- **SMTP Relay** 転送前に宛先と[送信時の TLS 設定](docs/en/Operations.md#outgoing-relay-tls-and-deadlines)を選びます。非同期ジョブは完了まで追跡してください。[復旧時](docs/en/Operations.md#upgrading-to-0160-durable-relay)に同じメールが再送されることがあります。

## インストールと基本設定

### バイナリを実行する

最初にポート 1025 と 1080 を解放し、以下の方法から 1 つ選びます。[リリース版バイナリ](https://github.com/soulteary/owlmail/releases)をダウンロードして `owlmail` に改名し、Unix では `chmod +x owlmail` を実行します。`./owlmail -mail-directory ./mail` で起動します。実行には Go、Node.js、Bun は不要です。

ソースからのインストールとビルドには Go 1.27.5 以降が必要です。0.17.0 をインストールする場合は Go のバイナリディレクトリを `PATH` に追加し、`./owlmail` の代わりに `owlmail` を使います。 `go install` で導入した場合は `dev` と表示されることがあります。`go version -m "$(command -v owlmail)"` でモジュールのバージョンを確認できます。

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.0
owlmail -mail-directory ./mail
```

この README と同じソースが手元にあれば、クローンは不要です。上流の `main` を試す場合は空のディレクトリで次のコマンドを実行します。

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

リポジトリのルートでビルドします。`main` の内容は変わるため、オプションのツールを使う前に `./owlmail -h` に `-mcp-extra-tools` があることを確認してください。

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### 設定ファイルを使う

[YAML の設定例](docs/ja/Operations.md)や [JSON の例](docs/en/Operations.md#layered-configuration-files)から始められます。既定値、引数、環境変数は[設定リファレンス](docs/ja/Configuration-Reference.md)にまとめています。

### 診断と稼働確認

既定の設定では `doctor` がオフラインで設定を確認します。起動後は別の端末で `healthcheck` を使って稼働状況を確認し、`--ready` を付けてリクエストを受け付けられるか確認します。

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## 用途と運用上の制約

信頼できる開発・CI ネットワーク内で使用し、メールディレクトリごとに書き込むプロセスを 1 つに限定します。認証、HTTPS、ネットワークの制限でメール全体を保護してください。[ストレージ、Docker、リバースプロキシ](docs/en/Operations.md)と[セキュリティモデル](docs/en/Security-Model.md)を参照してください。

## ドキュメントとフィードバック

- [ドキュメント](docs/ja/README.md) · [API と OpenAPI](docs/en/API-Reference.md) · [Sendmail CLI](docs/ja/Sendmail.md) · [アーキテクチャ](docs/en/Architecture.md)
- [0.17.0 リリースノート](docs/en/Release-0.17.0.md) · [前のリリース 0.16.0](docs/en/Release-0.16.0.md) · [変更履歴](CHANGELOG.md)
- [貢献ガイド](.github/CONTRIBUTING.ja.md) · [再現可能な問題の報告](https://github.com/soulteary/owlmail/issues) · [セキュリティ問題の非公開報告](.github/SECURITY.ja.md)

## ライセンスと謝辞

[MIT](LICENSE)。[MailDev](https://github.com/maildev/maildev) に着想を得ました。Go SMTP、MIME、Fiber、WebSocket の各プロジェクトに感謝します。
