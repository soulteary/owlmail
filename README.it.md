# OwlMail

OwlMail è una piattaforma self-hosted per testare le email e verificarne la consegna, destinata a sviluppatori, CI e agenti IA.

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[Avvio rapido](#avvio-rapido) · [Indirizzi](#indirizzi-locali) · [Versioni](#scegliere-la-versione) · [Browser](#esaminare-e-verificare-i-messaggi-nel-browser) · [Test CI](#attesa-verifica-e-pulizia-in-ci) · [IA e MCP](#agenti-ia-e-mcp) · [Migrazione da MailDev](#migrare-da-maildev-o-mailcatcher) · [Installazione](#installazione-e-configurazione-quotidiana) · [Documentazione](#documentazione-e-feedback)

## Avvio rapido

Usa Docker, Bash e curl 7.71+ con supporto SMTP. Questo esempio espone entrambe le porte solo sull’interfaccia di loopback e non richiede credenziali.

### 1. Avvia OwlMail

Verifica che le porte `1025` e `1080` dell’host siano libere. Al primo avvio scegli un nuovo nome per il contenitore e un nuovo volume.

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.1
```

Dopo l’avvio del contenitore, attendi che `/readyz` restituisca `HTTP 200` prima di inviare la mail.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. Invia un messaggio di prova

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

### 3. Apri la posta in arrivo

Apri [http://127.0.0.1:1080](http://127.0.0.1:1080) e seleziona **Hello OwlMail**. Il messaggio per `developer@example.test` dovrebbe contenere `Your test code is 123456.`

### Indirizzi locali

| Servizio | Indirizzo | Impostazioni di avvio rapido |
|---|---|---|
| SMTP | `127.0.0.1:1025` | TLS disattivato, nessuna autenticazione (NO AUTH) |
| Interfaccia Web | [http://127.0.0.1:1080](http://127.0.0.1:1080) | Nessuna credenziale richiesta |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [Elenco paginato dei messaggi](docs/en/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [YAML offline](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [Disattivato per impostazione predefinita](#agenti-ia-e-mcp) |
| Disponibilità | [GET /readyz](http://127.0.0.1:1080/readyz) | HTTP 200 quando il servizio è pronto |

**Applicazione sull’host.** Imposta il server SMTP su `127.0.0.1` e la porta su `1025`. Per questa prova locale disattiva TLS e autenticazione.

**Rete Compose condivisa.** Usa il nome del servizio OwlMail, ad esempio `owlmail`, come host SMTP e mantieni la porta `1025`. Dentro un contenitore `localhost` indica il contenitore stesso.

**Passaggio al binario locale.** Prima di avviarlo libera le porte con `docker stop owlmail`. Quando le porte sono di nuovo libere, puoi riavviare il contenitore con `docker start owlmail` e verificare `/readyz`. Se ricrei il contenitore, riutilizza il volume `owlmail-data` per conservare i messaggi.

![Posta in arrivo e anteprima di un messaggio in OwlMail](.github/assets/preview.png)

[Guarda l’arrivo di un messaggio in tempo reale (GIF)](.github/assets/realtime.gif)

## Scegliere la versione

Ospita OwlMail con Docker su Linux amd64 o arm64, oppure usa [un unico eseguibile Go](#eseguire-il-binario) con interfaccia Web integrata.

| Versione o modalità | Funzioni disponibili |
|---|---|
| [0.17.1](docs/en/Release-0.17.1.md) | L’avvio rapido usa la modalità `standalone`. Acquisisci email via SMTP, esaminale nel browser e verifica la consegna tramite REST o WebSocket. MCP è disattivato per impostazione predefinita e offre sette strumenti di sola lettura quando è attivo. |
| 0.17.1 · Strumenti HTTP facoltativi | Solo in modalità autonoma con HTTP autenticato puoi attivare singolarmente `get_attachment`, `check_email`, `mark_email_read` e `delete_email` con `-mcp-extra-tools`. L’accesso alla directory tramite stdio offre sempre solo i sette strumenti di sola lettura. |
| Modalità multiutente | La versione standard, sia come binario sia come immagine del contenitore, rifiuta l’avvio con `-mode multiuser`. La [versione candidata isolata](docs/en/Multiuser-Candidate.md) serve solo per i test. |

Per la CI fissa una versione o il digest dell’immagine. `main` segue lo sviluppo e `latest` l’ultima versione stabile. Il tag `0.17` viene aggiornato solo se la versione 0.17.x pubblicata è la più recente tra tutte le versioni stabili del progetto. Consulta i [file pubblicati](https://github.com/soulteary/owlmail/releases).

## Perché scegliere OwlMail

- **Esamina i messaggi.** Visualizza HTML, testo, intestazioni, sorgente e allegati. Controlla oggetto, corpo e host dei link nel browser o verifica gli hash degli allegati tramite API.
- **Verifica la consegna asincrona.** Salva un cursore prima di avviare l’azione nell’applicazione, attendi i messaggi dell’esecuzione e rimuovi solo quelli.
- **Collega un agente di sviluppo.** MCP consente di cercare, leggere e attendere messaggi. OwlMail non richiede un LLM.
- **Segui gli inoltri.** Esamina tentativi, risultati e categorie di errore dei webhook e del relay SMTP.
- **Conserva la posta in locale.** L’archivio EML supporta ripristino e quarantena. Puoi aggiungere un indice SQLite, S3 per gli allegati, Redis Streams e metriche Prometheus.

## Esaminare e verificare i messaggi nel browser

- Passa tra HTML, testo, intestazioni e sorgente. Esamina gli allegati e le immagini incorporate.
- Controlla il layout per telefoni, tablet e computer con sette larghezze di anteprima senza perdere la posizione di scorrimento.
- Usa la modalità scura, la ricerca, i filtri strutturati e l’esportazione ZIP. Seleziona più messaggi per segnarli come letti o eliminarli insieme.
- Apri la tavolozza dei comandi con `Ctrl/Cmd + K` o `?`. Usa `j/k` o `↑/↓` per spostarti, `/` per cercare e `r` per aggiornare.
- In **Verify** imposta i criteri per oggetto, corpo e host dei link. Aggiorna manualmente **Deliveries** per controllare i risultati di relay e webhook e confermare nuovi tentativi.

La ricerca di sottostringhe nell’oggetto e nel testo semplice (`text`) distingue maiuscole e minuscole. Il controllo dei link esamina gli URL senza aprirli. I numeri a sei cifre sono possibili codici di verifica, la cui validità va confermata. Alcuni comandi di Verify e Deliveries possono apparire in inglese.

L’anteprima HTML usa un iframe isolato. Immagini, caratteri e stili remoti sono bloccati per impostazione predefinita. Puoi caricarli per il messaggio selezionato.

Puoi anche elencare i messaggi tramite REST.

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

La lettura dei dettagli tramite `/api/v1` lascia invariato lo stato di lettura.

## Attesa, verifica e pulizia in CI

Lascia attiva l’istanza isolata dell’[avvio rapido](#avvio-rapido) sulle porte `1025` e `1080`, con l’inoltro disattivato.
Dalla radice del repository che contiene questo README e `examples/testing` della stessa revisione, esegui **un solo** comando per [Node.js 18+](examples/testing/javascript/run-check.mjs), [Python 3.10+](examples/testing/python/run_check.py) o [Go 1.27.5+](examples/testing/go/).

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

Gli esempi inviano direttamente due email di registrazione. Per testare l’applicazione, al punto 2 avvia la sua procedura di registrazione e conserva le intestazioni di esecuzione.

1. Salva il `cursor` restituito da `GET /api/v1/emails/cursor` prima di avviare l’invio.
2. Invia due messaggi con lo stesso oggetto allo stesso destinatario. Usa valori diversi per `X-OwlMail-Run-ID` nelle esecuzioni A e B.
3. Chiama `POST /api/v1/emails/wait` passando il cursore come `after`, il `run_id` e il destinatario della busta SMTP come `recipient`. Controlla `timed_out` e i messaggi restituiti.
4. Verifica oggetto, corpo e `attachment_count: 0` con `POST /api/v1/emails/:id/check`. Richiedi `passed: true`. Per i messaggi con file consulta i [controlli sugli allegati](docs/en/Testing-Recipes.md#attachment-delivery).
5. Pulisci A con `DELETE /api/v1/test-runs/:runID/emails`, ricontrolla B e poi pulisci B. Verifica ogni volta `deleted`, `failed` e `more_possible`.

Cerca `PASS` nel risultato. Anche se alla scadenza è arrivata solo una parte dei messaggi o un’asserzione fallisce, il server può restituire HTTP 200. Gli [esempi](examples/testing/README.md) verificano entrambi i casi. Gli ID di esecuzione raggruppano i messaggi senza limitarne l’accesso.

[GitHub Actions](docs/en/CI-Quickstart.md) · [Test di integrazione](docs/en/Integration-Testing.md) · [Regole di attesa e pulizia](docs/en/Delivery-Waits-and-Test-Runs.md) · [Esempi di agenti MCP](examples/testing/mcp/README.md)

## Agenti IA e MCP

Un agente può verificare l’arrivo di un’email di registrazione, controllare l’host di un link di reimpostazione della password senza aprirlo e segnalare un possibile codice a sei cifre. Chiedigli di comunicare l’esito senza registrare link o codici nei log.

OwlMail **0.17.1** tiene MCP su HTTP disattivato per impostazione predefinita. Quando lo attivi, hai a disposizione sette strumenti di sola lettura. In modalità autonoma con HTTP autenticato puoi attivare singolarmente altri quattro strumenti.

| Attività | Strumenti predefiniti | Strumenti HTTP facoltativi | Esempio |
|---|---|---|---|
| Cerca | `list_emails`, `search_emails`, `get_latest_email` | — | Cerca per destinatario o controlla le ultime consegne. |
| Leggi | `get_email`, `get_email_source`, `list_attachments` | — | Verifica nome del file, tipo MIME e SHA-256 di una fattura nei metadati. |
| Attendi | `wait_for_email` | — | Prima della registrazione ottieni il cursore dall’elenco o dalla ricerca. Passalo come `after` con il `recipient` esatto ed eventualmente il `run_id`. |
| Verifica | — | `check_email`, `get_attachment` | Controlla `passed` per le verifiche su contenuto, host dei link e allegati. Recupera i byte tramite `generated_file_name`. |
| Modifica | — | `mark_email_read`, `delete_email` | Modifica solo il messaggio selezionato dall’utente con la sua autorizzazione esplicita. |

**Streamable HTTP.** Arresta il contenitore dell’avvio rapido per liberare le porte 1025 e 1080. Imposta `OWLMAIL_WEB_PASSWORD` nella shell con una password non vuota e avvia il [binario](#eseguire-il-binario). Collegati a `http://127.0.0.1:1080/mcp` tramite Basic Auth con l’utente `agent` e la password scelta. Le stesse credenziali possono dare accesso a REST.

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

La directory locale `./mail` è separata dal volume Docker. Ripeti il passaggio 2 in un altro terminale per inviare **Hello OwlMail**.

**[stdio locale](docs/en/AI-Agent-Testing.md#stdio).** Fai avviare al client `./owlmail mcp-stdio -mail-directory /path/to/mail` su una directory EML esistente. Il processo legge i file salvati per intero e offre sempre solo i sette strumenti di sola lettura. Ottieni e usa il cursore nello stesso processo.

**[Strumenti HTTP facoltativi](docs/en/MCP-Reference.md#optional-http-tools).** Attivali singolarmente in modalità autonoma con HTTP autenticato e i controlli Origin di Web e MCP abilitati. In assenza di regole per client, la selezione è condivisa. Entrambi gli strumenti di verifica conservano lo stato di lettura. Il sorgente MIME può includere allegati anche quando `get_attachment` è disattivato.

Con `-mcp-clients-file` ogni agente HTTP ha un token Bearer e un elenco di strumenti dedicati. Solo `/mcp` passa da Basic a Bearer. La casella resta condivisa.

Tratta il contenuto delle email come dati non attendibili. `delete_email` mostra un’anteprima per impostazione predefinita. Il client deve mostrare l’ID e inviare `dry_run: false` per lo stesso ID solo dopo la conferma dell’utente.

[Configurare un agente](docs/en/AI-Agent-Testing.md) · [Riferimento MCP](docs/en/MCP-Reference.md) · [Test eseguibili per agenti](examples/testing/mcp/README.md)

## Migrare da MailDev o MailCatcher

**Solo SMTP.** Indica la [casella dell’avvio rapido](#indirizzi-locali) su `127.0.0.1:1025`. In una rete Compose condivisa usa il nome del servizio, ad esempio `owlmail:1025`. L’esempio locale funziona senza TLS né credenziali. Per cifrare SMTP scegli la porta corretta per STARTTLS o TLS implicito.

**Client REST MailDev esistenti.** La compatibilità è disattivata per impostazione predefinita. Avvia OwlMail con `-maildev-rest-compat` o aggiungi `-e OWLMAIL_MAILDEV_REST_COMPAT=true` prima del nome dell’immagine quando crei il contenitore. Per una prova in parallelo usa porte libere sull’host e un volume di posta separato.

Configura il client con l’indirizzo Web di OwlMail mantenendo i percorsi `/api/email`. Usa le credenziali Web configurate per accedere ai messaggi. Sulla porta dell’avvio rapido, il controllo seguente restituisce `true` con la compatibilità attiva e HTTP 404 con le impostazioni predefinite.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| Integrazione con MailDev 3.0.1 | Passaggio all’API nativa di OwlMail 0.17.1 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails` restituisce un oggetto paginato. Usa `offset` al posto di `skip`. |
| `GET /api/email/:id` segna il messaggio come letto | `GET /api/v1/emails/:id` conserva lo stato di lettura. Per segnarlo come letto usa `PATCH /api/v1/emails/:id/read`. |
| API Node.js o Socket.IO | Esegui OwlMail separatamente. Usa REST per le richieste e WebSocket su `/api/v1/ws` per gli eventi in tempo reale. |
| MCP | Aggiorna nomi e parametri. [Sette strumenti sono di sola lettura per impostazione predefinita](docs/en/MCP-Reference.md). Quattro strumenti HTTP facoltativi includono l’anteprima della cancellazione. |

Prima di attivare l’inoltro automatico, [confronta i destinatari di prova](docs/en/Relay-Rule-Migration.md) con `owlmail check-relay-rules`. Il codice 1 indica differenze. Dopo un timeout verifica il processo prima di riprovare. Un inoltro in sospeso può impedire la cancellazione.

Nei [16 casi di compatibilità REST MailDev](tests/compat/maildev/README.md), 6 hanno dato gli stessi risultati e 10 hanno mostrato differenze. Controlla i campi delle risposte e gli inoltri nella [guida alla migrazione](docs/it/Comparison-and-Migration.md).

**MailCatcher.** Abilita alcune rotte `/messages` con `-mailcatcher-rest-compat`. Adatta separatamente gli eventi in tempo reale.

## Automatizzare gli eventi e inoltrare la posta

- **Webhooks** Esporta una configurazione da `/webhooks` e riavvia con `-webhook-config`. La pagina lascia invariato il servizio in esecuzione. Leggi come gestire [filtri, firme e nuovi tentativi](docs/en/Webhook-Forwarding.md) o prova [l’esempio Compose](examples/webhooks/soulteary-webhook/README.md).

- **SMTP Relay** Scegli i destinatari e le [impostazioni TLS in uscita](docs/en/Operations.md#outgoing-relay-tls-and-deadlines) prima di inoltrare. Segui ogni attività asincrona fino al completamento. Il [ripristino](docs/en/Operations.md#upgrading-to-0160-durable-relay) può ripetere una consegna.

## Installazione e configurazione quotidiana

### Eseguire il binario

Scegli un metodo e libera prima le porte 1025 e 1080. Scarica un [binario pubblicato](https://github.com/soulteary/owlmail/releases), rinominalo `owlmail` ed esegui `chmod +x owlmail` su Unix. Avvialo con `./owlmail -mail-directory ./mail`. Per eseguirlo non occorrono Go, Node.js o Bun.

Entrambi i metodi di installazione da sorgente richiedono Go 1.27.5+. Per installare la versione 0.17.1 aggiungi la directory dei binari Go al `PATH` e usa `owlmail` al posto di `./owlmail`. Dopo `go install` il programma può mostrare `dev`. Verifica la versione del modulo con `go version -m "$(command -v owlmail)"`.

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.1
owlmail -mail-directory ./mail
```

Se hai già i sorgenti di questo README, salta la clonazione. Per provare il ramo `main` del progetto parti da una directory vuota.

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

Compila dalla radice del repository. Il ramo `main` può cambiare. Prima di usare gli strumenti opzionali verifica che `./owlmail -h` elenchi `-mcp-extra-tools`.

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### Usare un file di configurazione

Parti dall’[esempio YAML](docs/it/Operations.md) o dall’[esempio JSON](docs/en/Operations.md#layered-configuration-files). Consulta il [riferimento di configurazione](docs/it/Configuration-Reference.md) per valori predefiniti, opzioni e variabili d’ambiente.

### Diagnostica e controlli del servizio

Con le impostazioni predefinite, `doctor` verifica la configurazione offline. In un secondo terminale usa `healthcheck` per controllare che il servizio sia in esecuzione e `--ready` per verificare che sia pronto.

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## Ambito e limiti di utilizzo

In una rete di sviluppo o CI fidata usa un solo processo di scrittura per ogni directory di posta. Proteggi i messaggi completi con credenziali, HTTPS e controlli di rete. Consulta [archiviazione, Docker e proxy inversi](docs/en/Operations.md) e il [modello di sicurezza](docs/en/Security-Model.md).

## Documentazione e feedback

- [Documentazione](docs/it/README.md) · [API e OpenAPI](docs/en/API-Reference.md) · [CLI sendmail](docs/it/Sendmail.md) · [Architettura](docs/en/Architecture.md)
- [Note di rilascio 0.17.1](docs/en/Release-0.17.1.md) · [Versione precedente 0.17.0](docs/en/Release-0.17.0.md) · [Registro delle modifiche](CHANGELOG.md)
- [Contribuire](.github/CONTRIBUTING.it.md) · [Segnalare un problema riproducibile](https://github.com/soulteary/owlmail/issues) · [Segnalare un problema di sicurezza in privato](.github/SECURITY.it.md)

## Licenza e ringraziamenti

[MIT](LICENSE). Ispirato a [MailDev](https://github.com/maildev/maildev). Grazie ai progetti Go SMTP, MIME, Fiber e WebSocket.
