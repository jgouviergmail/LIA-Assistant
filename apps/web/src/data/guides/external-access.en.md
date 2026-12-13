# External access — integration guide

## 1. Principles

Your own devices can talk to LIA in **plain text**: you send a message, LIA answers in text, exactly as if you had typed it in the app. The text-to-speech, if you want it, happens on your device.

- **The key.** Make one key per device in *Settings › External access*. It is shown **once**: copy it into the device, never into a web page. Revoke it in one click if the device is lost.
- **Levels.** *Read only* asks and reads, LIA takes no action. *Standard* acts as in the app: anything that needs your confirmation (sending a mail, creating an event…) waits for you **in LIA**, never on the device. *Complete* no longer asks before the acts you may dispense in LIA (writing a mail, an SMS, a call, creating an event, a task, a contact, a routine or a reminder, signing in to a site with your vault); a deletion, a site's form, a connected tool, a network access and the browser still wait in LIA. Give a Complete key only to a device you alone use: whoever holds it can act in your name. Each act it dispensed appears in your register as « Without asking: one of your Complete keys ».
- **Concise answers.** An option per key: the answer keeps every fact you asked for, without greeting or recap — handy for a voice or a small screen. An action is said in one line too: what waits for your confirmation in LIA, or what was done.
- **The discussion.** A message goes to your Main discussion, or to a named one (`discussion=Garage`), or to a new one created on the fly (`create=1`).
- **Waiting.** A request waits for the answer up to `wait` seconds ({{WAIT_DEFAULT}} by default, {{WAIT_MAX}} at most on this LIA). If LIA needs longer, the answer says it is still working, and you ask for the rest later (section 2) or with the request's handle (sections 4 and 5).
- **Questions.** If LIA asks you to clarify (« Which Paul? »), your next message answers it. A confirmation is always given in the app: the answer gives you its link.
- **Security.** The address of your LIA is: `{{REST_URL}}`. Never put a key in a web page or in a program that relays other people's text. A key that leaks: revoke it, make another.

Syntax checked against each client's current documentation on 2026-12-11.

## 2. Siri and Shortcuts (iPhone, iPad, Mac)

An iPhone Shortcut reads the **body** of an answer, not its headers: use the two Shortcuts below.

**Shortcut 1 — « LIA »** (the one Siri starts):

1. Add **Dictate Text** (or *Ask for Input*, type *Text*).
2. Add **Get Contents of URL**:
   - URL: `{{REST_URL}}/messages?wait=50`
   - Method: **POST**
   - Headers: `Authorization` = `Bearer lak_…` (your key) and `Content-Type` = `text/plain; charset=utf-8`
   - Request Body: **File**, then choose the *Dictated Text* variable.
3. Add **Speak Text** (or *Show Result*) with *Contents of URL*.
4. Name the Shortcut « LIA »: « Hey Siri, LIA », then speak your request.

**Shortcut 2 — « LIA, the rest »**, for an answer that took longer than the wait:

1. **Get Contents of URL**: `{{REST_URL}}/requests/latest?wait=50`, method **GET**, header `Authorization` = `Bearer lak_…`.
2. **Speak Text** with *Contents of URL*.

When LIA asks you to clarify, run Shortcut 1 again with your answer. If a Shortcut stops on a time limit, lower `wait` (for example to 25) and use Shortcut 2 for the rest.

## 3. Android

**HTTP Shortcuts** (free, open source): create a shortcut with method **POST**, URL `{{REST_URL}}/messages?wait=50`, a header `Authorization: Bearer lak_…`, a header `Content-Type: text/plain; charset=utf-8`, and as request body a *custom text* holding a variable that asks for the text when the shortcut runs. Display or speak the response. A second shortcut, **GET** `{{REST_URL}}/requests/latest?wait=50`, gives the rest of a long answer.

**Tasker**: an *HTTP Request* action — method POST, the same URL and headers, body `%text` — then *Say* `%http_data`. Tasker also reads the response headers: `X-LIA-Status` and `X-LIA-Request` (sections 5 and 6).

## 4. ESP32 (Arduino)

Keep the Wi-Fi password, the key and the root certificate of your domain in a `secrets.h` that never goes into git. The board needs the time (NTP) to validate the certificate.

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD, LIA_KEY, LIA_URL ({{REST_URL}}), ROOT_CA

String askLia(const String& text) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);
  HTTPClient http;
  http.setTimeout(60000);  // longer than wait=50
  if (!http.begin(client, String(LIA_URL) + "/messages?wait=50")) return "";
  const char* keys[] = {"X-LIA-Status", "X-LIA-Request"};
  http.collectHeaders(keys, 2);
  http.addHeader("Authorization", String("Bearer ") + LIA_KEY);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  int code = http.POST(text);
  String answer = http.getString();
  String status = http.header("X-LIA-Status");  // answered, running, question…
  String handle = http.header("X-LIA-Request");  // to ask again: GET LIA_URL/requests/<handle>?wait=50
  http.end();
  return code > 0 ? answer : "";
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");
  while (time(nullptr) < 1700000000) delay(500);
  Serial.println(askLia("What is the weather tomorrow?"));
}

void loop() {}
```

## 5. The server side of a website

Call LIA **from your server**, never from the browser: a key in a page can be read by anyone (and LIA refuses calls from other sites' pages anyway).

```bash
curl -sS -X POST "{{REST_URL}}/messages?wait=50" \
  -H "Authorization: Bearer $LIA_KEY" \
  -H "Content-Type: text/plain; charset=utf-8" \
  --data-binary "What is the weather tomorrow?" -D -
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
    data="What is the weather tomorrow?".encode(),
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
  body: "What is the weather tomorrow?",
});
console.log(reply.headers.get("x-lia-status"), await reply.text());
```

Send an `Idempotency-Key` header (1 to 128 printable characters) to retry safely: the same key with the same message observes the first request instead of starting another one.

## 6. Reference

**Routes** (all under `{{REST_URL}}`):

| Method and path | What it does |
|---|---|
| `POST /messages` | sends the body as your message |
| `GET /requests/{handle}?wait=` | says where a request stands, waiting while it runs |
| `GET /requests/latest?wait=` | the same, for this key's latest request |
| `DELETE /requests/{handle}` | stops a request, as the app's Stop does |

**Query parameters of `POST /messages`**: `discussion` (a name or an id; Main when absent), `create` (`1` makes a missing discussion), `wait` (seconds, 0 to {{WAIT_MAX}}), `mode` (`auto`, `pipeline` or `react`), `lat`, `lon`, `accuracy` (your position, all together or none). Any other parameter is refused.

**Request headers**: `Authorization: Bearer lak_…` (or the bare key), `Content-Type: text/plain` (or none; JSON and forms are refused), `Idempotency-Key` (optional).

**Response**: always `text/plain; charset=utf-8`. Headers: `X-LIA-Status` (the status), `X-LIA-Request` (the handle, when a request exists), `X-LIA-Error` (the code of a failure or a refusal), and `Retry-After` / `Location` where useful.

| Status | HTTP | Body |
|---|---|---|
| `answered` | 200 | the answer |
| `question` | 200 | LIA's question; for a confirmation, a last line with the app's link |
| `failed`, `unknown` | 200 | what happened |
| `running` | 202 | LIA is still working on it |
| `busy`, `question_pending` | 409 | LIA is busy, or a confirmation waits in the app |
| `refused` | 429 | your usage limit is reached |
| `error` | 4xx, 503 | the refusal, in a sentence |

**Error codes** (`X-LIA-Error`): `external_access_key_refused`, `external_access_disabled`, `external_access_capability_closed`, `external_access_rate_limited`, `external_access_admission_unavailable`, `plain_text_required`, `external_access_request_invalid`, `external_access_unknown_parameter`, `external_access_body_too_large`, `external_access_request_unknown`, `idempotency_key_reused`, `request_in_progress`, `discussion_not_found`, `discussion_ambiguous`, `discussion_creation_closed`, `discussion_changed`; for a failed or unknown request: `interrupted`, `not_started`, `discussion_reset`, `no_answer_recorded`, `end_not_declared`, `recovering`, `not_found`. A refused request (`refused`) carries `usage_limit_exceeded` (your usage limit) or `instance_budget_exhausted` (this LIA's daily budget), and so does a request such a limit stopped once started (`failed`). Any other failure carries `failed`; a refusal without a code of its own carries `error`.

## 7. Troubleshooting

| What you see | What to do |
|---|---|
| 401 `external_access_key_refused` | Check the key, and that the header says `Bearer ` followed by the key. A revoked key answers the same. |
| 403 `external_access_disabled` | Turn on *Allow my devices to talk to LIA* in Settings › External access. |
| 403 `external_access_capability_closed` | External access is switched off on this LIA by its administrator. |
| 409 `busy` | LIA is answering another request: try again after `Retry-After` seconds. |
| 409 `question_pending` | A confirmation waits in the app: open the link in the answer. |
| 415 `plain_text_required` | Your client sends JSON or a form: send the message as plain text. |
| 429 | Too many requests for this key, or your usage limit is reached: wait `Retry-After` seconds. |
| 202 `running`, then nothing | The answer took longer than `wait`: ask with `GET /requests/latest`, or with the handle. |
| 524 or a cut connection | A proxy between you and LIA cut the wait: lower `wait` and ask again. |
