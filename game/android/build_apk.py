#!/usr/bin/env python3
"""
SkyReels Shadow Knight — Android APK builder
=============================================
Packages the Phase-1 textured 3D models + Phase-2 base-color textures +
playable Persian RPG into an installable, signed Android APK.

Uses a compact external toolchain (aapt2, dx.jar, android.jar, Java runtime)
configured via environment variables or --toolchain <dir>, and generates
MainActivity.class directly as JVM bytecode so no full JDK compiler is needed.

APK signing: both JAR v1 (RSA PKCS#7) and APK Signature Scheme v2 are applied.

Usage:
    python3 game/android/build_apk.py --toolchain /tmp/apk-toolchain
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "app", "src", "main")
ASSETS = os.path.join(APP, "assets")
PKG = "com.skyreels.shadowknight"


# ---------------------------------------------------------------------------
# Minimal JVM class-file emitter (Java 7 bytecode, dx-compatible)
# ---------------------------------------------------------------------------
class ClassWriter:
    OP_ALOAD_0, OP_ALOAD_1, OP_ALOAD_2 = 0x2A, 0x2B, 0x2C
    OP_ASTORE_1, OP_ASTORE_2 = 0x4C, 0x4D
    OP_ICONST_0, OP_ICONST_1, OP_ICONST_2 = 0x03, 0x04, 0x05
    OP_SIPUSH, OP_LDC, OP_NEW, OP_DUP = 0x11, 0x12, 0xBB, 0x59
    OP_INVOKEVIRTUAL, OP_INVOKESPECIAL = 0xB6, 0xB7
    OP_GETFIELD, OP_PUTFIELD = 0xB4, 0xB5
    OP_IFEQ, OP_GOTO, OP_RETURN = 0x99, 0xA7, 0xB1
    TWO_BYTE_OPS = {0x11, 0x99, 0xA7, 0xB4, 0xB5, 0xB6, 0xB7, 0xBB}

    def __init__(self, this_class, super_class):
        self.pool = [None]       # index 0 reserved
        self.index = {}          # dedup key -> constant-pool index
        self.this = self.class_ref(this_class)
        self.super = self.class_ref(super_class)
        self.code_attr = self.utf8("Code")
        self.fields = []
        self.methods = []

    def _add(self, key, data):
        if key in self.index:
            return self.index[key]
        idx = len(self.pool)
        self.pool.append(data)
        self.index[key] = idx
        return idx

    def utf8(self, s):
        b = s.encode("utf-8")
        return self._add(("u", s), struct.pack(">BH", 1, len(b)) + b)

    def integer(self, v):
        return self._add(("i", v), struct.pack(">Bi", 3, v))

    def string(self, s):
        u = self.utf8(s)
        return self._add(("s", s), struct.pack(">BH", 8, u))

    def class_ref(self, name):
        u = self.utf8(name)
        return self._add(("c", name), struct.pack(">BH", 7, u))

    def nat(self, name, desc):
        un, ud = self.utf8(name), self.utf8(desc)
        return self._add(("nt", name, desc), struct.pack(">BHH", 12, un, ud))

    def method(self, cls, name, desc, virtual=True):
        c, nt = self.class_ref(cls), self.nat(name, desc)
        tag = 10  # Methodref (constructors and class methods)
        return self._add(("m", tag, cls, name, desc), struct.pack(">BHH", tag, c, nt))

    def field(self, cls, name, desc):
        c, nt = self.class_ref(cls), self.nat(name, desc)
        return self._add(("f", cls, name, desc), struct.pack(">BHH", 9, c, nt))

    def add_field(self, name, desc, access=0x0002):
        self.fields.append((access, self.utf8(name), self.utf8(desc)))

    def add_method(self, name, desc, code, max_stack=6, max_locals=4, access=0x0001):
        """access: 0x0001 public, 0x0001|0x0100 public static, 0x0001|0x0002 public protected..."""
        self.methods.append((access, self.utf8(name), self.utf8(desc), code, max_stack, max_locals))

    def emit(self):
        out = bytearray()
        count = len(self.pool)
        assert count < 65535
        out += struct.pack(">IHHH", 0xCAFEBABE, 0, 51, count)
        for data in self.pool[1:]:
            out += data
        # access_flags(public super), this_class, super_class, interfaces
        out += struct.pack(">HHHH", 0x0021, self.this, self.super, 0)
        out += struct.pack(">H", len(self.fields))
        for acc, n, d in self.fields:
            out += struct.pack(">HHHH", acc, n, d, 0)
        out += struct.pack(">H", len(self.methods))
        for acc, n, d, code, ms, ml in self.methods:
            body = struct.pack(">HHI", ms, ml, len(code)) + bytes(code) + struct.pack(">HH", 0, 0)
            out += struct.pack(">HHHH", acc, n, d, 1)
            out += struct.pack(">HI", self.code_attr, len(body)) + body
        out += struct.pack(">H", 0)
        return bytes(out)


def gen_main_activity_class():
    A = "android/app/Activity"
    W = "android/webkit/WebView"
    WS = "android/webkit/WebSettings"
    WC = "android/webkit/WebViewClient"
    V = "android/view/View"
    WIN = "android/view/Window"
    ME = PKG.replace(".", "/") + "/MainActivity"

    c = ClassWriter(ME, A)
    f_web = c.field(ME, "web", "L" + W + ";")
    c.add_field("web", "L" + W + ";")

    def code(*ops):
        b = bytearray()
        for op in ops:
            if isinstance(op, int):
                b.append(op)
            elif isinstance(op, tuple):
                op, arg = op[0], op[1]
                b.append(op)
                if op in ClassWriter.TWO_BYTE_OPS:
                    b += struct.pack(">H", arg & 0xFFFF)
                else:
                    b.append(arg)
        return bytes(b)

    # <init>()V
    c.add_method("<init>", "()V", code(
        c.OP_ALOAD_0, (c.OP_INVOKESPECIAL, c.method(A, "<init>", "()V", False)), c.OP_RETURN
    ), 2, 1, 0x0001)

    # onCreate(Landroid/os/Bundle;)V
    settings_calls = [
        ("setJavaScriptEnabled", 1), ("setAllowFileAccess", 1),
        ("setAllowContentAccess", 1), ("setDomStorageEnabled", 1),
        ("setDatabaseEnabled", 1), ("setLoadWithOverviewMode", 1),
        ("setUseWideViewPort", 1), ("setMediaPlaybackRequiresUserGesture", 0),
        ("setCacheMode", 2),
    ]
    ops = [
        c.OP_ALOAD_0, c.OP_ALOAD_1, (c.OP_INVOKESPECIAL, c.method(A, "onCreate", "(Landroid/os/Bundle;)V", False)),
        c.OP_ALOAD_0, (c.OP_NEW, c.class_ref(W)), c.OP_DUP, c.OP_ALOAD_0,
        (c.OP_INVOKESPECIAL, c.method(W, "<init>", "(Landroid/content/Context;)V", False)),
        (c.OP_PUTFIELD, f_web),
        c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
        (c.OP_INVOKEVIRTUAL, c.method(W, "getSettings", "()L" + WS + ";")), c.OP_ASTORE_2,
    ]
    for name, val in settings_calls:
        ops += [c.OP_ALOAD_2, c.OP_ICONST_0 + val,
                (c.OP_INVOKEVIRTUAL, c.method(WS, name, "(Z)V" if name != "setCacheMode" else "(I)V"))]
    ops += [
        c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
        (c.OP_NEW, c.class_ref(WC)), c.OP_DUP,
        (c.OP_INVOKESPECIAL, c.method(WC, "<init>", "()V", False)),
        (c.OP_INVOKEVIRTUAL, c.method(W, "setWebViewClient", "(L" + WC + ";)V")),
        c.OP_ALOAD_0, (c.OP_GETFIELD, f_web), (c.OP_LDC, c.integer(0x0B0A0E)),
        (c.OP_INVOKEVIRTUAL, c.method(W, "setBackgroundColor", "(I)V")),
        c.OP_ALOAD_0, (c.OP_GETFIELD, f_web), (c.OP_LDC, c.string("file:///android_asset/index.html")),
        (c.OP_INVOKEVIRTUAL, c.method(W, "loadUrl", "(Ljava/lang/String;)V")),
        c.OP_ALOAD_0, c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
        (c.OP_INVOKEVIRTUAL, c.method(A, "setContentView", "(Landroid/view/View;)V")),
        c.OP_ALOAD_0, (c.OP_INVOKEVIRTUAL, c.method(A, "getWindow", "()L" + WIN + ";")),
        (c.OP_INVOKEVIRTUAL, c.method(WIN, "getDecorView", "()L" + V + ";")),
        (c.OP_SIPUSH, 5894),  # IMMERSIVE_STICKY | FULLSCREEN | HIDE_NAVIGATION | LAYOUT_*
        (c.OP_INVOKEVIRTUAL, c.method(V, "setSystemUiVisibility", "(I)V")),
        c.OP_RETURN,
    ]
    c.add_method("onCreate", "(Landroid/os/Bundle;)V", code(*ops), 5, 3, 0x0001)

    # onBackPressed()V  -> if web.canGoBack() web.goBack() else super.onBackPressed()
    else_off = 12  # size of the ifeq branch block (getfield+invokevirtual+ifeq = 3+3+3 = 9? computed below)
    back_ops = code(
        c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
        (c.OP_INVOKEVIRTUAL, c.method(W, "canGoBack", "()Z")),
    )
    # goto branch: aload_0, getfield, invokevirtual goBack, return = 1+3+3+1 = 8 bytes
    back_ops += code((c.OP_IFEQ, 11),
                     c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
                     (c.OP_INVOKEVIRTUAL, c.method(W, "goBack", "()V")),
                     c.OP_RETURN,
                     c.OP_ALOAD_0, (c.OP_INVOKESPECIAL, c.method(A, "onBackPressed", "()V", False)),
                     c.OP_RETURN)
    c.add_method("onBackPressed", "()V", back_ops, 2, 1, 0x0001)

    for name in ("onPause", "onResume"):
        c.add_method(name, "()V", code(
            c.OP_ALOAD_0, (c.OP_INVOKESPECIAL, c.method(A, name, "()V", False)),
            c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
            (c.OP_INVOKEVIRTUAL, c.method(W, name, "()V")),
            c.OP_RETURN
        ), 2, 1, 0x0001)
    c.add_method("onDestroy", "()V", code(
        c.OP_ALOAD_0, (c.OP_GETFIELD, f_web),
        (c.OP_INVOKEVIRTUAL, c.method(W, "destroy", "()V")),
        c.OP_ALOAD_0, (c.OP_INVOKESPECIAL, c.method(A, "onDestroy", "()V", False)),
        c.OP_RETURN
    ), 2, 1, 0x0001)
    return c.emit()


# ---------------------------------------------------------------------------
# Launcher icon (96x96 PNG, pure Python)
# ---------------------------------------------------------------------------
def write_launcher_icon(path):
    S = 96
    rows = []
    for y in range(S):
        row = bytearray()
        for x in range(S):
            dx, dy = x - S / 2 + 0.5, y - S / 2 + 0.5
            d = (dx * dx + dy * dy) ** 0.5
            if d > 46:
                c = (11, 10, 14)
            elif d > 43:
                c = (217, 173, 91)  # gold ring
            else:
                c = (26, 21, 34)
                # Horns
                if (abs(dx) > 12 and abs(dx) < 30 and dy < -6 and dy > -36
                        and abs(dx) > 10 + (dy + 36) * 0.55):
                    c = (196, 198, 210)
                # Helmet silhouette
                if abs(dx) < 20 and dy > -24 and dy < 30 and (abs(dx) < 15 or dy > 0):
                    c = (14, 13, 19)
                    # Purple glowing eyes
                    if (-4 < dy < 2 and (7 < abs(dx) < 14)):
                        c = (198, 96, 255)
                    # Silver visor crest
                    if abs(dx) < 2 and -24 < dy < -6:
                        c = (196, 198, 210)
                # Cape base
                if dy > 18 and abs(dx) < 28 - (dy - 18) * 0.15:
                    c = (40, 30, 52)
            row += bytes(c)
        rows.append(row)

    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", S, S, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


# ---------------------------------------------------------------------------
# ZIP helpers (4-byte alignment + v1/v2 signing)
# ---------------------------------------------------------------------------
def zipalign(src, dst):
    """Rewrite APK zip so every STORED entry's data starts on a 4-byte boundary.

    Android 11+ (targetSdk >= 30) refuses to install an APK whose
    resources.arsc is compressed or not 4-byte aligned, so this manual zip
    writer is what makes the package installable on modern devices.
    """
    import time as _time
    entries = []
    with zipfile.ZipFile(src, "r") as zin:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.compress_type == zipfile.ZIP_DEFLATED:
                co = zlib.compressobj(6, zlib.DEFLATED, -15)
                payload = co.compress(data) + co.flush()
            else:
                payload = data
            entries.append((info, data, payload))

    def dos_time(dt):
        y, mo, d, h, mi, s = dt
        return ((h << 11) | (mi << 5) | (s // 2), ((y - 1980) << 9) | (mo << 5) | d)

    with open(dst, "wb") as out:
        cd_records = []
        for info, data, payload in entries:
            name = info.filename.encode("utf-8")
            crc = zlib.crc32(data) & 0xFFFFFFFF
            method = info.compress_type
            flags = 0x0800  # UTF-8 names, no data descriptor
            t, d = dos_time(info.date_time)
            pos = out.tell()
            extra = b""
            if method == zipfile.ZIP_STORED:
                need = (-(pos + 30 + len(name))) % 4
                if need < 4:
                    need += 4
                # valid Android "zipalign" extra block (ID 0xD935) carrying padding
                extra = struct.pack("<HH", 0xD935, need - 4) + b"\x00" * (need - 4)
            out.write(struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, flags, method,
                                  t, d, crc, len(payload), len(data), len(name), len(extra)))
            out.write(name)
            out.write(extra)
            out.write(payload)
            cd_records.append((name, method, flags, t, d, crc, len(payload), len(data),
                               extra, info.external_attr, pos))
        cd_offset = out.tell()
        for (name, method, flags, t, d, crc, csize, usize, extra, ext_attr, pos) in cd_records:
            out.write(struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 0x031E, 20, flags, method,
                                  t, d, crc, csize, usize, len(name), len(extra), 0, 0, 0,
                                  ext_attr, pos))
            out.write(name)
            out.write(extra)
        cd_size = out.tell() - cd_offset
        out.write(struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(cd_records), len(cd_records),
                              cd_size, cd_offset, 0))


def sign_v1(apk_path, key_pem, cert_pem, workdir):
    """Add JAR v1 signature (MANIFEST.MF, CERT.SF, CERT.RSA) using openssl CMS."""
    def digest256(b):
        return base64.b64encode(hashlib.sha256(b).digest()).decode("ascii")

    def digest1(b):
        return base64.b64encode(hashlib.sha1(b).digest()).decode("ascii")

    manifest = bytearray(b"Manifest-Version: 1.0\r\nCreated-By: SkyReels APK Builder\r\n\r\n")
    sf_sections = bytearray()
    with zipfile.ZipFile(apk_path, "r") as z:
        for info in z.infolist():
            name = info.filename
            if name.startswith("META-INF/") and (name.endswith(".SF") or name.endswith(".RSA") or name.endswith(".DSA")):
                continue
            if name == "META-INF/MANIFEST.MF":
                continue
            raw = z.read(name)
            sec = (f"Name: {name}\r\nSHA1-Digest: {digest1(raw)}\r\n"
                   f"SHA-256-Digest: {digest256(raw)}\r\n\r\n").encode("ascii")
            manifest += sec
            sf_sections += (f"Name: {name}\r\nSHA1-Digest: {digest1(sec)}\r\n"
                            f"SHA-256-Digest: {digest256(sec)}\r\n\r\n").encode("ascii")
    sf = (b"Signature-Version: 1.0\r\nCreated-By: SkyReels APK Builder\r\n"
          + f"SHA1-Digest-Manifest: {digest1(bytes(manifest))}\r\n".encode("ascii")
          + f"SHA-256-Digest-Manifest: {digest256(bytes(manifest))}\r\n\r\n".encode("ascii")
          + sf_sections)
    mf_path, sf_path, rsa_path = (os.path.join(workdir, n) for n in ("MANIFEST.MF", "CERT.SF", "CERT.RSA"))
    open(mf_path, "wb").write(manifest)
    open(sf_path, "wb").write(sf)
    subprocess.run(["openssl", "cms", "-sign", "-binary", "-md", "sha256", "-nodetach",
                    "-in", sf_path, "-signer", cert_pem, "-inkey", key_pem,
                    "-outform", "DER", "-out", rsa_path], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with zipfile.ZipFile(apk_path, "a", compression=zipfile.ZIP_STORED) as z:
        z.write(mf_path, "META-INF/MANIFEST.MF")
        z.write(sf_path, "META-INF/CERT.SF")
        z.write(rsa_path, "META-INF/CERT.RSA")


def _lp(data, prefix=b""):
    return prefix + struct.pack("<I", len(data)) + data


def sign_v2(apk_path, key_pem, cert_pem):
    """Apply APK Signature Scheme v2 (required for targetSdk 30+)."""
    data = open(apk_path, "rb").read()
    eocd = data.rfind(b"PK\x05\x06")
    assert eocd > 0, "EOCD not found"
    cd_offset = struct.unpack_from("<I", data, eocd + 16)[0]
    cd_size = struct.unpack_from("<I", data, eocd + 12)[0]
    cd_bytes = data[cd_offset:eocd]
    eocd_bytes = data[eocd:]

    # Split zip contents into 1 MiB chunks; the central directory and the
    # EOCD (with its cd_offset pointing past the signing block) are extra chunks.
    chunks = []
    chunk = bytearray()
    for pos in range(cd_offset):
        chunk.append(data[pos])
        if len(chunk) == 1024 * 1024:
            chunks.append(bytes(chunk)); chunk = bytearray()
    if chunk:
        chunks.append(bytes(chunk))

    def make_signed_block(shift):
        # Per the APK Signature Scheme v2 spec, the EOCD digested here carries the
        # *signing block offset* in its central-directory-offset field (the APK
        # Signing Block is excluded from the digest; the real EOCD written to disk
        # points past it).
        adjusted_eocd = eocd_bytes[:16] + struct.pack("<I", cd_offset) + eocd_bytes[20:]
        all_chunks = chunks + [cd_bytes, adjusted_eocd]
        digests = b"".join(hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest() for c in all_chunks)
        final_digest = hashlib.sha256(b"\x5a" + struct.pack("<I", len(all_chunks)) + digests).digest()
        # signed data = length-prefixed(digests) + length-prefixed(certs) + length-prefixed(attrs)
        cert_der = subprocess.check_output(["openssl", "x509", "-in", cert_pem, "-outform", "DER"])
        digests_seq = _lp(struct.pack("<I", 0x0103) + _lp(final_digest))
        certs_seq = _lp(cert_der)
        attrs_seq = b""
        signed_data = _lp(digests_seq) + _lp(certs_seq) + _lp(attrs_seq)
        # RSA PKCS#1 v1.5 SHA-256 signature over the serialized signed-data bytes
        # directly (the 0x0102 prefix belongs to v1 JAR signing only).
        to_sign = signed_data
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_pem],
                             input=to_sign, stdout=subprocess.PIPE, check=True).stdout
        pubkey = subprocess.check_output(["openssl", "x509", "-in", cert_pem, "-pubkey", "-noout"])
        # Convert PEM SubjectPublicKeyInfo to DER
        pub_der = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "DER"],
                                 input=pubkey, stdout=subprocess.PIPE, check=True).stdout
        sig_info = struct.pack("<I", 0x0103) + _lp(sig)
        signatures_seq = _lp(sig_info)
        signer = _lp(signed_data) + _lp(signatures_seq) + _lp(pub_der)
        signers_seq = _lp(signer)
        block = _lp(signers_seq)
        pair = struct.pack("<Q", 4 + len(block)) + struct.pack("<I", 0x7109871a) + block
        base_len = 8 + len(pair) + 8 + 16
        pad = (-base_len) % 4096
        if 0 < pad < 12:
            pad += 4096
        verity = (struct.pack("<Q", pad - 8) + struct.pack("<I", 0x42726577)
                  + b"\x00" * (pad - 12)) if pad else b""
        total = base_len + len(verity)
        # Per spec the size field holds the block length *excluding* the leading
        # 8-byte size field itself.
        block_size_value = total - 8
        return (struct.pack("<Q", block_size_value) + pair + verity
                + struct.pack("<Q", block_size_value) + b"APK Sig Block 42")

    # Iterate twice: first estimate shift, then recompute with exact shift
    shift = len(make_signed_block(0))
    signed_block = make_signed_block(shift)
    assert len(signed_block) == shift, "v2 signing block size mismatch"
    new_eocd = eocd_bytes[:16] + struct.pack("<I", cd_offset + shift) + eocd_bytes[20:]
    open(apk_path, "wb").write(data[:cd_offset] + signed_block + cd_bytes + new_eocd)


def generate_keys(workdir):
    """Return the persistent release signing key/cert, creating them on first run.

    The key lives in game/android/keys/ (NOT in the temp build dir) so every
    later build is signed with the same certificate and Android accepts it as
    an in-place update. Losing this key means users can never upgrade without
    uninstalling first.
    """
    key_dir = workdir
    os.makedirs(key_dir, exist_ok=True)
    key = os.path.join(key_dir, "shadow_knight_release.pem")
    cert = os.path.join(key_dir, "shadow_knight_release.crt")
    if not (os.path.exists(key) and os.path.exists(cert)):
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", key, "-out", cert, "-days", "36500",
                        "-subj", "/CN=SkyReels Shadow Knight/O=SkyReels/C=IR"],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return key, cert


def run(cmd, **kw):
    print("+", " ".join(cmd))
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--toolchain", default=os.environ.get("APK_TOOLCHAIN", "/tmp/apk-toolchain"))
    ap.add_argument("--out", default=os.path.join(ROOT, "shadow_knight.apk"))
    ap.add_argument("--key-dir", default=os.path.join(ROOT, "keys"),
                    help="persistent signing key directory")
    args = ap.parse_args()

    aapt2 = os.path.join(args.toolchain, "aapt2")
    android_jar = os.path.join(args.toolchain, "android.jar")
    dx_jar = os.path.join(args.toolchain, "dx.jar")
    java = os.environ.get("JAVA_BIN")
    if not java:
        try:
            import jdk4py
            java = str(jdk4py.JAVA)
        except Exception:
            java = shutil.which("java")
    if not (java and os.path.isfile(java)):
        import glob
        found = glob.glob("/tmp/apkvenv/lib/python*/site-packages/jdk4py/java-runtime/bin/java")
        java = found[0] if found else None
    for p in (aapt2, android_jar, dx_jar):
        assert os.path.isfile(p), f"Missing toolchain file: {p}"
    assert java and os.path.isfile(java), "Java runtime not found"

    work = tempfile.mkdtemp(prefix="sk_apk_")
    try:
        icon = os.path.join(APP, "res", "drawable", "ic_launcher.png")
        write_launcher_icon(icon)

        # 1. Compile resources with aapt2
        compiled = os.path.join(work, "res.zip")
        run([aapt2, "compile", "--dir", os.path.join(APP, "res"), "-o", compiled])
        gen_dir = os.path.join(work, "gen")
        os.makedirs(gen_dir, exist_ok=True)
        base_apk = os.path.join(work, "base.apk")
        run([aapt2, "link", "-o", base_apk, "-I", android_jar,
             "--manifest", os.path.join(APP, "AndroidManifest.xml"),
             "--java", gen_dir, "-R", compiled, "--auto-add-overlay",
             "--min-sdk-version", "21", "--target-sdk-version", "34",
             "--version-code", "3", "--version-name", "1.3.0"])

        # 2. Emit MainActivity.class & convert to DEX
        cls_dir = os.path.join(work, "classes", PKG.replace(".", "/"))
        os.makedirs(cls_dir, exist_ok=True)
        open(os.path.join(cls_dir, "MainActivity.class"), "wb").write(gen_main_activity_class())
        classes_dex = os.path.join(work, "classes.dex")
        run([java, "-cp", dx_jar, "com.androidjarjar.dx.command.Main",
             "--dex", "--output=" + classes_dex, os.path.join(work, "classes")])

        # 3. Pack DEX + game assets
        aligned = os.path.join(work, "aligned.apk")
        with zipfile.ZipFile(base_apk, "r") as zin, zipfile.ZipFile(aligned, "w") as zout:
            for info in zin.infolist():
                zout.writestr(info, zin.read(info.filename))
            zout.writestr("classes.dex", open(classes_dex, "rb").read(), compress_type=zipfile.ZIP_STORED)
            # Ship the pre-built single-file web bundle. On file:///android_asset
            # modern WebView blocks ES modules and XHR, so index.html is the
            # module-free build (app.bundle.js + base64 GLBs) rather than the
            # source tree (js/, vendor/, models/ stay in the repo only).
            for base, dirs, files in os.walk(ASSETS):
                rel_dir = os.path.relpath(base, ASSETS).replace(os.sep, "/")
                if rel_dir == ".":
                    dirs[:] = [d for d in dirs if d not in ("js", "models", "vendor")]
                for fn in sorted(files):
                    rel = (fn if rel_dir == "." else rel_dir + "/" + fn)
                    if rel in ("index.html", "build/index.built.html", "build/_entry.js"):
                        continue
                    if rel.startswith("concepts/town_reference"):
                        continue
                    full = os.path.join(base, fn)
                    zi = zipfile.ZipInfo("assets/" + rel)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o644 << 16
                    zout.writestr(zi, open(full, "rb").read(), compress_type=zipfile.ZIP_DEFLATED)
            built_index = os.path.join(ASSETS, "build", "index.built.html")
            assert os.path.isfile(built_index), "run build_web.py first"
            zi = zipfile.ZipInfo("assets/index.html")
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, open(built_index, "rb").read(), compress_type=zipfile.ZIP_DEFLATED)

        # 4. Align and sign (v1 + v2)
        aligned2 = os.path.join(work, "aligned2.apk")
        zipalign(aligned, aligned2)
        shutil.copyfile(aligned2, args.out)
        key, cert = generate_keys(args.key_dir)
        sign_v1(args.out, key, cert, work)
        sign_v2(args.out, key, cert)
        print(f"\nAPK ready: {args.out} ({os.path.getsize(args.out)/1024/1024:.2f} MB)")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
