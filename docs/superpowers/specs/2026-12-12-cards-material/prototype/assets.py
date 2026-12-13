"""Textures and illustrations of proposal A (static files, drawn once)."""

import random
import shutil
import struct
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
A = HERE / "a"
SKY = REPO / "apps/web/public/avatars/sky/v1"


def png(width: int, height: int, pixels: bytes) -> bytes:
    """An RGBA PNG from raw rows, without any imaging library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    stride = width * 4
    raw = b"".join(b"\x00" + pixels[y * stride:(y + 1) * stride] for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def grain(size: int = 160, seed: int = 7) -> bytes:
    """Paper grain: mid-grey specks whose alpha varies, readable on light and dark."""
    rnd = random.Random(seed)
    out = bytearray()
    for _ in range(size * size):
        value = rnd.randint(70, 190)
        alpha = rnd.choice((0, 0, 0, 6, 10, 14, 18, 22))
        out += bytes((value, value, value, alpha))
    return png(size, size, bytes(out))


def fibres(size: int = 220, seed: int = 11) -> bytes:
    """Kraft and manila fibres: short strokes of varying alpha."""
    rnd = random.Random(seed)
    alpha = [[0] * size for _ in range(size)]
    for _ in range(520):
        x, y = rnd.randrange(size), rnd.randrange(size)
        length = rnd.randint(5, 16)
        dx, dy = rnd.choice(((1, 0), (1, 1), (1, -1), (2, 1)))
        a = rnd.randint(10, 28)
        for step in range(length):
            px, py = (x + dx * step) % size, (y + dy * step // 2) % size
            alpha[py][px] = max(alpha[py][px], a)
    out = bytearray()
    for row in alpha:
        for a in row:
            out += bytes((90, 70, 40, a))
    return png(size, size, bytes(out))


def svg(view: str, body: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{body}</svg>'


def perforated(w: int, h: int, r: float, step: float) -> str:
    """A stamp's silhouette: a rectangle bitten by round perforations."""
    holes = []
    x = step / 2
    while x < w:
        holes.append(f'<circle cx="{x:.2f}" cy="0" r="{r}"/><circle cx="{x:.2f}" cy="{h}" r="{r}"/>')
        x += step
    y = step / 2
    while y < h:
        holes.append(f'<circle cx="0" cy="{y:.2f}" r="{r}"/><circle cx="{w}" cy="{y:.2f}" r="{r}"/>')
        y += step
    return svg(
        f"0 0 {w} {h}",
        f'<defs><mask id="m"><rect width="{w}" height="{h}" fill="#fff"/><g fill="#000">{"".join(holes)}</g></mask></defs>'
        f'<rect width="{w}" height="{h}" fill="#000" mask="url(#m)"/>',
    )


FILES: dict[str, str] = {
    # Mask: a stamp's perforated edge.
    "stamp.svg": perforated(48, 58, 2.4, 6.6),
    # Mask: a postmark, a ring and three waves.
    "postmark.svg": svg(
        "0 0 120 60",
        '<g fill="none" stroke="#000" stroke-width="2.2">'
        '<circle cx="30" cy="30" r="21"/><circle cx="30" cy="30" r="15" stroke-width="1.2"/>'
        '<path d="M54 18 q8 -6 16 0 t16 0 t16 0 t16 0"/>'
        '<path d="M54 30 q8 -6 16 0 t16 0 t16 0 t16 0"/>'
        '<path d="M54 42 q8 -6 16 0 t16 0 t16 0 t16 0"/></g>',
    ),
    # Mask: contour lines of a topographic map, a seamless tile.
    "topo.svg": svg(
        "0 0 240 240",
        '<g fill="none" stroke="#000" stroke-width="1">'
        '<path d="M-10 60 C40 20 90 90 140 50 S220 30 250 70"/>'
        '<path d="M-10 80 C40 40 90 110 140 70 S220 50 250 90"/>'
        '<path d="M-10 100 C45 62 95 128 140 92 S220 72 250 110"/>'
        '<ellipse cx="70" cy="180" rx="38" ry="22"/><ellipse cx="70" cy="180" rx="24" ry="13"/><ellipse cx="70" cy="180" rx="11" ry="6"/>'
        '<path d="M120 250 C150 200 200 230 250 190"/><path d="M140 250 C165 214 205 240 250 210"/>'
        '<path d="M-10 150 C10 140 20 160 30 150"/></g>',
    ),
    # Mask: the guilloche of a ticket, waves crossing.
    "guilloche.svg": svg(
        "0 0 80 24",
        '<g fill="none" stroke="#000" stroke-width=".8">'
        '<path d="M0 12 C10 2 30 22 40 12 S70 2 80 12"/>'
        '<path d="M0 12 C10 22 30 2 40 12 S70 22 80 12"/>'
        '<path d="M0 6 C10 0 30 12 40 6 S70 0 80 6" opacity=".6"/>'
        '<path d="M0 18 C10 24 30 12 40 18 S70 24 80 18" opacity=".6"/></g>',
    ),
    # Mask: a paper clip.
    "clip.svg": svg(
        "0 0 24 64",
        '<path d="M8 20 V50 a6 6 0 0 0 12 0 V14 a9 9 0 0 0 -18 0 V48" fill="none" stroke="#000" stroke-width="2.6" stroke-linecap="round"/>',
    ),
    # Colour: a push pin seen from above, its shadow on the card.
    "pin.svg": svg(
        "0 0 40 40",
        '<defs><radialGradient id="h" cx=".38" cy=".34" r=".7"><stop offset="0" stop-color="#ff8a80"/><stop offset=".55" stop-color="#e53935"/><stop offset="1" stop-color="#b71c1c"/></radialGradient></defs>'
        '<ellipse cx="22" cy="24" rx="10" ry="6" fill="#000" opacity=".18"/>'
        '<circle cx="18" cy="18" r="10" fill="url(#h)"/><ellipse cx="15" cy="14" rx="3.4" ry="2.2" fill="#fff" opacity=".55"/>',
    ),
    # Colour: a crescent moon.
    "moon.svg": svg(
        "0 0 100 100",
        '<defs><radialGradient id="g" cx=".5" cy=".5" r=".5"><stop offset=".45" stop-color="#fff6d8" stop-opacity=".35"/><stop offset="1" stop-color="#fff6d8" stop-opacity="0"/></radialGradient>'
        '<mask id="c"><rect width="100" height="100" fill="#fff"/><circle cx="62" cy="40" r="20" fill="#000"/></mask></defs>'
        '<circle cx="50" cy="50" r="50" fill="url(#g)"/>'
        '<circle cx="50" cy="50" r="22" fill="#fff3c4" mask="url(#c)"/>',
    ),
    # Colour: a lamp's light cone, warm.
    "cone.svg": svg(
        "0 0 100 120",
        '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffd36b" stop-opacity=".75"/><stop offset="1" stop-color="#ffd36b" stop-opacity="0"/></linearGradient></defs>'
        '<path d="M38 0 H62 L100 120 H0 Z" fill="url(#g)"/>',
    ),
    # Colour: snowflakes, a seamless tile.
    "flakes.svg": svg(
        "0 0 60 60",
        '<g fill="#ffffff"><circle cx="8" cy="10" r="1.6"/><circle cx="30" cy="4" r="1.2"/><circle cx="50" cy="16" r="1.8"/>'
        '<circle cx="18" cy="34" r="1.3"/><circle cx="42" cy="40" r="1.6"/><circle cx="6" cy="52" r="1.2"/><circle cx="54" cy="56" r="1.4"/></g>',
    ),
    # Colour: the rain under a cloud, one patch.
    "rain.svg": svg(
        "0 0 110 64",
        '<g stroke="#7fb2e0" stroke-width="2" stroke-linecap="round" opacity=".85">'
        + "".join(
            f'<path d="M{x} {y} l-4 12"/>'
            for x, y in ((18, 2), (34, 10), (50, 0), (66, 8), (82, 2), (98, 10), (26, 30), (42, 38), (58, 28), (74, 36), (90, 30), (34, 52), (66, 50))
        )
        + "</g>",
    ),
}

def _topo(stroke: str, opacity: float) -> str:
    """Contour lines, their colour baked in: a background layer, no pseudo-element."""
    return svg(
        "0 0 240 240",
        f'<g fill="none" stroke="{stroke}" stroke-opacity="{opacity}" stroke-width="1">'
        '<path d="M-10 60 C40 20 90 90 140 50 S220 30 250 70"/>'
        '<path d="M-10 80 C40 40 90 110 140 70 S220 50 250 90"/>'
        '<path d="M-10 100 C45 62 95 128 140 92 S220 72 250 110"/>'
        '<ellipse cx="70" cy="180" rx="38" ry="22"/><ellipse cx="70" cy="180" rx="24" ry="13"/><ellipse cx="70" cy="180" rx="11" ry="6"/>'
        '<path d="M120 250 C150 200 200 230 250 190"/><path d="M140 250 C165 214 205 240 250 210"/></g>',
    )


def _guilloche(stroke: str, opacity: float) -> str:
    return svg(
        "0 0 80 24",
        f'<g fill="none" stroke="{stroke}" stroke-opacity="{opacity}" stroke-width=".8">'
        '<path d="M0 12 C10 2 30 22 40 12 S70 2 80 12"/><path d="M0 12 C10 22 30 2 40 12 S70 22 80 12"/>'
        '<path d="M0 6 C10 0 30 12 40 6 S70 0 80 6"/><path d="M0 18 C10 24 30 12 40 18 S70 24 80 18"/></g>',
    )


def _clip(stroke: str) -> str:
    return svg(
        "0 0 24 64",
        f'<path d="M8 20 V50 a6 6 0 0 0 12 0 V14 a9 9 0 0 0 -18 0 V48" fill="none" stroke="{stroke}" stroke-width="2.6" stroke-linecap="round" transform="rotate(8 12 32)"/>',
    )


FILES.update({
    "topo-light.svg": _topo("#6f8f4e", 0.28),
    "topo-dark.svg": _topo("#b5d39a", 0.16),
    "guilloche-light.svg": _guilloche("#7c3aed", 0.13),
    "guilloche-dark.svg": _guilloche("#c4b1ff", 0.12),
    "clip-light.svg": _clip("#7d8794"),
    "clip-dark.svg": _clip("#aab3bf"),
    # A strip of tape, its torn ends, slightly turned: white enough for a light paper,
    # translucent enough for a dark one.
    "tape.svg": svg(
        "0 0 96 28",
        '<g transform="rotate(-2.5 48 14)"><path d="M4 4 L92 4 L95 8 L92 12 L95 16 L92 20 L94 24 L4 24 L1 20 L4 16 L1 12 L4 8 Z" fill="#ffffff" fill-opacity=".5"/></g>',
    ),
    # A lightning bolt under a storm cloud.
    "bolt.svg": svg(
        "0 0 40 64",
        '<path d="M24 0 L6 36 H18 L12 64 L34 24 H22 L30 0 Z" fill="#ffd23f" stroke="#e0a800" stroke-width="1.2" stroke-linejoin="round"/>',
    ),
    # Wind: three curling streaks.
    "wind.svg": svg(
        "0 0 120 60",
        '<g fill="none" stroke="#ffffff" stroke-opacity=".85" stroke-width="3" stroke-linecap="round">'
        '<path d="M6 18 H78 a10 10 0 1 0 -10 -10"/><path d="M6 32 H100 a10 10 0 1 1 -10 10"/><path d="M18 46 H62"/></g>',
    ),
})


if __name__ == "__main__":
    A.mkdir(parents=True, exist_ok=True)
    (A / "grain.png").write_bytes(grain())
    (A / "fibres.png").write_bytes(fibres())
    for name, content in FILES.items():
        (A / name).write_text(content, encoding="utf-8")
    (A / "sky").mkdir(exist_ok=True)
    for source in SKY.glob("*.svg"):
        shutil.copyfile(source, A / "sky" / source.name)
    print("assets:", sorted(p.name for p in A.iterdir()))
