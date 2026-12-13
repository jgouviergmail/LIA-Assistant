# Accesso esterno — guida all'integrazione

## 1. Principi

I tuoi dispositivi possono parlare con LIA in **testo semplice**: invii un messaggio e LIA risponde in testo, esattamente come se lo avessi scritto nell'app. La lettura ad alta voce, se la vuoi, avviene sul tuo dispositivo.

- **La chiave.** Crea una chiave per dispositivo in *Impostazioni › Accesso esterno*. Viene mostrata **una sola volta**: copiala nel dispositivo, mai in una pagina web. Revocala con un clic se perdi il dispositivo.
- **I livelli.** *Sola lettura* chiede e legge, LIA non agisce. *Standard* agisce come nell'app: tutto ciò che richiede la tua conferma (inviare un'e-mail, creare un evento…) ti aspetta **in LIA**, mai sul dispositivo. *Completo* non chiede più prima degli atti che puoi dispensare in LIA (scrivere un'e-mail, un SMS, una chiamata, creare un evento, un'attività, un contatto, una routine o un promemoria, accedere a un sito con la tua cassaforte); un'eliminazione, il modulo di un sito, uno strumento collegato, un accesso alla rete e il browser ti aspettano sempre in LIA. Dai una chiave Completo solo a un dispositivo che usi solo tu: chi la possiede può agire a tuo nome. Ogni atto che ha dispensato compare nel tuo registro come «Senza chiederti: una delle tue chiavi Completo».
- **Risposte concise.** Un'opzione per chiave: la risposta conserva ogni fatto richiesto, senza formule né riepilogo; comodo per una voce o un piccolo schermo. Anche un'azione sta in una riga: ciò che aspetta la tua conferma in LIA, o ciò che è stato fatto.
- **La conversazione.** Un messaggio va nella tua conversazione principale, in una con un nome (`discussion=Garage`) o in una nuova creata al momento (`create=1`).
- **L'attesa.** Una richiesta attende la risposta fino a `wait` secondi ({{WAIT_DEFAULT}} per impostazione predefinita, al massimo {{WAIT_MAX}} su questo LIA). Se LIA ha bisogno di più tempo, la risposta dice che ci sta ancora lavorando e chiedi il seguito più tardi (sezione 2) o con l'identificativo della richiesta (sezioni 4 e 5).
- **Le domande.** Se LIA ti chiede un chiarimento («Quale Paolo?»), il tuo messaggio successivo risponde. Una conferma si dà sempre nell'app: la risposta te ne dà il link.
- **Sicurezza.** L'indirizzo del tuo LIA è: `{{REST_URL}}`. Non mettere mai una chiave in una pagina web né in un programma che inoltra testi di altre persone. Se una chiave trapela: revocala e creane un'altra.

Sintassi verificata sulla documentazione attuale di ogni client il 2026-12-11.

## 2. Siri e Comandi Rapidi (iPhone, iPad, Mac)

Un comando rapido di iPhone legge il **corpo** di una risposta, non le sue intestazioni: usa i due comandi qui sotto.

**Comando 1 — «LIA»** (quello che avvia Siri):

1. Aggiungi **Detta testo** (o *Chiedi input*, tipo *Testo*).
2. Aggiungi **Ottieni contenuti dell'URL**:
   - URL: `{{REST_URL}}/messages?wait=50`
   - Metodo: **POST**
   - Intestazioni: `Authorization` = `Bearer lak_…` (la tua chiave) e `Content-Type` = `text/plain; charset=utf-8`
   - Corpo della richiesta: **File**, poi scegli la variabile *Testo dettato*.
3. Aggiungi **Pronuncia testo** (o *Mostra risultato*) con *Contenuti dell'URL*.
4. Chiama il comando «LIA»: «Ehi Siri, LIA», poi di' la tua richiesta.

**Comando 2 — «LIA, il seguito»**, per una risposta più lunga dell'attesa:

1. **Ottieni contenuti dell'URL**: `{{REST_URL}}/requests/latest?wait=50`, metodo **GET**, intestazione `Authorization` = `Bearer lak_…`.
2. **Pronuncia testo** con *Contenuti dell'URL*.

Quando LIA ti chiede un chiarimento, riavvia il comando 1 con la tua risposta. Se un comando si interrompe per un limite di tempo, abbassa `wait` (per esempio a 25) e usa il comando 2 per il seguito.

## 3. Android

**HTTP Shortcuts** (gratuito, libero): crea una scorciatoia con metodo **POST**, URL `{{REST_URL}}/messages?wait=50`, un'intestazione `Authorization: Bearer lak_…`, un'intestazione `Content-Type: text/plain; charset=utf-8` e come corpo un *testo personalizzato* con una variabile che chiede il testo all'avvio. Mostra o pronuncia la risposta. Una seconda scorciatoia, **GET** `{{REST_URL}}/requests/latest?wait=50`, dà il seguito di una risposta lunga.

**Tasker**: un'azione *HTTP Request* — metodo POST, stessa URL e stesse intestazioni, corpo `%text` — poi *Say* `%http_data`. Tasker legge anche le intestazioni della risposta: `X-LIA-Status` e `X-LIA-Request` (sezioni 5 e 6).

## 4. ESP32 (Arduino)

Tieni la password del Wi-Fi, la chiave e il certificato radice del tuo dominio in un `secrets.h` che non finisce mai in git. La scheda ha bisogno dell'ora (NTP) per convalidare il certificato.

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD, LIA_KEY, LIA_URL ({{REST_URL}}), ROOT_CA

String askLia(const String& text) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);
  HTTPClient http;
  http.setTimeout(60000);  // più lungo di wait=50
  if (!http.begin(client, String(LIA_URL) + "/messages?wait=50")) return "";
  const char* keys[] = {"X-LIA-Status", "X-LIA-Request"};
  http.collectHeaders(keys, 2);
  http.addHeader("Authorization", String("Bearer ") + LIA_KEY);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  int code = http.POST(text);
  String answer = http.getString();
  String status = http.header("X-LIA-Status");  // answered, running, question…
  String handle = http.header("X-LIA-Request");  // per richiedere: GET LIA_URL/requests/<handle>?wait=50
  http.end();
  return code > 0 ? answer : "";
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");
  while (time(nullptr) < 1700000000) delay(500);
  Serial.println(askLia("Che tempo farà domani?"));
}

void loop() {}
```

## 5. Il server di un sito web

Chiama LIA **dal tuo server**, mai dal browser: chiunque può leggere una chiave messa in una pagina (e LIA rifiuta comunque le chiamate dalle pagine di altri siti).

```bash
curl -sS -X POST "{{REST_URL}}/messages?wait=50" \
  -H "Authorization: Bearer $LIA_KEY" \
  -H "Content-Type: text/plain; charset=utf-8" \
  --data-binary "Che tempo farà domani?" -D -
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
    data="Che tempo farà domani?".encode(),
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
  body: "Che tempo farà domani?",
});
console.log(reply.headers.get("x-lia-status"), await reply.text());
```

Invia un'intestazione `Idempotency-Key` (da 1 a 128 caratteri stampabili) per riprovare senza rischi: la stessa chiave con lo stesso messaggio osserva la prima richiesta invece di avviarne un'altra.

## 6. Riferimento

**Percorsi** (tutti sotto `{{REST_URL}}`):

| Metodo e percorso | Cosa fa |
|---|---|
| `POST /messages` | invia il corpo come tuo messaggio |
| `GET /requests/{handle}?wait=` | dice a che punto è una richiesta e attende mentre è in corso |
| `GET /requests/latest?wait=` | lo stesso, per l'ultima richiesta di questa chiave |
| `DELETE /requests/{handle}` | ferma una richiesta, come il pulsante Stop dell'app |

**Parametri di `POST /messages`**: `discussion` (un nome o un identificativo; la principale se manca), `create` (`1` crea una conversazione assente), `wait` (secondi, da 0 a {{WAIT_MAX}}), `mode` (`auto`, `pipeline` o `react`), `lat`, `lon`, `accuracy` (la tua posizione, tutti insieme o nessuno). Ogni altro parametro viene rifiutato.

**Intestazioni della richiesta**: `Authorization: Bearer lak_…` (o la sola chiave), `Content-Type: text/plain` (o nessuna; JSON e moduli vengono rifiutati), `Idempotency-Key` (facoltativa).

**Risposta**: sempre `text/plain; charset=utf-8`. Intestazioni: `X-LIA-Status` (lo stato), `X-LIA-Request` (l'identificativo, quando esiste una richiesta), `X-LIA-Error` (il codice di un errore o di un rifiuto), e `Retry-After` / `Location` quando servono.

| Stato | HTTP | Corpo |
|---|---|---|
| `answered` | 200 | la risposta |
| `question` | 200 | la domanda di LIA; per una conferma, un'ultima riga con il link dell'app |
| `failed`, `unknown` | 200 | cosa è successo |
| `running` | 202 | LIA ci sta ancora lavorando |
| `busy`, `question_pending` | 409 | LIA è occupata, o una conferma ti aspetta nell'app |
| `refused` | 429 | hai raggiunto il tuo limite di utilizzo |
| `error` | 4xx, 503 | il rifiuto, in una frase |

**Codici di errore** (`X-LIA-Error`): `external_access_key_refused`, `external_access_disabled`, `external_access_capability_closed`, `external_access_rate_limited`, `external_access_admission_unavailable`, `plain_text_required`, `external_access_request_invalid`, `external_access_unknown_parameter`, `external_access_body_too_large`, `external_access_request_unknown`, `idempotency_key_reused`, `request_in_progress`, `discussion_not_found`, `discussion_ambiguous`, `discussion_creation_closed`, `discussion_changed`; per una richiesta fallita o sconosciuta: `interrupted`, `not_started`, `discussion_reset`, `no_answer_recorded`, `end_not_declared`, `recovering`, `not_found`. Una richiesta rifiutata (`refused`) porta `usage_limit_exceeded` (il tuo limite di utilizzo) o `instance_budget_exhausted` (il budget giornaliero di questo LIA), come una richiesta che un tale limite ha fermato già avviata (`failed`). Ogni altro errore porta `failed`; un rifiuto senza codice proprio porta `error`.

## 7. Risoluzione dei problemi

| Cosa vedi | Cosa fare |
|---|---|
| 401 `external_access_key_refused` | Controlla la chiave e che l'intestazione dica `Bearer ` seguito dalla chiave. Una chiave revocata risponde allo stesso modo. |
| 403 `external_access_disabled` | Attiva *Consenti ai miei dispositivi di parlare con LIA* in Impostazioni › Accesso esterno. |
| 403 `external_access_capability_closed` | L'accesso esterno è disattivato su questo LIA dall'amministrazione. |
| 409 `busy` | LIA sta rispondendo a un'altra richiesta: riprova dopo `Retry-After` secondi. |
| 409 `question_pending` | Una conferma ti aspetta nell'app: apri il link della risposta. |
| 415 `plain_text_required` | Il tuo client invia JSON o un modulo: invia il messaggio in testo semplice. |
| 429 | Troppe richieste per questa chiave, o hai raggiunto il tuo limite di utilizzo: attendi `Retry-After` secondi. |
| 202 `running`, poi niente | La risposta ha richiesto più di `wait`: chiedi con `GET /requests/latest` o con l'identificativo. |
| 524 o connessione interrotta | Un intermediario tra te e LIA ha interrotto l'attesa: abbassa `wait` e richiedi. |
