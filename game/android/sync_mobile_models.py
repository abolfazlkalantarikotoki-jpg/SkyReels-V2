#!/usr/bin/env python3
"""Build the mobile-resolution (128px PBR textures) GLBs for the Android app.

The repo's game/modeling/exports/ keeps the full 256px PBR masters (16 MB of
GLBs). Inside the APK every GLB travels inline as base64, so the game ships
the 128px variant instead (~5 MB for the 6 models it loads).

Usage:
    python3 game/android/sync_mobile_models.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(ROOT, "..", ".."))
MODELING = os.path.join(REPO, "game", "modeling")
ASSETS_MODELS = os.path.join(ROOT, "app", "src", "main", "assets", "models")
TEX_SIZE = 128


def main():
    sys.path.insert(0, MODELING)
    import build_models

    tmp = tempfile.mkdtemp(prefix="sk_mobile_")
    try:
        build_models.main(tex_size=TEX_SIZE, out_dir=tmp)
        os.makedirs(ASSETS_MODELS, exist_ok=True)
        copied = 0
        total = 0
        for fn in sorted(os.listdir(tmp)):
            if not fn.endswith(".glb"):
                continue
            src = os.path.join(tmp, fn)
            dst = os.path.join(ASSETS_MODELS, fn)
            shutil.copyfile(src, dst)
            copied += 1
            total += os.path.getsize(dst)
        print(f"Synced {copied} mobile GLBs ({TEX_SIZE}px PBR) -> {ASSETS_MODELS} "
              f"({total / 1024 / 1024:.2f} MB)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
