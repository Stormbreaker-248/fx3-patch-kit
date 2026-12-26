# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
"""Disable the SD card media-rate inhibit checks in appFw.so."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused, a64_bl

RECIPE = {
    "feature": "cardspeed-off",
    "version": 1,
    "build": "7159d176e22861322ea0fb93ea413d31",
}

FILES = ["appFw.so"]

# Inhibit mapper: keeps bit 0x400 -> 1 (mode/setting unavailable), clears
# media-rate inhibit bits 0x800..0x8000 to return 0.
INHIBIT_MAP_HEAD = bytes.fromhex("2100805260015037")  # mov w1, #1; tbnz w0, #0xa, +0x2c
INHIBIT_MAP_OLD  = bytes.fromhex("c100805220017837")  # mov w1, #6; tbnz w0, #0xf, +0x2c
INHIBIT_MAP_NEW  = bytes.fromhex("00008052c0035fd6")  # mov w0, #0; ret
INHIBIT_MAP_TAIL = bytes.fromhex(
    "a1008052e0007037"  # mov w1, #5; tbnz w0, #0xe, +0x1c
    "81008052a0006837"  # mov w1, #4; tbnz w0, #0xd, +0x14
    "6100805260006037"  # mov w1, #3; tbnz w0, #0xc, +0x0c
    "002c4bd301781f53"  # ubfx x0, x0, #0xb, #1; lsl w1, w0, #1
    "e003012ac0035fd6"  # mov w0, w1; ret
)

# Slot wrapper sequence at bl + 8: ldrb w0, [x21, #0xc]; cmp w0, #0; csel w0, wzr, w6, ne
SLOT_OLD = bytes.fromhex("a03240391f000071e013861a")
SLOT_NEW = bytes.fromhex("1f2003d5" * 3)  # nop; nop; nop


def _hex(i, key):
    val = i.get(key)
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("inputs.%s must be a 0x... hex string" % key)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("inputs.%s is not valid hex: %s" % (key, e))


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    inhibit_map = _hex(i, "inhibit_map")
    slot1_bl = _hex(i, "slot1_bl")
    slot2_bl = _hex(i, "slot2_bl")

    for va, size, name in [
        (inhibit_map, 56, "inhibit_map"),
        (slot1_bl, 20, "slot1_bl"),
        (slot2_bl, 20, "slot2_bl"),
    ]:
        if va + size > elf.seg0_end:
            raise Refused("%s (%#x) is outside the first load segment" % (name, va))

    expected_imap = INHIBIT_MAP_HEAD + INHIBIT_MAP_OLD + INHIBIT_MAP_TAIL
    if elf.at(inhibit_map, len(expected_imap)) != expected_imap:
        raise Refused("inhibit_map at %#x does not match expected stock instructions" % inhibit_map)

    for tag, bl in [("slot1_bl", slot1_bl), ("slot2_bl", slot2_bl)]:
        if a64_bl(elf.u32(bl), bl) != inhibit_map:
            raise Refused("%s (%#x) does not BL to inhibit_map (%#x)" % (tag, bl, inhibit_map))
        st = elf.u32(bl + 4)
        if (st & 0xFFC003FF) not in (0xB9000260, 0xB9000280):
            raise Refused("%s + 4 (%#x) is not str w0, [x19|x20, #imm]: %#x" % (tag, bl + 4, st))
        if elf.at(bl + 8, len(SLOT_OLD)) != SLOT_OLD:
            raise Refused("%s + 8 (%#x) does not match ldrb/cmp/csel sequence" % (tag, bl + 8))

    _non_overlapping(
        [
            (inhibit_map, 56, "inhibit_map"),
            (slot1_bl, 20, "slot1_bl"),
            (slot2_bl, 20, "slot2_bl"),
        ]
    )


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write(read, va, new_bytes):
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": read("appFw.so", va, len(new_bytes)).hex(),
        "new": new_bytes.hex(),
    }


def modules(i, read):
    inhibit_map = _hex(i, "inhibit_map")
    slot1_bl = _hex(i, "slot1_bl")
    slot2_bl = _hex(i, "slot2_bl")

    ops = [
        _guard(read, 0, 16),
        _guard(read, inhibit_map, len(INHIBIT_MAP_HEAD)),
        _write(read, inhibit_map + 8, INHIBIT_MAP_NEW),
        _guard(read, inhibit_map + 16, len(INHIBIT_MAP_TAIL)),
    ]

    for bl in (slot1_bl, slot2_bl):
        ops.extend(
            [
                _guard(read, bl, 4),
                _guard(read, bl + 4, 4),
                _write(read, bl + 8, SLOT_NEW),
            ]
        )

    return [{"name": i["design"], "kind": "app-code", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
