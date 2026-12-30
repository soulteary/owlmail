# Riferimento di configurazione

[Avvio rapido](../../README.it.md) · [English](../en/Configuration-Reference.md) · [简体中文](../zh-CN/Configuration-Reference.md)

Questa guida descrive la modalità autonoma di [OwlMail 0.17.1](../en/Release-0.17.1.md). Gli strumenti MCP facoltativi e le opzioni sperimentali sono in tabelle separate. Nella colonna dei valori predefiniti `-` indica un valore non impostato.

## Ordine di precedenza

Gli argomenti della riga di comando prevalgono sulle variabili d’ambiente MailDev elencate. Seguono le variabili OwlMail, il file YAML o JSON a un solo livello e infine i valori predefiniti. Nel file usa i nomi delle opzioni senza il `-` iniziale. Vedi anche gli [esempi di configurazione e autenticazione](Operations.md).

Con `-smtp 0` e `-web 0` il sistema sceglie le porte. `-smtps-port 0` disattiva SMTPS. La [guida operativa](../en/Operations.md#os-selected-ports-for-parallel-tests) spiega come individuare gli indirizzi e verificare il servizio.

Per impostazione predefinita SMTP accetta messaggi senza autenticazione (NO AUTH). Configura insieme `-smtp-user` e `-smtp-password` e proteggi l’accesso con TLS.

## Opzioni della modalità autonoma

| Opzione | Variabile d’ambiente | Valore predefinito | Descrizione |
|---|---|---|---|
| `-smtp` | `MAILDEV_SMTP_PORT` / `OWLMAIL_SMTP_PORT` | 1025 | Porta SMTP. Con `0` il sistema sceglie la porta. |
| `-ip` | `MAILDEV_IP` / `OWLMAIL_SMTP_HOST` | localhost | Indirizzo di ascolto SMTP |
| `-smtp-max-message-mb` | `OWLMAIL_SMTP_MAX_MESSAGE_MB` | 100 | Dimensione massima dei messaggi in ingresso in MiB |
| `-smtp-max-concurrency` | `OWLMAIL_SMTP_MAX_CONCURRENCY` | 8 | Transazioni DATA simultanee per processo tra SMTP, STARTTLS e SMTPS. `0` indica nessun limite. A capacità piena restituisce l’errore temporaneo `451 4.3.2` |
| `-smtp-read-timeout` | `OWLMAIL_SMTP_READ_TIMEOUT` | 10s | Timeout di lettura per comandi SMTP e DATA |
| `-smtp-write-timeout` | `OWLMAIL_SMTP_WRITE_TIMEOUT` | 10s | Timeout di scrittura delle risposte SMTP |
| `-smtp-max-recipients` | `OWLMAIL_SMTP_MAX_RECIPIENTS` | 50 | Numero massimo di destinatari per messaggio |
| `-disable-web` | `OWLMAIL_DISABLE_WEB` | false | Eseguire solo SMTP, senza listener HTTP |
| `-web` | `MAILDEV_WEB_PORT` / `OWLMAIL_WEB_PORT` | 1080 | Porta Web. Con `0` il sistema sceglie la porta. |
| `-web-ip` | `MAILDEV_WEB_IP` / `OWLMAIL_WEB_HOST` | localhost | Indirizzo di ascolto Web |
| `-web-external-url` | `OWLMAIL_WEB_EXTERNAL_URL` | - | Origin HTTP(S) visibile dal browser per i deep link. Configura separatamente il sottopercorso con `-base-pathname` |
| `-web-allowed-origins` | `OWLMAIL_WEB_ALLOWED_ORIGINS` | - | Origini browser aggiuntive accettate su UI Web e API REST, oltre a quelle di OwlMail. `*` disattiva la convalida dell'origine |
| `-base-pathname` | `MAILDEV_BASE_PATHNAME` / `OWLMAIL_BASE_PATHNAME` | - | Prefisso del percorso URL come `/owlmail`. La radice resta predefinita |
| `-maildev-rest-compat` | `OWLMAIL_MAILDEV_REST_COMPAT` | false | Abilita esplicitamente il facade REST MailDev sotto `/api`. Socket.IO resta incompatibile |
| `-metrics-enabled` | `OWLMAIL_METRICS_ENABLED` | false | Espone metriche Prometheus su `/metrics` rispettando il percorso base. Usa la Basic Auth Web se configurata |
| `-mcp-enabled` | `OWLMAIL_MCP_ENABLED` | false | Abilita MCP su Streamable HTTP in `/mcp`, in sola lettura per impostazione predefinita. |
| `-mcp-session-timeout` | `OWLMAIL_MCP_SESSION_TIMEOUT` | 30m | Inattività massima delle sessioni MCP precedenti e limite per le attese |
| `-mcp-shutdown-timeout` | `OWLMAIL_MCP_SHUTDOWN_TIMEOUT` | 5s | Termine per chiudere le sessioni MCP durante l'arresto |
| `-mcp-allowed-origins` | `OWLMAIL_MCP_ALLOWED_ORIGINS` | - | Origini browser aggiuntive accettate su `/mcp`, oltre a quelle di OwlMail. `*` disattiva la convalida dell'origine |
| `-mail-directory` | `MAILDEV_MAIL_DIRECTORY` / `OWLMAIL_MAIL_DIR` | - | Directory locale dei messaggi |
| `-mail-retention-days` | `OWLMAIL_MAIL_RETENTION_DAYS` | 0 | Conservazione in giorni. `0` disattiva il limite. |
| `-mail-max-messages` | `OWLMAIL_MAIL_MAX_MESSAGES` | 0 | Numero massimo di messaggi. `0` disattiva il limite. |
| `-mail-max-disk-mb` | `OWLMAIL_MAIL_MAX_DISK_MB` | 0 | Spazio massimo in MiB. `0` disattiva il limite. |
| `-mail-cleanup-interval` | `OWLMAIL_MAIL_CLEANUP_INTERVAL` | 1h | Intervallo di pulizia automatica |
| `-mail-index-path` | `OWLMAIL_MAIL_INDEX_PATH` | - | Percorso opzionale per un indice SQLite ricostruibile. I file EML restano la fonte autorevole |
| `-s3-enabled` | `OWLMAIL_S3_ENABLED` | false | Memorizza gli allegati decodificati in uno storage compatibile S3 |
| `-s3-endpoint` | `OWLMAIL_S3_ENDPOINT` | - | Endpoint S3 personalizzato. Vuoto usa AWS S3 |
| `-s3-region` | `OWLMAIL_S3_REGION` | us-east-1 | Regione S3 |
| `-s3-bucket` | `OWLMAIL_S3_BUCKET` | - | Bucket esistente per gli allegati |
| `-s3-prefix` | `OWLMAIL_S3_PREFIX` | owlmail/attachments | Prefisso delle chiavi oggetto |
| `-s3-access-key` | `OWLMAIL_S3_ACCESS_KEY` | - | Chiave di accesso statica opzionale |
| `-s3-secret-key` | `OWLMAIL_S3_SECRET_KEY` | - | Chiave segreta statica opzionale |
| `-s3-session-token` | `OWLMAIL_S3_SESSION_TOKEN` | - | Token di sessione opzionale |
| `-s3-use-path-style` | `OWLMAIL_S3_USE_PATH_STYLE` | false | Usa l’indirizzamento bucket path-style |
| `-s3-startup-check` | `OWLMAIL_S3_STARTUP_CHECK` | false | Interrompe l’avvio se il primo controllo S3 in sola lettura fallisce |
| `-s3-health-check-interval` | `OWLMAIL_S3_HEALTH_CHECK_INTERVAL` | 30s | Intervallo dei controlli readiness S3 in background |
| `-s3-health-check-timeout` | `OWLMAIL_S3_HEALTH_CHECK_TIMEOUT` | 5s | Timeout per ogni controllo readiness S3 |
| `-web-user` | `MAILDEV_WEB_USER` / `OWLMAIL_WEB_USER` | - | Nome utente per HTTP Basic Auth |
| `-web-password` | `MAILDEV_WEB_PASS` / `OWLMAIL_WEB_PASSWORD` | - | Password per HTTP Basic Auth |
| `-https` | `MAILDEV_HTTPS` / `OWLMAIL_HTTPS_ENABLED` | false | Attiva HTTPS |
| `-https-cert` | `MAILDEV_HTTPS_CERT` / `OWLMAIL_HTTPS_CERT` | - | File del certificato HTTPS |
| `-https-key` | `MAILDEV_HTTPS_KEY` / `OWLMAIL_HTTPS_KEY` | - | File della chiave privata HTTPS |
| `-outgoing-host` | `MAILDEV_OUTGOING_HOST` / `OWLMAIL_OUTGOING_HOST` | - | Server SMTP in uscita |
| `-outgoing-port` | `MAILDEV_OUTGOING_PORT` / `OWLMAIL_OUTGOING_PORT` | 587 | Porta SMTP in uscita |
| `-outgoing-user` | `MAILDEV_OUTGOING_USER` / `OWLMAIL_OUTGOING_USER` | - | Nome utente SMTP in uscita |
| `-outgoing-pass` | `MAILDEV_OUTGOING_PASS` / `OWLMAIL_OUTGOING_PASSWORD` | - | Password SMTP in uscita |
| `-outgoing-secure` | `MAILDEV_OUTGOING_SECURE` / `OWLMAIL_OUTGOING_SECURE` | false | Alias MailDev per TLS implicito/SMTPS |
| `-outgoing-tls-mode` | `OWLMAIL_OUTGOING_TLS_MODE` | - | Se omesso: `plain`. Altrimenti `starttls` obbligatorio o `smtps` implicito |
| `-outgoing-insecure-skip-verify` | `OWLMAIL_OUTGOING_INSECURE_SKIP_VERIFY` | false | Disabilita verifica certificato/host (non sicuro) |
| `-outgoing-connect-timeout` | `OWLMAIL_OUTGOING_CONNECT_TIMEOUT` | 10s | Timeout connessione/saluto |
| `-outgoing-tls-handshake-timeout` | `OWLMAIL_OUTGOING_TLS_HANDSHAKE_TIMEOUT` | 10s | Timeout handshake TLS |
| `-outgoing-auth-timeout` | `OWLMAIL_OUTGOING_AUTH_TIMEOUT` | 10s | Timeout AUTH |
| `-outgoing-envelope-timeout` | `OWLMAIL_OUTGOING_ENVELOPE_TIMEOUT` | 10s | Timeout MAIL/RCPT |
| `-outgoing-data-timeout` | `OWLMAIL_OUTGOING_DATA_TIMEOUT` | 30s | Timeout DATA |
| `-outgoing-quit-timeout` | `OWLMAIL_OUTGOING_QUIT_TIMEOUT` | 5s | Timeout QUIT |
| `-auto-relay` | `MAILDEV_AUTO_RELAY` / `OWLMAIL_AUTO_RELAY` | false | Attiva l’inoltro automatico |
| `-auto-relay-addr` | `MAILDEV_AUTO_RELAY_ADDR` / `OWLMAIL_AUTO_RELAY_ADDR` | - | Destinatario fisso per l’inoltro automatico |
| `-auto-relay-rules` | `MAILDEV_AUTO_RELAY_RULES` / `OWLMAIL_AUTO_RELAY_RULES` | - | File JSON delle regole di inoltro automatico |
| `-webhook-config` | `OWLMAIL_WEBHOOK_CONFIG` | - | File JSON di configurazione dei webhook |
| `-webhook-max-concurrency` | `OWLMAIL_WEBHOOK_MAX_CONCURRENCY` | 8 | Consegne Webhook simultanee. `0` disabilita il limite |
| `-webhook-redis-url` | `OWLMAIL_WEBHOOK_REDIS_URL` | - | URL Redis per la consegna persistente dei webhook |
| `-webhook-redis-prefix` | `OWLMAIL_WEBHOOK_REDIS_PREFIX` | owlmail:webhooks | Prefisso delle chiavi Redis Streams |
| `-webhook-shutdown-timeout` | `OWLMAIL_WEBHOOK_SHUTDOWN_TIMEOUT` | 15s | Tempo massimo per completare i webhook in corso all’arresto |
| `-smtp-user` | `MAILDEV_INCOMING_USER` / `OWLMAIL_SMTP_USER` | - | Nome utente SMTP in ingresso. Insieme alla password rende AUTH obbligatorio |
| `-smtp-password` | `MAILDEV_INCOMING_PASS` / `OWLMAIL_SMTP_PASSWORD` | - | Password SMTP in ingresso. Insieme al nome utente rende AUTH obbligatorio |
| `-smtp-auth-require-tls` | `OWLMAIL_SMTP_AUTH_REQUIRE_TLS` | false | Rifiuta PLAIN/LOGIN prima di TLS. Richiede SMTP TLS attivo |
| `-tls` | `MAILDEV_INCOMING_SECURE` / `OWLMAIL_TLS_ENABLED` | false | Attiva TLS per SMTP in ingresso |
| `-tls-cert` | `MAILDEV_INCOMING_CERT` / `OWLMAIL_TLS_CERT` | - | File del certificato TLS per SMTP |
| `-tls-key` | `MAILDEV_INCOMING_KEY` / `OWLMAIL_TLS_KEY` | - | File della chiave privata TLS per SMTP |
| `-smtps-port` | `OWLMAIL_SMTPS_PORT` | 465 | Porta del listener TLS implicito (SMTPS) quando TLS è abilitato. `0` non avvia alcun listener SMTPS |
| `-log-level` | `MAILDEV_VERBOSE` / `MAILDEV_SILENT` / `OWLMAIL_LOG_LEVEL` | normal | Livello di registrazione dei log |
| `-mailcatcher-rest-compat` | `OWLMAIL_MAILCATCHER_REST_COMPAT` | false | Abilita la compatibilità REST MailCatcher opzionale |
| `-config` | `OWLMAIL_CONFIG_FILE` | - | Carica un file YAML o JSON all’avvio. CLI e ambiente hanno priorità |
| `-listen-info-file` | `OWLMAIL_LISTEN_INFO_FILE` | - | Scrive gli indirizzi effettivi in modo atomico in un file JSON privato. Usare un percorso diverso per ogni istanza. |
| `-log-format` | `OWLMAIL_LOG_FORMAT` | console | Formato dei log: `console` o `json` |
| `-use-uuid-for-email-id` | `OWLMAIL_USE_UUID_FOR_EMAIL_ID` | false | Usa UUID per i nuovi messaggi. Gli ID predefiniti sono composti da otto caratteri casuali. |

## Autenticazione Web e proxy inverso

Se TLS termina sul proxy inverso, imposta `OWLMAIL_WEB_EXTERNAL_SCHEME` su `https`. Usa `-web-external-url` per l’origine pubblica e `-base-pathname` per il prefisso del percorso.

| Valori configurati | Credenziali effettive |
|---|---|
| Nessuno | Autenticazione disabilitata |
| Solo nome utente | Il nome utente e una password temporanea casuale crittograficamente sicura di 32 caratteri, stampata una volta su stderr all’avvio |
| Solo password | Nome utente `admin` e password configurata |
| Entrambi i valori | Nome utente e password configurati |

Una password generata cambia a ogni riavvio. Leggila dall’output del processo
(`docker logs owlmail` nell’esempio con container), oppure configura entrambi i
valori per ottenere credenziali stabili. OwlMail non si avvia se non può scrivere
la password generata su stderr. Usa Basic Auth solo tramite localhost o HTTPS.

## Strumenti MCP facoltativi su HTTP

I quattro strumenti aggiuntivi si attivano singolarmente solo via HTTP in modalità `standalone`, con utente e password Web configurati. `delete_email` mostra un’anteprima per impostazione predefinita. Per eliminare il messaggio occorrono l’ID esatto e `dry_run: false`. stdio mantiene i sette strumenti di sola lettura.

| Opzione | Variabile d’ambiente | Valore predefinito | Descrizione |
|---|---|---|---|
| `-mcp-extra-tools` | `OWLMAIL_MCP_EXTRA_TOOLS` | - | Facoltativo in 0.17.1. Su HTTP autenticato si possono attivare i singoli strumenti separandone i nomi con virgole. `get_attachment` e `check_email` sono di sola lettura. `mark_email_read` e `delete_email` modificano la casella. |
| `-mcp-clients-file` | `OWLMAIL_MCP_CLIENTS_FILE` | - | Con `mcp-clients-file` ogni agente HTTP ha un token Bearer e un elenco di strumenti dedicati. Solo `/mcp` passa da Basic a Bearer. La casella resta condivisa. |

Mantieni attivi i controlli Origin per Web e MCP. Tutti i client autenticati dell’istanza condividono la selezione. Vedi il [riferimento MCP](../en/MCP-Reference.md#optional-http-tools).

## Opzioni riservate alla modalità multiutente

Il binario standard rifiuta l’avvio con `-mode multiuser` anche dopo un controllo positivo di `doctor`. Le opzioni seguenti descrivono la [versione candidata isolata](../en/Multiuser-Candidate.md). Richiede un proxy di identità fidato, account SMTP di sistema, TLS per AUTH e percorsi assoluti separati per la posta e il database di controllo.

Nella versione candidata il valore `0` indica un limite globale di 100000 messaggi per `-mail-max-messages` e di 10240 MiB per `-mail-max-disk-mb`. Superati questi limiti, le nuove consegne vengono rifiutate. `-mail-retention-days` deve restare a `0`. MCP, le interfacce di compatibilità REST, S3, il relay e i webhook sono disabilitati in questa modalità.

| Opzione | Variabile d’ambiente | Valore predefinito | Descrizione |
|---|---|---|---|
| `-multiuser-max-pending` | `OWLMAIL_MULTIUSER_MAX_PENDING` | 1000 | Numero massimo di caselle in attesa di assegnazione |
| `-multiuser-rcpt-per-minute` | `OWLMAIL_MULTIUSER_RCPT_PER_MINUTE` | 60 | Numero massimo di caselle create al minuto tramite SMTP RCPT |
| `-multiuser-auth-per-minute` | `OWLMAIL_MULTIUSER_AUTH_PER_MINUTE` | 120 | Numero massimo di tentativi SMTP AUTH al minuto |
| `-multiuser-max-messages` | `OWLMAIL_MULTIUSER_MAX_MESSAGES` | 10000 | Numero massimo di messaggi per casella |
| `-multiuser-max-disk-mb` | `OWLMAIL_MULTIUSER_MAX_DISK_MB` | 1024 | Spazio massimo per casella in MiB |
| `-pending-retention-days` | `OWLMAIL_PENDING_RETENTION_DAYS` | 7 | Giorni di conservazione dei messaggi nelle caselle in attesa |
| `-pending-empty-retention-hours` | `OWLMAIL_PENDING_EMPTY_RETENTION_HOURS` | 24 | Ore di conservazione delle caselle vuote in attesa |
| `-pending-cleanup-interval` | `OWLMAIL_PENDING_CLEANUP_INTERVAL` | 1h | Intervallo di pulizia delle caselle in attesa |
| `-mode` | `OWLMAIL_MODE` | standalone | La versione standard supporta solo `standalone` e rifiuta `multiuser`. |
| `-identity-namespace` | `OWLMAIL_IDENTITY_NAMESPACE` | main | Spazio dei nomi stabile per le identità |
| `-identity-trusted-proxies` | `OWLMAIL_IDENTITY_TRUSTED_PROXIES` | - | Reti dei proxy fidati in formato CIDR |
| `-identity-subject-header` | `OWLMAIL_IDENTITY_SUBJECT_HEADER` | X-Auth-User | Intestazione dell’identificativo stabile dell’utente |
| `-identity-email-header` | `OWLMAIL_IDENTITY_EMAIL_HEADER` | X-Auth-Email | Intestazione dell’indirizzo email |
| `-identity-verified-header` | `OWLMAIL_IDENTITY_VERIFIED_HEADER` | X-Auth-Email-Verified | Intestazione dello stato di verifica dell’indirizzo |
| `-claim-policy` | `OWLMAIL_CLAIM_POLICY` | - | Criterio di assegnazione dello storico. `explicit-history` o `verified-email` |
| `-control-database` | `OWLMAIL_CONTROL_DATABASE` | - | Percorso assoluto del database di controllo esterno alla directory di posta |
| `-system-smtp-accounts-file` | `OWLMAIL_SYSTEM_SMTP_ACCOUNTS_FILE` | - | File degli account di sistema SMTP |
| `-recipient-allowed-domains` | `OWLMAIL_RECIPIENT_ALLOWED_DOMAINS` | - | Domini dei destinatari consentiti |
