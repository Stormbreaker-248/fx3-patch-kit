# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Show Sony's electronic level on the Histogram screen of the DISP button too, in the viewfinder and on the rear screen (appFw.so).

The camera application builds the shooting display from a list of parts, one list for the viewfinder and one for the rear screen, and keeps a
table beside each list: a row for each part, a byte for each screen of the DISP button, 1 = shown. The change is one byte in the level's row
of each table. verify() proves the rows from the file: by Sony's own names of the parts, which stand in the file in the order of the rows, and
by the one pointer to each table (views).
"""

import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused

RECIPE = {
    "feature": "histogram-level-overlay",
    "version": 2,
    "build": "c0ce9cc37f30be4fc58cf3cbe1087567",
}

FILES = ["appFw.so"]

LEVEL_COL = 3                          # the screen Histogram; 2 is the screen Level
VIEWS = (                              # the inputs of each view; its list's first part, the level, the histogram
    ("viewfinder", "evf_row", "evf_cols", b"No1008_Background", b"No419_Digitallevel", b"No413_Histogram"),
    ("rear screen", "lcd_row", "lcd_cols", b"No506_MarkerDisplay", b"No242_Digitallevel", b"No236_Histogram"),
)


def _hex(i, key):
    val = i.get(key)
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("inputs.%s must be a 0x... hex string" % key)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("inputs.%s is not valid hex: %s" % (key, e))


def _check_inputs(i):
    want = {"design", "evf_row", "evf_cols", "lcd_row", "lcd_cols"}
    if not isinstance(i, dict) or set(i) != want:
        raise Refused("inputs keys must be exactly %s" % ", ".join(sorted(want)))
    if not isinstance(i["design"], str) or not i["design"]:
        raise Refused("inputs.design must be a non-empty string")
    if i["evf_cols"] not in (4, 5) or isinstance(i["evf_cols"], bool):
        raise Refused("inputs.evf_cols must be 4 or 5")
    if i["lcd_cols"] not in (4, 8) or isinstance(i["lcd_cols"], bool):
        raise Refused("inputs.lcd_cols must be 4 or 8")
    if (i["evf_cols"], i["lcd_cols"]) not in ((4, 4), (5, 8)):
        raise Refused("unsupported (evf_cols, lcd_cols) pair: %r" % ((i["evf_cols"], i["lcd_cols"]),))


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _expected_row(cols):
    return b"\x00\x00\x01\x00" + b"\x01" * (cols - 4)


def _pointers(elf):
    """{address: the places that hold it once the file is loaded}, from the file's own relocations."""
    dyn, tags, out = next(p for p in elf.ph if p[0] == 2), {}, {}
    for k in range(dyn[5] // 16):
        tag, value = struct.unpack_from("<qQ", elf.d, dyn[2] + 16 * k)
        if tag == 0:
            break
        tags.setdefault(tag, value)
    base = elf.off(tags[7])
    for place, info, value in struct.iter_unpack("<QQq", elf.d[base : base + tags[8] // 24 * 24]):
        if info == 0x403:
            out.setdefault(value, []).append(place)
    return out


def views(i, data):
    """Where the two tables and their lists lie: {pointers, views: [{name, names, parts, level, histogram, table, slot}]}. A table ends where
    the next address that a pointer in the file holds begins. Refused if one of Sony's names is not where the row says it is."""
    elf, out = Elf(data["appFw.so"] if isinstance(data, dict) else data), []
    pointers = _pointers(elf)
    for name, row_key, cols_key, first, level, histogram in VIEWS:
        at = elf.d.find(level + b"\0")
        if at < 0 or elf.d.find(level + b"\0", at + 1) >= 0:
            raise Refused("the %s's level is not named once in the file" % name)
        start = elf.d.rfind(b"\0" + first + b"\0", max(0, at - 400), at) + 1
        names = re.match(rb"(?:No[0-9]+_[^\0]*\0)+", elf.d[start : start + 0x10000]) if start else None
        names = names.group()[:-1].split(b"\0") if names else []
        if level not in names or names.count(histogram) != 1:
            raise Refused("the %s's list of parts does not run from %s over the level to the histogram" % (name, first.decode()))
        row, cols = _hex(i, row_key), i[cols_key]
        table = row - names.index(level) * cols
        if len(pointers.get(table, [])) != 1:
            raise Refused("%s (%#x) is not the level's row: no single pointer leads to the start of its table, %#x" % (row_key, row, table))
        end = min((a for a in pointers if a > table), default=elf.seg0_end)
        parts = min(len(names), (end - table) // cols)
        if names.index(histogram) >= parts or set(elf.at(table, parts * cols)) != {0, 1}:
            raise Refused("the %s's table at %#x is not one byte, 0 or 1, for each part and screen" % (name, table))
        shown = elf.at(table + names.index(histogram) * cols, 4)
        if shown != b"\x00\x00\x00\x01":
            raise Refused("of the first four screens the %s's histogram is not on the fourth alone: %s" % (name, shown.hex()))
        out.append({"name": name, "names": [n.decode("latin1") for n in names[:parts]], "parts": parts, "level": names.index(level),
                    "histogram": names.index(histogram), "table": table, "slot": pointers[table][0]})
    return {"pointers": pointers, "views": out}


def verify(i, data):
    _check_inputs(i)
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    spans = [(0, 16, "elf_header")]
    for label, row_key, cols_key in (
        ("evf", "evf_row", "evf_cols"),
        ("lcd", "lcd_row", "lcd_cols"),
    ):
        row = _hex(i, row_key)
        cols = i[cols_key]
        if row < 16 + cols or row + 2 * cols > elf.seg0_end:
            raise Refused("%s_row (%#x) is outside the first load segment" % (label, row))
        got = elf.at(row, cols)
        exp = _expected_row(cols)
        if got != exp:
            raise Refused("%s_row (%#x) reads %s, expected %s" % (label, row, got.hex(), exp.hex()))
        prev_row = elf.at(row - cols, cols)
        next_row = elf.at(row + cols, cols)
        ones = b"\x01" * cols
        if prev_row != ones or next_row != ones:
            raise Refused("%s_row (%#x) neighbouring rows are not all 0x01" % (label, row))
        spans.append((row - cols, 3 * cols, label))

    _non_overlapping(spans)
    views(i, data)


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write_byte(read, va):
    old = read("appFw.so", va, 1)
    if old != b"\x00":
        raise Refused("expected stock byte 00 at %#x, got %s" % (va, old.hex()))
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": old.hex(),
        "new": "01",
    }


def modules(i, read):
    _check_inputs(i)
    evf_row = _hex(i, "evf_row")
    evf_cols = i["evf_cols"]
    lcd_row = _hex(i, "lcd_row")
    lcd_cols = i["lcd_cols"]

    ops = [_guard(read, 0, 16)]
    for row, cols in ((evf_row, evf_cols), (lcd_row, lcd_cols)):
        ops.append(_guard(read, row, LEVEL_COL))
        if cols > LEVEL_COL + 1:
            ops.append(_guard(read, row + LEVEL_COL + 1, cols - LEVEL_COL - 1))
    ops.append(_write_byte(read, evf_row + LEVEL_COL))
    ops.append(_write_byte(read, lcd_row + LEVEL_COL))
    return [{"name": i["design"], "kind": "patchset", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
