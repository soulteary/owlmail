# OwlMail × MailDev × MailCatcher × Mailpit: guida a funzionalità, API e migrazione

[English](../en/Comparison-and-Migration.md) · [简体中文](../zh-CN/Comparison-and-Migration.md)

Per i test paralleli OwlMail offre un cursore di consegna, `X-OwlMail-Run-ID`,
controlli sul contenuto e pulizia per singola esecuzione. Il controllo dei link
confronta i nomi host senza aprire gli URL. MailDev si integra direttamente in Node.js.
MailCatcher offre `catchmail` e Mailpit supporta POP3 ed etichette.

**Sorgenti e date di verifica** · [Versioni](../comparison-baselines.json)

- [OwlMail 0.15.6](https://github.com/soulteary/owlmail/tree/2701dd8c19bf2771d33e14cdb8fc15f62b465beb) · 2026-12-26
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-26
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

A dicembre sono state riesaminate solo le versioni pubblicate di [OwlMail](https://github.com/soulteary/owlmail/releases/tag/v0.15.6)
e [MailDev](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1). La correzione [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) delle variabili del certificato
e della chiave TLS in ingresso è successiva al rilascio di MailDev.

Entrambi supportano MCP via Streamable HTTP e stdio. OwlMail offre 7 strumenti di sola
lettura, tra cui `wait_for_email`. La modalità `multiuser` rimane bloccata.
I 5 strumenti di MailDev permettono anche di eliminare un messaggio e scaricare allegati.

Con `-maildev-rest-compat` il codice copre 16 combinazioni di metodo HTTP e percorso.
Il [test delle due versioni](../../tests/compat/maildev/README.md) ha rilevato 6 risultati uguali e 10 diversi. La lettura di `/api/email/:id` segna il
messaggio come letto, `/api/v1/emails/:id` ne conserva lo stato. Adattare il client
Socket.IO a WebSocket. MailDev segue l’ordine del file, OwlMail applica `deny` prima
di `allow`. Controllare i destinatari prima di inoltrare. Manca uno strato di compatibilità per Mailpit.
