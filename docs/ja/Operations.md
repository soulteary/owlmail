# OwlMail の設定例

[設定リファレンス](Configuration-Reference.md) · [運用ガイド全文（英語）](../en/Operations.md)

各例は個別に実行します。先に OwlMail のバイナリを用意し、ポート 1025 と 1080 が空いていることを確認してください。証明書と秘密鍵のパスはテスト環境のものに置き換えてください。

## ローカルでの起動と永続化

コンテナ内では SMTP と Web がすべてのインターフェースで待ち受けます。[クイックスタート](../../README.ja.md)のようにホスト側で `-p 127.0.0.1:1025:1025` と `-p 127.0.0.1:1080:1080` を指定し、認証のない受信箱の公開を防ぎます。

テスト用の新しいディレクトリで次の例を `owlmail.yaml` に保存します。起動時にも 7 日を過ぎたメールが削除されるため、空のメールボックスを使ってください。書き込むプロセスは 1 つに限定します。

```yaml
smtp: 1025
web: 1080
mail-directory: ./mail
mail-retention-days: 7
```

```bash
./owlmail doctor -config ./owlmail.yaml
./owlmail -config ./owlmail.yaml
```

## Web の HTTPS

```bash
./owlmail \
  -https \
  -https-cert /path/to/cert.pem \
  -https-key /path/to/key.pem \
  -web 1080
```

## 受信 SMTP 認証モード

`-smtp-user` と `-smtp-password` をどちらも設定しない場合、既定の **NO AUTH** モードになります。未認証の配送に加え、SMTP 設定を必須とするアプリの
ために任意の PLAIN/LOGIN 認証情報も受け入れます。両方を設定すると SMTP AUTH
が必須になります。片方だけの設定は NO AUTH に戻らず、起動エラーになります。

認証情報を平文接続で送信させない場合は、SMTP TLS とともに
`-smtp-auth-require-tls`（または `OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true`）を
有効にします。平文 SMTP では PLAIN/LOGIN を通知せず、受け付けませんが、
STARTTLS 後および SMTPS では AUTH を利用できます。NO AUTH モードの匿名配送は
変わりません。有効かつ利用可能な SMTP TLS 設定がない場合、このオプションを
有効にすると起動に失敗します。

> [!WARNING]
> NO AUTH は意図的にアクセス制御を提供しません。開発互換性のため
> PLAIN/LOGIN は TLS なしでも使用できるため、実際の認証情報を使う前に TLS を
> 有効化し、SMTP リスナーを分離してください。

### STARTTLS と SMTPS

```bash
./owlmail \
  -tls \
  -tls-cert /path/to/cert.pem \
  -tls-key /path/to/key.pem \
  -smtps-port 0 \
  -smtp 1025
```

この例ではポート 1025 で STARTTLS を使い、`-smtps-port 0` で追加の SMTPS リスナーを無効にします。暗黙の TLS の既定ポートは 465 です。権限が足りない場合は、より大きなポート番号を選んでください。指定のポートを確保できない場合は起動に失敗します。

## テスト用 SMTP サーバーへの転送

どちらの例でも `smtp.example.test` を STARTTLS 対応のテスト用サーバーに置き換えてください。認証が必要な場合は、環境変数 `OWLMAIL_OUTGOING_USER` と `OWLMAIL_OUTGOING_PASSWORD` を設定してください。

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls
```

`starttls` は STARTTLS が通知されない場合や TLS／証明書検証の失敗時に
終了し、平文へ降格しません。`smtps` は接続開始時から TLS を使用し、
`plain` モードでは AUTH を許可しません。

### 自動転送

`relay-rules.json` に次の内容を保存します。`qa@example.test` はテスト用に管理しているアドレスに置き換えます。`-auto-relay-addr` で固定の転送先を指定すると、宛先の絞り込みを行わずに転送されます。この例では固定の転送先を設定しないでください。

```json
[
  { "allow": "qa@example.test" }
]
```

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls \
  -auto-relay \
  -auto-relay-rules relay-rules.json
```
