# Konfigurationsreferenz

[Schnellstart](../../README.de.md) · [English](../en/Configuration-Reference.md) · [简体中文](../zh-CN/Configuration-Reference.md)

Diese Referenz gilt für den Einzelbetrieb von [OwlMail 0.17.1](../en/Release-0.17.1.md). Optionale MCP-Tools und experimentelle Einstellungen stehen in eigenen Tabellen. `-` in der Spalte „Standard“ bedeutet, dass kein Wert gesetzt ist.

## Reihenfolge der Einstellungen

Befehlszeilenargumente haben Vorrang vor den aufgeführten MailDev-Umgebungsvariablen. Danach folgen die OwlMail-Umgebungsvariablen, die flache YAML- oder JSON-Datei und zuletzt die Standardwerte. In der Datei verwenden Sie den Optionsnamen ohne führendes `-`. Siehe auch [Beispiele für Betrieb und Authentifizierung](Operations.md).

Bei `-smtp 0` und `-web 0` wählt das Betriebssystem die Ports. `-smtps-port 0` deaktiviert SMTPS. Die [Betriebsanleitung](../en/Operations.md#os-selected-ports-for-parallel-tests) beschreibt die Adressermittlung und die Statusprüfungen.

Der SMTP-Empfang ist standardmäßig offen (NO AUTH). Setzen Sie `-smtp-user` und `-smtp-password` gemeinsam und schützen Sie die Anmeldung mit TLS.

## Optionen für den Einzelbetrieb

| Argument | Umgebungsvariable | Standard | Beschreibung |
|---|---|---|---|
| `-smtp` | `MAILDEV_SMTP_PORT` / `OWLMAIL_SMTP_PORT` | 1025 | SMTP-Port. Bei `0` wählt das Betriebssystem den Port. |
| `-ip` | `MAILDEV_IP` / `OWLMAIL_SMTP_HOST` | localhost | Lokale SMTP-Bindeadresse |
| `-smtp-max-message-mb` | `OWLMAIL_SMTP_MAX_MESSAGE_MB` | 100 | Maximale Größe eingehender Nachrichten in MiB |
| `-smtp-max-concurrency` | `OWLMAIL_SMTP_MAX_CONCURRENCY` | 8 | Gleichzeitige DATA-Transaktionen pro Prozess über SMTP, STARTTLS und SMTPS. `0` ist unbegrenzt. Bei vollem Limit folgt ein wiederholbarer Fehler `451 4.3.2` |
| `-smtp-read-timeout` | `OWLMAIL_SMTP_READ_TIMEOUT` | 10s | Lese-Timeout für SMTP-Befehle und DATA |
| `-smtp-write-timeout` | `OWLMAIL_SMTP_WRITE_TIMEOUT` | 10s | Schreib-Timeout für SMTP-Antworten |
| `-smtp-max-recipients` | `OWLMAIL_SMTP_MAX_RECIPIENTS` | 50 | Maximale Empfängerzahl pro Nachricht |
| `-disable-web` | `OWLMAIL_DISABLE_WEB` | false | Nur SMTP betreiben, ohne HTTP-Listener |
| `-web` | `MAILDEV_WEB_PORT` / `OWLMAIL_WEB_PORT` | 1080 | Web-Port. Bei `0` wählt das Betriebssystem den Port. |
| `-web-ip` | `MAILDEV_WEB_IP` / `OWLMAIL_WEB_HOST` | localhost | Lokale Web-Bindeadresse |
| `-web-external-url` | `OWLMAIL_WEB_EXTERNAL_URL` | - | Browser-sichtbarer HTTP(S)-Origin für generierte E-Mail-Deep-Links. Proxy-Unterpfade werden separat mit `-base-pathname` konfiguriert |
| `-web-allowed-origins` | `OWLMAIL_WEB_ALLOWED_ORIGINS` | - | Zusätzliche Browser-Origins für Web-UI und REST-API neben den eigenen von OwlMail. `*` deaktiviert die Origin-Prüfung |
| `-base-pathname` | `MAILDEV_BASE_PATHNAME` / `OWLMAIL_BASE_PATHNAME` | - | URL-Pfadpräfix wie `/owlmail`. Standardmäßig wird der Root-Pfad verwendet |
| `-maildev-rest-compat` | `OWLMAIL_MAILDEV_REST_COMPAT` | false | Aktiviert die optionale MailDev-REST-Fassade unter `/api`. Socket.IO bleibt inkompatibel |
| `-metrics-enabled` | `OWLMAIL_METRICS_ENABLED` | false | Prometheus-Metriken am Basispfad-abhängigen Endpunkt `/metrics` bereitstellen. Vorhandene Web-Basic-Auth gilt ebenfalls |
| `-mcp-enabled` | `OWLMAIL_MCP_ENABLED` | false | Aktiviert MCP über Streamable HTTP unter `/mcp`. Standardmäßig nur Lesezugriff. |
| `-mcp-session-timeout` | `OWLMAIL_MCP_SESSION_TIMEOUT` | 30m | Leerlaufzeit für ältere MCP-Sitzungen und Obergrenze für Wartezeiten |
| `-mcp-shutdown-timeout` | `OWLMAIL_MCP_SHUTDOWN_TIMEOUT` | 5s | Frist zum Schließen von MCP-Sitzungen beim Herunterfahren |
| `-mcp-allowed-origins` | `OWLMAIL_MCP_ALLOWED_ORIGINS` | - | Zusätzliche Browser-Origins für `/mcp` neben den eigenen von OwlMail. `*` deaktiviert die Origin-Prüfung |
| `-mail-directory` | `MAILDEV_MAIL_DIRECTORY` / `OWLMAIL_MAIL_DIR` | - | Verzeichnis für die lokale Speicherung von Nachrichten |
| `-mail-retention-days` | `OWLMAIL_MAIL_RETENTION_DAYS` | 0 | Aufbewahrungsdauer in Tagen. `0` hebt das Zeitlimit auf. |
| `-mail-max-messages` | `OWLMAIL_MAIL_MAX_MESSAGES` | 0 | Maximale Anzahl gespeicherter Nachrichten. `0` bedeutet unbegrenzt. |
| `-mail-max-disk-mb` | `OWLMAIL_MAIL_MAX_DISK_MB` | 0 | Maximaler Speicherplatz in MiB. `0` bedeutet unbegrenzt. |
| `-mail-cleanup-interval` | `OWLMAIL_MAIL_CLEANUP_INTERVAL` | 1h | Intervall der automatischen Bereinigung |
| `-mail-index-path` | `OWLMAIL_MAIL_INDEX_PATH` | - | Optionaler Pfad für einen wiederherstellbaren SQLite-Postfachindex. EML-Dateien bleiben maßgeblich |
| `-s3-enabled` | `OWLMAIL_S3_ENABLED` | false | Dekodierte Anhänge in S3-kompatiblem Objektspeicher ablegen |
| `-s3-endpoint` | `OWLMAIL_S3_ENDPOINT` | - | Benutzerdefinierter S3-Endpunkt. Leer verwendet AWS S3 |
| `-s3-region` | `OWLMAIL_S3_REGION` | us-east-1 | S3-Region |
| `-s3-bucket` | `OWLMAIL_S3_BUCKET` | - | Vorhandener Bucket für Anhänge |
| `-s3-prefix` | `OWLMAIL_S3_PREFIX` | owlmail/attachments | Objektschlüssel-Präfix für Anhänge |
| `-s3-access-key` | `OWLMAIL_S3_ACCESS_KEY` | - | Optionaler statischer Zugriffsschlüssel |
| `-s3-secret-key` | `OWLMAIL_S3_SECRET_KEY` | - | Optionaler statischer geheimer Schlüssel |
| `-s3-session-token` | `OWLMAIL_S3_SESSION_TOKEN` | - | Optionales Sitzungstoken |
| `-s3-use-path-style` | `OWLMAIL_S3_USE_PATH_STYLE` | false | Pfadbasierte Bucket-Adressierung verwenden |
| `-s3-startup-check` | `OWLMAIL_S3_STARTUP_CHECK` | false | Start abbrechen, wenn die erste schreibgeschützte S3-Bucket-Prüfung fehlschlägt |
| `-s3-health-check-interval` | `OWLMAIL_S3_HEALTH_CHECK_INTERVAL` | 30s | Intervall für S3-Readiness-Prüfungen im Hintergrund |
| `-s3-health-check-timeout` | `OWLMAIL_S3_HEALTH_CHECK_TIMEOUT` | 5s | Zeitlimit pro S3-Readiness-Prüfung |
| `-web-user` | `MAILDEV_WEB_USER` / `OWLMAIL_WEB_USER` | - | Benutzername für HTTP Basic Auth |
| `-web-password` | `MAILDEV_WEB_PASS` / `OWLMAIL_WEB_PASSWORD` | - | Passwort für HTTP Basic Auth |
| `-https` | `MAILDEV_HTTPS` / `OWLMAIL_HTTPS_ENABLED` | false | HTTPS aktivieren |
| `-https-cert` | `MAILDEV_HTTPS_CERT` / `OWLMAIL_HTTPS_CERT` | - | HTTPS-Zertifikatsdatei |
| `-https-key` | `MAILDEV_HTTPS_KEY` / `OWLMAIL_HTTPS_KEY` | - | Datei des privaten HTTPS-Schlüssels |
| `-outgoing-host` | `MAILDEV_OUTGOING_HOST` / `OWLMAIL_OUTGOING_HOST` | - | Ausgehender SMTP-Server |
| `-outgoing-port` | `MAILDEV_OUTGOING_PORT` / `OWLMAIL_OUTGOING_PORT` | 587 | Ausgehender SMTP-Port |
| `-outgoing-user` | `MAILDEV_OUTGOING_USER` / `OWLMAIL_OUTGOING_USER` | - | Benutzername für den SMTP-Versand |
| `-outgoing-pass` | `MAILDEV_OUTGOING_PASS` / `OWLMAIL_OUTGOING_PASSWORD` | - | Passwort für den SMTP-Versand |
| `-outgoing-secure` | `MAILDEV_OUTGOING_SECURE` / `OWLMAIL_OUTGOING_SECURE` | false | MailDev-kompatibler Alias für implizites TLS/SMTPS |
| `-outgoing-tls-mode` | `OWLMAIL_OUTGOING_TLS_MODE` | - | Ohne Wert `plain`. Sonst verpflichtendes `starttls` oder implizites `smtps` |
| `-outgoing-insecure-skip-verify` | `OWLMAIL_OUTGOING_INSECURE_SKIP_VERIFY` | false | Zertifikats-/Hostnamenprüfung deaktivieren (unsicher) |
| `-outgoing-connect-timeout` | `OWLMAIL_OUTGOING_CONNECT_TIMEOUT` | 10s | Connect-/Greeting-Frist |
| `-outgoing-tls-handshake-timeout` | `OWLMAIL_OUTGOING_TLS_HANDSHAKE_TIMEOUT` | 10s | TLS-Handshake-Frist |
| `-outgoing-auth-timeout` | `OWLMAIL_OUTGOING_AUTH_TIMEOUT` | 10s | AUTH-Frist |
| `-outgoing-envelope-timeout` | `OWLMAIL_OUTGOING_ENVELOPE_TIMEOUT` | 10s | MAIL/RCPT-Frist |
| `-outgoing-data-timeout` | `OWLMAIL_OUTGOING_DATA_TIMEOUT` | 30s | DATA-Frist |
| `-outgoing-quit-timeout` | `OWLMAIL_OUTGOING_QUIT_TIMEOUT` | 5s | QUIT-Frist |
| `-auto-relay` | `MAILDEV_AUTO_RELAY` / `OWLMAIL_AUTO_RELAY` | false | Automatische Weiterleitung aktivieren |
| `-auto-relay-addr` | `MAILDEV_AUTO_RELAY_ADDR` / `OWLMAIL_AUTO_RELAY_ADDR` | - | Feste Zieladresse für die automatische Weiterleitung |
| `-auto-relay-rules` | `MAILDEV_AUTO_RELAY_RULES` / `OWLMAIL_AUTO_RELAY_RULES` | - | JSON-Regeln für die automatische Weiterleitung |
| `-webhook-config` | `OWLMAIL_WEBHOOK_CONFIG` | - | JSON-Konfiguration für Webhooks |
| `-webhook-max-concurrency` | `OWLMAIL_WEBHOOK_MAX_CONCURRENCY` | 8 | Gleichzeitige Webhook-Zustellungen. `0` deaktiviert die Begrenzung |
| `-webhook-redis-url` | `OWLMAIL_WEBHOOK_REDIS_URL` | - | Redis-URL für dauerhafte Webhook-Zustellung |
| `-webhook-redis-prefix` | `OWLMAIL_WEBHOOK_REDIS_PREFIX` | owlmail:webhooks | Schlüsselpräfix für Redis Streams |
| `-webhook-shutdown-timeout` | `OWLMAIL_WEBHOOK_SHUTDOWN_TIMEOUT` | 15s | Zeitlimit für ausstehende Webhooks beim Herunterfahren |
| `-smtp-user` | `MAILDEV_INCOMING_USER` / `OWLMAIL_SMTP_USER` | - | Eingehender SMTP-Benutzername. Zusammen mit dem Passwort erzwingt er AUTH |
| `-smtp-password` | `MAILDEV_INCOMING_PASS` / `OWLMAIL_SMTP_PASSWORD` | - | Eingehendes SMTP-Passwort. Zusammen mit dem Benutzernamen erzwingt es AUTH |
| `-smtp-auth-require-tls` | `OWLMAIL_SMTP_AUTH_REQUIRE_TLS` | false | PLAIN/LOGIN vor TLS ablehnen. SMTP TLS muss aktiviert sein |
| `-tls` | `MAILDEV_INCOMING_SECURE` / `OWLMAIL_TLS_ENABLED` | false | TLS für eingehendes SMTP aktivieren |
| `-tls-cert` | `MAILDEV_INCOMING_CERT` / `OWLMAIL_TLS_CERT` | - | Zertifikatsdatei für SMTP mit TLS |
| `-tls-key` | `MAILDEV_INCOMING_KEY` / `OWLMAIL_TLS_KEY` | - | Datei des privaten TLS-Schlüssels für SMTP |
| `-smtps-port` | `OWLMAIL_SMTPS_PORT` | 465 | Port des impliziten TLS-Listeners (SMTPS), wenn TLS aktiviert ist. `0` startet keinen SMTPS-Listener |
| `-log-level` | `MAILDEV_VERBOSE` / `MAILDEV_SILENT` / `OWLMAIL_LOG_LEVEL` | normal | Protokollierungsstufe |
| `-mailcatcher-rest-compat` | `OWLMAIL_MAILCATCHER_REST_COMPAT` | false | Optionale MailCatcher-REST-Kompatibilität aktivieren |
| `-config` | `OWLMAIL_CONFIG_FILE` | - | YAML- oder JSON-Konfigurationsdatei beim Start laden. CLI und Umgebung haben Vorrang |
| `-listen-info-file` | `OWLMAIL_LISTEN_INFO_FILE` | - | Schreibt die tatsächlichen Adressen atomar in eine private JSON-Datei. Verwenden Sie pro Instanz einen eigenen Pfad. |
| `-log-format` | `OWLMAIL_LOG_FORMAT` | console | Protokollformat: `console` oder `json` |
| `-use-uuid-for-email-id` | `OWLMAIL_USE_UUID_FOR_EMAIL_ID` | false | UUIDs für neue Nachrichten verwenden. Standardmäßig bestehen IDs aus acht zufälligen Zeichen. |

## Web-Authentifizierung und Reverse-Proxy

Endet TLS am Reverse-Proxy, setzen Sie `OWLMAIL_WEB_EXTERNAL_SCHEME` auf `https`. Mit `-web-external-url` legen Sie die öffentliche Origin fest, mit `-base-pathname` den Pfadpräfix.

| Konfigurierte Werte | Effektive Zugangsdaten |
|---|---|
| Keine | Authentifizierung deaktiviert |
| Nur Benutzername | Der Benutzername und ein kryptografisch zufälliges temporäres Passwort mit 32 Zeichen. Das Passwort wird beim Start einmal auf stderr ausgegeben |
| Nur Passwort | Benutzername `admin` und das konfigurierte Passwort |
| Beide Werte | Der konfigurierte Benutzername und das konfigurierte Passwort |

Ein generiertes Passwort ändert sich bei jedem Neustart. Lesen Sie es aus der
Prozessausgabe (`docker logs owlmail` beim Container-Beispiel), oder konfigurieren
Sie beide Werte für stabile Zugangsdaten. OwlMail startet nicht, wenn das
generierte Passwort nicht auf stderr geschrieben werden kann. Verwenden Sie
Basic Auth nur über localhost oder HTTPS.

## Optionale MCP-Tools über HTTP

Nur im Modus `standalone` lassen sich über HTTP mit konfiguriertem Web-Benutzernamen und Passwort vier zusätzliche Tools einzeln aktivieren. `delete_email` zeigt zunächst eine Vorschau. Zum Löschen sind die genaue ID und `dry_run: false` erforderlich. stdio bleibt bei sieben Nur-Lese-Tools.

| Argument | Umgebungsvariable | Standard | Beschreibung |
|---|---|---|---|
| `-mcp-extra-tools` | `OWLMAIL_MCP_EXTRA_TOOLS` | - | Optional in 0.17.1. Bei authentifiziertem HTTP-MCP einzeln aktivierbar, durch Kommas getrennt. `get_attachment` und `check_email` lesen nur. `mark_email_read` und `delete_email` ändern das Postfach. |
| `-mcp-clients-file` | `OWLMAIL_MCP_CLIENTS_FILE` | - | Mit `mcp-clients-file` erhält jeder HTTP-Agent ein eigenes Bearer-Token und eigene Tools. Nur `/mcp` wechselt von Basic Auth zu Bearer. Das Postfach bleibt gemeinsam. |

Lassen Sie die Origin-Prüfungen für Web und MCP aktiviert. Die Auswahl gilt für alle angemeldeten Clients der Instanz. Siehe [MCP-Referenz](../en/MCP-Reference.md#optional-http-tools).

## Reservierte Optionen für den Mehrbenutzerbetrieb

Die reguläre Binärdatei verweigert den Start mit `-mode multiuser`, auch nach einer erfolgreichen Prüfung mit `doctor`. Die folgenden Optionen beschreiben den [isolierten Testkandidaten](../en/Multiuser-Candidate.md). Dieser benötigt einen vertrauenswürdigen Identitätsproxy, SMTP-Systemkonten, TLS für AUTH und getrennte absolute Pfade für Postfach und Kontrolldatenbank.

Im Testkandidaten steht `0` bei `-mail-max-messages` für insgesamt 100000 Nachrichten und bei `-mail-max-disk-mb` für 10240 MiB. Bei Erreichen der Grenzen wird die neue Zustellung abgelehnt. `-mail-retention-days` muss auf `0` bleiben. MCP, REST-Kompatibilität, S3, Relay und Webhooks sind in diesem Modus gesperrt.

| Argument | Umgebungsvariable | Standard | Beschreibung |
|---|---|---|---|
| `-multiuser-max-pending` | `OWLMAIL_MULTIUSER_MAX_PENDING` | 1000 | Maximale Zahl noch nicht zugeordneter Postfächer |
| `-multiuser-rcpt-per-minute` | `OWLMAIL_MULTIUSER_RCPT_PER_MINUTE` | 60 | Maximale Anzahl neuer Postfächer pro Minute über SMTP RCPT |
| `-multiuser-auth-per-minute` | `OWLMAIL_MULTIUSER_AUTH_PER_MINUTE` | 120 | Maximale Zahl der SMTP-AUTH-Versuche pro Minute |
| `-multiuser-max-messages` | `OWLMAIL_MULTIUSER_MAX_MESSAGES` | 10000 | Maximale Nachrichtenzahl je Postfach |
| `-multiuser-max-disk-mb` | `OWLMAIL_MULTIUSER_MAX_DISK_MB` | 1024 | Maximaler Speicherplatz pro Postfach in MiB |
| `-pending-retention-days` | `OWLMAIL_PENDING_RETENTION_DAYS` | 7 | Aufbewahrungsdauer für Nachrichten in nicht zugeordneten Postfächern in Tagen |
| `-pending-empty-retention-hours` | `OWLMAIL_PENDING_EMPTY_RETENTION_HOURS` | 24 | Aufbewahrungsdauer für leere, nicht zugeordnete Postfächer in Stunden |
| `-pending-cleanup-interval` | `OWLMAIL_PENDING_CLEANUP_INTERVAL` | 1h | Bereinigungsintervall für nicht zugeordnete Postfächer |
| `-mode` | `OWLMAIL_MODE` | standalone | Reguläre Builds unterstützen nur `standalone` und verweigern `multiuser`. |
| `-identity-namespace` | `OWLMAIL_IDENTITY_NAMESPACE` | main | Stabiler Namensraum für Benutzerkennungen |
| `-identity-trusted-proxies` | `OWLMAIL_IDENTITY_TRUSTED_PROXIES` | - | Vertrauenswürdige Proxy-Netze in CIDR-Schreibweise |
| `-identity-subject-header` | `OWLMAIL_IDENTITY_SUBJECT_HEADER` | X-Auth-User | Header für die stabile Benutzerkennung |
| `-identity-email-header` | `OWLMAIL_IDENTITY_EMAIL_HEADER` | X-Auth-Email | Header für die E-Mail-Adresse |
| `-identity-verified-header` | `OWLMAIL_IDENTITY_VERIFIED_HEADER` | X-Auth-Email-Verified | Header für den Verifizierungsstatus der E-Mail-Adresse |
| `-claim-policy` | `OWLMAIL_CLAIM_POLICY` | - | Richtlinie für die Übernahme früherer Nachrichten. `explicit-history` oder `verified-email` |
| `-control-database` | `OWLMAIL_CONTROL_DATABASE` | - | Absoluter Pfad zur Kontrolldatenbank außerhalb des Mail-Verzeichnisses |
| `-system-smtp-accounts-file` | `OWLMAIL_SYSTEM_SMTP_ACCOUNTS_FILE` | - | Datei der SMTP-Systemkonten |
| `-recipient-allowed-domains` | `OWLMAIL_RECIPIENT_ALLOWED_DOMAINS` | - | Zulässige Empfängerdomains |
