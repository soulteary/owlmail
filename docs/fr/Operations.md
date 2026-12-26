# Exemples de déploiement d’OwlMail

[Référence de configuration](Configuration-Reference.md) · [Guide complet en anglais](../en/Operations.md)

Exécutez les exemples séparément. Préparez le [binaire](../../README.fr.md#exécuter-le-binaire), libérez les ports 1025 et 1080 et remplacez les chemins du certificat et de la clé par ceux de votre environnement de test.

## Ports locaux et stockage

Dans le conteneur, OwlMail écoute sur toutes les interfaces. Comme dans le [démarrage rapide](../../README.fr.md#démarrage-rapide), limitez les ports publiés à la boucle locale de l’hôte avec `-p 127.0.0.1:1025:1025` et `-p 127.0.0.1:1080:1080`. La boîte sans authentification reste ainsi accessible en local.

Enregistrez cette configuration sous `owlmail.yaml` dans un nouveau dossier. Elle conserve les courriels pendant sept jours. Réservez chaque dossier de messagerie à un seul processus en écriture.

```yaml
smtp: 1025
web: 1080
mail-directory: ./mail
mail-retention-days: 7
```

```bash
./owlmail -config ./owlmail.yaml
```

L’option `-use-uuid-for-email-id` ou `OWLMAIL_USE_UUID_FOR_EMAIL_ID=true` attribue un UUID aux nouveaux messages. Les identifiants des messages existants restent inchangés.

## SMTP entrant et STARTTLS

Sans `-smtp-user` ni `-smtp-password`, OwlMail utilise le mode **NO AUTH**. La
remise sans authentification est autorisée et PLAIN/LOGIN acceptent aussi des
identifiants arbitraires pour les applications qui imposent des paramètres
SMTP. Avec les deux valeurs, SMTP AUTH devient obligatoire. Une seule valeur
empêche le démarrage au lieu de revenir silencieusement à NO AUTH.

Activez `-smtp-auth-require-tls` (ou
`OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true`) avec SMTP TLS pour éviter de transmettre
les identifiants en clair. SMTP non chiffré n’annonce ni n’accepte alors
PLAIN/LOGIN. AUTH reste disponible après STARTTLS et via SMTPS. La remise
anonyme du mode NO AUTH reste inchangée. Sans configuration SMTP TLS activée et
utilisable, cette option empêche le démarrage.

> [!WARNING]
> NO AUTH ne fournit volontairement aucun contrôle d’accès. PLAIN/LOGIN restent
> utilisables sans TLS pour le développement. Activez TLS avant d’utiliser de
> vrais identifiants et isolez l’écoute SMTP.

```bash
./owlmail \
  -tls \
  -tls-cert /path/to/cert.pem \
  -tls-key /path/to/key.pem \
  -smtps-port 0 \
  -smtp 1025
```

Cet exemple utilise STARTTLS sur le port 1025. `-smtps-port 0` désactive le port SMTPS supplémentaire. Le port par défaut du TLS implicite est 465. En cas de droits insuffisants, choisissez un port plus élevé. Le démarrage échoue si le port configuré ne peut pas être ouvert.

## HTTPS pour l’interface Web

HTTPS protège l’accès Web. Le chiffrement SMTP et l’[authentification Web](Configuration-Reference.md) se configurent séparément.

```bash
./owlmail \
  -https \
  -https-cert /path/to/cert.pem \
  -https-key /path/to/key.pem \
  -web 1080
```

## Transfert vers un serveur SMTP de test

Dans les deux exemples, remplacez `smtp.example.test` par votre serveur de test STARTTLS. Si le serveur exige une authentification, définissez `OWLMAIL_OUTGOING_USER` et `OWLMAIL_OUTGOING_PASSWORD` dans l’environnement.

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls
```

`starttls` échoue si STARTTLS n’est pas annoncé ou si TLS/certificat échoue,
sans repli en clair. `smtps` active TLS dès la connexion. AUTH est interdit en
mode `plain`.

### Limiter les transferts automatiques

Utilisez uniquement des messages fictifs et un destinataire de test sous votre contrôle. Enregistrez la règle suivante dans `relay-rules.json`. Elle autorise uniquement `qa@example.test`. Supprimez toute adresse de transfert fixe pour que les règles s’appliquent aux destinataires de l’enveloppe.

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

Avant la migration, comparez les [règles de transfert](Comparison-and-Migration.md). Une règle `allow` peut l’emporter sur une règle `deny` correspondante. En cas d’expiration du délai, vérifiez la tâche existante avant de relancer l’envoi.
