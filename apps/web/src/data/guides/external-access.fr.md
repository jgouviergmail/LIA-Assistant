# Accès externe — guide d'intégration

## 1. Principes

Tes propres appareils peuvent parler à LIA en **texte brut** : tu envoies un message, LIA répond en texte, exactement comme si tu l'avais tapé dans l'application. La lecture à voix haute, si tu la veux, se fait sur ton appareil.

- **La clé.** Crée une clé par appareil dans *Réglages › Accès externe*. Elle n'est affichée **qu'une fois** : copie-la dans l'appareil, jamais dans une page web. Révoque-la d'un clic si l'appareil est perdu.
- **Les niveaux.** *Lecture seule* demande et lit, LIA n'agit pas. *Standard* agit comme dans l'application : tout ce qui demande ta confirmation (envoyer un mail, créer un événement…) t'attend **dans LIA**, jamais sur l'appareil. *Complet* ne demande plus avant les actes que tu peux dispenser dans LIA (écrire un mail, un SMS, appeler, créer un événement, une tâche, un contact, une routine ou un rappel, te connecter à un site avec ton coffre) ; une suppression, le formulaire d'un site, un outil connecté, un accès réseau et le navigateur t'attendent toujours dans LIA. Ne donne une clé Complet qu'à un appareil que toi seul utilises : qui la détient peut agir en ton nom. Chaque acte qu'elle a dispensé figure dans ton registre sous « Sans te demander : une de tes clés Complet ».
- **Réponses concises.** Une option par clé : la réponse garde chaque fait demandé, sans formule ni récapitulatif — pratique pour une voix ou un petit écran. Une action aussi tient en une ligne : ce qui attend ta confirmation dans LIA, ou ce qui a été fait.
- **La discussion.** Un message va dans ta discussion Principale, ou dans une discussion nommée (`discussion=Garage`), ou dans une nouvelle créée au passage (`create=1`).
- **L'attente.** Une demande attend la réponse jusqu'à `wait` secondes ({{WAIT_DEFAULT}} par défaut, {{WAIT_MAX}} au plus sur ce LIA). Si LIA a besoin de plus, la réponse dit qu'elle y travaille encore, et tu demandes la suite plus tard (section 2) ou avec la poignée de la demande (sections 4 et 5).
- **Les questions.** Si LIA te demande une précision (« Quel Paul ? »), ton message suivant y répond. Une confirmation se donne toujours dans l'application : la réponse t'en donne le lien.
- **Sécurité.** L'adresse de ton LIA est : `{{REST_URL}}`. Ne mets jamais une clé dans une page web ni dans un programme qui relaie le texte d'autres personnes. Une clé qui fuit : révoque-la, crée-en une autre.

Syntaxe vérifiée sur la documentation actuelle de chaque client le 2026-12-11.

## 2. Siri et Raccourcis (iPhone, iPad, Mac)

Un raccourci iPhone lit le **corps** d'une réponse, pas ses en-têtes : utilise les deux raccourcis ci-dessous.

**Raccourci 1 — « LIA »** (celui que Siri lance) :

1. Ajoute **Dicter du texte** (ou *Demander une entrée*, type *Texte*).
2. Ajoute **Obtenir le contenu de l'URL** :
   - URL : `{{REST_URL}}/messages?wait=50`
   - Méthode : **POST**
   - En-têtes : `Authorization` = `Bearer lak_…` (ta clé) et `Content-Type` = `text/plain; charset=utf-8`
   - Corps de la requête : **Fichier**, puis choisis la variable *Texte dicté*.
3. Ajoute **Énoncer le texte** (ou *Afficher le résultat*) avec *Contenu de l'URL*.
4. Nomme le raccourci « LIA » : « Dis Siri, LIA », puis dis ta demande.

**Raccourci 2 — « LIA, la suite »**, pour une réponse plus longue que l'attente :

1. **Obtenir le contenu de l'URL** : `{{REST_URL}}/requests/latest?wait=50`, méthode **GET**, en-tête `Authorization` = `Bearer lak_…`.
2. **Énoncer le texte** avec *Contenu de l'URL*.

Quand LIA te demande une précision, relance le raccourci 1 avec ta réponse. Si un raccourci s'arrête sur une limite de temps, baisse `wait` (par exemple à 25) et utilise le raccourci 2 pour la suite.

## 3. Android

**HTTP Shortcuts** (gratuit, libre) : crée un raccourci de méthode **POST**, URL `{{REST_URL}}/messages?wait=50`, un en-tête `Authorization: Bearer lak_…`, un en-tête `Content-Type: text/plain; charset=utf-8`, et pour corps un *texte personnalisé* contenant une variable qui demande le texte au lancement. Affiche ou énonce la réponse. Un second raccourci, **GET** `{{REST_URL}}/requests/latest?wait=50`, donne la suite d'une longue réponse.

**Tasker** : une action *HTTP Request* — méthode POST, même URL et mêmes en-têtes, corps `%text` — puis *Say* `%http_data`. Tasker lit aussi les en-têtes de la réponse : `X-LIA-Status` et `X-LIA-Request` (sections 5 et 6).

## 4. ESP32 (Arduino)

Garde le mot de passe Wi-Fi, la clé et le certificat racine de ton domaine dans un `secrets.h` qui ne va jamais dans git. La carte a besoin de l'heure (NTP) pour valider le certificat.

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD, LIA_KEY, LIA_URL ({{REST_URL}}), ROOT_CA

String askLia(const String& text) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);
  HTTPClient http;
  http.setTimeout(60000);  // plus long que wait=50
  if (!http.begin(client, String(LIA_URL) + "/messages?wait=50")) return "";
  const char* keys[] = {"X-LIA-Status", "X-LIA-Request"};
  http.collectHeaders(keys, 2);
  http.addHeader("Authorization", String("Bearer ") + LIA_KEY);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  int code = http.POST(text);
  String answer = http.getString();
  String status = http.header("X-LIA-Status");  // answered, running, question…
  String handle = http.header("X-LIA-Request");  // pour redemander : GET LIA_URL/requests/<handle>?wait=50
  http.end();
  return code > 0 ? answer : "";
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");
  while (time(nullptr) < 1700000000) delay(500);
  Serial.println(askLia("Quelle météo demain ?"));
}

void loop() {}
```

## 5. Le serveur d'un site web

Appelle LIA **depuis ton serveur**, jamais depuis le navigateur : une clé dans une page se lit par n'importe qui (et LIA refuse de toute façon les appels venus des pages d'autres sites).

```bash
curl -sS -X POST "{{REST_URL}}/messages?wait=50" \
  -H "Authorization: Bearer $LIA_KEY" \
  -H "Content-Type: text/plain; charset=utf-8" \
  --data-binary "Quelle météo demain ?" -D -
```

```python
import os
import requests

URL = "{{REST_URL}}"
HEADERS = {"Authorization": f"Bearer {os.environ['LIA_KEY']}"}

reply = requests.post(
    f"{URL}/messages",
    params={"wait": 50},
    headers={**HEADERS, "Content-Type": "text/plain; charset=utf-8"},
    data="Quelle météo demain ?".encode(),
    timeout=100,
)
while reply.headers.get("X-LIA-Status") == "running":
    reply = requests.get(
        f"{URL}/requests/{reply.headers['X-LIA-Request']}",
        params={"wait": 50},
        headers=HEADERS,
        timeout=100,
    )
print(reply.text)
```

```javascript
const URL = "{{REST_URL}}";
const reply = await fetch(`${URL}/messages?wait=50`, {
  method: "POST",
  headers: {
    Authorization: `Bearer ${process.env.LIA_KEY}`,
    "Content-Type": "text/plain; charset=utf-8",
  },
  body: "Quelle météo demain ?",
});
console.log(reply.headers.get("x-lia-status"), await reply.text());
```

Envoie un en-tête `Idempotency-Key` (1 à 128 caractères imprimables) pour réessayer sans risque : la même clé avec le même message observe la première demande au lieu d'en lancer une autre.

## 6. Référence

**Routes** (toutes sous `{{REST_URL}}`) :

| Méthode et chemin | Ce qu'elle fait |
|---|---|
| `POST /messages` | envoie le corps comme ton message |
| `GET /requests/{handle}?wait=` | dit où en est une demande, en attendant pendant qu'elle tourne |
| `GET /requests/latest?wait=` | la même chose, pour la dernière demande de cette clé |
| `DELETE /requests/{handle}` | arrête une demande, comme le bouton Stop de l'application |

**Paramètres de `POST /messages`** : `discussion` (un nom ou un identifiant ; la Principale s'il manque), `create` (`1` crée une discussion absente), `wait` (secondes, de 0 à {{WAIT_MAX}}), `mode` (`auto`, `pipeline` ou `react`), `lat`, `lon`, `accuracy` (ta position, tous ensemble ou aucun). Tout autre paramètre est refusé.

**En-têtes de la requête** : `Authorization: Bearer lak_…` (ou la clé seule), `Content-Type: text/plain` (ou aucun ; le JSON et les formulaires sont refusés), `Idempotency-Key` (facultatif).

**Réponse** : toujours `text/plain; charset=utf-8`. En-têtes : `X-LIA-Status` (l'état), `X-LIA-Request` (la poignée, quand une demande existe), `X-LIA-Error` (le code d'un échec ou d'un refus), et `Retry-After` / `Location` quand c'est utile.

| État | HTTP | Corps |
|---|---|---|
| `answered` | 200 | la réponse |
| `question` | 200 | la question de LIA ; pour une confirmation, une dernière ligne avec le lien de l'application |
| `failed`, `unknown` | 200 | ce qui s'est passé |
| `running` | 202 | LIA y travaille encore |
| `busy`, `question_pending` | 409 | LIA est occupée, ou une confirmation t'attend dans l'application |
| `refused` | 429 | ta limite d'utilisation est atteinte |
| `error` | 4xx, 503 | le refus, en une phrase |

**Codes d'erreur** (`X-LIA-Error`) : `external_access_key_refused`, `external_access_disabled`, `external_access_capability_closed`, `external_access_rate_limited`, `external_access_admission_unavailable`, `plain_text_required`, `external_access_request_invalid`, `external_access_unknown_parameter`, `external_access_body_too_large`, `external_access_request_unknown`, `idempotency_key_reused`, `request_in_progress`, `discussion_not_found`, `discussion_ambiguous`, `discussion_creation_closed`, `discussion_changed` ; pour une demande échouée ou inconnue : `interrupted`, `not_started`, `discussion_reset`, `no_answer_recorded`, `end_not_declared`, `recovering`, `not_found`. Une demande refusée (`refused`) porte `usage_limit_exceeded` (ta limite d'utilisation) ou `instance_budget_exhausted` (le budget du jour de ce LIA), comme une demande qu'une telle limite a arrêtée en cours (`failed`). Tout autre échec porte `failed` ; un refus sans code propre porte `error`.

## 7. Dépannage

| Ce que tu vois | Que faire |
|---|---|
| 401 `external_access_key_refused` | Vérifie la clé, et que l'en-tête dit `Bearer ` suivi de la clé. Une clé révoquée répond pareil. |
| 403 `external_access_disabled` | Active *Autoriser mes appareils à parler à LIA* dans Réglages › Accès externe. |
| 403 `external_access_capability_closed` | L'accès externe est désactivé sur ce LIA par son administrateur. |
| 409 `busy` | LIA répond à une autre demande : réessaie après `Retry-After` secondes. |
| 409 `question_pending` | Une confirmation t'attend dans l'application : ouvre le lien de la réponse. |
| 415 `plain_text_required` | Ton client envoie du JSON ou un formulaire : envoie le message en texte brut. |
| 429 | Trop de demandes pour cette clé, ou ta limite d'utilisation est atteinte : attends `Retry-After` secondes. |
| 202 `running`, puis rien | La réponse a pris plus que `wait` : demande avec `GET /requests/latest`, ou avec la poignée. |
| 524 ou connexion coupée | Un relais entre toi et LIA a coupé l'attente : baisse `wait` et redemande. |
