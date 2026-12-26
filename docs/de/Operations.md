# OwlMail im Testbetrieb

[Konfigurationsreferenz](Configuration-Reference.md) · [Vollständiges Betriebshandbuch (Englisch)](../en/Operations.md)

Die folgenden Beispiele sind Alternativen. Bereiten Sie die [Binärdatei](../../README.de.md#binärdatei-ausführen) vor und geben Sie die Ports 1025 und 1080 frei. Ersetzen Sie die Zertifikats- und Schlüsselpfade durch die Pfade Ihrer Testumgebung.

## Lokale Ports und Speicherung

Im Container lauscht OwlMail auf allen Schnittstellen. Veröffentlichen Sie die Ports wie im [Schnellstart](../../README.de.md#schnellstart) nur auf der Loopback-Adresse des Hosts. Mit `-p 127.0.0.1:1025:1025` und `-p 127.0.0.1:1080:1080` vermeiden Sie, dass das offene Testpostfach über alle Netzwerkschnittstellen erreichbar ist.

Speichern Sie diese Konfiguration als `owlmail.yaml` in einem neuen Verzeichnis. Sie bewahrt Nachrichten sieben Tage auf. Lassen Sie immer nur eine Instanz in das Mail-Verzeichnis schreiben.

```yaml
smtp: 1025
web: 1080
mail-directory: ./mail
mail-retention-days: 7
```

```bash
./owlmail -config ./owlmail.yaml
```

Die Option `-use-uuid-for-email-id` oder `OWLMAIL_USE_UUID_FOR_EMAIL_ID=true` erzeugt für neue Nachrichten UUIDs. Die IDs bereits gespeicherter Nachrichten bleiben unverändert.

## Eingehendes SMTP und STARTTLS

Ohne `-smtp-user` und `-smtp-password` verwendet OwlMail standardmäßig **NO AUTH**. Nicht authentifizierte Zustellung ist erlaubt. PLAIN/LOGIN werden
dennoch angeboten und beliebige Zugangsdaten akzeptiert, damit Anwendungen mit
obligatorischen SMTP-Zugangsdaten ohne Serverkonfiguration getestet werden
können. Sind beide Werte gesetzt, ist SMTP AUTH erforderlich. Ein einzelner
Wert verhindert den Start, statt unbemerkt auf NO AUTH zurückzufallen.

Aktivieren Sie `-smtp-auth-require-tls` (oder
`OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true`) zusammen mit SMTP TLS, damit Zugangsdaten
nicht über eine unverschlüsselte Verbindung übertragen werden. SMTP im Klartext
bietet PLAIN/LOGIN dann weder an noch akzeptiert es diese Verfahren. Nach
STARTTLS und über SMTPS funktioniert AUTH weiterhin. Die anonyme Zustellung im
NO-AUTH-Modus bleibt erhalten. Ohne aktivierte, nutzbare SMTP-TLS-Konfiguration
verhindert diese Option den Start.

> [!WARNING]
> NO AUTH bietet absichtlich keine Zugriffskontrolle. PLAIN/LOGIN sind für die
> Entwicklung auch ohne TLS erlaubt. Verwenden Sie echte Zugangsdaten nur mit
> TLS und isolieren Sie den Listener.

```bash
./owlmail \
  -tls \
  -tls-cert /path/to/cert.pem \
  -tls-key /path/to/key.pem \
  -smtps-port 0 \
  -smtp 1025
```

Das Beispiel nutzt STARTTLS auf Port 1025. Mit `-smtps-port 0` bleibt der zusätzliche SMTPS-Listener aus. Für implizites TLS ist Port 465 voreingestellt. Wählen Sie bei fehlenden Rechten einen höheren Port. Wenn sich der konfigurierte Port nicht binden lässt, bricht der Start ab.

## HTTPS für die Weboberfläche

HTTPS schützt den Webzugang. SMTP-TLS und die [Web-Authentifizierung](Configuration-Reference.md) werden separat konfiguriert.

```bash
./owlmail \
  -https \
  -https-cert /path/to/cert.pem \
  -https-key /path/to/key.pem \
  -web 1080
```

## Weiterleitung an einen SMTP-Testserver

Ersetzen Sie `smtp.example.test` in beiden Beispielen durch Ihren STARTTLS-Testserver. Falls dieser eine Anmeldung verlangt, setzen Sie `OWLMAIL_OUTGOING_USER` und `OWLMAIL_OUTGOING_PASSWORD` in der Umgebung.

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls
```

`starttls` schlägt ohne angekündigtes STARTTLS oder bei TLS-/Zertifikatsfehlern
fehl und fällt nie auf Klartext zurück. `smtps` verwendet TLS ab Verbindungsaufbau.
AUTH ist im Modus `plain` nicht erlaubt.

### Automatische Weiterleitung einschränken

Testen Sie ausschließlich mit synthetischen Nachrichten und einem kontrollierten Empfänger. Speichern Sie die folgende Regel als `relay-rules.json`. Sie erlaubt nur `qa@example.test`. Entfernen Sie eine eventuell vorgegebene feste Weiterleitungsadresse, damit die Regeln auf die Umschlagempfänger angewandt werden.

```json
[
  { "allow": "qa@example.test" }
]
```

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls \
  -auto-relay \
  -auto-relay-rules relay-rules.json
```

Vergleichen Sie vor der Migration [die Weiterleitungsregeln](Comparison-and-Migration.md). `allow` kann eine passende `deny`-Regel überstimmen. Prüfen Sie nach einem Timeout den bestehenden Auftrag, bevor Sie erneut senden.
