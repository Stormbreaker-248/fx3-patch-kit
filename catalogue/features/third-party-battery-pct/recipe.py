# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple
"""Third-party battery percentage display in appFw.so (caution popups left stock).

The variants up to pct_2 are words only. pct_3_screens adds a third word and a small block of code in the loader's code slot, so that
the number shows on every screen: its places, checks and records are in src/battery_screens.py, its code in src/battery.c."""

import importlib.util
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused


def _from_src(name):
    """A module of this feature's own src/. Loaded by its path and not with `import`, which would give a second copy of the catalogue in the
    same process (the tests make some) the module of the first."""
    spec = importlib.util.spec_from_file_location("third_party_battery_pct_" + name, Path(__file__).resolve().parent / "src" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


battery_screens = _from_src("battery_screens")

RECIPE = {
    "feature": "third-party-battery-pct",
    "version": 2,
    "build": "05605117fbb232ce35ede73ea614cadb",
}

FILES = ["appFw.so"]

# Strict percentage-only translator profiles. Caution-popup reads are intentionally NOT patched.
VARIANTS = {
    "pct_12": {
        "pct_imms": [0x1A0, 0x48, 0x1A0, 0x48, 0x48, 0xB0, 0x48, 0xB0, 0x48, 0x48, 0x48, 0xB0],
        "pct_ctx_idxs": (0, 2, 4),
    },
    "pct_12_48": {
        # ILCE-1 / ILCE-9M3: same 12-site layout reading #0x48 instead of #0x1a0
        "pct_imms": [0x48, 0x48, 0x48, 0x48, 0x48, 0xB0, 0x48, 0xB0, 0x48, 0x48, 0x48, 0xB0],
        "pct_ctx_idxs": (0, 2, 4),
    },
    "pct_10": {
        # ILCE-6700: 10 translator sites (#0x24 / #0x50)
        "pct_imms": [0x24, 0x24, 0x24, 0x24, 0x24, 0x50, 0x24, 0x50, 0x24, 0x24],
        "pct_ctx_idxs": (0, 2, 4),
    },
    "pct_2": {
        # ILME-FX3 / FX3A / FX30: 2 translator sites (#0x24; no total_amount translator)
        "pct_imms": [0x24, 0x24],
        "pct_ctx_idxs": (0, 1),
    },
    "pct_3_screens": {
        # the same three bodies with the number on every screen: the two sites of pct_2, the site behind the screens that show the
        # percentage as text (#0x30), and the block
        "pct_imms": [0x24, 0x24, 0x30],
        "pct_ctx_idxs": (0, 1, 2),
        "block": battery_screens,
    },
}


def _variant(i):
    name = i.get("variant", "pct_12")
    if name not in VARIANTS:
        raise Refused("unsupported inputs.variant: %r" % (name,))
    return name, VARIANTS[name]


def _hex_val(val, label):
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("%s must be a 0x... hex string" % label)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("%s is not valid hex: %s" % (label, e))


def _hex_list(i, key, expected_len):
    items = i.get(key)
    if not isinstance(items, list) or len(items) != expected_len:
        raise Refused("inputs.%s must be a list of %d hex strings" % (key, expected_len))
    return [_hex_val(x, "%s[%d]" % (key, idx)) for idx, x in enumerate(items)]


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _mov_w_zero(ldrb_bytes):
    w = struct.unpack_from("<I", ldrb_bytes, 0)[0]
    if (w & 0xFFC00000) != 0x39400000 or (w & 0x1F) == 31:
        raise Refused("expected ldrb wD, [xN, #imm], got %#x" % w)
    return struct.pack("<I", 0x52800000 | (w & 0x1F))


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    _vname, v = _variant(i)
    pct_sites = _hex_list(i, "pct_sites", len(v["pct_imms"]))
    spans = [(0, 16, "elf_header")]

    for idx, (va, exp_imm) in enumerate(zip(pct_sites, v["pct_imms"])):
        if va < 16 or va + 4 > elf.seg0_end:
            raise Refused("pct_sites[%d] (%#x) out of range" % (idx, va))
        w = elf.u32(va)
        imm = (w >> 10) & 0xFFF
        if (w & 0xFFC00000) != 0x39400000 or imm != exp_imm or (w & 0x1F) == 31:
            raise Refused("pct_sites[%d] (%#x): expected ldrb wD, [xN, #%#x], got %#x" % (idx, va, exp_imm, w))
        spans.append((va, 4, "pct_%d" % idx))

    for idx in v["pct_ctx_idxs"]:
        spans.append((pct_sites[idx] - 16, 16, "pct_ctx_%d" % idx))

    if "block" in v:
        v["block"].verify(i, data)
        spans += v["block"].spans(i)

    _non_overlapping(spans)


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write_mov_zero(read, va):
    old = read("appFw.so", va, 4)
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": old.hex(),
        "new": _mov_w_zero(old).hex(),
    }


def modules(i, read):
    _vname, v = _variant(i)
    pct_sites = _hex_list(i, "pct_sites", len(v["pct_imms"]))

    ops = [_guard(read, 0, 16)]
    for idx in v["pct_ctx_idxs"]:
        ops.append(_guard(read, pct_sites[idx] - 16, 16))
    guards, block, hooks = v["block"].records(i, read) if "block" in v else ([], [], [])
    ops += guards + block
    for va in pct_sites:
        ops.append(_write_mov_zero(read, va))
    ops += hooks

    return [{"name": i["design"], "kind": "app-code", "ops": ops}]


def target_extra(i):
    """The loader's code slot, for the variant with a block; nothing for the others."""
    _vname, v = _variant(i)
    return v["block"].target_extra(i) if "block" in v else {}


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
