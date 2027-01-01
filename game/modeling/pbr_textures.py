#!/usr/bin/env python3
"""
Phase 3 — Full PBR texture sets (on top of Phase 2 base color)
===============================================================
Pure-Python procedural texture pipeline. Every material gets a complete
glTF 2.0 / PBR metal-roughness texture set, generated from one shared
procedural definition so that all maps line up pixel-perfect:

  basecolor/<mat>.png    albedo (Phase 2, unchanged)
  normal/<mat>.png       tangent-space normal map (RG = slopes, B = up)
  orm/<mat>.png          glTF-packed ORM: R = occlusion, G = roughness, B = metallic
  emissive/<mat>.png     emission mask for glowing materials (arcane, eyes, windows, potion)

The height field behind the normal & occlusion maps is derived from the same
procedural patterns as the albedo (engraved filigree, masonry courses, roof
shingles, cloth weave, rune veins, water ripples, bark fissures ...), so the
bumps land exactly on the painted detail. No Pillow / NumPy required.
"""

from __future__ import annotations

import json
import math
import os

from base_color import (MATERIALS, SIZE, _clamp, _hash2, _smooth_noise,
                        generate_textures, pixel_for, write_png)

# ---------------------------------------------------------------------------
# Tuning tables
# ---------------------------------------------------------------------------
NORMAL_STRENGTH = {
    "obsidian": 5.5, "dark_steel": 5.5, "steel": 4.0, "silver_trim": 6.0,
    "gold": 4.0, "iron": 4.5, "stone": 4.2, "stone_dark": 4.2,
    "plaster": 1.6, "timber": 4.0, "roof_tile": 5.0, "cape_black": 2.4,
    "cape_purple": 2.4, "banner_gold": 2.6, "leather": 2.8, "arcane": 4.0,
    "eye_glow": 1.5, "window_glow": 3.0, "water": 3.2, "bark": 4.5,
    "maple_red": 3.4, "maple_dark": 3.4, "snow": 1.8, "potion_red": 3.0,
    "glass": 1.4,
}

AO_STRENGTH = {
    "obsidian": 2.8, "dark_steel": 2.8, "stone": 3.0, "stone_dark": 3.0,
    "roof_tile": 3.0, "silver_trim": 3.2, "timber": 2.6, "arcane": 2.4,
}

EMISSIVE_STRENGTH = {"arcane": 2.4, "eye_glow": 2.8, "window_glow": 2.0}

DIELECTRICS = {
    "stone", "stone_dark", "plaster", "timber", "roof_tile", "bark",
    "maple_red", "maple_dark", "leather", "snow", "water", "glass",
    "window_glow", "cape_black", "cape_purple",
}


def _seed(name):
    return sum(ord(c) for c in name)


def _clamp2(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


# ---------------------------------------------------------------------------
# Height fields (0 = deep groove, 1 = raised ridge) — same patterns as albedo
# ---------------------------------------------------------------------------
def _metal_h(x, y, seed, engraved):
    n = _smooth_noise(x, y, 8, seed) * 0.55 + _smooth_noise(x, y, 24, seed + 1) * 0.30
    h = 0.42 + n * 0.28 + 0.05 * math.sin(y * 220.0 + n * 5.0)
    if engraved:
        s1 = abs(math.sin((x * 3 + math.sin(y * 2 * math.pi) * 0.12) * math.pi))
        s2 = abs(math.sin((x * 3 - math.sin(y * 2 * math.pi) * 0.12 + 0.5) * math.pi))
        ridge = min(s1, s2)
        if ridge < 0.055:
            h += 0.34          # bright engraved crest
        elif ridge < 0.11:
            h -= 0.24          # recessed groove
        rx, ry = (x * 4) % 1 - 0.5, (y * 4) % 1 - 0.5
        if rx * rx + ry * ry < 0.004:
            h += 0.38          # rivet
    return _clamp(h)


def _masonry_h(x, y, seed):
    rows, cols = 6, 4
    row = math.floor(y * rows)
    oy = (y * rows) % 1
    shift = 0.5 if row % 2 else 0.0
    ox = (x * cols + shift) % 1
    n = _smooth_noise(x, y, 16, seed) * 0.4 + _smooth_noise(x, y, 48, seed + 2) * 0.2
    h = 0.62 + n * 0.22
    if oy < 0.065 or ox < 0.045:
        h = 0.12               # mortar course
    elif oy < 0.13 or ox < 0.09:
        h = min(1.0, h + 0.14)  # chamfered brick edge
    return _clamp(h)


def _wood_h(x, y, seed):
    grain = math.sin(x * 36.0 + _smooth_noise(x, y, 6, seed) * 7.0) * 0.5 + 0.5
    fine = _smooth_noise(x, y, 32, seed + 1)
    h = 0.45 + grain * 0.28 + fine * 0.12
    if (x * 5) % 1 <= 0.04:
        h *= 0.45               # plank seam
    return _clamp(h)


def _shingles_h(x, y, seed):
    rows, cols = 10, 8
    row = math.floor(y * rows)
    oy = (y * rows) % 1
    shift = 0.5 if row % 2 else 0.0
    ox = (x * cols + shift) % 1
    n = _smooth_noise(x, y, 24, seed) * 0.15
    h = 0.28 + (1 - oy) * 0.55 + n
    if oy < 0.08 or ox < 0.04:
        h *= 0.45               # overlapping shingle edge
    return _clamp(h)


def _cloth_h(x, y, seed):
    n = _smooth_noise(x, y, 12, seed) * 0.35 + _smooth_noise(x, y, 40, seed + 3) * 0.18
    weave = (math.sin(x * 190) * math.sin(y * 190)) * 0.06
    fold = 0.10 * math.sin(x * 4 * math.pi + _smooth_noise(x, y, 4, seed) * 2.0)
    return _clamp(0.42 + n * 0.42 + weave * 2.2 + fold)


def _foliage_h(x, y, seed):
    n = _smooth_noise(x, y, 10, seed) * 0.5 + _smooth_noise(x, y, 32, seed + 5) * 0.4
    speck = 1.0 if _hash2(int(x * 256), int(y * 256), seed) > 0.88 else 0.0
    return _clamp(0.28 + n * 0.46 + speck * 0.34)


def _rune_h(x, y, seed):
    n = _smooth_noise(x, y, 12, seed) * 0.25
    vein = abs(math.sin((x * 4 + y * 2 + _smooth_noise(x, y, 6, seed) * 0.4) * math.pi))
    return _clamp(0.42 + n * 0.2 + (0.40 if vein < 0.07 else 0.0))


def _window_h(x, y, seed):
    ox, oy = x % 1, y % 1
    border = ox < 0.08 or ox > 0.92 or oy < 0.08 or oy > 0.92
    cross = abs(ox - 0.5) < 0.035 or abs(oy - 0.5) < 0.035
    if border or cross:
        return 0.90             # leaded mullion frame
    return _clamp(0.30 + 0.09 * math.sin(oy * 20.0))


def _water_h(x, y, seed):
    ripple = math.sin((x * 6 + math.sin(y * 4 * math.pi) * 0.25) * math.pi) * 0.5 + 0.5
    n = _smooth_noise(x, y, 12, seed) * 0.3
    return _clamp(0.35 + ripple * 0.35 + n * 0.25)


def _bark_h(x, y, seed):
    fissure = _smooth_noise(x, y * 0.25, 10, seed)
    ridge = math.sin(x * 28 + fissure * 6.0) * 0.5 + 0.5
    return _clamp(0.28 + ridge * 0.5 + _smooth_noise(x, y, 32, seed + 1) * 0.15)


def _simple_h(x, y, seed):
    return _clamp(0.42 + _smooth_noise(x, y, 16, seed) * 0.26)


def height_for(name, x, y):
    seed = _seed(name)
    if name in ("obsidian", "dark_steel"):
        return _metal_h(x, y, seed, True)
    if name in ("steel", "silver_trim", "gold", "iron"):
        return _metal_h(x, y, seed, name == "silver_trim")
    if name in ("stone", "stone_dark"):
        return _masonry_h(x, y, seed)
    if name == "timber":
        return _wood_h(x, y, seed)
    if name == "roof_tile":
        return _shingles_h(x, y, seed)
    if name in ("cape_black", "cape_purple", "banner_gold"):
        return _cloth_h(x, y, seed)
    if name == "leather":
        return _cloth_h(x, y, seed + 9)
    if name in ("maple_red", "maple_dark"):
        return _foliage_h(x, y, seed)
    if name in ("arcane", "eye_glow"):
        return _rune_h(x, y, seed)
    if name == "window_glow":
        return _window_h(x, y, seed)
    if name in ("water", "glass", "potion_red"):
        return _water_h(x, y, seed)
    if name == "bark":
        return _bark_h(x, y, seed)
    if name == "snow":
        return _simple_h(x, y, seed + 3)
    return _simple_h(x, y, seed)


# ---------------------------------------------------------------------------
# Roughness / metalness / emissive derived from the shared surface
# ---------------------------------------------------------------------------
def roughness_for(name, x, y, h):
    m = MATERIALS[name]
    seed = _seed(name)
    n = _smooth_noise(x, y, 24, seed + 7)
    r = m.roughness + (n - 0.5) * 0.16
    if name in ("obsidian", "dark_steel", "steel", "silver_trim", "gold", "iron"):
        r += (0.55 - h) * 0.45          # grooves collect dirt -> rougher
    elif name in ("stone", "stone_dark"):
        r += (0.55 - h) * 0.35
    elif name in ("water", "glass", "potion_red"):
        r = 0.06 + 0.07 * n
    return _clamp2(r, 0.03, 1.0)


def metalness_for(name, x, y, h):
    if name in DIELECTRICS:
        return 0.0
    m = MATERIALS[name]
    n = _smooth_noise(x, y, 20, _seed(name) + 11)
    return _clamp2(m.metallic * (0.82 + 0.26 * n) * (0.70 + 0.45 * h), 0.0, 1.0)


def emissive_for(name, x, y):
    """(r, g, b) emission in 0..1 for glowing materials, else None."""
    seed = _seed(name)
    if name == "arcane":
        vein = abs(math.sin((x * 4 + y * 2 + _smooth_noise(x, y, 6, seed) * 0.4) * math.pi))
        g = _clamp((0.14 - vein) / 0.14)
        g *= g
        k = 0.10 + 0.90 * g
        return (0.62 * k, 0.20 * k, 1.00 * k)
    if name == "eye_glow":
        n = _smooth_noise(x, y, 14, seed)
        k = 0.72 + 0.28 * n
        return (1.00 * k, 0.36 * k, 1.00 * k)
    if name == "window_glow":
        ox, oy = x % 1, y % 1
        border = ox < 0.08 or ox > 0.92 or oy < 0.08 or oy > 0.92
        cross = abs(ox - 0.5) < 0.035 or abs(oy - 0.5) < 0.035
        if border or cross:
            return (0.0, 0.0, 0.0)
        warmth = 0.55 + 0.45 * (1 - abs(oy - 0.38) * 1.2)
        flick = 0.92 + 0.08 * math.sin(ox * 9.0 + oy * 13.0)
        k = _clamp2(warmth * flick, 0.0, 1.0)
        return (1.00 * k, 0.62 * k, 0.24 * k)
    if name == "potion_red":
        swirl = math.sin((x * 5 + math.sin(y * 3 * math.pi) * 0.4) * math.pi) * 0.5 + 0.5
        k = 0.25 + 0.75 * swirl * swirl
        return (0.95 * k, 0.14 * k, 0.16 * k)
    return None


# ---------------------------------------------------------------------------
# Image synthesis helpers
# ---------------------------------------------------------------------------
def _binary_rows(fn, size=SIZE):
    """Evaluate fn(x, y) -> (r, g, b) in 0..1 over the tile; returns PNG rows."""
    rows = []
    for j in range(size):
        y = j / size
        row = bytearray()
        for i in range(size):
            r, g, b = fn(i / size, y)
            row.extend((int(_clamp(r) * 255), int(_clamp(g) * 255), int(_clamp(b) * 255)))
        rows.append(row)
    return rows


def _box_blur(grid, radius):
    """Separable, wrap-around box blur (keeps the tile seamless)."""
    n = len(grid)
    w = 2 * radius + 1
    tmp = [[0.0] * n for _ in range(n)]
    for j in range(n):
        row = grid[j]
        s = sum(row[k % n] for k in range(-radius, radius + 1))
        for i in range(n):
            tmp[j][i] = s / w
            s += row[(i + radius + 1) % n] - row[(i - radius) % n]
    out = [[0.0] * n for _ in range(n)]
    for i in range(n):
        s = sum(tmp[k % n][i] for k in range(-radius, radius + 1))
        for j in range(n):
            out[j][i] = s / w
            s += tmp[(j + radius + 1) % n][i] - tmp[(j - radius) % n][i]
    return out


def _normal_rows(grid, strength):
    """Tangent-space normal map (RGB) from the height grid."""
    n = len(grid)
    rows = []
    for j in range(n):
        cur = grid[j]
        up, down = grid[(j - 1) % n], grid[(j + 1) % n]
        row = bytearray()
        for i in range(n):
            dx = (cur[(i + 1) % n] - cur[(i - 1) % n]) * strength
            dy = (down[i] - up[i]) * strength
            nx, ny, nz = -dx, -dy, 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            nx *= inv
            ny *= inv
            nz *= inv
            row.extend((int((nx * 0.5 + 0.5) * 255), int((ny * 0.5 + 0.5) * 255),
                        int((nz * 0.5 + 0.5) * 255)))
        rows.append(row)
    return rows


def _orm_rows(name, grid, ao_map):
    n = len(grid)
    rows = []
    for j in range(n):
        y = j / n
        row = bytearray()
        hrow = grid[j]
        arow = ao_map[j]
        for i in range(n):
            x = i / n
            h = hrow[i]
            ao = _clamp2(1.0 - arow[i] * 1.0, 0.0, 1.0)
            r = roughness_for(name, x, y, h)
            m = metalness_for(name, x, y, h)
            row.extend((int(ao * 255), int(r * 255), int(m * 255)))
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def generate_all(out_dir, size=SIZE):
    """Generate the full PBR texture set for every material.

    Layout:
        <out_dir>/basecolor/<name>.png
        <out_dir>/normal/<name>.png
        <out_dir>/orm/<name>.png
        <out_dir>/emissive/<name>.png   (only for glowing materials)
        <out_dir>/manifest.json

    Returns {material: {"basecolor": bytes, "normal": bytes, "orm": bytes,
                        "emissive": bytes | None}}
    """
    os.makedirs(out_dir, exist_ok=True)
    base_dir = os.path.join(out_dir, "basecolor")
    normal_dir = os.path.join(out_dir, "normal")
    orm_dir = os.path.join(out_dir, "orm")
    emissive_dir = os.path.join(out_dir, "emissive")
    for d in (base_dir, normal_dir, orm_dir, emissive_dir):
        os.makedirs(d, exist_ok=True)

    # 1) Base color pass (Phase 2 generator, unchanged pixels)
    base = generate_textures(base_dir, size)

    manifest = {"tile": size, "generator": "SkyReels PBR texture pipeline · Phase 3",
                "materials": {}}
    out = {}
    for name in MATERIALS:
        # 2) Height grid from the shared procedural surface
        grid = []
        for j in range(size):
            y = j / size
            grid.append([height_for(name, i / size, y) for i in range(size)])

        # 3) Normal map
        normal_png = write_png(_normal_rows(grid, NORMAL_STRENGTH.get(name, 3.0)),
                               os.path.join(normal_dir, name + ".png"))

        # 4) ORM map: occlusion (cavity from blurred height) + roughness + metallic
        blurred = _box_blur(grid, 2)
        ao_k = AO_STRENGTH.get(name, 2.3)
        ao_store = []
        for j in range(size):
            ao_store.append([
                _clamp2((blurred[j][i] - grid[j][i]) * ao_k, 0.0, 0.9)
                for i in range(size)
            ])
        orm_png = write_png(_orm_rows(name, grid, ao_store),
                            os.path.join(orm_dir, name + ".png"))

        # 5) Emissive map for glowing materials
        emissive_png = None
        if emissive_for(name, 0.0, 0.0) is not None:
            emissive_png = write_png(
                _binary_rows(lambda x, y: emissive_for(name, x, y), size),
                os.path.join(emissive_dir, name + ".png"))

        out[name] = {
            "basecolor": base[name],
            "normal": normal_png,
            "orm": orm_png,
            "emissive": emissive_png,
        }
        manifest["materials"][name] = {
            "basecolor": "basecolor/" + name + ".png",
            "normal": "normal/" + name + ".png",
            "orm": "orm/" + name + ".png",
            "emissive": ("emissive/" + name + ".png") if emissive_png else None,
        }

    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return out


if __name__ == "__main__":
    root = os.path.dirname(os.path.abspath(__file__))
    data = generate_all(os.path.join(root, "textures"))
    total = sum(len(v["basecolor"]) + len(v["normal"]) + len(v["orm"]) +
                (len(v["emissive"]) if v["emissive"] else 0) for v in data.values())
    print("Generated PBR texture sets for %d materials (%d bytes total)" %
          (len(data), total))
