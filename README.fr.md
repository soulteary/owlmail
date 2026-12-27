# OwlMail

OwlMail est une plateforme auto-hébergée de test des e-mails et de vérification de leur livraison pour les développeurs, la CI et les agents IA.

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[Démarrage rapide](#démarrage-rapide) · [Adresses](#adresses-locales) · [Versions](#choisir-une-version) · [Navigateur](#vérifier-les-messages-dans-le-navigateur) · [Tests CI](#attendre-vérifier-et-nettoyer-en-ci) · [IA et MCP](#agents-ia-et-mcp) · [Migration MailDev](#migrer-depuis-maildev-ou-mailcatcher) · [Installation](#installation-et-configuration-courante) · [Documentation](#documentation-et-commentaires)

## Démarrage rapide

Utilisez Docker, Bash et curl 7.71+ avec prise en charge de SMTP. Cet exemple publie les deux ports uniquement sur la boucle locale et ne demande aucune identification.

### 1. Démarrer OwlMail

Vérifiez que les ports `1025` et `1080` de la machine hôte sont libres. Pour le premier essai, choisissez un nom de conteneur et un volume neufs.

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

Après le démarrage du conteneur, attendez que `/readyz` renvoie `HTTP 200` avant d’envoyer le courriel.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. Envoyer un message de test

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

### 3. Ouvrir la boîte de réception

Ouvrez [http://127.0.0.1:1080](http://127.0.0.1:1080) et sélectionnez **Hello OwlMail**. Le message adressé à `developer@example.test` doit contenir `Your test code is 123456.`

### Adresses locales

| Service | Adresse | Réglages du démarrage rapide |
|---|---|---|
| SMTP | `127.0.0.1:1025` | TLS désactivé, sans authentification (NO AUTH) |
| Interface Web | [http://127.0.0.1:1080](http://127.0.0.1:1080) | Aucun identifiant requis |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [Liste paginée des messages](docs/en/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [YAML hors ligne](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [Désactivé par défaut](#agents-ia-et-mcp) |
| Disponibilité | [GET /readyz](http://127.0.0.1:1080/readyz) | HTTP 200 quand le service est prêt |

**Application sur la machine hôte.** Indiquez `127.0.0.1` comme serveur SMTP et `1025` comme port. Pour ce test local, désactivez TLS et l’authentification.

**Réseau Compose partagé.** Utilisez le nom du service OwlMail, par exemple `owlmail`, comme serveur SMTP et conservez le port `1025`. Dans un conteneur, `localhost` désigne le conteneur lui-même.

**Exécution du binaire sur l’hôte.** Libérez les ports avec `docker stop owlmail`. Lorsqu’ils sont à nouveau libres, relancez le conteneur avec `docker start owlmail` et vérifiez `/readyz`. Si vous recréez le conteneur, réutilisez le volume `owlmail-data` pour conserver vos messages.

![Boîte de réception et aperçu d’un message dans OwlMail](.github/assets/preview.png)

[Voir un message arriver en temps réel (GIF)](.github/assets/realtime.gif)

## Choisir une version

Hébergez OwlMail avec Docker sur Linux amd64 ou arm64, ou utilisez [un seul exécutable Go](#exécuter-le-binaire) avec interface Web intégrée.

| Version ou mode | Fonctions disponibles |
|---|---|
| [0.17.0](docs/en/Release-0.17.0.md) | Le démarrage rapide utilise le mode `standalone`. Capturez les courriels SMTP, examinez-les dans le navigateur et testez leur livraison via REST ou WebSocket. MCP est désactivé par défaut et propose sept outils en lecture seule une fois activé. |
| 0.17.0 · Outils HTTP facultatifs | Seul le mode autonome avec authentification HTTP permet d’activer séparément `get_attachment`, `check_email`, `mark_email_read` et `delete_email` avec `-mcp-extra-tools`. L’accès au dossier via stdio reste limité aux sept outils en lecture seule. |
| Mode multiutilisateur | La version standard, en binaire ou en image de conteneur, refuse de démarrer avec `-mode multiuser`. La [version candidate isolée](docs/en/Multiuser-Candidate.md) est réservée aux tests. |

En CI, fixez la version ou le condensat de l’image. `main` suit le développement et `latest` la dernière version stable. Le tag `0.17` ne change que si la version 0.17.x publiée est la plus récente des versions stables du projet. Consultez les [fichiers publiés](https://github.com/soulteary/owlmail/releases).

## Pourquoi choisir OwlMail

- **Examiner les messages.** Consultez le HTML, le texte, les en-têtes, la source et les pièces jointes. Vérifiez l’objet, le corps et les hôtes des liens dans le navigateur ou les empreintes des pièces jointes via l’API.
- **Tester la livraison asynchrone.** Enregistrez un curseur avant de déclencher l’action dans votre application, attendez les messages de cette exécution et supprimez uniquement ceux-ci.
- **Connecter un agent de développement.** MCP permet de rechercher, de lire et d’attendre des messages. OwlMail fonctionne sans LLM.
- **Suivre les transferts.** Examinez les tentatives, les résultats et les catégories d’erreurs des webhooks et du relais SMTP.
- **Conserver les courriels en local.** Le stockage EML prend en charge la récupération et la mise en quarantaine. Les options incluent un index SQLite, S3 pour les pièces jointes, Redis Streams et les métriques Prometheus.

## Vérifier les messages dans le navigateur

- Passez du HTML au texte, aux en-têtes ou à la source et examinez les pièces jointes et les images intégrées.
- Testez les mises en page pour téléphone, tablette et ordinateur sur sept largeurs d’aperçu sans perdre votre position de lecture.
- Utilisez le mode sombre, la recherche, les filtres structurés et l’export ZIP. Marquez plusieurs messages comme lus ou supprimez-les en lot.
- Ouvrez la palette de commandes avec `Ctrl/Cmd + K` ou `?`. Utilisez `j/k` ou `↑/↓` pour naviguer, `/` pour rechercher et `r` pour actualiser.
- Définissez dans **Verify** les critères portant sur l’objet, le corps et les hôtes des liens. Actualisez **Deliveries** manuellement pour examiner les résultats des relais et webhooks et confirmer une nouvelle tentative.

Les recherches dans l’objet et le texte brut (`text`) portent sur des sous-chaînes et respectent la casse. La vérification analyse les URL sans les ouvrir. Les nombres à six chiffres sont des codes possibles, dont la validité reste à vérifier. Certaines commandes de Verify et Deliveries peuvent s’afficher en anglais.

L’aperçu HTML utilise une iframe isolée. Les images, polices et styles distants sont bloqués par défaut. Vous pouvez les charger pour le message sélectionné.

Vous pouvez aussi lister les messages via REST.

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

Consulter le détail d’un message par `/api/v1` laisse son état de lecture inchangé.

## Attendre, vérifier et nettoyer en CI

Laissez tourner l’instance isolée du [démarrage rapide](#démarrage-rapide) sur les ports `1025` et `1080`, sans transfert.
À la racine du dépôt contenant ce README et les exemples `examples/testing` de la même révision, exécutez **une seule** commande pour [Node.js 18+](examples/testing/javascript/run-check.mjs), [Python 3.10+](examples/testing/python/run_check.py) ou [Go 1.27.5+](examples/testing/go/).

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

Les exemples envoient directement deux courriels d’inscription. Pour tester votre application, déclenchez son processus d’inscription à l’étape 2 et conservez les en-têtes d’exécution.

1. Enregistrez le `cursor` de `GET /api/v1/emails/cursor` avant de déclencher l’envoi.
2. Envoyez deux messages de même objet au même destinataire. Donnez aux exécutions A et B des valeurs distinctes pour `X-OwlMail-Run-ID`.
3. Appelez `POST /api/v1/emails/wait` avec le curseur dans `after`, le `run_id` et le destinataire de l’enveloppe SMTP dans `recipient`. Vérifiez `timed_out` et les messages reçus.
4. Utilisez `POST /api/v1/emails/:id/check` pour vérifier l’objet, le corps et `attachment_count: 0`. Exigez `passed: true`. Pour les messages avec fichiers, consultez les [contrôles des pièces jointes](docs/en/Testing-Recipes.md#attachment-delivery).
5. Nettoyez A avec `DELETE /api/v1/test-runs/:runID/emails`, vérifiez à nouveau B, puis nettoyez B. Contrôlez `deleted`, `failed` et `more_possible` à chaque fois.

Vérifiez que `PASS` apparaît. Une réception partielle à l’expiration du délai ou une assertion en échec peut tout de même produire HTTP 200. Les [exemples](examples/testing/README.md) testent les deux cas. Les identifiants d’exécution regroupent les messages sans en restreindre l’accès.

[GitHub Actions](docs/en/CI-Quickstart.md) · [Tests d’intégration](docs/en/Integration-Testing.md) · [Règles d’attente et de nettoyage](docs/en/Delivery-Waits-and-Test-Runs.md) · [Exemples d’agents MCP](examples/testing/mcp/README.md)

## Agents IA et MCP

Un agent peut vérifier la réception d’un courriel d’inscription, contrôler l’hôte d’un lien de réinitialisation sans l’ouvrir et signaler un éventuel code à six chiffres. Demandez-lui de communiquer le résultat sans consigner les liens ni les codes.

OwlMail **0.17.0** désactive MCP sur HTTP par défaut. Une fois activé, MCP propose sept outils en lecture seule. En mode autonome avec authentification HTTP, vous pouvez activer séparément quatre outils supplémentaires.

| Tâche | Outils par défaut | Outils HTTP facultatifs | Exemple |
|---|---|---|---|
| Rechercher | `list_emails`, `search_emails`, `get_latest_email` | — | Rechercher par destinataire ou consulter les dernières livraisons. |
| Lire | `get_email`, `get_email_source`, `list_attachments` | — | Vérifier le nom de fichier, le type MIME et le SHA-256 d’une facture dans les métadonnées. |
| Attendre | `wait_for_email` | — | Avant l’inscription, obtenir un curseur par la liste ou la recherche. Le passer dans `after` avec le `recipient` exact et, si besoin, le `run_id`. |
| Vérifier | — | `check_email`, `get_attachment` | Contrôler `passed` pour le contenu, les hôtes des liens et les pièces jointes. Récupérer les octets par `generated_file_name`. |
| Modifier | — | `mark_email_read`, `delete_email` | Modifier uniquement le message sélectionné par l’utilisateur avec son autorisation explicite. |

**Streamable HTTP.** Arrêtez le conteneur du démarrage rapide pour libérer les ports 1025 et 1080. Dans le terminal, attribuez un mot de passe non vide à `OWLMAIL_WEB_PASSWORD` et démarrez le [binaire](#exécuter-le-binaire). Connectez-vous à `http://127.0.0.1:1080/mcp` via Basic Auth avec l’identifiant `agent` et ce mot de passe. Ces identifiants peuvent aussi donner accès à REST.

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

Le dossier local `./mail` est distinct du volume Docker. Dans un autre terminal, répétez l’étape 2 pour envoyer **Hello OwlMail**.

**[stdio en local](docs/en/AI-Agent-Testing.md#stdio).** Demandez au client de lancer `./owlmail mcp-stdio -mail-directory /path/to/mail` sur un dossier EML existant. Le processus analyse les fichiers entièrement enregistrés et ne propose que les sept outils en lecture seule. Obtenez et utilisez le curseur dans le même processus.

**[Outils HTTP facultatifs](docs/en/MCP-Reference.md#optional-http-tools).** Activez-les séparément en mode autonome avec authentification HTTP et contrôles d’origine Web et MCP actifs. Sans politique par client, la sélection est commune. Les deux outils de vérification préservent l’état de lecture. La source MIME peut contenir des pièces jointes même si `get_attachment` est désactivé.

Utilisez `-mcp-clients-file` pour attribuer à chaque agent HTTP un jeton Bearer et une liste d’outils. Seul `/mcp` passe de Basic à Bearer. La boîte reste partagée.

Traitez le contenu des courriels comme des données non fiables. `delete_email` affiche un aperçu par défaut. Le client doit montrer l’identifiant et n’envoyer `dry_run: false` pour cet identifiant qu’après confirmation de l’utilisateur.

[Configurer un agent](docs/en/AI-Agent-Testing.md) · [Référence MCP](docs/en/MCP-Reference.md) · [Tests exécutables pour agents](examples/testing/mcp/README.md)

## Migrer depuis MailDev ou MailCatcher

**SMTP seul.** Utilisez la [boîte du démarrage rapide](#adresses-locales) sur `127.0.0.1:1025`. Sur un réseau Compose partagé, utilisez le nom du service, par exemple `owlmail:1025`. L’exemple local fonctionne sans TLS ni identifiants. Pour chiffrer les échanges, choisissez le port correspondant à STARTTLS ou à TLS implicite.

**Clients REST MailDev existants.** La compatibilité est désactivée par défaut. Démarrez OwlMail avec `-maildev-rest-compat` ou ajoutez `-e OWLMAIL_MAILDEV_REST_COMPAT=true` avant le nom de l’image à la création du conteneur. Pour un essai en parallèle, choisissez des ports libres sur l’hôte et un volume de messagerie distinct.

Configurez le client avec l’adresse Web d’OwlMail en conservant les chemins `/api/email`. Utilisez les identifiants Web configurés pour accéder aux messages. Sur le port du démarrage rapide, le contrôle suivant renvoie `true` avec la compatibilité activée et HTTP 404 avec les réglages par défaut.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| Intégration MailDev 3.0.1 | Passage à l’API native d’OwlMail 0.17.0 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails` renvoie un objet paginé. Remplacez `skip` par `offset`. |
| `GET /api/email/:id` marque le message comme lu | `GET /api/v1/emails/:id` préserve l’état de lecture. Utilisez `PATCH /api/v1/emails/:id/read` pour marquer le message comme lu. |
| API Node.js ou Socket.IO | Lancez OwlMail séparément. Utilisez REST pour les requêtes et WebSocket sur `/api/v1/ws` pour les événements en direct. |
| MCP | Adaptez les noms et les arguments des outils. [Sept outils sont en lecture seule par défaut](docs/en/MCP-Reference.md). Quatre outils HTTP facultatifs permettent notamment de prévisualiser une suppression. |

Avant le relais automatique, [comparez des destinataires](docs/en/Relay-Rule-Migration.md) avec `owlmail check-relay-rules`. Le code 1 indique un écart. Après un délai dépassé, vérifiez la tâche avant de réessayer. Une tâche en attente peut empêcher la suppression.

Sur [16 cas de compatibilité REST MailDev](tests/compat/maildev/README.md), 6 ont donné les mêmes résultats et 10 ont révélé des différences. Vérifiez les champs de réponse et les transferts dans le [guide de migration](docs/fr/Comparison-and-Migration.md).

**MailCatcher.** Activez certaines routes `/messages` avec `-mailcatcher-rest-compat`. Adaptez les événements en direct séparément.

## Automatiser le traitement des messages ou les transférer

- **Webhooks** Exportez une configuration depuis `/webhooks`, puis redémarrez avec `-webhook-config`. La page laisse le service en cours inchangé. Consultez les [filtres, signatures et nouvelles tentatives](docs/en/Webhook-Forwarding.md) ou essayez [l’exemple Compose](examples/webhooks/soulteary-webhook/README.md).

- **SMTP Relay** Choisissez les destinataires et les [paramètres TLS sortants](docs/en/Operations.md#outgoing-relay-tls-and-deadlines) avant de transférer un message. Suivez chaque tâche asynchrone jusqu’à son terme. La [reprise](docs/en/Operations.md#upgrading-to-0160-durable-relay) peut provoquer un nouvel envoi.

## Installation et configuration courante

### Exécuter le binaire

Choisissez une méthode et libérez d’abord les ports 1025 et 1080. Téléchargez le [binaire publié](https://github.com/soulteary/owlmail/releases), renommez-le `owlmail` et exécutez `chmod +x owlmail` sous Unix. Lancez-le avec `./owlmail -mail-directory ./mail`. L’exécution ne requiert ni Go, ni Node.js, ni Bun.

Les deux méthodes à partir des sources nécessitent Go 1.27.5+. Pour installer la version 0.17.0, ajoutez le répertoire des binaires Go au `PATH` et utilisez `owlmail` à la place de `./owlmail`. Après `go install`, le programme peut afficher `dev`. Vérifiez la version du module avec `go version -m "$(command -v owlmail)"`.

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.0
owlmail -mail-directory ./mail
```

Si vous disposez des sources de ce README, ignorez le clonage. Pour essayer la branche `main` du dépôt en ligne, partez d’un répertoire vide.

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

Compilez à la racine du dépôt. La branche `main` évolue. Avant d’utiliser les outils facultatifs, vérifiez que `./owlmail -h` affiche `-mcp-extra-tools`.

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### Utiliser un fichier de configuration

Partez de l’[exemple YAML](docs/fr/Operations.md) ou de l’[exemple JSON](docs/en/Operations.md#layered-configuration-files). Consultez la [référence de configuration](docs/fr/Configuration-Reference.md) pour les valeurs par défaut, les options et les variables d’environnement.

### Diagnostiquer et vérifier le service

Avec les réglages par défaut, `doctor` vérifie la configuration hors ligne. Dans un autre terminal, utilisez `healthcheck` pour vérifier que le service fonctionne et `--ready` pour vérifier sa disponibilité.

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## Périmètre et déploiement

Réservez chaque dossier de messagerie à un seul processus en écriture sur un réseau de développement ou de CI de confiance. Protégez les messages complets par authentification, HTTPS et contrôle des accès réseau. Voir [stockage, Docker et proxy inverse](docs/en/Operations.md) et le [modèle de sécurité](docs/en/Security-Model.md).

## Documentation et commentaires

- [Documentation](docs/fr/README.md) · [API et OpenAPI](docs/en/API-Reference.md) · [CLI sendmail](docs/fr/Sendmail.md) · [Architecture](docs/en/Architecture.md)
- [Notes de version 0.17.0](docs/en/Release-0.17.0.md) · [Version précédente 0.16.0](docs/en/Release-0.16.0.md) · [Journal des modifications](CHANGELOG.md)
- [Contribuer](.github/CONTRIBUTING.fr.md) · [Signaler un problème reproductible](https://github.com/soulteary/owlmail/issues) · [Signaler un problème de sécurité en privé](.github/SECURITY.fr.md)

## Licence et remerciements

[MIT](LICENSE). Projet inspiré par [MailDev](https://github.com/maildev/maildev). Merci aux projets Go SMTP, MIME, Fiber et WebSocket.
