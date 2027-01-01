#!/usr/bin/env python3
"""
Phase 2 — Base Color (Albedo) texture generator & UV projection
===============================================================
Pure-Python procedural PBR base-color textures for every material in the
SkyReels Dark Fantasy RPG. No Pillow / NumPy required.

Each material gets a tileable RGB PNG (256x256) with hand-crafted procedural
detail: hammered obsidian & silver filigree, woven tattered cloth, stone
masonry, timber grain, roof shingles, red maple foliage, water ripples,
arcane rune veins, lit window panes, etc.

Textures are written to `textures/<material>.png` AND embedded directly into
the generated GLB files via glTF 2.0 `images` / `textures` / `samplers`.
"""

from __future__ import annotations

import math
import os
import struct
import zlib

from build_models import MATERIALS, vcross, vsub, vnorm

SIZE = 256
UV_SCALE = {  # texture tiles per meter (per material)
    "obsidian": 1.6, "dark_steel": 1.6, "steel": 1.6, "silver_trim": 1.8,
    "gold": 1.8, "iron": 1.4, "leather": 2.0, "cape_black": 1.1,
    "cape_purple": 1.1, "arcane": 2.0, "eye_glow": 2.0, "banner_gold": 1.4,
    "stone": 0.55, "stone_dark": 0.55, "plaster": 0.7, "timber": 1.1,
    "roof_tile": 0.9, "window_glow": 1.2, "water": 0.8, "bark": 1.2,
    "maple_red": 1.0, "maple_dark": 1.0, "snow": 0.6,
    "potion_red": 2.0, "glass": 2.0,
}


def _hash2(x, y, seed=0):
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF) / 0xFFFFFF


def _smooth_noise(x, y, freq, seed=0):
    """Tileable value noise in [0,1]."""
    fx, fy = x * freq, y * freq
    ix, iy = math.floor(fx), math.floor(fy)
    tx, ty = fx - ix, fy - iy
    tx = tx * tx * (3 - 2 * tx)
    ty = ty * ty * (3 - 2 * ty)
    def h(a, b):
        return _hash2(a % freq, b % freq, seed)
    a = h(ix, iy) * (1 - tx) + h(ix + 1, iy) * tx
    b = h(ix, iy + 1) * (1 - tx) + h(ix + 1, iy + 1) * tx
    return a * (1 - ty) + b * ty


def _clamp(v):
    return 0.0 if v < 0 else (1.0 if v > 1 else v)


def _shade(base, factor):
    return tuple(_clamp(c * factor) for c in base)


def _metal(x, y, base, seed, engraved=False):
    """Brushed / hammered metal with optional engraved filigree scrolls."""
    n = _smooth_noise(x, y, 8, seed) * 0.55 + _smooth_noise(x, y, 24, seed + 1) * 0.30
    brush = 0.06 * math.sin(y * 220.0 + n * 5.0)
    v = 0.72 + n * 0.55 + brush
    if engraved:
        # Ornate gothic diagonal filigree lines
        s1 = abs(math.sin((x * 3 + math.sin(y * 2 * math.pi) * 0.12) * math.pi))
        s2 = abs(math.sin((x * 3 - math.sin(y * 2 * math.pi) * 0.12 + 0.5) * math.pi))
        ridge = min(s1, s2)
        if ridge < 0.055:
            v *= 1.55  # bright silver engraved edge
        elif ridge < 0.11:
            v *= 0.62  # recessed groove
        # Small rivets at tile intersections
        rx, ry = (x * 4) % 1 - 0.5, (y * 4) % 1 - 0.5
        if rx * rx + ry * ry < 0.004:
            v *= 1.45
    return _shade(base, v)


def _masonry(x, y, base, seed, rows=6, cols=4):
    row = math.floor(y * rows)
    oy = (y * rows) % 1
    shift = 0.5 if row % 2 else 0.0
    ox = ((x * cols + shift) % 1)
    mortar = oy < 0.065 or ox < 0.045
    n = _smooth_noise(x, y, 16, seed) * 0.4 + _smooth_noise(x, y, 48, seed + 2) * 0.2
    v = 0.78 + n * 0.42
    if mortar:
        v *= 0.52
    elif oy < 0.13 or ox < 0.09:
        v *= 1.12  # bevel highlight
    return _shade(base, v)


def _wood(x, y, base, seed):
    grain = math.sin(x * 36.0 + _smooth_noise(x, y, 6, seed) * 7.0) * 0.5 + 0.5
    fine = _smooth_noise(x, y, 32, seed + 1)
    seams = 1.0 if (x * 5) % 1 > 0.04 else 0.55
    return _shade(base, (0.72 + grain * 0.30 + fine * 0.22) * seams)


def _shingles(x, y, base, seed):
    rows = 10
    cols = 8
    row = math.floor(y * rows)
    oy = (y * rows) % 1
    shift = 0.5 if row % 2 else 0.0
    ox = (x * cols + shift) % 1
    n = _smooth_noise(x, y, 24, seed) * 0.25
    v = 0.78 + n + (1 - oy) * 0.22
    if oy < 0.08 or ox < 0.04:
        v *= 0.58
    return _shade(base, v)


def _cloth(x, y, base, seed):
    weave = (math.sin(x * 190) * math.sin(y * 190)) * 0.06
    n = _smooth_noise(x, y, 12, seed) * 0.35 + _smooth_noise(x, y, 40, seed + 3) * 0.18
    fold = 0.10 * math.sin(x * 4 * math.pi + _smooth_noise(x, y, 4, seed) * 2.0)
    return _shade(base, 0.75 + n + weave + fold)


def _foliage(x, y, base, seed):
    n = _smooth_noise(x, y, 10, seed) * 0.5 + _smooth_noise(x, y, 32, seed + 5) * 0.4
    speck = 1.35 if _hash2(int(x * 256), int(y * 256), seed) > 0.88 else 0.85
    return _shade(base, (0.62 + n * 0.75) * speck)


def _rune(x, y, base, seed):
    n = _smooth_noise(x, y, 12, seed) * 0.25
    vein = abs(math.sin((x * 4 + y * 2 + _smooth_noise(x, y, 6, seed) * 0.4) * math.pi))
    glow = 1.55 if vein < 0.07 else 0.82
    return _shade(base, (0.85 + n) * glow)


def _window(x, y, base, seed):
    ox, oy = x % 1, y % 1
    border = ox < 0.08 or ox > 0.92 or oy < 0.08 or oy > 0.92
    cross = abs(ox - 0.5) < 0.035 or abs(oy - 0.5) < 0.035
    if border or cross:
        return (0.11, 0.075, 0.05)
    warmth = 0.85 + 0.30 * (1 - abs(oy - 0.35))
    return _shade(base, warmth)


def _water(x, y, base, seed):
    ripple = math.sin((x * 6 + math.sin(y * 4 * math.pi) * 0.25) * math.pi) * 0.5 + 0.5
    n = _smooth_noise(x, y, 12, seed) * 0.3
    return _shade(base, 0.80 + ripple * 0.28 + n)


def _bark(x, y, base, seed):
    fissure = _smooth_noise(x, y * 0.25, 10, seed)
    ridge = math.sin(x * 28 + fissure * 6.0) * 0.5 + 0.5
    return _shade(base, 0.62 + ridge * 0.45 + _smooth_noise(x, y, 32, seed + 1) * 0.2)


def _simple(x, y, base, seed):
    return _shade(base, 0.85 + _smooth_noise(x, y, 16, seed) * 0.30)


def pixel_for(name, x, y):
    base = MATERIALS[name].color
    seed = sum(ord(c) for c in name)
    if name in ("obsidian", "dark_steel"):
        return _metal(x, y, base, seed, engraved=True)
    if name in ("steel", "silver_trim", "gold", "iron"):
        return _metal(x, y, base, seed, engraved=(name == "silver_trim"))
    if name in ("stone", "stone_dark"):
        return _masonry(x, y, base, seed)
    if name == "plaster":
        return _simple(x, y, base, seed)
    if name == "timber":
        return _wood(x, y, base, seed)
    if name == "roof_tile":
        return _shingles(x, y, base, seed)
    if name in ("cape_black", "cape_purple", "banner_gold"):
        return _cloth(x, y, base, seed)
    if name == "leather":
        return _cloth(x, y, base, seed + 9)
    if name in ("maple_red", "maple_dark"):
        return _foliage(x, y, base, seed)
    if name in ("arcane", "eye_glow"):
        return _rune(x, y, base, seed)
    if name == "window_glow":
        return _window(x, y, base, seed)
    if name == "water" or name == "glass" or name == "potion_red":
        return _water(x, y, base, seed)
    if name == "bark":
        return _bark(x, y, base, seed)
    if name == "snow":
        return _simple(x, y, base, seed + 3)
    return _simple(x, y, base, seed)


def write_png(rgb_rows, path):
    """Write an RGB PNG (8-bit) using zlib; size inferred from the rows."""
    size = len(rgb_rows)
    raw = b"".join(b"\x00" + bytes(row) for row in rgb_rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return png


def generate_textures(out_dir, size=SIZE):
    """Generate one RGB base-color PNG per material; returns {material: bytes}."""
    os.makedirs(out_dir, exist_ok=True)
    out = {}
    for name in MATERIALS:
        rows = []
        for j in range(size):
            y = j / size
            row = bytearray()
            for i in range(size):
                x = i / size
                r, g, b = pixel_for(name, x, y)
                row.extend((int(_clamp(r) ** 0.85 * 255),
                            int(_clamp(g) ** 0.85 * 255),
                            int(_clamp(b) ** 0.85 * 255)))
            rows.append(row)
        out[name] = write_png(rows, os.path.join(out_dir, name + ".png"))
    return out


def triangle_uvs(va, vb, vc, material):
    """Triplanar box-projected UVs for a single triangle (flat tileable)."""
    n = vnorm(vcross(vsub(vb, va), vsub(vc, va)))
    ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
    s = UV_SCALE.get(material, 1.0)
    if ax >= ay and ax >= az:
        axis = 1
    elif ay >= az:
        axis = 0
    else:
        axis = 2
    uvs = []
    for v in (va, vb, vc):
        if axis == 0:    # top/bottom -> XZ
            uvs.extend((v[0] * s, v[2] * s))
        elif axis == 1:  # left/right -> ZY
            uvs.extend((v[2] * s, v[1] * s))
        else:            # front/back -> XY
            uvs.extend((v[0] * s, v[1] * s))
    return uvs


if __name__ == "__main__":
    root = os.path.dirname(os.path.abspath(__file__))
    data = generate_textures(os.path.join(root, "textures"))
    print("Generated %d base-color textures (%d bytes total)" % (len(data), sum(map(len, data.values()))))
