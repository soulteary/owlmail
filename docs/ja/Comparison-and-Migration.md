# OwlMail × MailDev × MailCatcher × Mailpit: 機能・API・移行ガイド

[English](../en/Comparison-and-Migration.md) · [简体中文](../zh-CN/Comparison-and-Migration.md)

並列テストでは、OwlMail の配信カーソルと `X-OwlMail-Run-ID` を使って、実行ごとに受信を待ち、内容を検証して削除できます。
リンク検証はホスト名を照合するだけで、URL にはアクセスしません。MailDev は Node.js に直接組み込めます。
MailCatcher には `catchmail` があり、Mailpit は POP3 とタグをサポートします。

**確認したソースと確認日** · [バージョン一覧](../comparison-baselines.json)

- [OwlMail 0.17.1](../../VERSION) · 2026-12-30
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-30
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

[ローカルでビルドした OwlMail](../../tests/compat/maildev/source_id.py) と [MailDev の npm パッケージ](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1) を比較しました。
MailDev の受信 TLS 証明書と秘密鍵の環境変数に関する修正 [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) はリリース後の変更です。

両者とも Streamable HTTP と stdio で MCP を利用できます。OwlMail は `wait_for_email` を含む
7 個の読み取り専用ツールを提供し、`multiuser` モードでの起動は無効です。
MailDev の 5 個のツールにはメール削除と添付ファイルのダウンロードが含まれます。
HTTP では `-mcp-extra-tools` で 4 個の追加ツールを個別に有効化できます。
`-mcp-clients-file` で Agent ごとに Bearer トークンと許可ツールを指定します。受信箱は共通です。

[MCP の比較テスト](../../tests/compat/maildev/README.md#mcp-comparison)では、詳細取得で既読にしたのは MailDev の stdio だけでした。HTTP の削除ツールに ID だけを渡すと、MailDev は削除し、OwlMail はプレビューを返しました。

`-maildev-rest-compat` を有効にすると、HTTP メソッドとパスの 16 組がソース上で対応します。
[両サービスの動作比較](../../tests/compat/maildev/README.md)では、6 件が一致し、10 件に違いがありました。`/api/email/:id` は既読にしますが、`/api/v1/emails/:id` は既読状態を維持します。
Socket.IO クライアントは標準 WebSocket に移行してください。転送ルールは MailDev がファイル順、OwlMail が
`deny`、`allow` の順に適用します。転送先を事前に確認してください。Mailpit 互換 API はありません。

転送前に [`owlmail check-relay-rules`](../en/Relay-Rule-Migration.md) で宛先を検証してください。
30 秒後に HTTP 500 と `X-OwlMail-Relay-Result: unconfirmed` が返ったら、
自動再送せず `Location` でジョブを確認します。`failed` なら受信側の記録を確認してから再試行します。
削除時に 409 と `source_protected` が返ったら、保護が解除されるまで待ち、一覧を再取得してください。

## MailDev からの移行で確認すること

[設定リファレンス](Configuration-Reference.md)にある `MAILDEV_*` の別名は、対応する `OWLMAIL_*` より優先されます。既存の環境変数を確認し、[互換機能を有効にしたテスト用インスタンス](../../README.ja.md#maildev-または-mailcatcher-から移行する)で、新旧の一覧を比較してください。

```bash
curl --fail --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/email/summary
curl --fail --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/v1/emails/preview
```

- **一覧**　互換 API の `items` はネイティブ API では `previews` です。テストでは件数と並び順が一致しても、空の表示名やタイムスタンプの小数部の扱いが異なりました。
- **添付ファイル**　同名のファイルは生成されたファイル名で区別します。HTML 内の画像は、埋め込みデータと添付ファイルへのパスの違いも確認してください。
- **転送**　応答が遅い場合、互換 API が HTTP 500 を返した後に転送が成功することがあります。再試行の前にジョブの結果を確認します。ネイティブ API はジョブを受け付けると HTTP 202 を返します。

[全ルートの対応表（英語）](../en/Comparison-and-Migration.md#maildev-migration) · [比較テストの記録](../../tests/compat/maildev/expected.json)
