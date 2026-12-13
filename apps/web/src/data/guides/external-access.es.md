# Acceso externo — guía de integración

## 1. Principios

Tus propios dispositivos pueden hablar con LIA en **texto plano**: envías un mensaje y LIA responde en texto, exactamente como si lo hubieras escrito en la app. La lectura en voz alta, si la quieres, se hace en tu dispositivo.

- **La clave.** Crea una clave por dispositivo en *Ajustes › Acceso externo*. Solo se muestra **una vez**: cópiala en el dispositivo, nunca en una página web. Revócala con un clic si pierdes el dispositivo.
- **Los niveles.** *Solo lectura* pregunta y lee, LIA no actúa. *Estándar* actúa como en la app: todo lo que necesita tu confirmación (enviar un correo, crear un evento…) te espera **en LIA**, nunca en el dispositivo. *Completo* ya no pregunta antes de los actos que puedes dispensar en LIA (escribir un correo, un SMS, una llamada, crear un evento, una tarea, un contacto, una rutina o un recordatorio, iniciar sesión en un sitio con tu caja fuerte); una eliminación, el formulario de un sitio, una herramienta conectada, un acceso a la red y el navegador siguen esperándote en LIA. Da una clave Completo solo a un dispositivo que uses tú solo: quien la tenga puede actuar en tu nombre. Cada acto que dispensó aparece en tu registro como «Sin preguntarte: una de tus claves Completo».
- **Respuestas concisas.** Una opción por clave: la respuesta conserva cada dato que pediste, sin fórmulas ni resumen; práctico para una voz o una pantalla pequeña. Una acción también cabe en una línea: lo que espera tu confirmación en LIA, o lo que se hizo.
- **La conversación.** Un mensaje va a tu conversación principal, a una con nombre (`discussion=Garaje`) o a una nueva creada al momento (`create=1`).
- **La espera.** Una solicitud espera la respuesta hasta `wait` segundos ({{WAIT_DEFAULT}} por defecto, {{WAIT_MAX}} como máximo en este LIA). Si LIA necesita más, la respuesta dice que sigue trabajando y pides el resto más tarde (sección 2) o con el identificador de la solicitud (secciones 4 y 5).
- **Las preguntas.** Si LIA te pide una aclaración («¿Qué Pablo?»), tu siguiente mensaje la responde. Una confirmación se da siempre en la app: la respuesta te da su enlace.
- **Seguridad.** La dirección de tu LIA es: `{{REST_URL}}`. Nunca pongas una clave en una página web ni en un programa que transmita textos de otras personas. Si una clave se filtra: revócala y crea otra.

Sintaxis comprobada con la documentación actual de cada cliente el 2026-12-11.

## 2. Siri y Atajos (iPhone, iPad, Mac)

Un atajo de iPhone lee el **cuerpo** de una respuesta, no sus cabeceras: usa los dos atajos de abajo.

**Atajo 1 — «LIA»** (el que lanza Siri):

1. Añade **Dictar texto** (o *Solicitar entrada*, tipo *Texto*).
2. Añade **Obtener contenido de URL**:
   - URL: `{{REST_URL}}/messages?wait=50`
   - Método: **POST**
   - Cabeceras: `Authorization` = `Bearer lak_…` (tu clave) y `Content-Type` = `text/plain; charset=utf-8`
   - Cuerpo de la solicitud: **Archivo**, luego elige la variable *Texto dictado*.
3. Añade **Leer texto** (o *Mostrar resultado*) con *Contenido de URL*.
4. Llama al atajo «LIA»: «Oye Siri, LIA», y di tu solicitud.

**Atajo 2 — «LIA, el resto»**, para una respuesta más larga que la espera:

1. **Obtener contenido de URL**: `{{REST_URL}}/requests/latest?wait=50`, método **GET**, cabecera `Authorization` = `Bearer lak_…`.
2. **Leer texto** con *Contenido de URL*.

Cuando LIA te pida una aclaración, vuelve a lanzar el atajo 1 con tu respuesta. Si un atajo se detiene por un límite de tiempo, baja `wait` (por ejemplo a 25) y usa el atajo 2 para el resto.

## 3. Android

**HTTP Shortcuts** (gratuito, libre): crea un acceso directo con método **POST**, URL `{{REST_URL}}/messages?wait=50`, una cabecera `Authorization: Bearer lak_…`, una cabecera `Content-Type: text/plain; charset=utf-8` y como cuerpo un *texto personalizado* con una variable que pide el texto al lanzarlo. Muestra o lee la respuesta. Un segundo acceso directo, **GET** `{{REST_URL}}/requests/latest?wait=50`, da el resto de una respuesta larga.

**Tasker**: una acción *HTTP Request* — método POST, la misma URL y las mismas cabeceras, cuerpo `%text` — y luego *Say* `%http_data`. Tasker también lee las cabeceras de la respuesta: `X-LIA-Status` y `X-LIA-Request` (secciones 5 y 6).

## 4. ESP32 (Arduino)

Guarda la contraseña wifi, la clave y el certificado raíz de tu dominio en un `secrets.h` que nunca va a git. La placa necesita la hora (NTP) para validar el certificado.

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD, LIA_KEY, LIA_URL ({{REST_URL}}), ROOT_CA

String askLia(const String& text) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);
  HTTPClient http;
  http.setTimeout(60000);  // más largo que wait=50
  if (!http.begin(client, String(LIA_URL) + "/messages?wait=50")) return "";
  const char* keys[] = {"X-LIA-Status", "X-LIA-Request"};
  http.collectHeaders(keys, 2);
  http.addHeader("Authorization", String("Bearer ") + LIA_KEY);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  int code = http.POST(text);
  String answer = http.getString();
  String status = http.header("X-LIA-Status");  // answered, running, question…
  String handle = http.header("X-LIA-Request");  // para volver a preguntar: GET LIA_URL/requests/<handle>?wait=50
  http.end();
  return code > 0 ? answer : "";
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");
  while (time(nullptr) < 1700000000) delay(500);
  Serial.println(askLia("¿Qué tiempo hará mañana?"));
}

void loop() {}
```

## 5. El servidor de un sitio web

Llama a LIA **desde tu servidor**, nunca desde el navegador: cualquiera puede leer una clave puesta en una página (y LIA rechaza de todos modos las llamadas desde páginas de otros sitios).

```bash
curl -sS -X POST "{{REST_URL}}/messages?wait=50" \
  -H "Authorization: Bearer $LIA_KEY" \
  -H "Content-Type: text/plain; charset=utf-8" \
  --data-binary "¿Qué tiempo hará mañana?" -D -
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
    data="¿Qué tiempo hará mañana?".encode(),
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
  body: "¿Qué tiempo hará mañana?",
});
console.log(reply.headers.get("x-lia-status"), await reply.text());
```

Envía una cabecera `Idempotency-Key` (de 1 a 128 caracteres imprimibles) para reintentar sin riesgo: la misma clave con el mismo mensaje observa la primera solicitud en lugar de lanzar otra.

## 6. Referencia

**Rutas** (todas bajo `{{REST_URL}}`):

| Método y ruta | Qué hace |
|---|---|
| `POST /messages` | envía el cuerpo como tu mensaje |
| `GET /requests/{handle}?wait=` | dice en qué punto está una solicitud y espera mientras se ejecuta |
| `GET /requests/latest?wait=` | lo mismo, para la última solicitud de esta clave |
| `DELETE /requests/{handle}` | detiene una solicitud, como el botón Detener de la app |

**Parámetros de `POST /messages`**: `discussion` (un nombre o un identificador; la principal si falta), `create` (`1` crea una conversación que no existe), `wait` (segundos, de 0 a {{WAIT_MAX}}), `mode` (`auto`, `pipeline` o `react`), `lat`, `lon`, `accuracy` (tu posición, todos juntos o ninguno). Cualquier otro parámetro se rechaza.

**Cabeceras de la solicitud**: `Authorization: Bearer lak_…` (o la clave sola), `Content-Type: text/plain` (o ninguna; JSON y formularios se rechazan), `Idempotency-Key` (opcional).

**Respuesta**: siempre `text/plain; charset=utf-8`. Cabeceras: `X-LIA-Status` (el estado), `X-LIA-Request` (el identificador, cuando existe una solicitud), `X-LIA-Error` (el código de un fallo o de un rechazo), y `Retry-After` / `Location` cuando es útil.

| Estado | HTTP | Cuerpo |
|---|---|---|
| `answered` | 200 | la respuesta |
| `question` | 200 | la pregunta de LIA; para una confirmación, una última línea con el enlace de la app |
| `failed`, `unknown` | 200 | lo que ha pasado |
| `running` | 202 | LIA sigue trabajando en ello |
| `busy`, `question_pending` | 409 | LIA está ocupada, o una confirmación te espera en la app |
| `refused` | 429 | has alcanzado tu límite de uso |
| `error` | 4xx, 503 | el rechazo, en una frase |

**Códigos de error** (`X-LIA-Error`): `external_access_key_refused`, `external_access_disabled`, `external_access_capability_closed`, `external_access_rate_limited`, `external_access_admission_unavailable`, `plain_text_required`, `external_access_request_invalid`, `external_access_unknown_parameter`, `external_access_body_too_large`, `external_access_request_unknown`, `idempotency_key_reused`, `request_in_progress`, `discussion_not_found`, `discussion_ambiguous`, `discussion_creation_closed`, `discussion_changed`; para una solicitud fallida o desconocida: `interrupted`, `not_started`, `discussion_reset`, `no_answer_recorded`, `end_not_declared`, `recovering`, `not_found`. Una solicitud rechazada (`refused`) lleva `usage_limit_exceeded` (tu límite de uso) o `instance_budget_exhausted` (el presupuesto diario de este LIA), igual que una solicitud que ese límite detuvo ya iniciada (`failed`). Cualquier otro fallo lleva `failed`; un rechazo sin código propio lleva `error`.

## 7. Resolución de problemas

| Lo que ves | Qué hacer |
|---|---|
| 401 `external_access_key_refused` | Comprueba la clave y que la cabecera diga `Bearer ` seguido de la clave. Una clave revocada responde igual. |
| 403 `external_access_disabled` | Activa *Permitir que mis dispositivos hablen con LIA* en Ajustes › Acceso externo. |
| 403 `external_access_capability_closed` | El acceso externo está desactivado en este LIA por su administración. |
| 409 `busy` | LIA está respondiendo a otra solicitud: vuelve a intentarlo tras `Retry-After` segundos. |
| 409 `question_pending` | Una confirmación te espera en la app: abre el enlace de la respuesta. |
| 415 `plain_text_required` | Tu cliente envía JSON o un formulario: envía el mensaje en texto plano. |
| 429 | Demasiadas solicitudes para esta clave, o has alcanzado tu límite de uso: espera `Retry-After` segundos. |
| 202 `running` y luego nada | La respuesta tardó más que `wait`: pregunta con `GET /requests/latest` o con el identificador. |
| 524 o conexión cortada | Un intermediario entre tú y LIA cortó la espera: baja `wait` y vuelve a preguntar. |
