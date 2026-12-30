# OwlMail 設定リファレンス

[日本語で始める](../../README.ja.md) · [English](../en/Configuration-Reference.md) · [한국어](../ko/Configuration-Reference.md)

[0.17.1](../en/Release-0.17.1.md) の単体運用を基準に、追加の MCP ツールと実験用の項目を別表にまとめています。既定値の `-` は未設定を示します。

## 設定の優先順位

コマンドライン引数、表に記載した MailDev の環境変数、OwlMail の環境変数、設定ファイル、既定値の順に優先します。YAML または JSON のキーは引数から先頭の `-` を除いた名前です。[設定例と認証の手順](Operations.md)も参照してください。

`-smtp 0` と `-web 0` を指定すると OS がポートを割り当てます。`-smtps-port 0` は SMTPS を無効にします。[実際のアドレスの確認とヘルスチェック](../en/Operations.md#os-selected-ports-for-parallel-tests)を参照してください。

## 単体運用の引数と環境変数

| 引数 | 環境変数 | 既定値 | 説明 |
|---|---|---|---|
| `-smtp` | `MAILDEV_SMTP_PORT` / `OWLMAIL_SMTP_PORT` | 1025 | SMTP の待ち受けポート。`0` で OS が自動割り当て |
| `-ip` | `MAILDEV_IP` / `OWLMAIL_SMTP_HOST` | localhost | SMTP の待ち受けアドレス |
| `-smtp-max-message-mb` | `OWLMAIL_SMTP_MAX_MESSAGE_MB` | 100 | 受信メッセージの最大サイズ（MiB） |
| `-smtp-max-concurrency` | `OWLMAIL_SMTP_MAX_CONCURRENCY` | 8 | SMTP・STARTTLS・SMTPS 全体でのプロセス単位の同時 DATA トランザクション数。`0` は無制限。上限時は再試行可能な `451 4.3.2` を返す |
| `-smtp-read-timeout` | `OWLMAIL_SMTP_READ_TIMEOUT` | 10s | SMTP コマンドおよび DATA の読み取りタイムアウト |
| `-smtp-write-timeout` | `OWLMAIL_SMTP_WRITE_TIMEOUT` | 10s | SMTP 応答の書き込みタイムアウト |
| `-smtp-max-recipients` | `OWLMAIL_SMTP_MAX_RECIPIENTS` | 50 | 1 メッセージあたりの最大受信者数 |
| `-disable-web` | `OWLMAIL_DISABLE_WEB` | false | HTTP リスナーを起動せず SMTP のみ実行 |
| `-web` | `MAILDEV_WEB_PORT` / `OWLMAIL_WEB_PORT` | 1080 | Web UI と API の待ち受けポート。`0` で OS が自動割り当て |
| `-web-ip` | `MAILDEV_WEB_IP` / `OWLMAIL_WEB_HOST` | localhost | Web UI と API の待ち受けアドレス |
| `-web-external-url` | `OWLMAIL_WEB_EXTERNAL_URL` | - | 生成するメール深層リンク用のブラウザー公開 HTTP(S) origin。プロキシのサブパスは `-base-pathname` で別途設定 |
| `-web-allowed-origins` | `OWLMAIL_WEB_ALLOWED_ORIGINS` | - | OwlMail 自身のオリジンに加えて Web UI と REST API で受け入れるブラウザーオリジン。`*` はオリジン検証を無効化 |
| `-base-pathname` | `MAILDEV_BASE_PATHNAME` / `OWLMAIL_BASE_PATHNAME` | - | `/owlmail` などの URL パス接頭辞。既定はルートパス |
| `-maildev-rest-compat` | `OWLMAIL_MAILDEV_REST_COMPAT` | false | MailDev 互換の REST API（`/api`）を有効化。Socket.IO には非対応 |
| `-metrics-enabled` | `OWLMAIL_METRICS_ENABLED` | false | ベースパス配下の `/metrics` で Prometheus メトリクスを公開。Web Basic Auth 設定時は同じ認証で保護 |
| `-mcp-enabled` | `OWLMAIL_MCP_ENABLED` | false | `/mcp` で MCP Streamable HTTP を有効化。既定は読み取り専用です。 |
| `-mcp-session-timeout` | `OWLMAIL_MCP_SESSION_TIMEOUT` | 30m | 旧プロトコルのアイドルセッションを閉じるまでの時間。配信待機時間の上限にも適用 |
| `-mcp-shutdown-timeout` | `OWLMAIL_MCP_SHUTDOWN_TIMEOUT` | 5s | シャットダウン時に MCP セッションを終了する期限 |
| `-mcp-allowed-origins` | `OWLMAIL_MCP_ALLOWED_ORIGINS` | - | OwlMail 自身のオリジンに加えて `/mcp` で受け入れるブラウザーオリジン。`*` はオリジン検証を無効化 |
| `-mail-directory` | `MAILDEV_MAIL_DIRECTORY` / `OWLMAIL_MAIL_DIR` | - | メールの保存先ディレクトリ |
| `-mail-retention-days` | `OWLMAIL_MAIL_RETENTION_DAYS` | 0 | メールの保存日数。`0` は無制限。 |
| `-mail-max-messages` | `OWLMAIL_MAIL_MAX_MESSAGES` | 0 | メールの最大保存件数。`0` は無制限。 |
| `-mail-max-disk-mb` | `OWLMAIL_MAIL_MAX_DISK_MB` | 0 | メールボックスの最大容量（MiB）。`0` は無制限。 |
| `-mail-cleanup-interval` | `OWLMAIL_MAIL_CLEANUP_INTERVAL` | 1h | 保存期限や容量の超過を確認してメールを整理する間隔 |
| `-mail-index-path` | `OWLMAIL_MAIL_INDEX_PATH` | - | 再構築可能な SQLite メールボックス索引の任意パス。EML ファイルが引き続き正本 |
| `-s3-enabled` | `OWLMAIL_S3_ENABLED` | false | デコード済み添付ファイルを S3 互換ストレージに保存 |
| `-s3-endpoint` | `OWLMAIL_S3_ENDPOINT` | - | カスタム S3 エンドポイント。空の場合は AWS S3 |
| `-s3-region` | `OWLMAIL_S3_REGION` | us-east-1 | S3 リージョン |
| `-s3-bucket` | `OWLMAIL_S3_BUCKET` | - | 添付ファイル用の既存バケット |
| `-s3-prefix` | `OWLMAIL_S3_PREFIX` | owlmail/attachments | オブジェクトキープレフィックス |
| `-s3-access-key` | `OWLMAIL_S3_ACCESS_KEY` | - | 任意の静的アクセスキー |
| `-s3-secret-key` | `OWLMAIL_S3_SECRET_KEY` | - | 任意の静的シークレットキー |
| `-s3-session-token` | `OWLMAIL_S3_SESSION_TOKEN` | - | 任意のセッショントークン |
| `-s3-use-path-style` | `OWLMAIL_S3_USE_PATH_STYLE` | false | パス形式のバケットアドレスを使用 |
| `-s3-startup-check` | `OWLMAIL_S3_STARTUP_CHECK` | false | 最初の読み取り専用 S3 バケット確認に失敗した場合は起動を中止 |
| `-s3-health-check-interval` | `OWLMAIL_S3_HEALTH_CHECK_INTERVAL` | 30s | バックグラウンド S3 readiness 確認間隔 |
| `-s3-health-check-timeout` | `OWLMAIL_S3_HEALTH_CHECK_TIMEOUT` | 5s | 各 S3 readiness 確認のタイムアウト |
| `-web-user` | `MAILDEV_WEB_USER` / `OWLMAIL_WEB_USER` | - | HTTP Basic 認証のユーザー名 |
| `-web-password` | `MAILDEV_WEB_PASS` / `OWLMAIL_WEB_PASSWORD` | - | HTTP Basic 認証のパスワード |
| `-https` | `MAILDEV_HTTPS` / `OWLMAIL_HTTPS_ENABLED` | false | HTTPS を有効化 |
| `-https-cert` | `MAILDEV_HTTPS_CERT` / `OWLMAIL_HTTPS_CERT` | - | HTTPS の証明書ファイル |
| `-https-key` | `MAILDEV_HTTPS_KEY` / `OWLMAIL_HTTPS_KEY` | - | HTTPS の秘密鍵ファイル |
| `-outgoing-host` | `MAILDEV_OUTGOING_HOST` / `OWLMAIL_OUTGOING_HOST` | - | 転送先 SMTP サーバーのホスト名 |
| `-outgoing-port` | `MAILDEV_OUTGOING_PORT` / `OWLMAIL_OUTGOING_PORT` | 587 | 転送先 SMTP サーバーのポート |
| `-outgoing-user` | `MAILDEV_OUTGOING_USER` / `OWLMAIL_OUTGOING_USER` | - | 転送先 SMTP サーバーの認証ユーザー名 |
| `-outgoing-pass` | `MAILDEV_OUTGOING_PASS` / `OWLMAIL_OUTGOING_PASSWORD` | - | 転送先 SMTP サーバーの認証パスワード |
| `-outgoing-secure` | `MAILDEV_OUTGOING_SECURE` / `OWLMAIL_OUTGOING_SECURE` | false | MailDev 互換の暗黙 TLS/SMTPS エイリアス |
| `-outgoing-tls-mode` | `OWLMAIL_OUTGOING_TLS_MODE` | - | 未設定は `plain`、または必須 `starttls`／暗黙 `smtps` |
| `-outgoing-insecure-skip-verify` | `OWLMAIL_OUTGOING_INSECURE_SKIP_VERIFY` | false | 証明書・ホスト名検証を無効化（危険） |
| `-outgoing-connect-timeout` | `OWLMAIL_OUTGOING_CONNECT_TIMEOUT` | 10s | 接続／グリーティング期限 |
| `-outgoing-tls-handshake-timeout` | `OWLMAIL_OUTGOING_TLS_HANDSHAKE_TIMEOUT` | 10s | TLS ハンドシェイク期限 |
| `-outgoing-auth-timeout` | `OWLMAIL_OUTGOING_AUTH_TIMEOUT` | 10s | AUTH 期限 |
| `-outgoing-envelope-timeout` | `OWLMAIL_OUTGOING_ENVELOPE_TIMEOUT` | 10s | MAIL/RCPT 期限 |
| `-outgoing-data-timeout` | `OWLMAIL_OUTGOING_DATA_TIMEOUT` | 30s | DATA 期限 |
| `-outgoing-quit-timeout` | `OWLMAIL_OUTGOING_QUIT_TIMEOUT` | 5s | QUIT 期限 |
| `-auto-relay` | `MAILDEV_AUTO_RELAY` / `OWLMAIL_AUTO_RELAY` | false | SMTP による自動転送を有効化 |
| `-auto-relay-addr` | `MAILDEV_AUTO_RELAY_ADDR` / `OWLMAIL_AUTO_RELAY_ADDR` | - | 自動転送先のメールアドレス |
| `-auto-relay-rules` | `MAILDEV_AUTO_RELAY_RULES` / `OWLMAIL_AUTO_RELAY_RULES` | - | 自動転送ルールの JSON ファイル |
| `-webhook-config` | `OWLMAIL_WEBHOOK_CONFIG` | - | Webhook 転送設定の JSON ファイル |
| `-webhook-max-concurrency` | `OWLMAIL_WEBHOOK_MAX_CONCURRENCY` | 8 | 同時 Webhook 配信数。`0` は上限なし |
| `-webhook-redis-url` | `OWLMAIL_WEBHOOK_REDIS_URL` | - | Webhook 配信を永続化する Redis の URL |
| `-webhook-redis-prefix` | `OWLMAIL_WEBHOOK_REDIS_PREFIX` | owlmail:webhooks | Redis Streams のキーの接頭辞 |
| `-webhook-shutdown-timeout` | `OWLMAIL_WEBHOOK_SHUTDOWN_TIMEOUT` | 15s | 終了時に Webhook 配信の完了を待つ時間 |
| `-smtp-user` | `MAILDEV_INCOMING_USER` / `OWLMAIL_SMTP_USER` | - | 受信 SMTP ユーザー名。パスワードと同時設定すると AUTH を必須化 |
| `-smtp-password` | `MAILDEV_INCOMING_PASS` / `OWLMAIL_SMTP_PASSWORD` | - | 受信 SMTP パスワード。ユーザー名と同時設定すると AUTH を必須化 |
| `-smtp-auth-require-tls` | `OWLMAIL_SMTP_AUTH_REQUIRE_TLS` | false | TLS 確立前の PLAIN/LOGIN を拒否。SMTP TLS の有効化が必要 |
| `-tls` | `MAILDEV_INCOMING_SECURE` / `OWLMAIL_TLS_ENABLED` | false | SMTP で STARTTLS を有効にし、設定に応じて SMTPS も起動 |
| `-tls-cert` | `MAILDEV_INCOMING_CERT` / `OWLMAIL_TLS_CERT` | - | SMTP TLS の証明書ファイル |
| `-tls-key` | `MAILDEV_INCOMING_KEY` / `OWLMAIL_TLS_KEY` | - | SMTP TLS の秘密鍵ファイル |
| `-smtps-port` | `OWLMAIL_SMTPS_PORT` | 465 | TLS 有効時の暗黙 TLS（SMTPS）リスナーのポート。`0` を指定すると SMTPS リスナーを起動しない |
| `-log-level` | `MAILDEV_VERBOSE` / `MAILDEV_SILENT` / `OWLMAIL_LOG_LEVEL` | normal | ログの出力レベル |
| `-mailcatcher-rest-compat` | `OWLMAIL_MAILCATCHER_REST_COMPAT` | false | オプションの MailCatcher REST 互換 API を有効化 |
| `-config` | `OWLMAIL_CONFIG_FILE` | - | 起動時に YAML または JSON を読み込む。CLI と環境変数を優先 |
| `-listen-info-file` | `OWLMAIL_LISTEN_INFO_FILE` | - | 実際の待ち受けアドレスを非公開の JSON ファイルにアトミックに書き込みます。インスタンスごとに異なるパスを指定してください。 |
| `-log-format` | `OWLMAIL_LOG_FORMAT` | console | ログの出力形式は `console` または `json` |
| `-use-uuid-for-email-id` | `OWLMAIL_USE_UUID_FOR_EMAIL_ID` | false | 新着メールの ID に、既定の 8 文字のランダム文字列に代えて UUID を使用 |

## Web 認証とリバースプロキシ

| 設定値 | 実際の認証情報 |
|---|---|
| どちらも未設定 | 認証は無効 |
| ユーザー名のみ | 指定したユーザー名と、暗号学的に安全な 32 文字の一時パスワード。起動時に一度だけ stderr に出力されます |
| パスワードのみ | ユーザー名 `admin` と指定したパスワード |
| 両方 | 指定したユーザー名とパスワード |

一時パスワードは起動のたびに変わります。標準エラーに出力できない場合は起動に失敗します。Basic Auth はローカル接続または HTTPS で使用してください。

リバースプロキシで TLS を終端する場合は `OWLMAIL_WEB_EXTERNAL_SCHEME` を `https` に設定します。公開オリジンは `-web-external-url`、サブパスは `-base-pathname` で指定します。

## HTTP MCP の追加ツール

単体運用の HTTP MCP で Web のユーザー名とパスワードを明示し、Web と MCP の両方で Origin 検証を有効にしてください。stdio は常に 7 個の読み取り専用ツールに限られます。

| 引数 | 環境変数 | 既定値 | 説明 |
|---|---|---|---|
| `-mcp-extra-tools` | `OWLMAIL_MCP_EXTRA_TOOLS` | - | 0.17.1 では、認証付き HTTP MCP で個別に有効にするツールをカンマ区切りで指定します。`get_attachment` と `check_email` は読み取り専用です。`mark_email_read` と `delete_email` はメールボックスを変更します。 |
| `-mcp-clients-file` | `OWLMAIL_MCP_CLIENTS_FILE` | - | `mcp-clients-file` を使うと HTTP エージェントごとに Bearer トークンとツールを設定できます。Basic 認証から切り替わるのは `/mcp` のみです。メールボックスは共有のままです。 |

`delete_email` は既定では削除内容をプレビューします。対象の ID を利用者に示し、明示的な承認を得た後に同じ ID と `dry_run: false` を指定します。[MCP の詳細](../en/MCP-Reference.md#optional-http-tools)

## 複数ユーザー用の予約設定

通常のバイナリは、`doctor` による設定確認を通過しても `-mode multiuser` での起動を拒否します。以下の項目は[隔離した検証用ビルド](../en/Multiuser-Candidate.md)向けです。MCP、互換 REST API、S3、Relay、Webhook はこのモードでは使えません。

検証用ビルドで値を `0` にすると、`-mail-max-messages` は全メールボックス合計で 100000 件、`-mail-max-disk-mb` は 10240 MiB が上限になります。上限を超える新着メールは拒否され、保存済みのメールは削除されません。

| 引数 | 環境変数 | 既定値 | 説明 |
|---|---|---|---|
| `-multiuser-max-pending` | `OWLMAIL_MULTIUSER_MAX_PENDING` | 1000 | 所有者が未確定のメールボックス数の上限 |
| `-multiuser-rcpt-per-minute` | `OWLMAIL_MULTIUSER_RCPT_PER_MINUTE` | 60 | SMTP RCPT による新規メールボックス作成の毎分上限 |
| `-multiuser-auth-per-minute` | `OWLMAIL_MULTIUSER_AUTH_PER_MINUTE` | 120 | SMTP AUTH 試行回数の毎分上限 |
| `-multiuser-max-messages` | `OWLMAIL_MULTIUSER_MAX_MESSAGES` | 10000 | メールボックスごとの保存件数の上限 |
| `-multiuser-max-disk-mb` | `OWLMAIL_MULTIUSER_MAX_DISK_MB` | 1024 | メールボックスごとの使用容量の上限（MiB） |
| `-pending-retention-days` | `OWLMAIL_PENDING_RETENTION_DAYS` | 7 | 所有者が未確定のメールボックスのメール保存日数 |
| `-pending-empty-retention-hours` | `OWLMAIL_PENDING_EMPTY_RETENTION_HOURS` | 24 | 所有者が未確定の空のメールボックスを保持する時間 |
| `-pending-cleanup-interval` | `OWLMAIL_PENDING_CLEANUP_INTERVAL` | 1h | 所有者が未確定のメールボックスを整理する間隔 |
| `-mode` | `OWLMAIL_MODE` | standalone | 通常版は `standalone` のみ。`multiuser` での起動は拒否 |
| `-identity-namespace` | `OWLMAIL_IDENTITY_NAMESPACE` | main | 認証元を区別する名前空間 |
| `-identity-trusted-proxies` | `OWLMAIL_IDENTITY_TRUSTED_PROXIES` | - | 認証ヘッダーの送信を許可するプロキシの範囲 |
| `-identity-subject-header` | `OWLMAIL_IDENTITY_SUBJECT_HEADER` | X-Auth-User | 利用者を識別する固定 ID のヘッダー名 |
| `-identity-email-header` | `OWLMAIL_IDENTITY_EMAIL_HEADER` | X-Auth-Email | メールアドレスを伝えるヘッダー名 |
| `-identity-verified-header` | `OWLMAIL_IDENTITY_VERIFIED_HEADER` | X-Auth-Email-Verified | メールアドレスの確認状態を伝えるヘッダー名 |
| `-claim-policy` | `OWLMAIL_CLAIM_POLICY` | - | アドレスの割り当て方法。`verified-email` または `explicit-history` |
| `-control-database` | `OWLMAIL_CONTROL_DATABASE` | - | 制御用データベースの絶対パス |
| `-system-smtp-accounts-file` | `OWLMAIL_SYSTEM_SMTP_ACCOUNTS_FILE` | - | システム用 SMTP アカウントファイルのパス |
| `-recipient-allowed-domains` | `OWLMAIL_RECIPIENT_ALLOWED_DOMAINS` | - | 受信を許可するメールアドレスのドメイン |
