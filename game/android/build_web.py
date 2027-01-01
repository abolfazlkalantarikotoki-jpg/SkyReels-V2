#!/usr/bin/env python3
"""Build the single-file, offline web bundle that ships inside the APK.

Android WebView serves `file:///android_asset/index.html`, and on that origin
modern WebView blocks ES module imports (`<script type="module">` +
importmap) and XHR/fetch of local files. Three.js + GLTFLoader + the game
therefore have to be bundled into one classic script, and the GLB models have
to travel inline as base64 (decoded and handed to GLTFLoader.parse()).

Outputs (into app/src/main/assets/build/):
    app.bundle.js  - esbuild IIFE bundle: three + GLTFLoader + game.js + ui.js
    glb-data.js    - `window.__GLB = { "hero_knight.glb": "<base64>", ... }`
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "app", "src", "main")
ASSETS = os.path.join(APP, "assets")
OUT_DIR = os.path.join(ASSETS, "build")
MODELS = os.path.join(ASSETS, "models")
ESBUILD = os.environ.get("ESBUILD", "/tmp/webbuild/node_modules/.bin/esbuild")


def used_models():
    """Models actually referenced by the game/UI sources."""
    import re
    src = ""
    for fn in ("game.js", "ui.js"):
        src += open(os.path.join(ASSETS, "js", fn), encoding="utf-8").read()
    refs = set(re.findall(r"['\"]([A-Za-z0-9_]+\.glb)['\"]", src))
    return sorted(r for r in refs if os.path.isfile(os.path.join(MODELS, r)))


def build_glb_data():
    """Emit window.__GLB with the models the game uses, base64-encoded."""
    os.makedirs(OUT_DIR, exist_ok=True)
    parts = ["window.__GLB = window.__GLB || {};\n"]
    total = 0
    files = used_models()
    for fn in files:
        raw = open(os.path.join(MODELS, fn), "rb").read()
        b64 = base64.b64encode(raw).decode("ascii")
        parts.append(f'window.__GLB[{fn!r}] = "{b64}";\n')
        total += len(raw)
    out = os.path.join(OUT_DIR, "glb-data.js")
    open(out, "w", encoding="utf-8").write("".join(parts))
    print(f"glb-data.js: {len(files)} models {files}, {total/1024/1024:.2f} MB raw -> {os.path.getsize(out)/1024/1024:.2f} MB base64")
    return out


def build_bundle():
    """esbuild IIFE bundle: three + addons + game.js + ui.js -> app.bundle.js."""
    entry = os.path.join(OUT_DIR, "_entry.js")
    open(entry, "w", encoding="utf-8").write(
        "import './../js/game.js';\nimport './../js/ui.js';\n")
    out = os.path.join(OUT_DIR, "app.bundle.js")
    cmd = [
        ESBUILD, entry,
        "--bundle", "--format=iife", "--target=es2019",
        "--minify", "--legal-comments=none",
        "--alias:three=" + os.path.join(ASSETS, "vendor", "three", "three.module.js"),
        "--alias:three/addons=" + os.path.join(ASSETS, "vendor", "three", "addons"),
        "--outfile=" + out,
        "--log-level=warning",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        sys.exit(res.returncode)
    if res.stderr.strip():
        print(res.stderr.strip())
    os.remove(entry)
    print(f"app.bundle.js: {os.path.getsize(out)/1024:.1f} KB")
    return out


def build_html():
    """Rewrite index.html to load classic scripts only (no modules/importmap)."""
    src = open(os.path.join(ASSETS, "index.html"), encoding="utf-8").read()
    start = src.index('<script type="importmap">')
    end = src.index("</script>", start) + len("</script>\n")
    src = src[:start] + src[end:]
    src = src.replace('<script type="module" src="js/game.js"></script>\n', "")
    src = src.replace('<script type="module" src="js/ui.js"></script>\n', "")
    tags = ('<script src="build/glb-data.js"></script>\n'
            '<script src="build/app.bundle.js"></script>\n')
    src = src.replace("</body>", tags + "</body>")
    out = os.path.join(OUT_DIR, "index.built.html")
    open(out, "w", encoding="utf-8").write(src)
    print("index.built.html written")
    return out


if __name__ == "__main__":
    build_glb_data()
    build_bundle()
    build_html()
