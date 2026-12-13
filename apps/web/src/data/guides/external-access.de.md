# Externer Zugriff — Integrationsanleitung

## 1. Grundsätze

Deine eigenen Geräte können mit LIA im **Klartext** sprechen: Du sendest eine Nachricht, LIA antwortet als Text, genau so, als hättest du sie in der App getippt. Das Vorlesen, falls du es möchtest, geschieht auf deinem Gerät.

- **Der Schlüssel.** Erstelle unter *Einstellungen › Externer Zugriff* einen Schlüssel pro Gerät. Er wird **nur einmal** angezeigt: Kopiere ihn ins Gerät, nie in eine Webseite. Widerrufe ihn mit einem Klick, wenn das Gerät verloren geht.
- **Stufen.** *Nur lesen* fragt und liest, LIA handelt nicht. *Standard* handelt wie in der App: Alles, was deine Bestätigung braucht (eine E-Mail senden, einen Termin anlegen …), wartet **in LIA** auf dich, nie auf dem Gerät. *Vollständig* fragt nicht mehr vor den Handlungen, die du in LIA freigeben kannst (per E-Mail schreiben, eine SMS, ein Anruf, einen Termin, eine Aufgabe, einen Kontakt, eine Routine oder eine Erinnerung anlegen, dich mit deinem Tresor bei einer Website anmelden); eine Löschung, das Formular einer Website, ein verbundenes Werkzeug, ein Netzwerkzugriff und der Browser warten weiterhin in LIA. Gib einen vollständigen Schlüssel nur einem Gerät, das nur du nutzt: Wer ihn besitzt, kann in deinem Namen handeln. Jede Handlung, die er freigegeben hat, steht in deinem Register als „Ohne Rückfrage: einer deiner vollständigen Schlüssel“.
- **Knappe Antworten.** Eine Option pro Schlüssel: Die Antwort behält jede erfragte Tatsache, ohne Floskel und Zusammenfassung — praktisch für eine Stimme oder einen kleinen Bildschirm. Auch eine Aktion passt in eine Zeile: was in LIA auf deine Bestätigung wartet oder was erledigt wurde.
- **Die Unterhaltung.** Eine Nachricht geht in deine Hauptunterhaltung, in eine benannte (`discussion=Garage`) oder in eine neue, die dabei angelegt wird (`create=1`).
- **Das Warten.** Eine Anfrage wartet bis zu `wait` Sekunden auf die Antwort (standardmäßig {{WAIT_DEFAULT}}, auf diesem LIA höchstens {{WAIT_MAX}}). Braucht LIA länger, sagt die Antwort, dass LIA noch daran arbeitet, und du fragst später nach dem Rest (Abschnitt 2) oder mit dem Handle der Anfrage (Abschnitte 4 und 5).
- **Fragen.** Bittet LIA um eine Präzisierung (« Welcher Paul? »), beantwortet deine nächste Nachricht sie. Eine Bestätigung wird immer in der App gegeben: Die Antwort nennt dir ihren Link.
- **Sicherheit.** Die Adresse deines LIA lautet: `{{REST_URL}}`. Lege einen Schlüssel nie in eine Webseite oder in ein Programm, das Texte anderer Personen weiterleitet. Ein Schlüssel ist durchgesickert: Widerrufe ihn und erstelle einen neuen.

Syntax am 2026-12-11 anhand der aktuellen Dokumentation jedes Clients geprüft.

## 2. Siri und Kurzbefehle (iPhone, iPad, Mac)

Ein iPhone-Kurzbefehl liest den **Inhalt** einer Antwort, nicht ihre Header: Verwende die beiden Kurzbefehle unten.

**Kurzbefehl 1 — « LIA »** (den Siri startet):

1. Füge **Text diktieren** hinzu (oder *Nach Eingabe fragen*, Typ *Text*).
2. Füge **Inhalte von URL abrufen** hinzu:
   - URL: `{{REST_URL}}/messages?wait=50`
   - Methode: **POST**
   - Header: `Authorization` = `Bearer lak_…` (dein Schlüssel) und `Content-Type` = `text/plain; charset=utf-8`
   - Anfrageinhalt: **Datei**, dann die Variable *Diktierter Text* wählen.
3. Füge **Text sprechen** (oder *Ergebnis anzeigen*) mit *Inhalte von URL* hinzu.
4. Nenne den Kurzbefehl « LIA »: « Hey Siri, LIA », dann sprich deine Anfrage.

**Kurzbefehl 2 — « LIA, der Rest »**, für eine Antwort, die länger als die Wartezeit dauerte:

1. **Inhalte von URL abrufen**: `{{REST_URL}}/requests/latest?wait=50`, Methode **GET**, Header `Authorization` = `Bearer lak_…`.
2. **Text sprechen** mit *Inhalte von URL*.

Bittet LIA um eine Präzisierung, starte Kurzbefehl 1 erneut mit deiner Antwort. Bricht ein Kurzbefehl wegen eines Zeitlimits ab, senke `wait` (zum Beispiel auf 25) und hole den Rest mit Kurzbefehl 2.

## 3. Android

**HTTP Shortcuts** (kostenlos, quelloffen): Erstelle einen Shortcut mit Methode **POST**, URL `{{REST_URL}}/messages?wait=50`, einem Header `Authorization: Bearer lak_…`, einem Header `Content-Type: text/plain; charset=utf-8` und als Anfrageinhalt einem *benutzerdefinierten Text* mit einer Variablen, die beim Start nach dem Text fragt. Zeige die Antwort an oder lass sie vorlesen. Ein zweiter Shortcut, **GET** `{{REST_URL}}/requests/latest?wait=50`, liefert den Rest einer langen Antwort.

**Tasker**: eine Aktion *HTTP Request* — Methode POST, dieselbe URL und dieselben Header, Inhalt `%text` — dann *Say* `%http_data`. Tasker liest auch die Header der Antwort: `X-LIA-Status` und `X-LIA-Request` (Abschnitte 5 und 6).

## 4. ESP32 (Arduino)

Bewahre das WLAN-Passwort, den Schlüssel und das Stammzertifikat deiner Domain in einer `secrets.h` auf, die nie in git landet. Die Platine braucht die Uhrzeit (NTP), um das Zertifikat zu prüfen.

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD, LIA_KEY, LIA_URL ({{REST_URL}}), ROOT_CA

String askLia(const String& text) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);
  HTTPClient http;
  http.setTimeout(60000);  // länger als wait=50
  if (!http.begin(client, String(LIA_URL) + "/messages?wait=50")) return "";
  const char* keys[] = {"X-LIA-Status", "X-LIA-Request"};
  http.collectHeaders(keys, 2);
  http.addHeader("Authorization", String("Bearer ") + LIA_KEY);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  int code = http.POST(text);
  String answer = http.getString();
  String status = http.header("X-LIA-Status");  // answered, running, question…
  String handle = http.header("X-LIA-Request");  // erneut fragen: GET LIA_URL/requests/<handle>?wait=50
  http.end();
  return code > 0 ? answer : "";
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");
  while (time(nullptr) < 1700000000) delay(500);
  Serial.println(askLia("Wie wird das Wetter morgen?"));
}

void loop() {}
```

## 5. Der Server einer Website

Rufe LIA **von deinem Server** aus auf, nie aus dem Browser: Ein Schlüssel in einer Seite kann jeder lesen (und LIA lehnt Aufrufe aus den Seiten anderer Websites ohnehin ab).

```bash
curl -sS -X POST "{{REST_URL}}/messages?wait=50" \
  -H "Authorization: Bearer $LIA_KEY" \
  -H "Content-Type: text/plain; charset=utf-8" \
  --data-binary "Wie wird das Wetter morgen?" -D -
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
    data="Wie wird das Wetter morgen?".encode(),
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
  body: "Wie wird das Wetter morgen?",
});
console.log(reply.headers.get("x-lia-status"), await reply.text());
```

Sende einen Header `Idempotency-Key` (1 bis 128 druckbare Zeichen), um gefahrlos erneut zu senden: Derselbe Schlüssel mit derselben Nachricht beobachtet die erste Anfrage, statt eine weitere zu starten.

## 6. Referenz

**Routen** (alle unter `{{REST_URL}}`):

| Methode und Pfad | Was sie tut |
|---|---|
| `POST /messages` | sendet den Inhalt als deine Nachricht |
| `GET /requests/{handle}?wait=` | sagt, wo eine Anfrage steht, und wartet, solange sie läuft |
| `GET /requests/latest?wait=` | dasselbe für die letzte Anfrage dieses Schlüssels |
| `DELETE /requests/{handle}` | stoppt eine Anfrage wie die Stopp-Taste der App |

**Parameter von `POST /messages`**: `discussion` (ein Name oder eine ID; ohne Angabe die Hauptunterhaltung), `create` (`1` legt eine fehlende Unterhaltung an), `wait` (Sekunden, von 0 bis {{WAIT_MAX}}), `mode` (`auto`, `pipeline` oder `react`), `lat`, `lon`, `accuracy` (deine Position, alle zusammen oder keiner). Jeder andere Parameter wird abgelehnt.

**Anfrage-Header**: `Authorization: Bearer lak_…` (oder nur der Schlüssel), `Content-Type: text/plain` (oder keiner; JSON und Formulare werden abgelehnt), `Idempotency-Key` (optional).

**Antwort**: immer `text/plain; charset=utf-8`. Header: `X-LIA-Status` (der Status), `X-LIA-Request` (das Handle, wenn eine Anfrage existiert), `X-LIA-Error` (der Code eines Fehlers oder einer Ablehnung) sowie `Retry-After` / `Location`, wo nützlich.

| Status | HTTP | Inhalt |
|---|---|---|
| `answered` | 200 | die Antwort |
| `question` | 200 | die Frage von LIA; bei einer Bestätigung eine letzte Zeile mit dem Link der App |
| `failed`, `unknown` | 200 | was passiert ist |
| `running` | 202 | LIA arbeitet noch daran |
| `busy`, `question_pending` | 409 | LIA ist beschäftigt, oder eine Bestätigung wartet in der App |
| `refused` | 429 | dein Nutzungslimit ist erreicht |
| `error` | 4xx, 503 | die Ablehnung, in einem Satz |

**Fehlercodes** (`X-LIA-Error`): `external_access_key_refused`, `external_access_disabled`, `external_access_capability_closed`, `external_access_rate_limited`, `external_access_admission_unavailable`, `plain_text_required`, `external_access_request_invalid`, `external_access_unknown_parameter`, `external_access_body_too_large`, `external_access_request_unknown`, `idempotency_key_reused`, `request_in_progress`, `discussion_not_found`, `discussion_ambiguous`, `discussion_creation_closed`, `discussion_changed`; für eine fehlgeschlagene oder unbekannte Anfrage: `interrupted`, `not_started`, `discussion_reset`, `no_answer_recorded`, `end_not_declared`, `recovering`, `not_found`. Eine abgelehnte Anfrage (`refused`) trägt `usage_limit_exceeded` (dein Nutzungslimit) oder `instance_budget_exhausted` (das Tagesbudget dieses LIA), ebenso eine Anfrage, die ein solches Limit unterwegs gestoppt hat (`failed`). Jeder andere Fehler trägt `failed`; eine Ablehnung ohne eigenen Code trägt `error`.

## 7. Fehlerbehebung

| Was du siehst | Was zu tun ist |
|---|---|
| 401 `external_access_key_refused` | Prüfe den Schlüssel und dass der Header `Bearer ` gefolgt vom Schlüssel lautet. Ein widerrufener Schlüssel antwortet genauso. |
| 403 `external_access_disabled` | Schalte *Meinen Geräten erlauben, mit LIA zu sprechen* unter Einstellungen › Externer Zugriff ein. |
| 403 `external_access_capability_closed` | Der externe Zugriff ist auf diesem LIA von der Administration deaktiviert. |
| 409 `busy` | LIA beantwortet gerade eine andere Anfrage: Versuche es nach `Retry-After` Sekunden erneut. |
| 409 `question_pending` | Eine Bestätigung wartet in der App: Öffne den Link in der Antwort. |
| 415 `plain_text_required` | Dein Client sendet JSON oder ein Formular: Sende die Nachricht als Klartext. |
| 429 | Zu viele Anfragen für diesen Schlüssel, oder dein Nutzungslimit ist erreicht: Warte `Retry-After` Sekunden. |
| 202 `running`, dann nichts | Die Antwort dauerte länger als `wait`: Frage mit `GET /requests/latest` oder mit dem Handle nach. |
| 524 oder abgebrochene Verbindung | Ein Proxy zwischen dir und LIA hat das Warten abgebrochen: Senke `wait` und frage erneut. |
