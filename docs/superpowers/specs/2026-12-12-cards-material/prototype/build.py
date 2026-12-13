"""Build the « cartes en matière » prototype page from LIA's real cards.

Throwaway design prototype (see ../../2026-12-12-cards-material-design.md): it
renders the French reference corpus of the API with the application's compiled
stylesheet, then layers proposal A (``proto-a.css``) on a copy of each card.

Usage, from this folder, with the development stack up (``task dev:detach``):

    python -I build.py --fetch      # first time: fetch the compiled CSS and Inter
    python -I build.py              # rebuild after an edit
    python -I -m http.server 8711 --bind 127.0.0.1 --directory <out>

The output goes OUTSIDE the repository (``--out``, default: the system temp
folder), because it holds the compiled stylesheet and two fonts (~5 MB).
"""

import argparse
import html
import json
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
CORPUS = REPO / "apps/api/tests/unit/domains/agents/display/card_reference_corpus.json"
ICON_FONT = REPO / "apps/web/public/fonts/material-symbols/MaterialSymbolsOutlined.woff2"
DEV_WEB = "https://localhost:3000"
WEB_CONTAINER = "lia-web-dev"

sys.path.insert(0, str(HERE))
from families import EXTRA_HTML, FAMILIES, INTRO  # noqa: E402

IMAGE_MAP = {
    "/api/v1/media/images/reference-still": "img/still.svg",
    "/api/v1/media/images/reference-poster-dune": "img/poster-2.svg",
    "/api/v1/media/images/reference-poster-paradis": "img/poster-3.svg",
    "/api/v1/media/images/reference-poster": "img/poster-1.svg",
    "/api/v1/connectors/google-places/photo/places/demo/photos/photo0": "img/place-photo.svg",
    "/api/v1/connectors/google-places/photo/places/demo/photos/avatar": "img/place-avatar.svg",
    "/api/v1/connectors/google-location/static-map": "img/map-location.svg",
    "/api/v1/connectors/street-view": "img/street-view.svg",
    "/api/v1/connectors/google-routes/static-map": "img/map-route.svg",
}

SKY_STATES = [
    ("sunny", "light_mode", "Ensoleillé"), ("partly-cloudy", "partly_cloudy_day", "Éclaircies"),
    ("cloudy", "cloud", "Nuageux"), ("overcast", "cloud", "Couvert"),
    ("light-rain", "rainy", "Pluie faible"), ("rainy", "rainy", "Pluie"), ("heavy-rain", "rainy", "Forte pluie"),
    ("drizzle", "rainy", "Bruine"), ("stormy", "thunderstorm", "Orage"), ("tropical-storm", "thunderstorm", "Tempête tropicale"),
    ("hurricane", "thunderstorm", "Ouragan"), ("tornado", "thunderstorm", "Tornade"), ("snowy", "ac_unit", "Neige"),
    ("light-snow", "ac_unit", "Neige faible"), ("heavy-snow", "ac_unit", "Forte neige"), ("sleet", "ac_unit", "Neige fondue"),
    ("blizzard", "ac_unit", "Blizzard"), ("foggy", "foggy", "Brouillard"), ("misty", "foggy", "Brume"),
    ("hazy", "foggy", "Brume sèche"), ("smoky", "foggy", "Fumée"), ("dusty", "foggy", "Poussière"),
    ("windy", "air", "Venteux"), ("breezy", "air", "Brise"), ("gusty", "air", "Rafales"),
    ("clear-night", "dark_mode", "Nuit claire"), ("night", "dark_mode", "Nuit"),
    ("partly-cloudy-night", "partly_cloudy_night", "Nuit nuageuse"), ("default", "thermostat", "État inconnu"),
]


def _dev_context(out: Path) -> ssl.SSLContext:
    """Trust the dev stack's own certificate (the `ssl_certs` volume), verified."""
    cert = out / "dev-cert.pem"
    subprocess.run(["docker", "cp", f"{WEB_CONTAINER}:/certs/cert.pem", str(cert)], check=True)
    return ssl.create_default_context(cafile=str(cert))


def _get(url: str, context: ssl.SSLContext) -> bytes:
    with urllib.request.urlopen(url, context=context, timeout=300) as response:  # noqa: S310 - fixed dev URL
        return response.read()


def fetch(out: Path) -> None:
    """Fetch the compiled stylesheet and the Inter face it declares."""
    (out / "fonts").mkdir(parents=True, exist_ok=True)
    context = _dev_context(out)
    landing = _get(DEV_WEB + "/fr", context).decode("utf-8", "replace")
    href = re.search(r'href="(/_next/static/css/[^"]+\.css[^"]*)"', landing)
    if not href:
        raise SystemExit("no stylesheet link on the dev landing page")
    css = _get(DEV_WEB + html.unescape(href.group(1)), context).decode("utf-8")
    (out / "layout.css").write_text(css, encoding="utf-8")
    face = re.search(r"@font-face\s*\{[^}]*font-family:\s*'inter'[^}]*url\(([^)]+\.woff2)\)", css)
    if not face:
        raise SystemExit("no 'inter' face in the compiled stylesheet")
    (out / "fonts/inter.woff2").write_bytes(_get(DEV_WEB + face.group(1).strip("'\""), context))
    shutil.copyfile(ICON_FONT, out / "fonts/MaterialSymbolsOutlined.woff2")


def build_css(out: Path) -> None:
    """Re-root the compiled stylesheet for a static page."""
    css = (out / "layout.css").read_text(encoding="utf-8")

    def keep_face(match: re.Match[str]) -> str:
        block = match.group(0)
        if "font-family: 'inter'" in block or "font-family:'inter'" in block:
            return re.sub(r"url\([^)]+\.woff2\)", "url(fonts/inter.woff2)", block)
        if "MaterialSymbolsOutlined.woff2" in block:
            return block.replace("/fonts/material-symbols/MaterialSymbolsOutlined.woff2", "fonts/MaterialSymbolsOutlined.woff2")
        if "/_next/static/media/" in block:
            return ""
        return block

    css = re.sub(r"@font-face\s*\{[^}]*\}", keep_face, css)
    css = css.replace("html.dark[data-oled]", ".dark[data-oled]")
    (out / "app.css").write_text(re.sub(r"/\*[\s\S]*?\*/", "", css), encoding="utf-8")


def local_images(markup: str) -> str:
    """Point every image of a reference card at a local placeholder."""

    def swap(match: re.Match[str]) -> str:
        src = html.unescape(match.group(1))
        for prefix, target in IMAGE_MAP.items():
            if src.startswith(prefix):
                return f'src="{target}"'
        return match.group(0)

    return re.sub(r'src="([^"]+)"', swap, markup)


def corpus_cards() -> dict[str, str]:
    """The French corpus cases, by id (the first case of each id wins)."""
    by_id: dict[str, str] = {}
    for case in json.loads(CORPUS.read_text(encoding="utf-8")):
        if case["language"] == "fr":
            by_id.setdefault(case["id"], case["html"])
    return by_id


def card_markup(family: dict, cards: dict[str, str]) -> str:
    parts: list[str] = []
    for case_id in family.get("cases", []):
        markup = cards[case_id]
        pick = family.get("pick_case", {}).get(case_id)
        parts.append(pick(markup) if pick else markup)
    parts.extend(EXTRA_HTML[extra] for extra in family.get("extra", []))
    return local_images("".join(parts))


def sky_tool() -> str:
    """A list that puts the first weather card under any condition LIA emits."""
    options = "".join(
        f'<option value="{cls}|{icon}|{html.escape(label)}">{html.escape(label)}</option>'
        for cls, icon, label in SKY_STATES
    )
    return f'<div class="sky-tool"><label for="sky-state">Essayer un autre ciel</label><select id="sky-state">{options}</select></div>'


def section(family: dict, cards: dict[str, str]) -> str:
    markup = card_markup(family, cards)
    facts = "".join(
        f"<div><dt>{html.escape(label)}</dt><dd>{html.escape(text)}</dd></div>"
        for label, text in (
            ("Matière", family["material"]),
            ("Illustration", family["illustration"]),
            ("Ce qui ne bouge pas", family["kept"]),
        )
    )
    tool = sky_tool() if family.get("tool") == "sky" else ""
    return f"""
<section class="family" id="{family['key']}" data-family="{family['key']}">
  <div class="study">
    <h2>{html.escape(family['title'])}</h2>
    <p class="entity">{html.escape(family['entity'])}</p>
    <dl>{facts}</dl>{tool}
  </div>
  <div class="pair">
    <figure class="variant now"><figcaption>Aujourd'hui</figcaption><div class="frame"><div class="markdown-content">{markup}</div></div></figure>
    <figure class="variant proto" data-proto="A"><figcaption>Proposition A</figcaption><div class="frame"><div class="markdown-content">{markup}</div></div></figure>
  </div>
</section>"""


def build(out: Path) -> None:
    if not (out / "layout.css").exists():
        raise SystemExit(f"{out / 'layout.css'} is missing: run with --fetch first (dev stack up)")
    build_css(out)
    cards = corpus_cards()
    nav = "".join(f'<a href="#{f["key"]}">{html.escape(f["short"])}</a>' for f in FAMILIES)
    body = "".join(section(f, cards) for f in FAMILIES)
    page = (HERE / "template.html").read_text(encoding="utf-8")
    page = page.replace("{{INTRO}}", INTRO).replace("{{NAV}}", nav).replace("{{BODY}}", body)
    (out / "index.html").write_text(page, encoding="utf-8")
    shutil.copyfile(HERE / "proto-a.css", out / "proto-a.css")
    for folder in ("a", "img"):
        shutil.copytree(HERE / folder, out / folder, dirs_exist_ok=True)
    print("built", out / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "lia-cards-material-site")
    parser.add_argument("--fetch", action="store_true", help="fetch the compiled CSS and Inter from the dev web container")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        fetch(args.out)
    build(args.out)
