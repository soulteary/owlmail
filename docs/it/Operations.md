# Esempi operativi per OwlMail

[Riferimento di configurazione](Configuration-Reference.md) · [Guida operativa completa in inglese](../en/Operations.md)

Esegui gli esempi separatamente. Prepara il [binario](../../README.it.md#eseguire-il-binario), libera le porte 1025 e 1080 e sostituisci i percorsi del certificato e della chiave con quelli dell’ambiente di test.

## Porte locali e archiviazione

Nel contenitore OwlMail ascolta su tutte le interfacce. Come nell’[avvio rapido](../../README.it.md#avvio-rapido), pubblica le porte solo sul loopback dell’host con `-p 127.0.0.1:1025:1025` e `-p 127.0.0.1:1080:1080` per mantenere locale la casella senza autenticazione.

Salva questa configurazione come `owlmail.yaml` in una nuova directory. I messaggi vengono conservati per sette giorni. Consenti la scrittura a un solo processo per ogni directory di posta.

```yaml
smtp: 1025
web: 1080
mail-directory: ./mail
mail-retention-days: 7
```

```bash
./owlmail -config ./owlmail.yaml
```

L’opzione `-use-uuid-for-email-id` o `OWLMAIL_USE_UUID_FOR_EMAIL_ID=true` assegna un UUID ai nuovi messaggi. Gli ID dei messaggi esistenti restano invariati.

## SMTP in ingresso e STARTTLS

Senza `-smtp-user` e `-smtp-password`, OwlMail usa **NO AUTH**. Accetta la
consegna non autenticata e credenziali PLAIN/LOGIN arbitrarie per le applicazioni
che richiedono comunque parametri SMTP. Con entrambi i valori SMTP AUTH diventa
obbligatorio. Un solo valore impedisce l’avvio invece di tornare silenziosamente
a NO AUTH.

Abilita `-smtp-auth-require-tls` (o
`OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true`) insieme a SMTP TLS per impedire che le
credenziali attraversino una connessione in chiaro. SMTP in chiaro non annuncia
né accetta PLAIN/LOGIN. AUTH continua a funzionare dopo STARTTLS e tramite
SMTPS. La consegna anonima in modalità NO AUTH resta invariata. Senza una
configurazione SMTP TLS attiva e utilizzabile, l’opzione impedisce l’avvio.

> [!WARNING]
> NO AUTH non fornisce deliberatamente controllo degli accessi. PLAIN/LOGIN è
> consentito senza TLS per lo sviluppo. Abilita TLS prima di usare credenziali
> reali e isola il listener SMTP.

```bash
./owlmail \
  -tls \
  -tls-cert /path/to/cert.pem \
  -tls-key /path/to/key.pem \
  -smtps-port 0 \
  -smtp 1025
```

L’esempio usa STARTTLS sulla porta 1025. `-smtps-port 0` disattiva la porta SMTPS aggiuntiva. La porta predefinita per TLS implicito è la 465. Se i permessi non bastano, scegliere una porta più alta. Se la porta configurata non si apre, l’avvio si interrompe.

## HTTPS per l’interfaccia Web

HTTPS protegge l’accesso Web. Configura separatamente la cifratura SMTP e l’[autenticazione Web](Configuration-Reference.md).

```bash
./owlmail \
  -https \
  -https-cert /path/to/cert.pem \
  -https-key /path/to/key.pem \
  -web 1080
```

## Inoltro a un server SMTP di prova

In entrambi gli esempi sostituire `smtp.example.test` con il proprio server di prova STARTTLS. Se richiede l’autenticazione, impostare le variabili d’ambiente `OWLMAIL_OUTGOING_USER` e `OWLMAIL_OUTGOING_PASSWORD`.

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls
```

`starttls` fallisce se STARTTLS non è annunciato o se TLS/certificato fallisce,
senza downgrade in chiaro. `smtps` usa TLS dall’apertura della connessione.
AUTH non è consentito in modalità `plain`.

### Limitare l’inoltro automatico

Usa soltanto messaggi fittizi e un destinatario di prova sotto il tuo controllo. Salva la regola seguente in `relay-rules.json`. Consente solo `qa@example.test`. Rimuovi l’eventuale indirizzo fisso di inoltro affinché le regole si applichino ai destinatari della busta.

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

Prima della migrazione confronta le [regole di inoltro](Comparison-and-Migration.md). Una regola `allow` può prevalere su una regola `deny` corrispondente. In caso di timeout verifica l’attività esistente prima di ripetere l’invio.
