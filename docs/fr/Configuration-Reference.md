# Référence de configuration

[Démarrage rapide](../../README.fr.md) · [English](../en/Configuration-Reference.md) · [简体中文](../zh-CN/Configuration-Reference.md)

Cette référence décrit le mode autonome d’[OwlMail 0.17.0](../en/Release-0.17.0.md). Des tableaux distincts présentent les outils MCP facultatifs et les options expérimentales. Dans la colonne « Par défaut », `-` indique une valeur non définie.

## Ordre de priorité

Les arguments de la ligne de commande priment sur les variables MailDev répertoriées, suivies des variables OwlMail, du fichier YAML ou JSON à un seul niveau et enfin des valeurs par défaut. Dans le fichier, utilisez le nom de l’option sans le `-` initial. Voir les [exemples de déploiement et d’authentification](Operations.md).

Avec `-smtp 0` et `-web 0`, le système choisit les ports. `-smtps-port 0` désactive SMTPS. Le [guide d’exploitation](../en/Operations.md#os-selected-ports-for-parallel-tests) explique comment trouver les adresses et vérifier le service.

La réception SMTP est ouverte par défaut (NO AUTH). Configurez ensemble `-smtp-user` et `-smtp-password` et protégez l’authentification par TLS.

## Options du mode autonome

| Option | Variable d’environnement | Par défaut | Description |
|---|---|---|---|
| `-smtp` | `MAILDEV_SMTP_PORT` / `OWLMAIL_SMTP_PORT` | 1025 | Port SMTP. Avec `0`, le système choisit le port. |
| `-ip` | `MAILDEV_IP` / `OWLMAIL_SMTP_HOST` | localhost | Adresse d’écoute SMTP |
| `-smtp-max-message-mb` | `OWLMAIL_SMTP_MAX_MESSAGE_MB` | 100 | Taille maximale des messages entrants en MiB |
| `-smtp-max-concurrency` | `OWLMAIL_SMTP_MAX_CONCURRENCY` | 8 | Transactions DATA simultanées par processus pour SMTP, STARTTLS et SMTPS. `0` signifie illimité. La saturation renvoie l’erreur temporaire `451 4.3.2` |
| `-smtp-read-timeout` | `OWLMAIL_SMTP_READ_TIMEOUT` | 10s | Délai de lecture des commandes SMTP et de DATA |
| `-smtp-write-timeout` | `OWLMAIL_SMTP_WRITE_TIMEOUT` | 10s | Délai d’écriture des réponses SMTP |
| `-smtp-max-recipients` | `OWLMAIL_SMTP_MAX_RECIPIENTS` | 50 | Nombre maximal de destinataires par message |
| `-disable-web` | `OWLMAIL_DISABLE_WEB` | false | Exécuter SMTP sans écouteur HTTP |
| `-web` | `MAILDEV_WEB_PORT` / `OWLMAIL_WEB_PORT` | 1080 | Port Web. Avec `0`, le système choisit le port. |
| `-web-ip` | `MAILDEV_WEB_IP` / `OWLMAIL_WEB_HOST` | localhost | Adresse d’écoute Web |
| `-web-external-url` | `OWLMAIL_WEB_EXTERNAL_URL` | - | Origine HTTP(S) visible par le navigateur pour les liens profonds. Configurez séparément le sous-chemin avec `-base-pathname` |
| `-web-allowed-origins` | `OWLMAIL_WEB_ALLOWED_ORIGINS` | - | Origines de navigateur supplémentaires acceptées sur l'UI Web et l'API REST, en plus de celles d'OwlMail. `*` désactive la validation d'origine |
| `-base-pathname` | `MAILDEV_BASE_PATHNAME` / `OWLMAIL_BASE_PATHNAME` | - | Préfixe de chemin URL tel que `/owlmail`. La racine reste la valeur par défaut |
| `-maildev-rest-compat` | `OWLMAIL_MAILDEV_REST_COMPAT` | false | Active explicitement la façade REST MailDev sous `/api`. Socket.IO reste incompatible |
| `-metrics-enabled` | `OWLMAIL_METRICS_ENABLED` | false | Expose les métriques Prometheus sur `/metrics` sous le chemin de base. L’authentification Basic Web existante s’applique |
| `-mcp-enabled` | `OWLMAIL_MCP_ENABLED` | false | Active MCP via Streamable HTTP sous `/mcp`, en lecture seule par défaut. |
| `-mcp-session-timeout` | `OWLMAIL_MCP_SESSION_TIMEOUT` | 30m | Délai d’inactivité des anciennes sessions MCP et durée maximale des attentes |
| `-mcp-shutdown-timeout` | `OWLMAIL_MCP_SHUTDOWN_TIMEOUT` | 5s | Délai de fermeture des sessions MCP à l'arrêt |
| `-mcp-allowed-origins` | `OWLMAIL_MCP_ALLOWED_ORIGINS` | - | Origines de navigateur supplémentaires acceptées sur `/mcp`, en plus de celles d'OwlMail. `*` désactive la validation d'origine |
| `-mail-directory` | `MAILDEV_MAIL_DIRECTORY` / `OWLMAIL_MAIL_DIR` | - | Dossier de stockage local des messages |
| `-mail-retention-days` | `OWLMAIL_MAIL_RETENTION_DAYS` | 0 | Durée de conservation en jours. `0` désactive la limite. |
| `-mail-max-messages` | `OWLMAIL_MAIL_MAX_MESSAGES` | 0 | Nombre maximal de messages. `0` désactive la limite. |
| `-mail-max-disk-mb` | `OWLMAIL_MAIL_MAX_DISK_MB` | 0 | Espace maximal en Mio. `0` désactive la limite. |
| `-mail-cleanup-interval` | `OWLMAIL_MAIL_CLEANUP_INTERVAL` | 1h | Intervalle de nettoyage automatique |
| `-mail-index-path` | `OWLMAIL_MAIL_INDEX_PATH` | - | Chemin facultatif d’un index SQLite reconstructible. Les fichiers EML restent la source de vérité |
| `-s3-enabled` | `OWLMAIL_S3_ENABLED` | false | Stocker les pièces jointes décodées dans un stockage compatible S3 |
| `-s3-endpoint` | `OWLMAIL_S3_ENDPOINT` | - | Point d’accès S3 personnalisé. Vide utilise AWS S3 |
| `-s3-region` | `OWLMAIL_S3_REGION` | us-east-1 | Région S3 |
| `-s3-bucket` | `OWLMAIL_S3_BUCKET` | - | Bucket existant pour les pièces jointes |
| `-s3-prefix` | `OWLMAIL_S3_PREFIX` | owlmail/attachments | Préfixe des clés d’objet |
| `-s3-access-key` | `OWLMAIL_S3_ACCESS_KEY` | - | Clé d’accès statique facultative |
| `-s3-secret-key` | `OWLMAIL_S3_SECRET_KEY` | - | Clé secrète statique facultative |
| `-s3-session-token` | `OWLMAIL_S3_SESSION_TOKEN` | - | Jeton de session facultatif |
| `-s3-use-path-style` | `OWLMAIL_S3_USE_PATH_STYLE` | false | Utiliser l’adressage de bucket par chemin |
| `-s3-startup-check` | `OWLMAIL_S3_STARTUP_CHECK` | false | Arrêter le démarrage si la première vérification S3 en lecture seule échoue |
| `-s3-health-check-interval` | `OWLMAIL_S3_HEALTH_CHECK_INTERVAL` | 30s | Intervalle de rafraîchissement de la disponibilité S3 |
| `-s3-health-check-timeout` | `OWLMAIL_S3_HEALTH_CHECK_TIMEOUT` | 5s | Délai maximal de chaque vérification S3 |
| `-web-user` | `MAILDEV_WEB_USER` / `OWLMAIL_WEB_USER` | - | Nom d’utilisateur pour HTTP Basic Auth |
| `-web-password` | `MAILDEV_WEB_PASS` / `OWLMAIL_WEB_PASSWORD` | - | Mot de passe pour HTTP Basic Auth |
| `-https` | `MAILDEV_HTTPS` / `OWLMAIL_HTTPS_ENABLED` | false | Activer HTTPS |
| `-https-cert` | `MAILDEV_HTTPS_CERT` / `OWLMAIL_HTTPS_CERT` | - | Fichier du certificat HTTPS |
| `-https-key` | `MAILDEV_HTTPS_KEY` / `OWLMAIL_HTTPS_KEY` | - | Fichier de la clé privée HTTPS |
| `-outgoing-host` | `MAILDEV_OUTGOING_HOST` / `OWLMAIL_OUTGOING_HOST` | - | Serveur SMTP sortant |
| `-outgoing-port` | `MAILDEV_OUTGOING_PORT` / `OWLMAIL_OUTGOING_PORT` | 587 | Port SMTP sortant |
| `-outgoing-user` | `MAILDEV_OUTGOING_USER` / `OWLMAIL_OUTGOING_USER` | - | Nom d’utilisateur SMTP sortant |
| `-outgoing-pass` | `MAILDEV_OUTGOING_PASS` / `OWLMAIL_OUTGOING_PASSWORD` | - | Mot de passe SMTP sortant |
| `-outgoing-secure` | `MAILDEV_OUTGOING_SECURE` / `OWLMAIL_OUTGOING_SECURE` | false | Alias MailDev pour TLS implicite/SMTPS |
| `-outgoing-tls-mode` | `OWLMAIL_OUTGOING_TLS_MODE` | - | Sans valeur : `plain`. Sinon `starttls` obligatoire ou `smtps` implicite |
| `-outgoing-insecure-skip-verify` | `OWLMAIL_OUTGOING_INSECURE_SKIP_VERIFY` | false | Désactive la vérification certificat/hôte (dangereux) |
| `-outgoing-connect-timeout` | `OWLMAIL_OUTGOING_CONNECT_TIMEOUT` | 10s | Délai connexion/accueil |
| `-outgoing-tls-handshake-timeout` | `OWLMAIL_OUTGOING_TLS_HANDSHAKE_TIMEOUT` | 10s | Délai négociation TLS |
| `-outgoing-auth-timeout` | `OWLMAIL_OUTGOING_AUTH_TIMEOUT` | 10s | Délai AUTH |
| `-outgoing-envelope-timeout` | `OWLMAIL_OUTGOING_ENVELOPE_TIMEOUT` | 10s | Délai MAIL/RCPT |
| `-outgoing-data-timeout` | `OWLMAIL_OUTGOING_DATA_TIMEOUT` | 30s | Délai DATA |
| `-outgoing-quit-timeout` | `OWLMAIL_OUTGOING_QUIT_TIMEOUT` | 5s | Délai QUIT |
| `-auto-relay` | `MAILDEV_AUTO_RELAY` / `OWLMAIL_AUTO_RELAY` | false | Activer le transfert automatique |
| `-auto-relay-addr` | `MAILDEV_AUTO_RELAY_ADDR` / `OWLMAIL_AUTO_RELAY_ADDR` | - | Destinataire fixe du transfert automatique |
| `-auto-relay-rules` | `MAILDEV_AUTO_RELAY_RULES` / `OWLMAIL_AUTO_RELAY_RULES` | - | Fichier JSON des règles de transfert automatique |
| `-webhook-config` | `OWLMAIL_WEBHOOK_CONFIG` | - | Fichier JSON de configuration des webhooks |
| `-webhook-max-concurrency` | `OWLMAIL_WEBHOOK_MAX_CONCURRENCY` | 8 | Livraisons Webhook simultanées. `0` désactive la limite |
| `-webhook-redis-url` | `OWLMAIL_WEBHOOK_REDIS_URL` | - | URL Redis pour la livraison persistante des webhooks |
| `-webhook-redis-prefix` | `OWLMAIL_WEBHOOK_REDIS_PREFIX` | owlmail:webhooks | Préfixe des clés Redis Streams |
| `-webhook-shutdown-timeout` | `OWLMAIL_WEBHOOK_SHUTDOWN_TIMEOUT` | 15s | Délai de traitement des webhooks en cours à l’arrêt |
| `-smtp-user` | `MAILDEV_INCOMING_USER` / `OWLMAIL_SMTP_USER` | - | Nom d’utilisateur SMTP entrant. Avec le mot de passe, rend AUTH obligatoire |
| `-smtp-password` | `MAILDEV_INCOMING_PASS` / `OWLMAIL_SMTP_PASSWORD` | - | Mot de passe SMTP entrant. Avec le nom d’utilisateur, rend AUTH obligatoire |
| `-smtp-auth-require-tls` | `OWLMAIL_SMTP_AUTH_REQUIRE_TLS` | false | Refuser PLAIN/LOGIN avant TLS. Nécessite l’activation de SMTP TLS |
| `-tls` | `MAILDEV_INCOMING_SECURE` / `OWLMAIL_TLS_ENABLED` | false | Activer TLS pour le SMTP entrant |
| `-tls-cert` | `MAILDEV_INCOMING_CERT` / `OWLMAIL_TLS_CERT` | - | Fichier du certificat TLS pour SMTP |
| `-tls-key` | `MAILDEV_INCOMING_KEY` / `OWLMAIL_TLS_KEY` | - | Fichier de la clé privée TLS pour SMTP |
| `-smtps-port` | `OWLMAIL_SMTPS_PORT` | 465 | Port du listener TLS implicite (SMTPS) lorsque TLS est activé. `0` ne démarre aucun listener SMTPS |
| `-log-level` | `MAILDEV_VERBOSE` / `MAILDEV_SILENT` / `OWLMAIL_LOG_LEVEL` | normal | Niveau de journalisation |
| `-mailcatcher-rest-compat` | `OWLMAIL_MAILCATCHER_REST_COMPAT` | false | Activer la compatibilité REST MailCatcher facultative |
| `-config` | `OWLMAIL_CONFIG_FILE` | - | Charger un fichier YAML ou JSON au démarrage. La CLI et l’environnement sont prioritaires |
| `-listen-info-file` | `OWLMAIL_LISTEN_INFO_FILE` | - | Écrit les adresses effectives dans un fichier JSON privé de manière atomique. Utilisez un chemin distinct par instance. |
| `-log-format` | `OWLMAIL_LOG_FORMAT` | console | Format des journaux : `console` ou `json` |
| `-use-uuid-for-email-id` | `OWLMAIL_USE_UUID_FOR_EMAIL_ID` | false | Utiliser des UUID pour les nouveaux messages. Par défaut, les identifiants comportent huit caractères aléatoires. |

## Authentification Web et proxy inverse

Si le proxy inverse termine TLS, définissez `OWLMAIL_WEB_EXTERNAL_SCHEME` sur `https`. Utilisez `-web-external-url` pour l’origine publique et `-base-pathname` pour le préfixe de chemin.

| Valeurs configurées | Identifiants effectifs |
|---|---|
| Aucune | Authentification désactivée |
| Nom d’utilisateur uniquement | Le nom d’utilisateur et un mot de passe temporaire aléatoire cryptographiquement sûr de 32 caractères, affiché une fois sur stderr au démarrage |
| Mot de passe uniquement | Nom d’utilisateur `admin` et mot de passe configuré |
| Les deux valeurs | Nom d’utilisateur et mot de passe configurés |

Un mot de passe généré change à chaque redémarrage. Consultez la sortie du
processus (`docker logs owlmail` pour l’exemple avec conteneur), ou configurez
les deux valeurs pour conserver des identifiants stables. OwlMail ne démarre pas
si le mot de passe généré ne peut pas être écrit sur stderr. Utilisez Basic Auth
uniquement via localhost ou HTTPS.

## Outils MCP facultatifs sur HTTP

En mode `standalone`, seuls les clients HTTP peuvent utiliser ces quatre outils facultatifs, activés individuellement avec un identifiant et un mot de passe Web configurés. `delete_email` affiche un aperçu par défaut. La suppression exige l’identifiant exact et `dry_run: false`. stdio conserve les sept outils en lecture seule.

| Option | Variable d’environnement | Par défaut | Description |
|---|---|---|---|
| `-mcp-extra-tools` | `OWLMAIL_MCP_EXTRA_TOOLS` | - | Facultatif en 0.17.0. Sur HTTP authentifié, indiquez les noms des outils à activer, séparés par des virgules. `get_attachment` et `check_email` sont en lecture seule. `mark_email_read` et `delete_email` modifient la boîte. |
| `-mcp-clients-file` | `OWLMAIL_MCP_CLIENTS_FILE` | - | Utilisez `mcp-clients-file` pour attribuer à chaque agent HTTP un jeton Bearer et une liste d’outils. Seul `/mcp` passe de Basic à Bearer. La boîte reste partagée. |

Gardez les contrôles d’origine Web et MCP actifs. Tous les clients authentifiés de l’instance partagent la sélection. Voir la [référence MCP](../en/MCP-Reference.md#optional-http-tools).

## Options réservées au mode multiutilisateur

Le binaire standard refuse de démarrer avec `-mode multiuser`, même après un contrôle réussi de `doctor`. Les options suivantes concernent la [version candidate isolée](../en/Multiuser-Candidate.md). Elle requiert un proxy d’identité de confiance, des comptes système SMTP, TLS pour AUTH et des chemins absolus distincts pour la messagerie et la base de contrôle.

Dans la version candidate, `0` fixe la limite globale à 100000 messages pour `-mail-max-messages` et à 10240 Mio pour `-mail-max-disk-mb`. Au-delà, les nouvelles livraisons sont refusées. `-mail-retention-days` doit rester à `0`. MCP, les interfaces de compatibilité REST, S3, le relais et les webhooks sont indisponibles dans ce mode.

| Option | Variable d’environnement | Par défaut | Description |
|---|---|---|---|
| `-multiuser-max-pending` | `OWLMAIL_MULTIUSER_MAX_PENDING` | 1000 | Nombre maximal de boîtes en attente d’attribution |
| `-multiuser-rcpt-per-minute` | `OWLMAIL_MULTIUSER_RCPT_PER_MINUTE` | 60 | Nombre maximal de boîtes créées par minute via SMTP RCPT |
| `-multiuser-auth-per-minute` | `OWLMAIL_MULTIUSER_AUTH_PER_MINUTE` | 120 | Nombre maximal de tentatives SMTP AUTH par minute |
| `-multiuser-max-messages` | `OWLMAIL_MULTIUSER_MAX_MESSAGES` | 10000 | Nombre maximal de messages par boîte |
| `-multiuser-max-disk-mb` | `OWLMAIL_MULTIUSER_MAX_DISK_MB` | 1024 | Espace maximal par boîte en Mio |
| `-pending-retention-days` | `OWLMAIL_PENDING_RETENTION_DAYS` | 7 | Conservation en jours des messages en attente d’attribution |
| `-pending-empty-retention-hours` | `OWLMAIL_PENDING_EMPTY_RETENTION_HOURS` | 24 | Conservation en heures des boîtes vides en attente d’attribution |
| `-pending-cleanup-interval` | `OWLMAIL_PENDING_CLEANUP_INTERVAL` | 1h | Intervalle de nettoyage des boîtes en attente d’attribution |
| `-mode` | `OWLMAIL_MODE` | standalone | La version standard accepte uniquement `standalone` et refuse `multiuser`. |
| `-identity-namespace` | `OWLMAIL_IDENTITY_NAMESPACE` | main | Espace de noms stable des identités |
| `-identity-trusted-proxies` | `OWLMAIL_IDENTITY_TRUSTED_PROXIES` | - | Réseaux des mandataires de confiance au format CIDR |
| `-identity-subject-header` | `OWLMAIL_IDENTITY_SUBJECT_HEADER` | X-Auth-User | En-tête de l’identifiant stable du compte |
| `-identity-email-header` | `OWLMAIL_IDENTITY_EMAIL_HEADER` | X-Auth-Email | En-tête de l’adresse électronique |
| `-identity-verified-header` | `OWLMAIL_IDENTITY_VERIFIED_HEADER` | X-Auth-Email-Verified | En-tête de l’état de vérification de l’adresse |
| `-claim-policy` | `OWLMAIL_CLAIM_POLICY` | - | Politique d’attribution de l’historique. `explicit-history` ou `verified-email` |
| `-control-database` | `OWLMAIL_CONTROL_DATABASE` | - | Chemin absolu de la base de contrôle hors du dossier de messagerie |
| `-system-smtp-accounts-file` | `OWLMAIL_SYSTEM_SMTP_ACCOUNTS_FILE` | - | Fichier des comptes système SMTP |
| `-recipient-allowed-domains` | `OWLMAIL_RECIPIENT_ALLOWED_DOMAINS` | - | Domaines destinataires autorisés |
