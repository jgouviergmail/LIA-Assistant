# Cards with material: the approved prototype

Supporting material of [the design](../2026-12-12-cards-material-design.md). It is a
throwaway prototype, not product code: nothing here is imported by the application.

## What is here

| Path | What it is |
|---|---|
| `prototype/proto-a.css` | The approved look, as CSS. Every rule is scoped under `#app [data-proto=A]`, the prototype's wrapper; production rules go into the family sheets instead (see the design, section 6). |
| `prototype/a/` | The textures and illustrations the CSS uses. `a/sky/` is a copy of the avatar's sky artwork (`apps/web/public/avatars/sky/v1`). |
| `prototype/assets.py` | Draws `a/` again (stamp, postmark, pin, tape, clip, contour lines, guilloche, bolt, wind, rain, flakes, grain, fibres). |
| `prototype/families.py` | The study of each family as shown to the owner (French), and the demonstration cards (rain and night weather, realistic research texts). |
| `prototype/template.html` | The page: theme (light, dark, OLED), view (today, proposal A, both), width (phone, desktop), the sky selector. |
| `prototype/build.py` | Builds the page from the French reference corpus and the application's compiled stylesheet. |
| `prototype/placeholders.py`, `prototype/img/` | Stand-ins for the corpus images, which live behind the API. |
| `prototype/extra_render*.json` | The SMS, news and confirmation cards, rendered by LIA's own renderers with sample data (they are not in the reference corpus). |

## See it

With the development stack up (`task dev:detach`), from `prototype/`:

```bash
python -I -B build.py --fetch          # fetches the compiled CSS and the Inter face, then builds
python -I -m http.server 8711 --bind 127.0.0.1 --directory "$TEMP/lia-cards-material-site"
```

Then open `http://127.0.0.1:8711/`. The output (compiled stylesheet, two fonts, about
5 MB) goes outside the repository (`--out` to choose where). The fetch trusts the dev
stack's own certificate, copied from the `lia-web-dev` container: no verification is
turned off. After an edit of `proto-a.css` or `families.py`, `python -I -B build.py`
rebuilds without fetching.

The three cards outside the corpus were rendered inside `lia-api-dev` with
`SmsCard().render`, `NewsArticleCard().render` and `drafts.card_html.to_html_card`
(sample data, `RenderContext(language="fr")`); the news card was given the family class
`lia-news`, which the renderer does not emit yet.
