#!/usr/bin/env python3
"""
SkyReels Dark Fantasy RPG — Phase 1: Procedural 3D Modeling Pipeline
=====================================================================
Zero-dependency pure-Python mesh generator producing game-ready GLB (glTF 2.0)
and OBJ/MTL assets for the hero, town, castle, and equipment shown in the
Persian RPG UI concept.

Usage:
    python3 game/modeling/build_models.py

Outputs:
    game/modeling/exports/*.glb     glTF 2.0 binary (Blender / Unity / Godot / Three.js)
    game/modeling/exports/*.obj     Wavefront OBJ + MTL (Blender / Maya / 3ds Max)
    game/modeling/catalog.json      Asset manifest with stats and Persian labels
"""

from __future__ import annotations

import json
import math
import os
import struct
from dataclasses import dataclass, field
from typing import Callable, Iterable

ROOT = os.path.dirname(os.path.abspath(__file__))
EXPORT_DIR = os.path.join(ROOT, "exports")
TEXTURE_DIR = os.path.join(ROOT, "textures")


# ---------------------------------------------------------------------------
# Vector / matrix math
# ---------------------------------------------------------------------------

def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vmul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vlen(a):
    return math.sqrt(vdot(a, a))


def vnorm(a):
    l = vlen(a)
    return vmul(a, 1.0 / l) if l > 1e-9 else (0.0, 1.0, 0.0)


def mat_identity():
    return [[1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0]]


def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
            for i in range(4)]


def mat_vec(m, p):
    return (
        m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2] + m[0][3],
        m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2] + m[1][3],
        m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2] + m[2][3],
    )


def translate(x=0.0, y=0.0, z=0.0):
    m = mat_identity()
    m[0][3], m[1][3], m[2][3] = x, y, z
    return m


def scale(x=1.0, y=None, z=None):
    y = x if y is None else y
    z = x if z is None else z
    m = mat_identity()
    m[0][0], m[1][1], m[2][2] = x, y, z
    return m


def rot_x(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = mat_identity()
    m[1][1], m[1][2], m[2][1], m[2][2] = c, -s, s, c
    return m


def rot_y(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = mat_identity()
    m[0][0], m[0][2], m[2][0], m[2][2] = c, s, -s, c
    return m


def rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = mat_identity()
    m[0][0], m[0][1], m[1][0], m[1][1] = c, -s, s, c
    return m


def trs(x=0.0, y=0.0, z=0.0, rx=0.0, ry=0.0, rz=0.0, sx=1.0, sy=None, sz=None):
    """Compose translation * Rz * Ry * Rx * scale."""
    sy = sx if sy is None else sy
    sz = sx if sz is None else sz
    m = translate(x, y, z)
    m = mat_mul(m, rot_z(rz))
    m = mat_mul(m, rot_y(ry))
    m = mat_mul(m, rot_x(rx))
    m = mat_mul(m, scale(sx, sy, sz))
    return m


# ---------------------------------------------------------------------------
# Mesh container & primitives
# ---------------------------------------------------------------------------

@dataclass
class Mesh:
    verts: list = field(default_factory=list)
    tris: list = field(default_factory=list)  # (i0, i1, i2)

    def add_tri(self, a, b, c):
        n = len(self.verts)
        self.verts.extend([tuple(a), tuple(b), tuple(c)])
        self.tris.append((n, n + 1, n + 2))

    def add_quad(self, a, b, c, d):
        self.add_tri(a, b, c)
        self.add_tri(a, c, d)

    def transformed(self, m):
        return Mesh([mat_vec(m, v) for v in self.verts], list(self.tris))

    def merged(self, other):
        off = len(self.verts)
        self.verts.extend(other.verts)
        self.tris.extend([(a + off, b + off, c + off) for a, b, c in other.tris])
        return self

    def orient_outward(self):
        """Flip triangles so their normals face away from the mesh centroid."""
        if not self.tris:
            return self
        cx = sum(v[0] for v in self.verts) / len(self.verts)
        cy = sum(v[1] for v in self.verts) / len(self.verts)
        cz = sum(v[2] for v in self.verts) / len(self.verts)
        c = (cx, cy, cz)
        fixed = []
        for a, b, d in self.tris:
            va, vb, vd = self.verts[a], self.verts[b], self.verts[d]
            n = vcross(vsub(vb, va), vsub(vd, va))
            center = vmul(vadd(vadd(va, vb), vd), 1.0 / 3.0)
            if vdot(n, vsub(center, c)) < 0:
                fixed.append((a, d, b))
            else:
                fixed.append((a, b, d))
        self.tris = fixed
        return self

    def bounds(self):
        if not self.verts:
            return (0, 0, 0), (0, 0, 0)
        lo = [min(v[i] for v in self.verts) for i in range(3)]
        hi = [max(v[i] for v in self.verts) for i in range(3)]
        return tuple(lo), tuple(hi)


def box(w, h, d, cx=0.0, cy=0.0, cz=0.0):
    """Box of size (w,h,d) centered at (cx,cy,cz)."""
    x0, x1 = cx - w / 2, cx + w / 2
    y0, y1 = cy - h / 2, cy + h / 2
    z0, z1 = cz - d / 2, cz + d / 2
    p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    m = Mesh()
    for a, b, c, d_ in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
                        (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)]:
        m.add_quad(p[a], p[b], p[c], p[d_])
    return m.orient_outward()


def frustum(w0, d0, w1, d1, h, cx=0.0, cy=0.0, cz=0.0):
    """Rectangular frustum from y=cy (w0 x d0) to y=cy+h (w1 x d1)."""
    def ring(w, d, y):
        return [(cx - w / 2, y, cz - d / 2), (cx + w / 2, y, cz - d / 2),
                (cx + w / 2, y, cz + d / 2), (cx - w / 2, y, cz + d / 2)]
    b = ring(w0, d0, cy)
    t = ring(w1, d1, cy + h)
    m = Mesh()
    m.add_quad(b[0], b[3], b[2], b[1])
    m.add_quad(t[0], t[1], t[2], t[3])
    for i in range(4):
        j = (i + 1) % 4
        m.add_quad(b[i], b[j], t[j], t[i])
    return m.orient_outward()


def cylinder(r0, r1, h, seg=12, cy=0.0, cx=0.0, cz=0.0, cap=True):
    m = Mesh()
    for i in range(seg):
        a0 = 2 * math.pi * i / seg
        a1 = 2 * math.pi * (i + 1) / seg
        b0 = (cx + r0 * math.cos(a0), cy, cz + r0 * math.sin(a0))
        b1 = (cx + r0 * math.cos(a1), cy, cz + r0 * math.sin(a1))
        t0 = (cx + r1 * math.cos(a0), cy + h, cz + r1 * math.sin(a0))
        t1 = (cx + r1 * math.cos(a1), cy + h, cz + r1 * math.sin(a1))
        m.add_quad(b0, b1, t1, t0)
        if cap:
            if r0 > 1e-6:
                m.add_tri((cx, cy, cz), b1, b0)
            if r1 > 1e-6:
                m.add_tri((cx, cy + h, cz), t0, t1)
    return m.orient_outward()


def sphere(r, u=12, v=8, cx=0.0, cy=0.0, cz=0.0, sx=1.0, sy=1.0, sz=1.0):
    m = Mesh()
    for j in range(v):
        p0 = math.pi * j / v
        p1 = math.pi * (j + 1) / v
        for i in range(u):
            t0 = 2 * math.pi * i / u
            t1 = 2 * math.pi * (i + 1) / u

            def pt(p, t):
                return (cx + r * sx * math.sin(p) * math.cos(t),
                        cy + r * sy * math.cos(p),
                        cz + r * sz * math.sin(p) * math.sin(t))
            a, b, c, d = pt(p0, t0), pt(p0, t1), pt(p1, t1), pt(p1, t0)
            if j > 0:
                m.add_tri(a, b, c)
            if j < v - 1:
                m.add_tri(a, c, d)
    return m.orient_outward()


def torus(R, r, seg=16, tube=6, cx=0.0, cy=0.0, cz=0.0):
    m = Mesh()
    for i in range(seg):
        a0 = 2 * math.pi * i / seg
        a1 = 2 * math.pi * (i + 1) / seg
        for j in range(tube):
            b0 = 2 * math.pi * j / tube
            b1 = 2 * math.pi * (j + 1) / tube

            def pt(a, b):
                return (cx + (R + r * math.cos(b)) * math.cos(a),
                        cy + r * math.sin(b),
                        cz + (R + r * math.cos(b)) * math.sin(a))
            m.add_quad(pt(a0, b0), pt(a1, b0), pt(a1, b1), pt(a0, b1))
    return m.orient_outward()


def lathe(profile, seg=12, cx=0.0, cz=0.0, cap=True):
    """Surface of revolution around Y from [(radius, y), ...] bottom to top."""
    m = Mesh()
    for k in range(len(profile) - 1):
        r0, y0 = profile[k]
        r1, y1 = profile[k + 1]
        for i in range(seg):
            a0 = 2 * math.pi * i / seg
            a1 = 2 * math.pi * (i + 1) / seg
            p00 = (cx + r0 * math.cos(a0), y0, cz + r0 * math.sin(a0))
            p01 = (cx + r0 * math.cos(a1), y0, cz + r0 * math.sin(a1))
            p10 = (cx + r1 * math.cos(a0), y1, cz + r1 * math.sin(a0))
            p11 = (cx + r1 * math.cos(a1), y1, cz + r1 * math.sin(a1))
            if r0 < 1e-6:
                m.add_tri((cx, y0, cz), p11, p10)
            elif r1 < 1e-6:
                m.add_tri(p00, p01, (cx, y1, cz))
            else:
                m.add_quad(p00, p01, p11, p10)
    if cap and profile[0][0] > 1e-6:
        r0, y0 = profile[0]
        for i in range(seg):
            a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
            m.add_tri((cx, y0, cz),
                      (cx + r0 * math.cos(a1), y0, cz + r0 * math.sin(a1)),
                      (cx + r0 * math.cos(a0), y0, cz + r0 * math.sin(a0)))
    return m.orient_outward()


def extrude_polygon(points, depth, axis="z"):
    """Extrude a 2D polygon in XY along Z (or XZ along Y) to a solid prism."""
    m = Mesh()
    half = depth / 2.0

    def pt(p, s):
        x, y = p
        if axis == "z":
            return (x, y, s * half)
        return (x, s * half, y)

    n = len(points)
    for i in range(1, n - 1):
        a, b, c = points[0], points[i], points[i + 1]
        m.add_tri(pt(a, -1), pt(b, -1), pt(c, -1))
        m.add_tri(pt(a, 1), pt(c, 1), pt(b, 1))
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        m.add_quad(pt(a, -1), pt(b, -1), pt(b, 1), pt(a, 1))
    return m.orient_outward()


def gable_roof(width, depth, height, eave=0.12):
    """Steep medieval gabled roof, ridge along Z; base at y=0."""
    w, d, h = width / 2 + eave, depth / 2 + eave, height
    m = Mesh()
    # Two roof slopes as thick slabs
    slope_len = math.hypot(w, h)
    nx = h / slope_len
    ny = w / slope_len
    thick = 0.09
    for sign in (-1, 1):
        p0 = (0, h, -d)
        p1 = (0, h, d)
        p2 = (sign * w, 0, d)
        p3 = (sign * w, 0, -d)
        q0 = vsub(p0, (sign * nx * thick, ny * thick, 0))
        q1 = vsub(p1, (sign * nx * thick, ny * thick, 0))
        q2 = vsub(p2, (sign * nx * thick, ny * thick, 0))
        q3 = vsub(p3, (sign * nx * thick, ny * thick, 0))
        m.add_quad(p0, p1, p2, p3)
        m.add_quad(q3, q2, q1, q0)
        m.add_quad(p0, q0, q1, p1)
        m.add_quad(p2, q2, q3, p3)
        m.add_quad(p0, p3, q3, q0)
        m.add_quad(p1, q1, q2, p2)
    # Gable end triangles (wall fill)
    for z in (-d + 0.04, d - 0.04):
        m.add_tri((-w + 0.05, 0, z), (w - 0.05, 0, z), (0, h - 0.02, z))
    return m


def cloth(width, height, segx=8, segy=10, wave=0.05,
          hem: Callable[[float], float] | None = None,
          taper: float = 1.0):
    """Draped cloth panel in XY plane, top edge at y=0 hanging down to -height.
    `hem(u)` returns the hem height offset for column u in [-1,1] (tattered edge).
    """
    m = Mesh()

    def pt(u, v):
        # v=0 top, v=1 bottom
        hw = (width / 2) * (1.0 - (1.0 - taper) * v)
        x = u * hw + math.sin(v * 5.0 + u * 2.2) * wave * v
        y = -height * v
        if v > 0.85 and hem is not None:
            y += hem(u) * (v - 0.85) / 0.15
        z = math.sin(u * math.pi * 2.0 + v * 1.6) * wave * 1.6 * v
        return (x, y, z)

    for j in range(segy):
        v0, v1 = j / segy, (j + 1) / segy
        for i in range(segx):
            u0 = -1.0 + 2.0 * i / segx
            u1 = -1.0 + 2.0 * (i + 1) / segx
            m.add_quad(pt(u0, v0), pt(u1, v0), pt(u1, v1), pt(u0, v1))
    return m


def rock(r, seed=1, stretch=(1.0, 1.0, 1.0)):
    """Faceted low-poly rock / cliff chunk."""
    m = sphere(r, u=9, v=6, sx=stretch[0], sy=stretch[1], sz=stretch[2])
    out = Mesh()
    for idx, (a, b, c) in enumerate(m.tris):
        def jitter(v):
            h = math.sin(v[0] * 11.3 + v[1] * 7.7 + v[2] * 5.1 + seed * 3.7)
            return vmul(v, 1.0 + 0.18 * h)
        out.add_tri(jitter(m.verts[a]), jitter(m.verts[b]), jitter(m.verts[c]))
    return out.orient_outward()


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

@dataclass
class Material:
    color: tuple
    metallic: float = 0.0
    roughness: float = 0.8
    emissive: tuple = (0.0, 0.0, 0.0)
    alpha: float = 1.0
    double_sided: bool = False


MATERIALS = {
    "obsidian":      Material((0.055, 0.052, 0.068), 0.85, 0.30),
    "dark_steel":    Material((0.155, 0.160, 0.195), 0.88, 0.34),
    "steel":         Material((0.42, 0.45, 0.51), 0.92, 0.25),
    "silver_trim":   Material((0.72, 0.74, 0.80), 0.95, 0.20),
    "gold":          Material((0.84, 0.62, 0.22), 0.90, 0.27),
    "cape_black":    Material((0.038, 0.034, 0.050), 0.05, 0.88, double_sided=True),
    "cape_purple":   Material((0.19, 0.07, 0.34), 0.10, 0.68, (0.08, 0.02, 0.16), double_sided=True),
    "arcane":        Material((0.58, 0.24, 1.00), 0.20, 0.18, (0.65, 0.22, 1.00)),
    "eye_glow":      Material((0.92, 0.46, 1.00), 0.10, 0.15, (1.00, 0.36, 1.00)),
    "leather":       Material((0.12, 0.08, 0.06), 0.05, 0.76),
    "stone":         Material((0.30, 0.30, 0.32), 0.02, 0.90),
    "stone_dark":    Material((0.18, 0.18, 0.20), 0.02, 0.92),
    "plaster":       Material((0.52, 0.47, 0.40), 0.00, 0.90),
    "timber":        Material((0.11, 0.075, 0.05), 0.00, 0.82),
    "roof_tile":     Material((0.26, 0.12, 0.09), 0.00, 0.84),
    "window_glow":   Material((1.00, 0.70, 0.30), 0.00, 0.30, (1.00, 0.55, 0.16)),
    "water":         Material((0.14, 0.26, 0.36), 0.30, 0.12, alpha=0.88),
    "bark":          Material((0.13, 0.09, 0.07), 0.00, 0.95),
    "maple_red":     Material((0.56, 0.10, 0.07), 0.00, 0.80),
    "maple_dark":    Material((0.34, 0.05, 0.05), 0.00, 0.86),
    "iron":          Material((0.10, 0.10, 0.12), 0.78, 0.45),
    "snow":          Material((0.78, 0.82, 0.88), 0.00, 0.78),
    "potion_red":    Material((0.85, 0.08, 0.10), 0.10, 0.15, (0.45, 0.02, 0.03)),
    "glass":         Material((0.75, 0.85, 0.95), 0.10, 0.10, alpha=0.45),
    "banner_gold":   Material((0.62, 0.44, 0.14), 0.25, 0.70, double_sided=True),
}


# ---------------------------------------------------------------------------
# Model & exporters
# ---------------------------------------------------------------------------

@dataclass
class Part:
    name: str
    name_fa: str
    mesh: Mesh
    material: str


class Model:
    def __init__(self, id: str, name_fa: str, category: str, description_fa: str,
                 scale_note: str = ""):
        self.id = id
        self.name_fa = name_fa
        self.category = category
        self.description_fa = description_fa
        self.scale_note = scale_note
        self.parts: list[Part] = []

    def add(self, name: str, name_fa: str, mesh: Mesh, material: str,
            matrix=None):
        if matrix is not None:
            mesh = mesh.transformed(matrix)
        self.parts.append(Part(name, name_fa, mesh, material))
        return self

    def add_placed(self, other: "Model", matrix):
        """Instance another model's parts into this model with a transform."""
        for p in other.parts:
            self.add(p.name, p.name_fa, p.mesh.transformed(matrix), p.material)
        return self

    def stats(self):
        tris = sum(len(p.mesh.tris) for p in self.parts)
        verts = sum(len(p.mesh.verts) for p in self.parts)
        all_v = [v for p in self.parts for v in p.mesh.verts]
        if all_v:
            lo = [round(min(v[i] for v in all_v), 3) for i in range(3)]
            hi = [round(max(v[i] for v in all_v), 3) for i in range(3)]
            size = [round(hi[i] - lo[i], 3) for i in range(3)]
        else:
            lo, hi, size = [0, 0, 0], [0, 0, 0], [0, 0, 0]
        return {"triangles": tris, "vertices": verts, "parts": len(self.parts),
                "bounds_min": lo, "bounds_max": hi, "size": size}

    def part_meta(self):
        out = []
        for p in self.parts:
            lo, hi = p.mesh.bounds()
            out.append({
                "name": p.name,
                "name_fa": p.name_fa,
                "material": p.material,
                "triangles": len(p.mesh.tris),
                "center": [round((lo[i] + hi[i]) / 2, 4) for i in range(3)],
                "bounds_min": [round(x, 4) for x in lo],
                "bounds_max": [round(x, 4) for x in hi],
            })
        return out

    # -- glTF 2.0 binary ----------------------------------------------------
    def export_glb(self, path: str, textures: dict | None = None):
        from base_color import triangle_uvs
        from pbr_textures import EMISSIVE_STRENGTH
        bin_data = bytearray()
        buffer_views = []
        accessors = []
        gltf_meshes = []
        nodes = []
        used_mats = []
        textures = textures or {}

        def push_data(raw, target=None):
            while len(bin_data) % 4:
                bin_data.append(0)
            offset = len(bin_data)
            bin_data.extend(raw)
            bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw)}
            if target is not None:
                bv["target"] = target
            buffer_views.append(bv)
            return len(buffer_views) - 1

        for part in self.parts:
            mesh = part.mesh
            if not mesh.tris:
                continue
            # Flat-shaded normals + triplanar base-color UVs: one vertex per corner
            pos = []
            nrm = []
            uv = []
            idx = []
            for a, b, c in mesh.tris:
                va, vb, vc = mesh.verts[a], mesh.verts[b], mesh.verts[c]
                n = vnorm(vcross(vsub(vb, va), vsub(vc, va)))
                base = len(pos) // 3
                pos.extend(va + vb + vc)
                nrm.extend(n + n + n)
                uv.extend(triangle_uvs(va, vb, vc, part.material))
                idx.extend([base, base + 1, base + 2])

            pos_bv = push_data(struct.pack("<%df" % len(pos), *pos), 34962)
            nrm_bv = push_data(struct.pack("<%df" % len(nrm), *nrm), 34962)
            uv_bv = push_data(struct.pack("<%df" % len(uv), *uv), 34962)
            idx_bv = push_data(struct.pack("<%dI" % len(idx), *idx), 34963)

            lo = [min(pos[i::3]) for i in range(3)]
            hi = [max(pos[i::3]) for i in range(3)]
            pos_acc = len(accessors)
            accessors.append({"bufferView": pos_bv, "componentType": 5126,
                              "count": len(pos) // 3, "type": "VEC3",
                              "min": lo, "max": hi})
            nrm_acc = len(accessors)
            accessors.append({"bufferView": nrm_bv, "componentType": 5126,
                              "count": len(nrm) // 3, "type": "VEC3"})
            uv_acc = len(accessors)
            accessors.append({"bufferView": uv_bv, "componentType": 5126,
                              "count": len(uv) // 2, "type": "VEC2"})
            idx_acc = len(accessors)
            accessors.append({"bufferView": idx_bv, "componentType": 5125,
                              "count": len(idx), "type": "SCALAR"})

            if part.material not in used_mats:
                used_mats.append(part.material)
            mat_idx = used_mats.index(part.material)
            mesh_idx = len(gltf_meshes)
            gltf_meshes.append({
                "name": part.name,
                "primitives": [{
                    "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc,
                                   "TEXCOORD_0": uv_acc},
                    "indices": idx_acc,
                    "material": mat_idx,
                    "mode": 4,
                }],
            })
            nodes.append({"name": part.name, "mesh": mesh_idx,
                          "extras": {"label_fa": part.name_fa}})

        gltf_mats = []
        gltf_images = []
        gltf_textures = []
        tex_index = {}
        extensions_used = set()

        def add_texture(mat, kind, data):
            tkey = (mat, kind)
            if tkey in tex_index:
                return tex_index[tkey]
            img_bv = push_data(data)
            img_idx = len(gltf_images)
            gltf_images.append({"name": "%s_%s" % (mat, kind),
                                "bufferView": img_bv, "mimeType": "image/png"})
            tex_idx = len(gltf_textures)
            gltf_textures.append({"sampler": 0, "source": img_idx})
            tex_index[tkey] = tex_idx
            return tex_idx

        for key in used_mats:
            m = MATERIALS[key]
            tset = textures.get(key) if textures else None
            gm = {
                "name": key,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, m.alpha] if tset else list(m.color) + [m.alpha],
                    "metallicFactor": m.metallic,
                    "roughnessFactor": m.roughness,
                },
                "emissiveFactor": list(m.emissive),
                "doubleSided": m.double_sided,
            }
            if tset:
                gm["pbrMetallicRoughness"]["baseColorTexture"] = {
                    "index": add_texture(key, "basecolor", tset["basecolor"])}
                if tset.get("orm"):
                    orm_idx = add_texture(key, "orm", tset["orm"])
                    gm["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": orm_idx}
                    gm["pbrMetallicRoughness"]["metallicFactor"] = 1.0
                    gm["pbrMetallicRoughness"]["roughnessFactor"] = 1.0
                    gm["occlusionTexture"] = {"index": orm_idx, "strength": 1.0}
                if tset.get("normal"):
                    gm["normalTexture"] = {"index": add_texture(key, "normal", tset["normal"]),
                                           "scale": 1.0}
                if tset.get("emissive"):
                    gm["emissiveTexture"] = {"index": add_texture(key, "emissive", tset["emissive"])}
                    gm["emissiveFactor"] = [1.0, 1.0, 1.0]
                    strength = EMISSIVE_STRENGTH.get(key, 1.0)
                    if strength != 1.0:
                        gm.setdefault("extensions", {})["KHR_materials_emissive_strength"] = {
                            "emissiveStrength": strength}
                        extensions_used.add("KHR_materials_emissive_strength")
            gltf_mats.append(gm)

        root_idx = len(nodes)
        nodes.append({"name": self.id, "children": list(range(len(nodes)))})
        gltf = {
            "asset": {"version": "2.0", "generator": "SkyReels RPG Modeling Pipeline · Phase 3 PBR Textures"},
            "scene": 0,
            "scenes": [{"name": self.name_fa, "nodes": [root_idx]}],
            "nodes": nodes,
            "meshes": gltf_meshes,
            "materials": gltf_mats,
            "accessors": accessors,
            "bufferViews": buffer_views,
            "buffers": [{"byteLength": len(bin_data)}],
        }
        if extensions_used:
            gltf["extensionsUsed"] = sorted(extensions_used)
        if gltf_images:
            gltf["images"] = gltf_images
            gltf["textures"] = gltf_textures
            gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987,
                                 "wrapS": 10497, "wrapT": 10497}]
        json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        while len(json_bytes) % 4:
            json_bytes += b" "
        while len(bin_data) % 4:
            bin_data.append(0)
        total = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
        with open(path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total))
            f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
            f.write(json_bytes)
            f.write(struct.pack("<II", len(bin_data), 0x004E4942))
            f.write(bin_data)

    # -- Wavefront OBJ / MTL ------------------------------------------------
    def export_obj(self, path: str, texture_dir: str | None = None):
        mtl_path = os.path.splitext(path)[0] + ".mtl"
        mtl_name = os.path.basename(mtl_path)
        used = sorted({p.material for p in self.parts})
        with open(mtl_path, "w", encoding="utf-8") as f:
            f.write("# SkyReels RPG material library — Phase 3 PBR maps\n")
            for key in used:
                m = MATERIALS[key]
                f.write(f"newmtl {key}\n")
                f.write(f"Kd {m.color[0]:.4f} {m.color[1]:.4f} {m.color[2]:.4f}\n")
                f.write(f"Ke {m.emissive[0]:.4f} {m.emissive[1]:.4f} {m.emissive[2]:.4f}\n")
                f.write(f"Ns {(1.0 - m.roughness) * 200:.1f}\n")
                f.write(f"d {m.alpha:.3f}\n")
                f.write(f"Pr {m.roughness:.3f}\n")
                f.write(f"Pm {m.metallic:.3f}\n")
                if texture_dir:
                    # Relative paths from the .mtl location to the texture set
                    rel = os.path.relpath(texture_dir, os.path.dirname(os.path.abspath(mtl_path)))
                    rel = rel.replace(os.sep, "/")
                    f.write(f"map_Kd {rel}/basecolor/{key}.png\n")
                    f.write(f"map_Bump -bm 1.0 {rel}/normal/{key}.png\n")
                    f.write(f"map_Pr {rel}/orm/{key}.png\n")
                    if key in ("arcane", "eye_glow", "window_glow", "potion_red"):
                        f.write(f"map_Ke {rel}/emissive/{key}.png\n")
                f.write("\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write("# SkyReels RPG — %s\n" % self.name_fa)
            f.write("mtllib %s\n" % mtl_name)
            off = 1
            for p in self.parts:
                f.write("o %s\n" % p.name)
                f.write("usemtl %s\n" % p.material)
                for v in p.mesh.verts:
                    f.write("v %.5f %.5f %.5f\n" % v)
                for a, b, c in p.mesh.tris:
                    f.write("f %d %d %d\n" % (a + off, b + off, c + off))
                off += len(p.mesh.verts)


# ---------------------------------------------------------------------------
# Reusable sub-asset builders
# ---------------------------------------------------------------------------

def greatsword_model(scale=1.0, id="item_greatsword", name_fa="شمشیر بزرگ سایه‌زن"):
    m = Model(id, name_fa, "equipment",
              "شمشیر دو دسته قهرمان با تیغهٔ نقره‌ای و خطوط جادویی بنفش", "طول 1.55 متر")
    # Blade: long tapered diamond-section from crossguard (y=0.18) to tip (y=1.50)
    blade = Mesh()
    prof = [(0.18, 0.085, 0.018),
            (0.36, 0.080, 0.016),
            (1.12, 0.046, 0.011),
            (1.50, 0.000, 0.000)]
    rings = []
    for y, w, t in prof:
        rings.append([(-w, y, 0), (0, y, t), (w, y, 0), (0, y, -t)])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(4):
            j = (i + 1) % 4
            blade.add_quad(r0[i], r0[j], r1[j], r1[i])
    blade.orient_outward()
    m.add("blade", "تیغه", blade, "steel")

    # Arcane fuller/rune channel along the center of the blade
    rune = box(0.022, 1.02, 0.026, cy=0.68, cz=0.008)
    m.add("rune_channel", "مجاری جادویی", rune, "arcane")
    # Rune branching sparks etched onto the blade surface
    for i, y in enumerate([0.45, 0.65, 0.85, 1.02]):
        m.add(f"rune_{i}", f"نشان جادویی {i+1}",
              box(0.055 - i * 0.008, 0.010, 0.014,
                  cx=(0.014 if i % 2 == 0 else -0.014), cy=y, cz=0.015), "arcane",
              rot_z(20 if i % 2 == 0 else -20))

    # Crossguard with sweeping winged spikes
    guard = box(0.52, 0.055, 0.075, cy=0.16)
    m.add("crossguard", "دستهٔ ضربه‌گیر", guard, "obsidian")
    for s in (-1, 1):
        wing = extrude_polygon([(0.0, -0.02), (s * 0.20, -0.01),
                                (s * 0.36, 0.14), (s * 0.30, -0.06),
                                (s * 0.10, -0.08)], 0.05)
        m.add(f"guard_wing_{'R' if s>0 else 'L'}",
              "بال ضربه‌گیر راست" if s > 0 else "بال ضربه‌گیر چپ",
              wing, "silver_trim", translate(0, 0.16, 0))
        m.add(f"guard_spike_{'R' if s>0 else 'L'}",
              "خار ضربه‌گیر", cylinder(0.03, 0.0, 0.20, 6), "silver_trim",
              trs(s * 0.27, 0.16, 0, rz=-s * 62))
    m.add("guard_gem", "جواهر مرکزی", sphere(0.048, 8, 6), "arcane",
          translate(0, 0.17, 0.045))

    # Grip + pommel
    m.add("grip", "دسته", cylinder(0.028, 0.032, 0.32, 8, cy=-0.16), "leather")
    for y in [-0.06, -0.13, -0.20, -0.27]:
        m.add(f"grip_ring_{y}", "حلقهٔ دسته", torus(0.032, 0.006, 10, 4, cy=y), "silver_trim")
    m.add("pommel", "سر دسته", lathe([(0.0, -0.52), (0.06, -0.47),
                                     (0.045, -0.41), (0.028, -0.38)], 8), "silver_trim")
    if scale != 1.0:
        for p in m.parts:
            p.mesh = p.mesh.transformed(scale(scale))
    return m


def shield_model():
    m = Model("item_shield", "سپر نگهبان سایه", "equipment",
              "سپر کوتاه آهنی با نشان تاج و حاشیهٔ نقره‌ای", "ارتفاع 0.95 متر")
    shape = [(-0.30, 0.46), (0.30, 0.46), (0.34, 0.10),
             (0.26, -0.28), (0.0, -0.48), (-0.26, -0.28), (-0.34, 0.10)]
    m.add("shield_body", "بدنهٔ سپر", extrude_polygon(shape, 0.06), "obsidian")
    rim_shape = [(-0.33, 0.49), (0.33, 0.49), (0.37, 0.10),
                 (0.29, -0.31), (0.0, -0.52), (-0.29, -0.31), (-0.37, 0.10)]
    m.add("rim", "حاشیهٔ فلزی", extrude_polygon(rim_shape, 0.035), "silver_trim",
          translate(0, 0, -0.012))
    m.add("boss", "مرکز سپر", lathe([(0.09, 0.04), (0.06, 0.10), (0.0, 0.14)], 10),
          "silver_trim", mat_mul(translate(0, 0, 0.03), rot_x(-90)))
    for s in (-1, 1):
        m.add(f"crest_wing_{s}", "نشان بال", box(0.05, 0.26, 0.025,
              cx=s * 0.10, cy=0.10, cz=0.045), "arcane", rot_z(-s * 18))
    m.add("crest_gem", "جواهر نشان", sphere(0.05, 8, 6, cz=0.07), "arcane")
    return m


def potion_model():
    m = Model("item_potion", "شفابخش سرخ", "equipment",
              "بطری شیشه‌ای حاوی معجون سلامتی سرخ", "ارتفاع 0.22 متر")
    m.add("glass", "بدنهٔ شیشه‌ای", lathe([
        (0.0, 0.0), (0.055, 0.0), (0.062, 0.05), (0.062, 0.12),
        (0.028, 0.16), (0.024, 0.19)], 12), "glass")
    m.add("liquid", "معجون", lathe([
        (0.0, 0.008), (0.050, 0.008), (0.056, 0.05), (0.056, 0.095), (0.0, 0.095)], 12),
        "potion_red")
    m.add("cork", "درپوش", cylinder(0.024, 0.028, 0.035, 10, cy=0.185), "leather")
    m.add("label", "برچسب", box(0.06, 0.045, 0.005, cy=0.065, cz=0.060), "banner_gold")
    return m


def lantern_model():
    m = Model("lantern_post", "چراغ آهنی خیابان", "environment",
              "چراغ آویز فلزی با شیشهٔ زرد گرم برای میدان شهر", "ارتفاع 3.4 متر")
    m.add("base", "پایه", lathe([(0.22, 0.0), (0.20, 0.15), (0.10, 0.35),
                                 (0.075, 0.55)], 10), "iron")
    m.add("post", "تیرک", cylinder(0.065, 0.05, 2.75, 10, cy=0.5), "iron")
    m.add("bracket", "بازوی آویز", box(0.52, 0.045, 0.045, cx=0.24, cy=3.12), "iron")
    m.add("bracket_curve", "تکیه‌گاه", box(0.04, 0.30, 0.04, cx=0.10, cy=2.98),
          "iron", rot_z(42))
    m.add("chain", "زنجیر", cylinder(0.012, 0.012, 0.22, 6, cy=2.90, cx=0.44), "iron")
    m.add("lantern_roof", "سقف چراغ", lathe([(0.0, 0.0), (0.18, -0.10),
                                            (0.12, -0.13)], 6), "iron",
          translate(0.44, 2.82, 0))
    m.add("glass", "شیشهٔ چراغ", box(0.20, 0.26, 0.20, cx=0.44, cy=2.62), "window_glow")
    for s in (-1, 1):
        m.add(f"frame_{s}", "قاب آهنی", box(0.022, 0.28, 0.22,
              cx=0.44 + s * 0.10, cy=2.62), "iron")
    m.add("lantern_bottom", "کف چراغ", box(0.22, 0.03, 0.22, cx=0.44, cy=2.48), "iron")
    return m


def banner_model():
    m = Model("royal_banner", "پرچم سلطنتی", "environment",
              "پرچم عمودی پارچه‌ای با نشان طلایی و تیرک چوبی", "ارتفاع 3.6 متر")
    m.add("pole", "تیرک پرچم", cylinder(0.045, 0.035, 3.6, 8), "timber")
    m.add("finial", "سر تیرک", lathe([(0.0, 0.0), (0.08, 0.08), (0.0, 0.28)], 8),
          "gold", translate(0, 3.55, 0))
    m.add("crossbar", "میلهٔ افقی", box(0.85, 0.045, 0.045, cx=0.38, cy=3.28), "timber")
    hem = lambda u: -0.12 * abs(math.sin(u * 3.0)) - 0.08
    m.add("cloth", "پارچهٔ پرچم", cloth(0.72, 1.75, 8, 10, 0.025, hem, taper=1.0),
          "cape_black", trs(0.40, 3.25, 0, ry=90))
    m.add("emblem", "نشان طلایی", extrude_polygon([
        (0.0, 0.34), (0.09, 0.08), (0.26, 0.02), (0.08, -0.08),
        (0.12, -0.30), (0.0, -0.18), (-0.12, -0.30), (-0.08, -0.08),
        (-0.26, 0.02), (-0.09, 0.08)], 0.02), "banner_gold",
        trs(0.40, 2.50, 0, ry=90))
    return m


def maple_tree_model():
    m = Model("red_maple", "درخت افرای سرخ", "environment",
              "درخت تنومند با شاخه‌های پیچ و تاج برگ‌های سرخ پاییزی", "ارتفاع 6.8 متر")
    m.add("trunk", "تنه", lathe([(0.42, 0.0), (0.34, 0.8), (0.28, 2.0),
                                 (0.20, 3.2), (0.12, 4.2)], 9), "bark")
    m.add("roots", "ریشه‌ها", rock(0.55, 3, (1.4, 0.35, 1.4)), "bark",
          translate(0, 0.15, 0))
    branches = [
        (0.0, 3.0, 25, 0.0, 1.9), (0.0, 3.2, -30, 40, 1.8),
        (0.0, 3.6, 28, 130, 1.7), (0.0, 3.7, -22, 220, 1.8),
        (0.0, 4.0, 15, 310, 1.5),
    ]
    for i, (x, y, rz, ry, length) in enumerate(branches):
        mat = trs(x, y, 0, ry=ry, rz=rz)
        m.add(f"branch_{i}", f"شاخهٔ {i+1}", cylinder(0.13, 0.045, length, 7),
              "bark", mat)
        tip = mat_vec(mat, (0, length, 0))
        for j, (ox, oy, oz, r) in enumerate([
                (-0.55, 0.25, 0.1, 0.85), (0.5, 0.05, -0.2, 0.78),
                (0.0, 0.55, 0.35, 0.92), (0.2, -0.15, 0.6, 0.70)]):
            m.add(f"foliage_{i}_{j}", "خوشهٔ برگ سرخ",
                  rock(r, seed=i * 7 + j, stretch=(1.25, 0.72, 1.15)),
                  "maple_red" if (i + j) % 3 else "maple_dark",
                  translate(tip[0] + ox, tip[1] + oy, tip[2] + oz))
    m.add("crown_center", "تاج مرکزی", rock(1.15, 9, (1.35, 0.70, 1.30)),
          "maple_red", translate(0, 5.5, 0))
    return m


def fountain_model():
    m = Model("stone_fountain", "فوارهٔ سنگی میدان", "environment",
              "فوارهٔ دو طبقه با حوض مدور و مجسمهٔ مرکزی", "قطر 4.6 متر، ارتفاع 3.4 متر")
    m.add("outer_step", "پلهٔ بیرونی", cylinder(2.35, 2.30, 0.14, 24), "stone_dark")
    m.add("basin_wall", "دیوارهٔ حوض", lathe([
        (2.15, 0.14), (2.22, 0.42), (2.12, 0.72), (1.92, 0.72),
        (1.92, 0.30), (0.0, 0.30)], 24), "stone")
    m.add("basin_rim", "لبهٔ حوض", torus(2.10, 0.09, 24, 6, cy=0.72), "stone_dark")
    m.add("water", "آب حوض", cylinder(1.90, 1.90, 0.02, 24, cy=0.60), "water")
    m.add("pedestal", "پایهٔ مرکزی", lathe([
        (0.65, 0.30), (0.52, 0.85), (0.36, 1.25), (0.44, 1.50),
        (0.95, 1.62), (1.05, 1.72), (0.92, 1.76)], 16), "stone")
    m.add("upper_water", "حوض بالا", cylinder(0.88, 0.88, 0.02, 16, cy=1.73), "water")
    m.add("column", "ستون میانی", lathe([
        (0.30, 1.75), (0.22, 2.25), (0.26, 2.50), (0.0, 2.65)], 12), "stone_dark")
    m.add("statue", "پیکرهٔ مرکزی", lathe([
        (0.0, 2.55), (0.20, 2.72), (0.14, 3.02), (0.22, 3.15),
        (0.10, 3.35), (0.0, 3.48)], 10), "stone")
    for i in range(8):
        a = 2 * math.pi * i / 8
        m.add(f"gargoyle_{i}", "تزئین سنگی", box(0.16, 0.26, 0.22), "stone_dark",
              trs(2.05 * math.cos(a), 0.80, 2.05 * math.sin(a), ry=math.degrees(a)))
    return m


def town_house_model(variant="a"):
    is_b = variant == "b"
    m = Model("town_house_" + variant,
              "خانهٔ چوب‌ساز شهر (نوع «ب»)" if is_b else "خانهٔ چوب‌ساز شهر (نوع «الف»)",
              "environment",
              "خانهٔ قرون وسطایی با پی سنگی، قاب چوبی، پنجره‌های روشن و سقف شیب‌دار",
              "ابعاد تقریبی 5 × 7 × 8 متر")
    w, d, h = (4.8, 6.4, 3.2) if not is_b else (5.6, 5.2, 3.6)
    m.add("foundation", "پیٔ سنگی", box(w + 0.25, 0.65, d + 0.25, cy=0.325), "stone_dark")
    m.add("lower_walls", "دیوار طبقهٔ همکف", box(w, 2.1, d, cy=1.70), "stone")
    m.add("upper_walls", "دیوار طبقهٔ بالا", box(w + 0.35, 2.0, d + 0.35, cy=3.72), "plaster",
          translate(0, 0, 0) if not is_b else translate(0.15, 0, 0))
    m.add("jetty_beam", "تیر برون‌زده", box(w + 0.50, 0.20, d + 0.50, cy=2.78), "timber")

    # Timber framing on front (+Z) and sides
    for x in [-w / 2 + 0.05, 0.0, w / 2 - 0.05]:
        m.add(f"post_{x}", "ستون چوبی", box(0.16, 2.05, 0.18,
              cx=x, cy=3.72, cz=d / 2 + 0.20), "timber")
    for y in [2.88, 3.75, 4.68]:
        m.add(f"beam_{y}", "تیر افقی", box(w + 0.40, 0.15, 0.18,
              cy=y, cz=d / 2 + 0.20), "timber")
    for s in (-1, 1):
        m.add(f"brace_{s}", "مهار مورب", box(0.12, 1.25, 0.16,
              cx=s * w * 0.25, cy=3.75, cz=d / 2 + 0.20), "timber", rot_z(s * 42))

    # Door and windows with glowing glass
    m.add("door", "در ورودی", box(0.95, 1.75, 0.12, cx=-0.7, cy=1.50, cz=d / 2 + 0.06),
          "timber")
    m.add("door_arch", "قاب در", box(1.15, 0.14, 0.16, cx=-0.7, cy=2.42, cz=d / 2 + 0.08),
          "stone_dark")
    m.add("door_knob", "دستگیره", sphere(0.05, 6, 4, cx=-0.38, cy=1.45, cz=d / 2 + 0.14),
          "gold")
    for idx, (x, y) in enumerate([(0.95, 1.75), (-1.35, 3.75), (0.0, 3.75), (1.35, 3.75)]):
        m.add(f"window_{idx}", f"پنجرهٔ {idx+1}",
              box(0.72, 0.88, 0.08, cx=x, cy=y, cz=d / 2 + 0.22), "window_glow")
        m.add(f"window_frame_{idx}", "قاب پنجره",
              box(0.86, 0.12, 0.14, cx=x, cy=y + 0.48, cz=d / 2 + 0.24), "timber")
        m.add(f"window_sill_{idx}", "طاقچه",
              box(0.90, 0.10, 0.20, cx=x, cy=y - 0.48, cz=d / 2 + 0.26), "timber")
        m.add(f"window_mullion_{idx}", "میلهٔ پنجره",
              box(0.06, 0.90, 0.10, cx=x, cy=y, cz=d / 2 + 0.27), "timber")

    # Side windows
    for s in (-1, 1):
        for k, zz in enumerate([-d * 0.22, d * 0.22]):
            m.add(f"side_win_{s}_{k}", "پنجرهٔ کناری",
                  box(0.08, 0.72, 0.62, cx=s * (w / 2 + 0.20), cy=3.75, cz=zz),
                  "window_glow")

    # Steep roof + ridge + chimney
    roof_y = 4.72 if not is_b else 4.85
    m.add("roof", "سقف سفالین", gable_roof(w + 0.5, d + 0.5, 2.6 if not is_b else 2.2),
          "roof_tile", translate(0, roof_y, 0))
    m.add("ridge", "تاج سقف", box(0.18, 0.16, d + 0.7, cy=roof_y + (2.6 if not is_b else 2.2)),
          "timber")
    m.add("chimney", "دودکش", box(0.58, 1.7, 0.58, cx=w * 0.28,
          cy=roof_y + 1.3, cz=-d * 0.22), "stone_dark")
    m.add("chimney_cap", "کلاهک دودکش", box(0.72, 0.12, 0.72, cx=w * 0.28,
          cy=roof_y + 2.18, cz=-d * 0.22), "stone")
    return m


def castle_model():
    m = Model("gothic_castle", "قلعهٔ گوتیک کوهستان", "environment",
              "قلعهٔ عظیم با برج‌های بلند، منارههای نوک‌تیز، کوه صخره‌ای و جزایر معلق",
              "پیروی از قلعهٔ پس‌زمینهٔ تصویر مرجع")
    # Rocky mountain foundation (kept below the castle walls so towers stay visible)
    m.add("mountain", "کوه صخره‌ای", rock(11.0, 5, (1.10, 0.58, 0.95)),
          "stone_dark", translate(0, 3.8, 0))
    m.add("mountain_snow", "کلاهک برفی", rock(4.2, 11, (1.1, 0.35, 1.0)),
          "snow", translate(-8.0, 7.5, -2.5))
    # Main keep
    m.add("keep_base", "پایهٔ قلعه", box(11.0, 8.0, 9.0, cy=13.5), "stone")
    m.add("keep_upper", "برج مرکزی", frustum(8.5, 7.5, 7.0, 6.2, 9.0, cy=17.5), "stone")
    m.add("keep_crown", "تاج مرکزی", cylinder(4.2, 0.0, 9.0, 8, cy=26.5), "roof_tile")
    m.add("central_spire", "منارهٔ اصلی", cylinder(0.65, 0.0, 7.5, 6, cy=34.5), "dark_steel")
    # Cluster of slender gothic roof turrets around the keep crown
    for i, (x, z, h) in enumerate([(-3.0, -2.5, 8.0), (3.0, -2.5, 9.0),
                                   (-3.0, 2.5, 7.0), (3.0, 2.5, 8.5),
                                   (0.0, -3.5, 10.0), (-1.6, 3.2, 6.0),
                                   (1.6, 3.2, 6.5)]):
        m.add(f"roof_turret_{i}", "منارهٔ کلیسایی", cylinder(0.85, 0.0, h, 6,
              cy=26.0, cx=x, cz=z), "dark_steel")
    # Towers
    tower_specs = [(-6.5, -4.5, 2.1, 22.0), (6.5, -4.5, 2.1, 22.0),
                   (-6.5, 4.5, 1.9, 19.0), (6.5, 4.5, 1.9, 19.0),
                   (-3.6, 5.6, 1.4, 16.0), (3.6, 5.6, 1.4, 16.0),
                   (0.0, -6.2, 1.6, 24.0)]
    for i, (x, z, r, h) in enumerate(tower_specs):
        m.add(f"tower_{i}", f"برج {i+1}", cylinder(r, r * 0.85, h, 10,
              cx=x, cy=11.0, cz=z), "stone")
        m.add(f"tower_roof_{i}", "سقف مخروطی برج",
              cylinder(r * 1.15, 0.0, r * 3.4, 10, cx=x, cy=11.0 + h, cz=z), "roof_tile")
        m.add(f"tower_finial_{i}", "سر مناره",
              cylinder(0.08, 0.0, 1.6, 6, cx=x, cy=11.0 + h + r * 3.4, cz=z), "dark_steel")
        # Lit slit windows on both faces of each tower
        for k in range(3):
            for side in (-1, 1):
                m.add(f"tower_win_{i}_{k}_{side}", "پنجرهٔ برج",
                      box(0.22, 1.1, 0.14, cx=x, cy=13.5 + k * 3.4,
                          cz=z + side * r * 0.92), "window_glow")
    # Outer curtain walls & gatehouse
    for s in (-1, 1):
        m.add(f"curtain_{s}", "دیوار پیرامونی", box(8.0, 6.5, 1.2,
              cx=s * 9.0, cy=12.0, cz=1.5), "stone_dark")
    m.add("gatehouse", "درگاه قلعه", box(4.0, 7.0, 2.2, cy=12.0, cz=5.2), "stone")
    m.add("gate_arch", "درگاه ورودی", box(2.0, 3.0, 0.2, cy=10.5, cz=6.35), "timber")
    # Glowing window grid on both faces of the keep
    for row in range(3):
        for col in range(4):
            for side in (-1, 1):
                m.add(f"keep_win_{row}_{col}_{side}", "پنجرهٔ قلعه",
                      box(0.45, 0.85, 0.12, cx=-3.3 + col * 2.2,
                          cy=15.0 + row * 3.2, cz=side * 4.55), "window_glow")
    # Buttresses
    for s in (-1, 1):
        for k in range(3):
            m.add(f"buttress_{s}_{k}", "پشت‌بند", box(0.8, 8.0, 1.0,
                  cx=s * 4.6, cy=15.0, cz=-3.0 + k * 3.0), "stone_dark")
    return m


def floating_island_model():
    m = Model("floating_island", "جزیرهٔ سنگی معلق", "environment",
              "جزیرهٔ صخره‌ای وارون با بقایای برج و پوشش گیاهی برای آسمان بازی",
              "قطر 7 متر")
    m.add("underside", "زیرسنگ وارون", lathe([
        (0.0, -6.5), (1.2, -5.0), (2.6, -3.2), (3.4, -1.2), (3.6, 0.0)], 10),
        "stone_dark")
    m.add("top", "سطح جزیره", lathe([(3.6, 0.0), (3.5, 0.45), (0.0, 0.55)], 10),
          "stone")
    m.add("grass", "پوشش گیاهی", rock(2.6, 4, (1.25, 0.12, 1.15)),
          "maple_dark", translate(0, 0.60, 0))
    m.add("ruin_tower", "برج ویران", cylinder(0.75, 0.65, 2.6, 8, cy=0.55, cx=0.9),
          "stone_dark")
    m.add("ruin_arch", "طاق ویران", box(1.5, 0.35, 0.35, cx=-1.0, cy=1.5),
          "stone", rot_z(12))
    for i, (x, z) in enumerate([(-1.8, 0.6), (1.9, -0.9), (0.2, 1.8)]):
        m.add(f"shard_{i}", "سنگ شناور", rock(0.45 + i * 0.12, i + 12),
              "stone", translate(x, -1.4 - i * 0.8, z))
    return m


def hero_knight_model():
    """Main playable character — matching the black horned knight in the concept."""
    m = Model("hero_knight", "شوالیهٔ سایه (قهرمان)", "character",
              "قهرمان اصلی با زره obsidian، شاخ‌های بلند، دوش‌بندهای خاردار، شنل پاره و شمشیر جادویی",
              "قد 1.88 متر · مقیاس پروتاگونیست")

    # --- Boots / greaves / legs (y = 0 .. 0.92) ---
    for s, side_fa in [(-1, "چپ"), (1, "راست")]:
        x = s * 0.18
        m.add(f"sabaton_{s}", f"کفش زرهی {side_fa}",
              extrude_polygon([(-0.11, 0.0), (0.20, 0.0), (0.24, 0.08),
                               (0.08, 0.16), (-0.11, 0.14)], 0.20),
              "obsidian", trs(x, 0.02, 0.04, ry=0 if s > 0 else 180))
        m.add(f"greave_{s}", f"ساق‌بند {side_fa}",
              frustum(0.19, 0.19, 0.15, 0.16, 0.44, cx=x, cy=0.13), "obsidian")
        m.add(f"greave_trim_{s}", "لبهٔ نقره‌ای ساق",
              box(0.05, 0.42, 0.02, cx=x + s * 0.08, cy=0.34, cz=0.085),
              "silver_trim")
        m.add(f"knee_{s}", f"زانه‌بند {side_fa}",
              lathe([(0.0, 0.0), (0.13, 0.06), (0.11, 0.18), (0.0, 0.22)], 8),
              "dark_steel", translate(x, 0.55, 0.09))
        m.add(f"knee_spike_{s}", "خار زانو", cylinder(0.035, 0.0, 0.13, 5),
              "silver_trim", trs(x, 0.60, 0.19, rx=70))
        m.add(f"thigh_{s}", f"ران‌بند {side_fa}",
              frustum(0.21, 0.22, 0.25, 0.25, 0.34, cx=x, cy=0.72), "obsidian")
        m.add(f"thigh_plate_{s}", "صفحهٔ ران",
              box(0.16, 0.28, 0.04, cx=x, cy=0.88, cz=0.12), "dark_steel")

    # --- Belt, tassets & armored skirt ---
    m.add("pelvis", "کمربند زرهی", frustum(0.36, 0.25, 0.42, 0.28, 0.18, cy=1.02),
          "obsidian")
    m.add("belt", "کمربند چرمی", cylinder(0.245, 0.245, 0.09, 12, cy=1.07), "leather")
    m.add("buckle", "سگک کمربند", box(0.12, 0.10, 0.04, cy=1.11, cz=0.24), "silver_trim")
    for s in (-1, 1):
        m.add(f"tasset_{s}", "زرهٔ دامن", frustum(0.18, 0.04, 0.14, 0.04, 0.34,
              cx=s * 0.20, cy=0.72, cz=0.13), "dark_steel", rot_x(-8))
    m.add("front_fauld", "زرهٔ جلویی", cloth(0.34, 0.42, 4, 5, 0.01, taper=0.75),
          "obsidian", trs(0, 1.02, 0.22, rx=-10))

    # --- Torso cuirass (y = 1.08 .. 1.56) ---
    m.add("cuirass", "زرهٔ سینه", frustum(0.42, 0.28, 0.50, 0.30, 0.48, cy=1.08),
          "obsidian")
    m.add("breastplate", "صفحهٔ سینه", extrude_polygon([
        (-0.22, 0.0), (0.0, -0.06), (0.22, 0.0), (0.25, 0.28),
        (0.0, 0.42), (-0.25, 0.28)], 0.06), "dark_steel", translate(0, 1.18, 0.16))
    m.add("chest_emblem", "نشان سینه", extrude_polygon([
        (0.0, 0.18), (0.055, 0.0), (0.0, -0.16), (-0.055, 0.0)], 0.03),
        "arcane", translate(0, 1.36, 0.195))
    for s in (-1, 1):
        m.add(f"rib_trim_{s}", "نوار تزئینی زره",
              box(0.025, 0.36, 0.025, cx=s * 0.18, cy=1.32, cz=0.185),
              "silver_trim", rot_z(s * 12))
    m.add("gorget", "گردن‌بند", cylinder(0.15, 0.17, 0.11, 10, cy=1.54), "dark_steel")

    # --- Spiked pauldrons & arms ---
    for s, side_fa in [(-1, "چپ"), (1, "راست")]:
        px = s * 0.36
        m.add(f"pauldron_{s}", f"دوش‌بند خاردار {side_fa}",
              sphere(0.21, 10, 7, sx=1.25, sy=0.80, sz=1.05), "obsidian",
              translate(px, 1.49, 0))
        m.add(f"pauldron_plate_{s}", "لایهٔ بیرونی دوش",
              frustum(0.30, 0.26, 0.18, 0.16, 0.12, cx=px, cy=1.40), "dark_steel")
        for k, (rz, rx) in enumerate([(s * 38, -12), (s * 12, -25), (-s * 18, -10)]):
            m.add(f"pauldron_spike_{s}_{k}", "خار دوش",
                  cylinder(0.045, 0.0, 0.26, 5),
                  "silver_trim", trs(px + s * (0.04 + k * 0.03), 1.59, -0.02 + k * 0.07,
                                     rx=rx, rz=rz))
        m.add(f"upper_arm_{s}", f"بازو {side_fa}",
              cylinder(0.095, 0.085, 0.32, 8, cy=1.16, cx=s * 0.38), "obsidian")
        m.add(f"elbow_{s}", "آرنج‌بند", sphere(0.10, 8, 6, cx=s * 0.39, cy=1.13),
              "dark_steel")
        m.add(f"elbow_spike_{s}", "خار آرنج", cylinder(0.03, 0.0, 0.14, 5),
              "silver_trim", trs(s * 0.44, 1.14, 0, rz=-s * 70))
        # Right arm bent forward to grip the sword, left arm relaxed
        if s > 0:
            m.add("forearm_1", "ساعدبند راست", cylinder(0.085, 0.07, 0.28, 8),
                  "obsidian", trs(0.42, 0.92, 0.02, rz=-8, rx=16))
            m.add("gauntlet_1", "دستکش زرهی راست", box(0.11, 0.15, 0.12,
                  cx=0.46, cy=0.92, cz=0.10), "dark_steel")
        else:
            m.add("forearm_-1", "ساعدبند چپ", cylinder(0.085, 0.07, 0.32, 8),
                  "obsidian", trs(-0.40, 0.81, 0.02, rz=6, rx=4))
            m.add("gauntlet_-1", "دستکش زرهی چپ", box(0.11, 0.15, 0.12,
                  cx=-0.44, cy=0.80, cz=0.08), "dark_steel")

    # --- Horned helmet (y = 1.60 .. 1.95) ---
    m.add("helmet_dome", "کلاهخود", lathe([
        (0.145, 1.60), (0.165, 1.69), (0.155, 1.78),
        (0.10, 1.87), (0.0, 1.92)], 10), "obsidian")
    m.add("visor", "روی‌بند", extrude_polygon([
        (-0.13, 0.0), (0.13, 0.0), (0.14, 0.14), (0.0, 0.22), (-0.14, 0.14)], 0.10),
        "dark_steel", translate(0, 1.62, 0.11))
    m.add("visor_slit", "شکاف درخشان روی‌بند",
          box(0.17, 0.012, 0.025, cy=1.75, cz=0.172), "eye_glow")
    for s in (-1, 1):
        m.add(f"eye_{s}", "چشم درخشان", box(0.060, 0.022, 0.04,
              cx=s * 0.055, cy=1.75, cz=0.185), "eye_glow", rot_z(-s * 14))
    m.add("helm_crest", "تاج کلاهخود", extrude_polygon([
        (-0.025, 0.0), (0.025, 0.0), (0.0, 0.24)], 0.05),
        "silver_trim", translate(0, 1.85, 0))
    for s, side_fa in [(-1, "چپ"), (1, "راست")]:
        horn = lathe([(0.055, 0.0), (0.045, 0.14), (0.028, 0.28),
                      (0.012, 0.40), (0.0, 0.46)], 8)
        m.add(f"horn_{s}", f"شاخ {side_fa}", horn, "silver_trim",
              trs(s * 0.14, 1.80, -0.01, rz=-s * 28, rx=-10))

    # --- Tattered layered cape ---
    hem_outer = lambda u: -0.18 * abs(math.sin(u * 4.3)) - 0.10 * abs(math.cos(u * 7.1))
    hem_inner = lambda u: -0.28 * abs(math.cos(u * 3.1)) - 0.06
    m.add("cape_lining", "آستر بنفش شنل", cloth(0.84, 1.05, 10, 10, 0.04, hem_inner, 1.20),
          "cape_purple", trs(0, 1.50, -0.13, rx=8))
    m.add("cape_back", "شنل بلند پاره", cloth(1.05, 1.42, 12, 12, 0.06, hem_outer, 1.45),
          "cape_black", trs(0, 1.53, -0.22, rx=8))
    m.add("cape_left", "دامن شنل چپ", cloth(0.62, 1.16, 8, 10, 0.05, hem_inner, 1.25),
          "cape_black", trs(-0.28, 1.45, -0.18, rx=6, ry=-28))
    m.add("cape_right", "دامن شنل راست", cloth(0.62, 1.18, 8, 10, 0.05, hem_inner, 1.25),
          "cape_black", trs(0.28, 1.45, -0.18, rx=6, ry=28))
    m.add("clasp", "بست شنل", sphere(0.055, 8, 6, cy=1.50, cz=0.16), "silver_trim")

    # --- Greatsword in right hand, resting point-down ---
    sword = greatsword_model()
    sword_mat = trs(0.48, 0.78, 0.16, rx=-6, rz=176, ry=-10, sx=0.50)
    for p in sword.parts:
        m.add("sword_" + p.name, "شمشیر · " + p.name_fa,
              p.mesh.transformed(sword_mat), p.material)

    return m


def town_diorama_model(house_a, house_b, fountain, tree, lantern, banner):
    """Assembled town-square scene matching the reference screenshot."""
    m = Model("town_square", "میدان شهر (صحنهٔ کامل)", "scene",
              "دیورامای میدان اصلی: خانه‌های چوب‌ساز، فواره، افرای سرخ، پرچم و چراغ‌ها",
              "مقیاس 1 واحد = 1 متر · آمادهٔ صحنه‌پردازی")
    m.add("cobble_plaza", "بستر سنگ‌فرش", cylinder(14.0, 14.0, 0.18, 32),
          "stone_dark", translate(0, -0.18, 0))
    m.add_placed(fountain, translate(0, 0, -1.0))

    # Left and right rows of houses facing inward onto the plaza (+X / -X)
    placements = [
        (house_a, -8.0, 0, -3.4, 96, 0.95),
        (house_b, -8.4, 0, 3.6, 84, 1.00),
        (house_a, 8.0, 0, -3.4, -96, 1.00),
        (house_b, 8.4, 0, 3.6, -84, 0.95),
        (house_a, -3.8, 0, 9.6, 172, 0.88),
        (house_b, 3.8, 0, 9.8, -172, 0.90),
    ]
    for i, (h, x, y, z, ry, s) in enumerate(placements):
        m.add_placed(h, trs(x, y, z, ry=ry, sx=s))

    m.add_placed(tree, trs(-4.4, 0, -1.4, ry=20, sx=1.0))
    m.add_placed(lantern, trs(-3.6, 0, 2.0, ry=10))
    m.add_placed(lantern, trs(3.8, 0, 2.2, ry=170))
    m.add_placed(banner, trs(-4.3, 0, -2.6, ry=100, sx=0.9))
    m.add_placed(banner, trs(4.3, 0, -2.6, ry=-100, sx=0.9))

    # Market props / crates
    for i, (x, z) in enumerate([(-5.7, 1.6), (5.9, 1.5), (-6.2, -1.2)]):
        m.add(f"crate_{i}", "صندوق بازار", box(0.75, 0.65, 0.75, cx=x, cy=0.325, cz=z),
              "timber", rot_y(18 * i))
    return m


# ---------------------------------------------------------------------------
# Build & catalog
# ---------------------------------------------------------------------------

def main(tex_size=None, out_dir=None):
    from base_color import SIZE
    from pbr_textures import generate_all
    export_dir = out_dir or EXPORT_DIR
    tex_size = tex_size or SIZE
    os.makedirs(export_dir, exist_ok=True)
    if out_dir:
        texture_dir = os.path.join(out_dir, "textures")
    else:
        texture_dir = TEXTURE_DIR
    textures = generate_all(texture_dir, tex_size)
    print("Generated full PBR texture sets (%dpx) for %d materials in %s "
          "(basecolor / normal / orm / emissive)" %
          (tex_size, len(textures), os.path.relpath(texture_dir, ROOT)))
    models = []
    models.append(hero_knight_model())
    models.append(town_house_model("a"))
    models.append(town_house_model("b"))
    models.append(fountain_model())
    models.append(maple_tree_model())
    models.append(lantern_model())
    models.append(banner_model())
    models.append(castle_model())
    models.append(floating_island_model())
    models.append(greatsword_model())
    models.append(shield_model())
    models.append(potion_model())
    models.append(town_diorama_model(
        town_house_model("a"), town_house_model("b"), fountain_model(),
        maple_tree_model(), lantern_model(), banner_model()))

    catalog = {
        "project": "SkyReels Dark Fantasy RPG",
        "phase": "3 — PBR Textures",
        "unit": "meter (Y-up, glTF 2.0)",
        "models": [],
    }
    for m in models:
        glb = os.path.join(export_dir, m.id + ".glb")
        obj = os.path.join(export_dir, m.id + ".obj")
        m.export_glb(glb, textures)
        m.export_obj(obj, texture_dir=texture_dir)
        entry = {
            "id": m.id,
            "name_fa": m.name_fa,
            "category": m.category,
            "description_fa": m.description_fa,
            "scale_note": m.scale_note,
            "glb": "exports/" + m.id + ".glb",
            "obj": "exports/" + m.id + ".obj",
            "glb_bytes": os.path.getsize(glb),
            **m.stats(),
            "parts_meta": m.part_meta(),
        }
        catalog["models"].append(entry)
        print(f"  {m.id:20s} {entry['triangles']:6d} tris  "
              f"{entry['parts']:3d} parts  {entry['glb_bytes']/1024:7.1f} KB")

    catalog["phase"] = "3 — PBR Textures"
    catalog["textures"] = {
        "tile": tex_size,
        "maps": ["basecolor", "normal", "orm", "emissive"],
        "materials": sorted(MATERIALS),
    }
    catalog_path = os.path.join(out_dir, "catalog.json") if out_dir else os.path.join(ROOT, "catalog.json")
    with open(catalog_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)
    total_tris = sum(x["triangles"] for x in catalog["models"])
    print(f"\nGenerated {len(models)} models · {total_tris} triangles · catalog.json")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Build SkyReels RPG models + PBR textures")
    ap.add_argument("--tex-size", type=int, default=None, help="texture tile size in px (default 256)")
    ap.add_argument("--out", default=None, help="override output directory (e.g. mobile 128px build)")
    args = ap.parse_args()
    main(tex_size=args.tex_size, out_dir=args.out)
