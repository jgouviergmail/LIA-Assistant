# WebAnswerRefused

**Severity**: warning · **Component**: web · **Rule**: `alerts-core.yml`

## What it means

A signed-in page asked its server something, the server answered 2xx, and the page's
own schema did not accept the answer. The page then shows a failure sentence, or no
control at all, while the server holds a successful request and no error: nothing in
the API logs or in `http_requests_total` tells it apart from a healthy read.

The page reports each refusal once per request and issue code, through the client
telemetry route (`POST /product/events`, item `refusal`); the server counts it in
`product_answer_refusals_total` and writes one `web_answer_refused` line naming the
route template and the validator's issue code. The counter has no label on purpose:
its series exists from boot, so the first refusal of an endpoint is counted.

## Why it matters

The person cannot use the screen, and nothing else says so. On 2026-12-08 the
discussions settings had been unreadable for ten days: the source catalogue had gained
two entries on the server and the page's own list had not, so the page refused every
settings answer behind a 200.

## Diagnose

1. The log line, in Loki: `{container="lia-api-prod"} |= "web_answer_refused"`. It
   carries `method`, `endpoint` (the server's route template) and `code` (the
   validator's issue code), never a path, an identifier or a value. When one answer has
   several readers (the chat's stream, a command's status, the conversation's cards), it
   also carries `part`, the reader that refused its piece (`activity`,
   `application_state`, `habit_proposal`, `location_map`, `route_map`, `place_photos`,
   `browser_takeovers`…): search the web sources for that token to find the schema. A
   WebSocket's message is filed under the socket's own route, as a `GET` (the request that
   opens it), with its reader as `part` (`live_message` for the browser's live view).
2. Read the code:
   - `invalid_value`: a closed list. A member the server sends is missing from the
     page's list. `apps/api/tests/unit/test_web_closed_lists_guard.py` holds every such
     list to its server vocabulary; if it passes on the deployed commit, see step 3.
   - `unrecognized_keys`: a strict object met a field the server added.
   - `invalid_type`, `invalid_format`, `too_big`, `too_small`: the page's schema and
     the response model disagree on one field's type, nullability or bounds.
3. Rule out a page opened before a deployment. Such a page keeps its older bundle, so
   before it reports it asks its own server which build it serves
   (`GET /api/build-stamp`, on the web origin). A page that runs another build reports
   nothing: it tells the person a new version is available and offers the reload. A
   counted refusal therefore comes from a page running the deployed build, unless the
   bundle carries no stamp. From inside the web container,
   `node -e "fetch('http://' + process.env.HOSTNAME + ':3000/api/build-stamp').then(r => r.text()).then(console.log)"`
   answers `{"build":null}` for a build made outside `apps/web/Dockerfile.prod`: nothing
   is then compared, and only the dates tell a stale page from a defect (refusals that
   start with a deployment, `docker inspect -f '{{.Created}}' lia-web-prod`, and fade
   within the day are tabs opened before it).
4. Reproduce: open the screen that reads the endpoint, with the browser's network
   panel; the answer is the one the page refuses.

## Resolve

Bring the page's schema and the server's response model back in step, in the same
change, and deploy. A page opened before that deployment needs nothing but the reload
it offers. If the web bundle was built with client telemetry off
(`NEXT_PUBLIC_PRODUCT_TELEMETRY`), this alert never fires: the page then reports
nothing.
