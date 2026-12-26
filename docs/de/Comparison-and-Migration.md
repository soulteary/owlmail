# OwlMail × MailDev × MailCatcher × Mailpit: Funktions-, API- und Migrationsleitfaden

[English](../en/Comparison-and-Migration.md) · [简体中文](../zh-CN/Comparison-and-Migration.md)

Für parallele Tests bietet OwlMail einen Zustellcursor, `X-OwlMail-Run-ID`,
Prüfungen des Inhalts und eine gezielte Bereinigung. Die Prüfung der Linkziele
vergleicht Hostnamen, ohne die URLs aufzurufen. MailDev lässt sich direkt
in Node.js einbetten. MailCatcher bietet `catchmail`, Mailpit POP3 und Tags.

**Geprüfte Quellen und Datum** · [Versionsliste](../comparison-baselines.json)

- [OwlMail 0.15.6](https://github.com/soulteary/owlmail/tree/2701dd8c19bf2771d33e14cdb8fc15f62b465beb) · 2026-12-26
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-26
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

Im Dezember wurden nur [OwlMail](https://github.com/soulteary/owlmail/releases/tag/v0.15.6) und [MailDev](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1) neu geprüft.
Die Korrektur der Umgebungsvariablen für eingehende TLS-Zertifikate und Schlüssel
folgte in [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) nach der Veröffentlichung.

Beide unterstützen MCP über Streamable HTTP und stdio. OwlMail bietet 7 reine Lesewerkzeuge,
darunter `wait_for_email`. Der Modus `multiuser` bleibt gesperrt. Die 5 Werkzeuge
von MailDev erlauben auch das Löschen und den Download von Anhängen.

Mit `-maildev-rest-compat` deckt OwlMail laut Quellcode 16 Kombinationen aus
HTTP-Methode und Pfad ab. Im [Vergleichstest](../../tests/compat/maildev/README.md) stimmten 6 Fälle überein, bei 10 gab es Unterschiede. Der Abruf von
`/api/email/:id` markiert die Nachricht als gelesen, `/api/v1/emails/:id` erhält den Lesestatus.
Für Socket.IO muss der Client auf WebSocket umgestellt werden. MailDev wertet Regeln
in Dateireihenfolge aus, OwlMail prüft `deny` vor `allow`. Kontrollieren Sie die Empfänger
vor dem Weiterleiten. Für Mailpit gibt es keine Kompatibilitätsschicht.
