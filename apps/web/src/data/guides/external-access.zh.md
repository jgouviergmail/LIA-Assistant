# 外部访问 — 集成指南

## 1. 基本原则

你自己的设备可以用**纯文本**与 LIA 对话：你发送一条消息，LIA 以文本回复，就像你在应用中输入的一样。如需朗读，由你的设备完成。

- **密钥。** 在 *设置 › 外部访问* 中为每台设备创建一个密钥。它**只显示一次**：把它复制到设备中，切勿放进网页。设备丢失时一键撤销。
- **级别。** *只读* 只提问和读取，LIA 不执行任何操作。*标准* 像在应用中一样操作：所有需要你确认的事项（发送邮件、创建日程……）都在 **LIA 中**等你，绝不在设备上。*完全* 对你可以在 LIA 中免除确认的行为（发邮件、发短信、打电话，创建日程、任务、联系人、例程或提醒，用你的保险箱登录网站）不再询问；删除、网站表单、已连接的工具、网络访问和浏览器仍在 LIA 中等你确认。只把完全级别的密钥交给你独自使用的设备：持有它的人可以以你的名义行事。它免除确认的每个行为都会在你的记录中显示为“未询问：你的一个完全级别密钥”。
- **简洁回答。** 每个密钥一个选项：回答保留你要求的每个事实，没有客套和总结——适合语音或小屏幕。操作也只用一行说明：在 LIA 中等待你确认的内容，或已经完成的内容。
- **对话。** 消息进入你的主对话，或进入指定名称的对话（`discussion=Garage`），或进入当场新建的对话（`create=1`）。
- **等待。** 一个请求最多等待 `wait` 秒获取回答（默认 {{WAIT_DEFAULT}}，此 LIA 上最多 {{WAIT_MAX}}）。如果 LIA 需要更久，回答会说明它仍在处理，你可以稍后询问后续结果（第 2 节），或使用请求的句柄（第 4、5 节）。
- **提问。** 如果 LIA 请你澄清（“哪个保罗？”），你的下一条消息就是回答。确认总是在应用中完成：回答会给出链接。
- **安全。** 你的 LIA 地址是：`{{REST_URL}}`。切勿把密钥放进网页，或放进转发他人文本的程序。密钥泄露时：撤销它，再新建一个。

已于 2026-12-11 对照各客户端的现行文档核对语法。

## 2. Siri 与快捷指令（iPhone、iPad、Mac）

iPhone 快捷指令只读取回答的**正文**，不读取响应头：请使用下面两个快捷指令。

**快捷指令 1 — “LIA”**（由 Siri 启动）：

1. 添加 **听写文本**（或 *请求输入*，类型 *文本*）。
2. 添加 **获取 URL 内容**：
   - URL：`{{REST_URL}}/messages?wait=50`
   - 方法：**POST**
   - 头部：`Authorization` = `Bearer lak_…`（你的密钥）和 `Content-Type` = `text/plain; charset=utf-8`
   - 请求体：**文件**，然后选择 *听写的文本* 变量。
3. 添加 **朗读文本**（或 *显示结果*），内容为 *URL 的内容*。
4. 将快捷指令命名为“LIA”：说“嘿 Siri，LIA”，然后说出你的请求。

**快捷指令 2 — “LIA，后续”**，用于耗时超过等待时间的回答：

1. **获取 URL 内容**：`{{REST_URL}}/requests/latest?wait=50`，方法 **GET**，头部 `Authorization` = `Bearer lak_…`。
2. **朗读文本**，内容为 *URL 的内容*。

当 LIA 请你澄清时，带着你的回答再次运行快捷指令 1。如果快捷指令因时间限制而停止，请调低 `wait`（例如 25），并用快捷指令 2 获取后续。

## 3. 安卓

**HTTP Shortcuts**（免费、开源）：创建一个快捷方式，方法 **POST**，URL `{{REST_URL}}/messages?wait=50`，头部 `Authorization: Bearer lak_…` 和 `Content-Type: text/plain; charset=utf-8`，请求体为包含变量的*自定义文本*，运行时询问文本。显示或朗读回答。第二个快捷方式 **GET** `{{REST_URL}}/requests/latest?wait=50` 用于获取长回答的后续。

**Tasker**：一个 *HTTP Request* 动作——方法 POST，相同的 URL 和头部，请求体 `%text`——然后 *Say* `%http_data`。Tasker 也能读取响应头：`X-LIA-Status` 和 `X-LIA-Request`（第 5、6 节）。

## 4. ESP32（Arduino）

把 Wi-Fi 密码、密钥和你域名的根证书放在不进入 git 的 `secrets.h` 中。开发板需要时间（NTP）来验证证书。

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD, LIA_KEY, LIA_URL ({{REST_URL}}), ROOT_CA

String askLia(const String& text) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);
  HTTPClient http;
  http.setTimeout(60000);  // 比 wait=50 更长
  if (!http.begin(client, String(LIA_URL) + "/messages?wait=50")) return "";
  const char* keys[] = {"X-LIA-Status", "X-LIA-Request"};
  http.collectHeaders(keys, 2);
  http.addHeader("Authorization", String("Bearer ") + LIA_KEY);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  int code = http.POST(text);
  String answer = http.getString();
  String status = http.header("X-LIA-Status");  // answered, running, question…
  String handle = http.header("X-LIA-Request");  // 再次询问：GET LIA_URL/requests/<handle>?wait=50
  http.end();
  return code > 0 ? answer : "";
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");
  while (time(nullptr) < 1700000000) delay(500);
  Serial.println(askLia("明天天气怎么样？"));
}

void loop() {}
```

## 5. 网站的服务器端

**从你的服务器**调用 LIA，切勿从浏览器调用：放在页面中的密钥任何人都能读到（而且 LIA 本来就会拒绝来自其他网站页面的调用）。

```bash
curl -sS -X POST "{{REST_URL}}/messages?wait=50" \
  -H "Authorization: Bearer $LIA_KEY" \
  -H "Content-Type: text/plain; charset=utf-8" \
  --data-binary "明天天气怎么样？" -D -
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
    data="明天天气怎么样？".encode(),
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
  body: "明天天气怎么样？",
});
console.log(reply.headers.get("x-lia-status"), await reply.text());
```

发送 `Idempotency-Key` 头部（1 到 128 个可打印字符）即可安全重试：相同的键加相同的消息会查看第一个请求，而不会再启动一个。

## 6. 参考

**路由**（均位于 `{{REST_URL}}` 之下）：

| 方法与路径 | 作用 |
|---|---|
| `POST /messages` | 把请求体作为你的消息发送 |
| `GET /requests/{handle}?wait=` | 说明请求的进展，运行期间持续等待 |
| `GET /requests/latest?wait=` | 同上，针对此密钥的最新请求 |
| `DELETE /requests/{handle}` | 停止请求，与应用中的停止按钮相同 |

**`POST /messages` 的参数**：`discussion`（名称或 ID；缺省为主对话），`create`（`1` 表示新建不存在的对话），`wait`（秒，0 到 {{WAIT_MAX}}），`mode`（`auto`、`pipeline` 或 `react`），`lat`、`lon`、`accuracy`（你的位置，全部提供或都不提供）。其他参数一律拒绝。

**请求头**：`Authorization: Bearer lak_…`（或仅密钥），`Content-Type: text/plain`（或不提供；JSON 和表单会被拒绝），`Idempotency-Key`（可选）。

**回答**：始终为 `text/plain; charset=utf-8`。响应头：`X-LIA-Status`（状态），`X-LIA-Request`（存在请求时的句柄），`X-LIA-Error`（失败或拒绝的代码），以及必要时的 `Retry-After` / `Location`。

| 状态 | HTTP | 正文 |
|---|---|---|
| `answered` | 200 | 回答 |
| `question` | 200 | LIA 的提问；若为确认，最后一行附应用链接 |
| `failed`、`unknown` | 200 | 发生了什么 |
| `running` | 202 | LIA 仍在处理 |
| `busy`、`question_pending` | 409 | LIA 正忙，或有确认在应用中等你 |
| `refused` | 429 | 你的使用额度已用完 |
| `error` | 4xx、503 | 用一句话说明拒绝原因 |

**错误代码**（`X-LIA-Error`）：`external_access_key_refused`、`external_access_disabled`、`external_access_capability_closed`、`external_access_rate_limited`、`external_access_admission_unavailable`、`plain_text_required`、`external_access_request_invalid`、`external_access_unknown_parameter`、`external_access_body_too_large`、`external_access_request_unknown`、`idempotency_key_reused`、`request_in_progress`、`discussion_not_found`、`discussion_ambiguous`、`discussion_creation_closed`、`discussion_changed`；失败或未知的请求：`interrupted`、`not_started`、`discussion_reset`、`no_answer_recorded`、`end_not_declared`、`recovering`、`not_found`。被拒绝的请求（`refused`）携带 `usage_limit_exceeded`（你的使用额度）或 `instance_budget_exhausted`（此 LIA 的当日预算），已开始后被此类限制中止的请求（`failed`）也一样。其他任何失败携带 `failed`；没有专属代码的拒绝携带 `error`。

## 7. 故障排除

| 你看到的 | 怎么做 |
|---|---|
| 401 `external_access_key_refused` | 检查密钥，以及头部是否为 `Bearer ` 加密钥。已撤销的密钥也会这样回答。 |
| 403 `external_access_disabled` | 在 设置 › 外部访问 中开启 *允许我的设备与 LIA 对话*。 |
| 403 `external_access_capability_closed` | 此 LIA 的管理员已关闭外部访问。 |
| 409 `busy` | LIA 正在回答另一个请求：等待 `Retry-After` 秒后重试。 |
| 409 `question_pending` | 有确认在应用中等你：打开回答中的链接。 |
| 415 `plain_text_required` | 你的客户端发送了 JSON 或表单：请以纯文本发送消息。 |
| 429 | 此密钥请求过多，或你的使用额度已用完：等待 `Retry-After` 秒。 |
| 202 `running`，之后没有下文 | 回答耗时超过 `wait`：用 `GET /requests/latest` 或句柄询问。 |
| 524 或连接中断 | 你与 LIA 之间的代理中断了等待：调低 `wait` 后再问。 |
