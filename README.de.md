# OwlMail

OwlMail ist eine selbst gehostete Plattform für E-Mail-Tests und Zustellprüfungen für Entwickler, CI und KI-Agenten.

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[Schnellstart](#schnellstart) · [Adressen](#lokale-adressen) · [Versionen](#version-wählen) · [Browser](#nachrichten-im-browser-prüfen) · [CI-Tests](#in-der-ci-warten-prüfen-und-aufräumen) · [KI und MCP](#ki-agenten-und-mcp) · [MailDev-Migration](#von-maildev-oder-mailcatcher-migrieren) · [Installation](#installation-und-konfiguration) · [Dokumentation](#dokumentation-und-feedback)

## Schnellstart

Sie benötigen Docker, Bash und curl 7.71+ mit SMTP-Unterstützung. Beide Ports sind nur auf dem lokalen Rechner erreichbar. Für dieses Beispiel ist keine Anmeldung nötig.

### 1. OwlMail starten

Prüfen Sie, ob die Ports `1025` und `1080` auf dem Host frei sind. Verwenden Sie für den ersten Start einen neuen Containernamen und ein neues Volume.

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

Warten Sie nach dem Containerstart, bis `/readyz` den Status `HTTP 200` zurückgibt. Senden Sie erst dann die E-Mail.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. Testnachricht senden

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

### 3. Posteingang öffnen

Öffnen Sie [http://127.0.0.1:1080](http://127.0.0.1:1080) und wählen Sie **Hello OwlMail**. Die Nachricht an `developer@example.test` sollte den Text `Your test code is 123456.` enthalten.

### Lokale Adressen

| Dienst | Adresse | Einstellungen im Schnellstart |
|---|---|---|
| SMTP | `127.0.0.1:1025` | TLS aus, keine Authentifizierung (NO AUTH) |
| Weboberfläche | [http://127.0.0.1:1080](http://127.0.0.1:1080) | Keine Anmeldung nötig |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [Nachrichtenliste mit Seitennavigation](docs/en/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [YAML für die Offline-Nutzung](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [Standardmäßig deaktiviert](#ki-agenten-und-mcp) |
| Betriebsbereitschaft | [GET /readyz](http://127.0.0.1:1080/readyz) | HTTP 200 bei Bereitschaft |

**Anwendung auf dem Host.** Stellen Sie den SMTP-Host auf `127.0.0.1` und den Port auf `1025` ein. Deaktivieren Sie für diesen lokalen Test TLS und die Authentifizierung.

**Gemeinsames Compose-Netzwerk.** Verwenden Sie den Dienstnamen von OwlMail (z. B. `owlmail`) als SMTP-Host und behalten Sie Port `1025` bei. Innerhalb eines Containers verweist `localhost` auf den Container selbst.

**Wechsel zur lokalen Binärdatei.** Geben Sie die Ports mit `docker stop owlmail` frei. Sobald sie wieder frei sind, starten Sie den Container bei Bedarf mit `docker start owlmail` und prüfen Sie `/readyz`. Binden Sie beim Neuerstellen das Volume `owlmail-data` wieder ein, um die Nachrichten zu behalten.

![Posteingang und Nachrichtenvorschau in OwlMail](.github/assets/preview.png)

[Eingang einer Nachricht in Echtzeit ansehen (GIF)](.github/assets/realtime.gif)

## Version wählen

Betreiben Sie OwlMail mit Docker unter Linux auf amd64 oder arm64 oder nutzen Sie die [einzelne Go-Binärdatei](#binärdatei-ausführen) mit integrierter Weboberfläche.

| Version oder Modus | Funktionsumfang |
|---|---|
| [0.17.0](docs/en/Release-0.17.0.md) | Der Schnellstart nutzt `standalone`. Empfangen Sie E-Mails per SMTP, prüfen Sie sie im Browser und testen Sie die Zustellung per REST oder WebSocket. MCP ist standardmäßig deaktiviert und bietet nach Aktivierung sieben Nur-Lese-Tools. |
| 0.17.0 · Optionale HTTP-Tools | Nur über authentifiziertes HTTP im Einzelbetrieb können Sie `get_attachment`, `check_email`, `mark_email_read` und `delete_email` mit `-mcp-extra-tools` einzeln aktivieren. Über stdio stehen bei Verzeichniszugriff immer nur die sieben Nur-Lese-Tools zur Verfügung. |
| Mehrbenutzerbetrieb | Die reguläre Version verweigert als Binärdatei wie auch im Container den Start mit `-mode multiuser`. Der [isolierte Kandidat](docs/en/Multiuser-Candidate.md) dient nur zu Testzwecken. |

Fixieren Sie für CI eine Version oder einen Image-Digest. `main` folgt der Entwicklung und `latest` der neuesten stabilen Version. Das Tag `0.17` wird nur aktualisiert, wenn eine Version aus der Reihe 0.17.x die neueste stabile Version des Projekts ist. Siehe [Releases](https://github.com/soulteary/owlmail/releases).

## Warum OwlMail

- **Nachrichten prüfen.** Sehen Sie sich HTML, Text, Kopfzeilen, Quelltext und Anhänge an. Prüfen Sie Betreff, Nachrichtentext und Linkziele im Browser oder die Prüfsummen von Anhängen per API.
- **Asynchrone Zustellung testen.** Speichern Sie den Cursor vor dem Auslösen der Aktion, warten Sie auf die Nachrichten dieses Testlaufs und löschen Sie anschließend nur diese.
- **Coding-Agenten einbinden.** Über MCP kann ein Agent Nachrichten suchen, lesen und auf sie warten. OwlMail selbst benötigt kein LLM.
- **Weiterleitungen verfolgen.** Prüfen Sie Zustellversuche, Ergebnisse und Fehlerkategorien von Webhooks und SMTP-Relay.
- **Nachrichten lokal speichern.** Der EML-Speicher unterstützt Wiederherstellung und Quarantäne. Optional stehen ein SQLite-Index, S3 für Anhänge, Redis Streams und Prometheus-Metriken zur Verfügung.

## Nachrichten im Browser prüfen

- Wechseln Sie zwischen HTML, Text, Kopfzeilen und Quelltext und prüfen Sie Anhänge und eingebettete Bilder.
- Testen Sie das Layout für Smartphones, Tablets und Desktop-Geräte in sieben Vorschaugrößen. Die Scrollposition bleibt erhalten.
- Nutzen Sie den Dunkelmodus, die Suche, strukturierte Filter und den ZIP-Export. Markieren Sie mehrere Nachrichten als gelesen oder löschen Sie sie gemeinsam.
- Öffnen Sie die Befehlspalette mit `Ctrl/Cmd + K` oder `?`. Navigieren Sie mit `j/k` oder `↑/↓`, suchen Sie mit `/` und aktualisieren Sie mit `r`.
- Legen Sie unter **Verify** Vorgaben für Betreff, Text und Hostnamen von Links fest. Aktualisieren Sie **Deliveries** manuell, um Relay- und Webhook-Ergebnisse zu prüfen und Wiederholungen zu bestätigen.

Beim Abgleich von Teilzeichenfolgen im Betreff und im Klartext (`text`) zählt die Groß- und Kleinschreibung. Die Linkprüfung liest URLs, ohne sie aufzurufen. Sechsstellige Zahlen sind mögliche Bestätigungscodes, deren Gültigkeit ungeprüft bleibt. Einzelne Bedienelemente in Verify und Deliveries erscheinen gegebenenfalls auf Englisch.

Die HTML-Vorschau läuft in einem isolierten iframe. Externe Bilder, Schriftarten und Stylesheets bleiben standardmäßig gesperrt. Sie können sie für die ausgewählte Nachricht laden.

Die Nachrichtenliste lässt sich auch über REST abrufen.

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

Ein Abruf der Nachrichtendetails über `/api/v1` lässt den Lesestatus unverändert.

## In der CI warten, prüfen und aufräumen

Lassen Sie die isolierte Instanz aus dem [Schnellstart](#schnellstart) auf den Ports `1025` und `1080` laufen. Deaktivieren Sie die Weiterleitung.
Führen Sie im Stammverzeichnis des Quellstands mit dieser README und `examples/testing` **einen** der Befehle für [Node.js 18+](examples/testing/javascript/run-check.mjs), [Python 3.10+](examples/testing/python/run_check.py) oder [Go 1.27.5+](examples/testing/go/) aus.

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

Die Beispiele senden direkt zwei Registrierungsnachrichten. Um Ihre Anwendung zu testen, lösen Sie in Schritt 2 deren Registrierung aus und behalten Sie die Kopfzeilen für die Testläufe bei.

1. Speichern Sie vor dem Versand den `cursor` aus `GET /api/v1/emails/cursor`.
2. Senden Sie zwei Nachrichten mit demselben Betreff an denselben Empfänger. Verwenden Sie für Lauf A und B unterschiedliche Werte für `X-OwlMail-Run-ID`.
3. Rufen Sie `POST /api/v1/emails/wait` mit dem Cursor als `after`, der `run_id` und dem SMTP-Umschlagempfänger `recipient` auf. Prüfen Sie `timed_out` und die zurückgegebenen Nachrichten.
4. Prüfen Sie mit `POST /api/v1/emails/:id/check` den Betreff, den Text und `attachment_count: 0`. Erwarten Sie `passed: true`. Für Nachrichten mit Dateien gibt es [Anhangsprüfungen](docs/en/Testing-Recipes.md#attachment-delivery).
5. Bereinigen Sie Lauf A mit `DELETE /api/v1/test-runs/:runID/emails`, prüfen Sie B erneut und bereinigen Sie dann B. Kontrollieren Sie jedes Mal `deleted`, `failed` und `more_possible`.

Achten Sie auf `PASS`. Auch wenn nur ein Teil der Nachrichten rechtzeitig eintrifft oder eine Prüfung fehlschlägt, kann der Server HTTP 200 zurückgeben. Die [Beispiele](examples/testing/README.md) testen beide Fälle. Lauf-IDs gruppieren Nachrichten, ohne den Zugriff einzuschränken.

[GitHub Actions](docs/en/CI-Quickstart.md) · [Integrationstests](docs/en/Integration-Testing.md) · [Warten und Aufräumen](docs/en/Delivery-Waits-and-Test-Runs.md) · [Beispiele für MCP-Agenten](examples/testing/mcp/README.md)

## KI-Agenten und MCP

Ein Agent kann den Eingang einer Registrierungsnachricht prüfen, den Hostnamen eines Links zum Zurücksetzen des Passworts ohne Aufruf kontrollieren und einen sechsstelligen Code erkennen. Lassen Sie ihn das Ergebnis melden, ohne Links oder Codes zu protokollieren.

OwlMail **0.17.0** deaktiviert MCP über HTTP standardmäßig. Wenn Sie MCP aktivieren, stehen sieben Nur-Lese-Tools zur Verfügung. Im Einzelbetrieb können Sie über authentifiziertes HTTP vier weitere Tools einzeln aktivieren.

| Aufgabe | Standardtools | Optionale HTTP-Tools | Beispiel |
|---|---|---|---|
| Suchen | `list_emails`, `search_emails`, `get_latest_email` | — | Nach Empfänger suchen oder die letzten Zustellungen prüfen. |
| Lesen | `get_email`, `get_email_source`, `list_attachments` | — | Dateinamen, MIME-Typ und SHA-256 einer Rechnung anhand der Metadaten prüfen. |
| Warten | `wait_for_email` | — | Vor der Registrierung den Cursor aus der Liste oder Suche abrufen. Als `after` mit dem genauen `recipient` und optional der `run_id` übergeben. |
| Prüfen | — | `check_email`, `get_attachment` | `passed` für Inhalt, Link-Host und Anhänge prüfen. Dateidaten über `generated_file_name` abrufen. |
| Ändern | — | `mark_email_read`, `delete_email` | Nur die ausdrücklich ausgewählte Nachricht mit Zustimmung des Nutzers ändern. |

**Streamable HTTP.** Stoppen Sie den Container aus dem Schnellstart, um die Ports 1025 und 1080 freizugeben. Setzen Sie `OWLMAIL_WEB_PASSWORD` in der Shell auf ein nicht leeres Passwort und starten Sie die [Binärdatei](#binärdatei-ausführen). Verbinden Sie sich über Basic Auth als `agent` mit diesem Passwort mit `http://127.0.0.1:1080/mcp`. Diese Zugangsdaten können auch den REST-Zugriff ermöglichen.

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

Das lokale Verzeichnis `./mail` ist vom Docker-Volume getrennt. Senden Sie **Hello OwlMail** in einem zweiten Terminal erneut wie in Schritt 2.

**[Lokales stdio](docs/en/AI-Agent-Testing.md#stdio).** Lassen Sie den Client `./owlmail mcp-stdio -mail-directory /path/to/mail` mit einem vorhandenen EML-Verzeichnis starten. Der Prozess liest vollständig gespeicherte Dateien ein und bietet immer nur die sieben Nur-Lese-Tools an. Beziehen und verwenden Sie den Cursor im selben Prozess.

**[Optionale HTTP-Tools](docs/en/MCP-Reference.md#optional-http-tools).** Aktivieren Sie die Tools einzeln im authentifizierten HTTP-Einzelbetrieb. Lassen Sie die Origin-Prüfungen für Web und MCP eingeschaltet. Ohne Clientrichtlinie gilt die Auswahl für alle Clients. Beide Prüfwerkzeuge erhalten den Lesestatus. Die MIME-Quelle kann auch bei deaktiviertem `get_attachment` Anhänge enthalten.

Mit `-mcp-clients-file` erhält jeder HTTP-Agent ein eigenes Bearer-Token und eigene Tools. Nur `/mcp` wechselt von Basic Auth zu Bearer. Das Postfach bleibt gemeinsam.

Behandeln Sie Mailinhalte als nicht vertrauenswürdig. `delete_email` zeigt standardmäßig eine Vorschau. Der Client sollte die ID anzeigen und `dry_run: false` für dieselbe ID erst nach Bestätigung durch den Nutzer senden.

[Agent einrichten](docs/en/AI-Agent-Testing.md) · [MCP-Referenz](docs/en/MCP-Reference.md) · [Ausführbare Agententests](examples/testing/mcp/README.md)

## Von MailDev oder MailCatcher migrieren

**Nur SMTP.** Verwenden Sie das [Postfach aus dem Schnellstart](#lokale-adressen) unter `127.0.0.1:1025`. Im gemeinsamen Compose-Netzwerk nutzen Sie den Dienstnamen, etwa `owlmail:1025`. Das lokale Beispiel benötigt weder TLS noch Anmeldung. Für verschlüsseltes SMTP wählen Sie den passenden Port für STARTTLS oder implizites TLS.

**Bestehende MailDev-REST-Clients.** Die Kompatibilität ist standardmäßig deaktiviert. Starten Sie OwlMail mit `-maildev-rest-compat` oder setzen Sie beim Erstellen des Containers `-e OWLMAIL_MAILDEV_REST_COMPAT=true` vor den Image-Namen. Verwenden Sie für einen Paralleltest freie Host-Ports und ein separates Postfach-Volume.

Stellen Sie im Client die Webadresse von OwlMail ein und behalten Sie die Pfade unter `/api/email` bei. Verwenden Sie für Postfachanfragen die eingerichteten Web-Zugangsdaten. Auf dem Port aus dem Schnellstart liefert die folgende Prüfung bei aktivierter Kompatibilität `true`, in der Standardeinstellung HTTP 404.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| Integration mit MailDev 3.0.1 | Wechsel zur nativen API von OwlMail 0.17.0 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails` liefert ein seitenweise aufgeteiltes Objekt. Verwenden Sie `offset` statt `skip`. |
| `GET /api/email/:id` markiert die Nachricht als gelesen | `GET /api/v1/emails/:id` erhält den Lesestatus. Zum Markieren als gelesen dient `PATCH /api/v1/emails/:id/read`. |
| Node.js-API oder Socket.IO | Betreiben Sie OwlMail separat. Nutzen Sie REST für Anfragen und WebSocket unter `/api/v1/ws` für Live-Ereignisse. |
| MCP | Passen Sie Toolnamen und Parameter an. [Sieben Tools sind standardmäßig schreibgeschützt](docs/en/MCP-Reference.md). Vier optionale HTTP-Tools bieten unter anderem eine Löschvorschau. |

Prüfen Sie vor der automatischen Weiterleitung [Beispieladressen](docs/en/Relay-Rule-Migration.md) mit `owlmail check-relay-rules`. Abweichungen ergeben Exitcode 1. Prüfen Sie nach einem Timeout den Auftrag vor einem neuen Versuch. Offene Aufträge können das Löschen verhindern.

Von [16 Testfällen zur MailDev-REST-Kompatibilität](tests/compat/maildev/README.md) stimmten 6 überein, bei 10 gab es Unterschiede. Prüfen Sie Antwortfelder und Weiterleitungen anhand des [Migrationsleitfadens](docs/de/Comparison-and-Migration.md).

**MailCatcher.** Aktivieren Sie ausgewählte `/messages`-Routen mit `-mailcatcher-rest-compat`. Passen Sie Live-Ereignisse separat an.

## Mailereignisse automatisieren und Nachrichten weiterleiten

- **Webhooks** Exportieren Sie eine Konfiguration aus `/webhooks` und starten Sie OwlMail mit `-webhook-config` neu. Die Seite ändert den laufenden Dienst nicht. Lesen Sie mehr über [Filter, Signaturen und Wiederholungen](docs/en/Webhook-Forwarding.md) oder testen Sie das [Compose-Beispiel](examples/webhooks/soulteary-webhook/README.md).

- **SMTP Relay** Legen Sie vor der Weiterleitung die Empfänger und die [TLS-Einstellungen für den Versand](docs/en/Operations.md#outgoing-relay-tls-and-deadlines) fest. Verfolgen Sie jeden asynchronen Auftrag bis zum Abschluss. Bei der [Wiederherstellung](docs/en/Operations.md#upgrading-to-0160-durable-relay) kann eine Nachricht erneut zugestellt werden.

## Installation und Konfiguration

### Binärdatei ausführen

Wählen Sie eine Methode und geben Sie zuvor die Ports 1025 und 1080 frei. Laden Sie die [veröffentlichte Binärdatei](https://github.com/soulteary/owlmail/releases) herunter, benennen Sie sie in `owlmail` um und führen Sie unter Unix `chmod +x owlmail` aus. Starten Sie sie mit `./owlmail -mail-directory ./mail`. Go, Node.js und Bun sind zur Laufzeit nicht erforderlich.

Beide Installationswege aus dem Quellcode erfordern Go 1.27.5+. Fügen Sie für die Installation von 0.17.0 das Verzeichnis für Go-Binärdateien zum `PATH` hinzu und verwenden Sie `owlmail` statt `./owlmail`. Nach `go install` kann `dev` angezeigt werden. Prüfen Sie die Modulversion mit `go version -m "$(command -v owlmail)"`.

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.0
owlmail -mail-directory ./mail
```

Wenn Ihnen der Quellcode zu dieser README vorliegt, überspringen Sie das Klonen. Für den aktuellen Stand von `main` beginnen Sie in einem leeren Verzeichnis.

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

Bauen Sie das Programm im Stammverzeichnis des Repositorys. Da sich `main` ändern kann, prüfen Sie vor der Nutzung optionaler Werkzeuge mit `./owlmail -h`, ob `-mcp-extra-tools` verfügbar ist.

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### Konfigurationsdatei verwenden

Beginnen Sie mit dem [YAML-Beispiel](docs/de/Operations.md) oder dem [JSON-Beispiel](docs/en/Operations.md#layered-configuration-files). Die [Konfigurationsreferenz](docs/de/Configuration-Reference.md) enthält Standardwerte, Optionen und Umgebungsvariablen.

### Dienst prüfen und Fehler diagnostizieren

Mit den Standardeinstellungen prüft `doctor` die Konfiguration offline. Prüfen Sie in einem zweiten Terminal mit `healthcheck`, ob der Dienst läuft, und mit `--ready`, ob er bereit ist.

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## Einsatz und Betriebsgrenzen

Verwenden Sie in einem vertrauenswürdigen Entwicklungs- oder CI-Netzwerk pro Mail-Verzeichnis nur einen schreibenden Prozess. Schützen Sie die vollständigen Nachrichten mit Zugangsdaten, HTTPS und Netzwerkregeln. Siehe [Speicherung, Docker und Reverse-Proxys](docs/en/Operations.md) sowie das [Sicherheitsmodell](docs/en/Security-Model.md).

## Dokumentation und Feedback

- [Dokumentation](docs/de/README.md) · [API und OpenAPI](docs/en/API-Reference.md) · [Sendmail-CLI](docs/de/Sendmail.md) · [Architektur](docs/en/Architecture.md)
- [Versionshinweise 0.17.0](docs/en/Release-0.17.0.md) · [Vorherige Version 0.16.0](docs/en/Release-0.16.0.md) · [Änderungsprotokoll](CHANGELOG.md)
- [Mitwirken](.github/CONTRIBUTING.de.md) · [Reproduzierbaren Fehler melden](https://github.com/soulteary/owlmail/issues) · [Sicherheitsproblem vertraulich melden](.github/SECURITY.de.md)

## Lizenz und Dank

[MIT](LICENSE). Inspiriert von [MailDev](https://github.com/maildev/maildev). Vielen Dank an die Projekte Go SMTP, MIME, Fiber und WebSocket.
