# OwlMail × MailDev × MailCatcher × Mailpit: Funktions-, API- und Migrationsleitfaden

[English](../en/Comparison-and-Migration.md) · [简体中文](../zh-CN/Comparison-and-Migration.md)

Für parallele Tests bietet OwlMail einen Zustellcursor, `X-OwlMail-Run-ID`,
Prüfungen des Inhalts und eine gezielte Bereinigung. Die Prüfung der Linkziele
vergleicht Hostnamen, ohne die URLs aufzurufen. MailDev lässt sich direkt
in Node.js einbetten. MailCatcher bietet `catchmail`, Mailpit POP3 und Tags.

**Geprüfte Quellen und Datum** · [Versionsliste](../comparison-baselines.json)

- [OwlMail 0.17.0](../../VERSION) · 2026-12-27
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-27
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

Der Vergleich nutzt einen [lokalen OwlMail-Build](../../tests/compat/maildev/source_id.py) und die [npm-Version von MailDev](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1).
Die Korrektur der Umgebungsvariablen für eingehende TLS-Zertifikate und Schlüssel
folgte in [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) nach der Veröffentlichung.

Beide unterstützen MCP über Streamable HTTP und stdio. OwlMail bietet 7 reine Lesewerkzeuge,
darunter `wait_for_email`. Der Modus `multiuser` bleibt gesperrt. Die 5 Werkzeuge
von MailDev erlauben auch das Löschen und den Download von Anhängen.
Über HTTP kann OwlMail mit `-mcp-extra-tools` vier weitere Werkzeuge freigeben.
Mit `-mcp-clients-file` erhält jeder Agent ein eigenes Bearer-Token und eine Liste
erlaubter Werkzeuge. Alle nutzen dasselbe Postfach.

Im [MCP-Vergleich](../../tests/compat/maildev/README.md#mcp-comparison) markierte nur MailDev über stdio die Nachricht beim Abruf als gelesen. Bei einer Löschanfrage nur mit ID löschte MailDev über HTTP sofort, OwlMail zeigte eine Vorschau.

Mit `-maildev-rest-compat` deckt OwlMail laut Quellcode 16 Kombinationen aus
HTTP-Methode und Pfad ab. Im [Vergleichstest](../../tests/compat/maildev/README.md) stimmten 6 Fälle überein, bei 10 gab es Unterschiede. Der Abruf von
`/api/email/:id` markiert die Nachricht als gelesen, `/api/v1/emails/:id` erhält den Lesestatus.
Für Socket.IO muss der Client auf WebSocket umgestellt werden. MailDev wertet Regeln
in Dateireihenfolge aus, OwlMail prüft `deny` vor `allow`. Kontrollieren Sie die Empfänger
vor dem Weiterleiten. Für Mailpit gibt es keine Kompatibilitätsschicht.

Prüfen Sie vor der Weiterleitung die Empfänger mit [`owlmail check-relay-rules`](../en/Relay-Rule-Migration.md).
Nach 30 Sekunden kann HTTP 500 mit `X-OwlMail-Relay-Result: unconfirmed` auftreten.
Fragen Sie den Auftrag unter `Location` ab. Wiederholen Sie die Anfrage nicht automatisch.
Prüfen Sie bei `failed` vor einem neuen Versuch die Empfangsprotokolle. Bei HTTP 409
mit `source_protected` warten Sie auf die Freigabe und prüfen vor dem Löschen die Liste erneut.
