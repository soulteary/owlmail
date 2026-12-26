# OwlMail × MailDev × MailCatcher × Mailpit : guide des fonctionnalités, de l'API et de la migration

[English](../en/Comparison-and-Migration.md) · [简体中文](../zh-CN/Comparison-and-Migration.md)

Pour les tests en parallèle, OwlMail propose un curseur de livraison,
`X-OwlMail-Run-ID`, des assertions et un nettoyage par exécution. La vérification
des liens compare les noms d’hôtes sans ouvrir les URL. MailDev s’intègre
directement à Node.js. MailCatcher fournit `catchmail` et Mailpit propose POP3 et des étiquettes.

**Sources et dates de vérification** · [Versions](../comparison-baselines.json)

- [OwlMail 0.15.6](https://github.com/soulteary/owlmail/tree/2701dd8c19bf2771d33e14cdb8fc15f62b465beb) · 2026-12-26
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-26
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

Seules les versions publiées d’[OwlMail](https://github.com/soulteary/owlmail/releases/tag/v0.15.6) et de [MailDev](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1) ont été
réexaminées en décembre. Le correctif [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) pour les variables du
certificat et de la clé TLS entrants est postérieur à la publication de MailDev.

Les deux projets proposent MCP via Streamable HTTP et stdio. OwlMail offre
7 outils en lecture seule, dont `wait_for_email`. Le mode `multiuser` reste bloqué.
Les 5 outils de MailDev permettent aussi de supprimer un message et de télécharger une pièce jointe.

Avec `-maildev-rest-compat`, le code couvre 16 couples méthode HTTP et chemin.
Le [test des deux versions](../../tests/compat/maildev/README.md) a donné 6 résultats identiques et 10 différents. La lecture de `/api/email/:id` marque
le message comme lu. `/api/v1/emails/:id` préserve son état. Adaptez le client
Socket.IO au protocole WebSocket. MailDev respecte l’ordre du fichier, OwlMail
applique `deny` avant `allow`. Vérifiez les destinataires avant tout transfert.
Il n’existe aucune couche de compatibilité avec Mailpit.
