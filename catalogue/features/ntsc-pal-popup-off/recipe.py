# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# The idea, on the A7 IV, is from Erlla/sony-a7m4-custom-firmware (methods/13-suppress-ntsc-pal-popup, GPL-3.0); see NOTICE.
"""Suppress the Running in NTSC / Running in PAL boot modal popups in appFw.so."""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused

RECIPE = {
    "feature": "ntsc-pal-popup-off",
    "version": 1,
    "build": "55ed5f60ff6417e86acddd1a54250adb",
}

FILES = ["appFw.so"]

PRE_LEN = 16
POST_LEN = 16
MOV_X0_X19 = 0xAA1303E0
CMP_W0_1 = 0x7100041F


def _hex(i, key):
    val = i.get(key)
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("inputs.%s must be a 0x... hex string" % key)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("inputs.%s is not valid hex: %s" % (key, e))


def _sext(val, bits):
    return val - (1 << bits) if val & (1 << (bits - 1)) else val


def _cbz_to_b(cbz_bytes):
    """Rewrite a 32-bit CBZ wD, +imm19 instruction into an unconditional B +imm26 to the same target."""
    w = struct.unpack_from("<I", cbz_bytes, 0)[0]
    rt = w & 0x1F
    if (w & 0xFF000000) != 0x34000000 or rt not in (20, 21):
        raise Refused("expected cbz w20|w21, #imm19, got %#x" % w)
    imm19 = _sext((w >> 5) & 0x7FFFF, 19)
    return struct.pack("<I", 0x14000000 | (imm19 & 0x3FFFFFF))


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _check_post(post_words, label, va):
    # Variant A: ldr w0, [x29, #imm]; cbz w0, +imm; cmp w0, #1; b.eq +imm
    variant_a = (
        (post_words[0] & 0xFFC003FF) == 0xB94003A0
        and (post_words[1] & 0xFF00001F) == 0x34000000
        and post_words[2] == CMP_W0_1
        and (post_words[3] & 0xFF00001F) == 0x54000000
    )
    # Variant B: cbz wR, +imm; cmp wR, #1; b.eq +imm; adrp x20, page
    rn = post_words[0] & 0x1F
    variant_b = (
        (post_words[0] & 0xFF000000) == 0x34000000
        and (post_words[1] & 0xFFFFFC1F) == 0x7100041F
        and ((post_words[1] >> 5) & 0x1F) == rn
        and (post_words[2] & 0xFF00001F) == 0x54000000
        and (post_words[3] & 0x9F00001F) == 0x90000014
    )
    if not (variant_a or variant_b):
        raise Refused("%s + 4 (%#x) does not match expected post-popup sequence" % (label, va + 4))


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    ntsc_cbz = _hex(i, "ntsc_cbz")
    pal_cbz = _hex(i, "pal_cbz")
    spans = [(0, 16, "elf_header")]

    for label, va in [("ntsc_cbz", ntsc_cbz), ("pal_cbz", pal_cbz)]:
        if va % 4 != 0:
            raise Refused("%s (%#x) is not 4-byte aligned" % (label, va))
        if va < PRE_LEN + 16 or va + 4 + POST_LEN > elf.seg0_end:
            raise Refused("%s (%#x) is outside the first load segment" % (label, va))

        old = elf.u32(va)
        rt = old & 0x1F
        if (old & 0xFF000000) != 0x34000000 or rt not in (20, 21):
            raise Refused("%s (%#x) is not cbz w20|w21, #imm19: %#x" % (label, va, old))

        pre = struct.unpack("<4I", elf.at(va - PRE_LEN, PRE_LEN))
        if (
            (pre[0] & 0xFC000000) != 0x94000000
            or pre[1] != (0xB9400000 | rt)
            or pre[2] != MOV_X0_X19
            or (pre[3] & 0xFC000000) != 0x94000000
        ):
            raise Refused("%s - 16 (%#x) does not match bl/ldr/mov/bl sequence" % (label, va - PRE_LEN))

        post = struct.unpack("<4I", elf.at(va + 4, POST_LEN))
        _check_post(post, label, va)
        spans.append((va - PRE_LEN, PRE_LEN + 4 + POST_LEN, label))

    _non_overlapping(spans)


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write_cbz_to_b(read, va):
    old = read("appFw.so", va, 4)
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": old.hex(),
        "new": _cbz_to_b(old).hex(),
    }


def modules(i, read):
    ntsc_cbz = _hex(i, "ntsc_cbz")
    pal_cbz = _hex(i, "pal_cbz")

    ops = [
        _guard(read, 0, 16),
        _guard(read, ntsc_cbz - PRE_LEN, PRE_LEN),
        _guard(read, ntsc_cbz + 4, POST_LEN),
        _guard(read, pal_cbz - PRE_LEN, PRE_LEN),
        _guard(read, pal_cbz + 4, POST_LEN),
        _write_cbz_to_b(read, ntsc_cbz),
        _write_cbz_to_b(read, pal_cbz),
    ]
    return [{"name": i["design"], "kind": "patchset", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
