"""Placeholder pictures for the prototype (the corpus images live behind the API)."""

from pathlib import Path

IMG = Path(__file__).resolve().parent / "img"


def svg(w: int, h: int, body: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{body}</svg>'


def poster(top: str, bottom: str, sun: str, hills: str) -> str:
    return svg(400, 600, f"""
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient></defs>
<rect width="400" height="600" fill="url(#g)"/>
<circle cx="250" cy="230" r="90" fill="{sun}" opacity=".9"/>
<path d="M0 420 Q120 340 220 400 T400 380 V600 H0Z" fill="{hills}"/>
<path d="M0 480 Q150 430 260 470 T400 460 V600 H0Z" fill="#000" opacity=".35"/>
<rect x="40" y="520" width="200" height="14" rx="3" fill="#fff" opacity=".85"/>
<rect x="40" y="544" width="130" height="10" rx="3" fill="#fff" opacity=".6"/>""")


FILES = {
    "poster-1.svg": poster("#1d2b53", "#7e2553", "#ffcc66", "#2b1b3d"),
    "poster-2.svg": poster("#c2733a", "#f3c98b", "#fff1c9", "#8a4b2a"),
    "poster-3.svg": poster("#0e5e6f", "#9fd8cb", "#ffffff", "#0b3c49"),
    "still.svg": svg(800, 450, """
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#25335c"/><stop offset="1" stop-color="#5a7bb5"/></linearGradient></defs>
<rect width="800" height="450" fill="url(#g)"/>
<rect x="80" y="250" width="640" height="200" fill="#1a2440"/>
<circle cx="300" cy="215" r="60" fill="#e8c39e"/><rect x="250" y="270" width="100" height="160" rx="40" fill="#c0504d"/>
<circle cx="500" cy="225" r="55" fill="#d9a77a"/><rect x="455" y="275" width="90" height="150" rx="36" fill="#4f81bd"/>"""),
    "place-photo.svg": svg(800, 500, """
<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9cc8e8"/><stop offset="1" stop-color="#f6e7c8"/></linearGradient></defs>
<rect width="800" height="500" fill="url(#s)"/>
<rect x="120" y="160" width="560" height="340" fill="#c98f5b"/><rect x="120" y="140" width="560" height="30" fill="#8c5a3a"/>
<g fill="#5b3a29">""" + "".join(f'<rect x="{150 + i * 105}" y="210" width="60" height="90" rx="30"/>' for i in range(5)) + """</g>
<rect x="340" y="360" width="120" height="140" rx="60" fill="#3d2418"/>
<rect x="0" y="470" width="800" height="30" fill="#7a6a58"/>"""),
    "place-avatar.svg": svg(120, 120, '<rect width="120" height="120" fill="#c98f5b"/><circle cx="60" cy="48" r="22" fill="#f6e7c8"/><rect x="28" y="78" width="64" height="42" rx="20" fill="#f6e7c8"/>'),
    "map-location.svg": svg(800, 400, """
<rect width="800" height="400" fill="#eef0e6"/>
<path d="M0 260 C200 220 380 330 800 250 V300 C400 380 200 270 0 310Z" fill="#a9d3ea"/>
<rect x="520" y="40" width="200" height="120" rx="8" fill="#cfe5b8"/>
<g stroke="#ffffff" stroke-width="14" fill="none"><path d="M0 120 H800"/><path d="M300 0 V400"/><path d="M80 0 L460 400"/></g>
<g stroke="#f6d38b" stroke-width="10" fill="none"><path d="M0 190 H800"/></g>
<circle cx="400" cy="185" r="16" fill="#d64541"/><circle cx="400" cy="185" r="6" fill="#fff"/>"""),
    "street-view.svg": svg(800, 400, """
<defs><linearGradient id="k" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#bcd8ee"/><stop offset="1" stop-color="#eef4f8"/></linearGradient></defs>
<rect width="800" height="400" fill="url(#k)"/>
<path d="M0 120 L260 170 V330 L0 400Z" fill="#d7c2a3"/><path d="M800 110 L540 170 V330 L800 400Z" fill="#c9b08f"/>
<path d="M260 330 L540 330 L800 400 L0 400Z" fill="#8e8b86"/><path d="M395 330 h10 l30 70 h-70z" fill="#f3f1ea"/>"""),
    "map-route.svg": svg(800, 400, """
<rect width="800" height="400" fill="#eef0e6"/>
<path d="M0 300 C220 260 420 360 800 290 V340 C420 400 220 300 0 350Z" fill="#a9d3ea"/>
<g stroke="#ffffff" stroke-width="12" fill="none"><path d="M0 90 H800"/><path d="M220 0 V400"/><path d="M560 0 V400"/></g>
<path d="M120 320 C220 250 300 200 380 170 S560 110 680 80" stroke="#2f6fd6" stroke-width="9" fill="none" stroke-linecap="round"/>
<circle cx="120" cy="320" r="13" fill="#2e9d58"/><circle cx="680" cy="80" r="13" fill="#d64541"/>"""),
}

if __name__ == "__main__":
    IMG.mkdir(parents=True, exist_ok=True)
    for name, content in FILES.items():
        (IMG / name).write_text(content, encoding="utf-8")
    print("wrote", len(FILES), "placeholders")
