# セキュリティポリシー

## Languages / 语言 / Sprachen / Langues / Lingue / 言語 / 언어

[English](https://github.com/soulteary/owlmail/security/policy) | [简体中文](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.zh-CN.md) | [Deutsch](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.de.md) | [Français](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.fr.md) | [Italiano](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.it.md) | [日本語](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.ja.md) | [한국어](https://github.com/soulteary/owlmail/blob/main/.github/SECURITY.ko.md)

## サポートされているバージョン

現在、以下のバージョンに対してセキュリティアップデートを提供しています：

| バージョン | サポート |
|-----------|---------|
| 0.17.x | ✅ はい |
| 0.16.x | ✅ はい |
| 0.15.x | ✅ はい |
| 0.14.x (Alpha) | Preview; multiuser gate CLOSED |
| 0.13.x | ✅ はい |
| 0.12.x | ✅ はい |
| 0.11.x | ✅ はい |
| 0.10.x | ✅ はい |
| 0.9.x | ✅ はい |
| 0.8.x 以前 | ❌ いいえ |

## 脆弱性の報告

OwlMailのセキュリティを真剣に受け止めています。セキュリティの脆弱性を発見した場合は、公開イシューで報告**しないでください**。

### 報告方法

セキュリティの脆弱性は次の方法で報告してください：

1. **メール**: [security@owlmail.dev](mailto:security@owlmail.dev) に送信
   - 説明的な件名を使用してください
   - 脆弱性の詳細な説明を含めてください
   - 再現手順を提供してください（可能な場合）
   - 潜在的な影響を説明してください

2. **応答を待つ**: 48時間以内に受領確認をします

3. **プロセス**:
   - 脆弱性の深刻度を評価します
   - セキュリティ問題として確認された場合、以下を実行します：
     - 修正を開発します
     - セキュリティアドバイザリを準備します
     - パッチされたバージョンをリリースします
   - 進捗状況を更新し続けます

### 含めるべき内容

脆弱性をよりよく理解し修正するために、レポートに以下を含めてください：

- **脆弱性の種類**: 例：SQLインジェクション、XSS、権限昇格など
- **影響を受けるコンポーネント**: どの機能やコンポーネントが影響を受けるか
- **再現手順**: 脆弱性を再現する方法の詳細な手順
- **潜在的な影響**: 脆弱性がもたらす可能性のある結果
- **推奨される修正**（ある場合）

### バグバウンティ

現在、正式なバグバウンティプログラムはありませんが、セキュリティへの貢献を真剣に受け止め、適切に認識します（あなたの許可を得て）。

## セキュリティのベストプラクティス

### ユーザー向け

- **最新の状態を保つ**: OwlMailを最新バージョンに更新してください
- **ネットワークセキュリティ**: 本番環境でHTTPS/TLSを使用してください
- **アクセス制御**: 適切な認証と承認を設定してください
- **環境の分離**: 保護されていないインスタンスをパブリックネットワークに公開しないでください
- **機密情報**: コードや設定にパスワードやキーをハードコードしないでください

### HTML メールプレビューの分離

OwlMail は取得した HTML メールを信頼できないコンテンツとして扱います。サーバーで
能動的コンテンツを除去し、Web UI は sandbox 権限のない `srcdoc` iframe、
`referrerpolicy="no-referrer"`、厳格な CSP を使って表示します。

外部画像、フォント、スタイルシート、メディアは既定で遮断されます。**外部コンテンツを
読み込む**操作は現在のメールだけに適用され、送信者が指定したインフラへ接続して
IP アドレスや追跡 ID を漏らす可能性があります。CID 画像はローカル添付のままです。

### 開発者向け

- **依存関係の更新**: セキュリティパッチを取得するために依存関係を定期的に更新してください
- **コードレビュー**: すべてのコード変更を慎重にレビューしてください
- **セキュリティテスト**: 開発中にセキュリティテストを実行してください
- **最小権限**: 最小権限の原則に従ってください
- **入力検証**: 常にユーザー入力を検証し、サニタイズしてください

## 既知のセキュリティ問題

既知のセキュリティ問題は修正後に開示します。詳細については [Security Advisories](https://github.com/soulteary/owlmail/security/advisories) を確認してください。

## セキュリティアップデート

セキュリティアップデートは以下を通じてリリースされます：

- GitHub Releases
- Security Advisories
- プロジェクトドキュメントの更新

## 連絡先

- **セキュリティ問題**: [security@owlmail.dev](mailto:security@owlmail.dev)
- **一般的な問題**: [GitHub Issues](https://github.com/soulteary/owlmail/issues) に提出

## 謝辞

責任を持ってセキュリティ問題を報告するすべての研究者とユーザーに感謝します。あなたの貢献は、OwlMailを安全に保つために役立ちます。
