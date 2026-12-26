# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern
"""find_rule.py BODY appFw.so: finds the rule engine's tables and the rule that switches Bright Monitoring off, and prints the recipe's inputs.

BODY is the short name for the design (a7iv, fx2, ...). Nothing here is trusted: the recipe proves every address again. A body whose rules
never bar Bright Monitoring while the magnifier is open is told so. Standard library only; reads the file, writes nothing."""

import importlib.util
import json
import re
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
WORD = re.compile(rb"[A-Za-z_][A-Za-z0-9_]*")


def load_recipe():
    spec = importlib.util.spec_from_file_location("recipe_brightmag_find", Path(__file__).resolve().parents[1] / "recipe.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tables(app, elf, kinds):
    """{names, ranges, by_source, kinds}: the three tables' addresses, and the engine's compare of an action's kind."""
    loads = elf.loads
    data, end = loads[1][3], loads[1][3] + loads[1][5]
    text_end = loads[0][5]

    def u64(va):
        return struct.unpack_from("<Q", app, elf.off(va))[0]

    def word(p):
        if not 0x1000 < p < text_end:
            return None
        m = WORD.match(app, elf.off(p))
        return m.group().decode() if m and app[m.end()] == 0 else None
    # names: the longest run of pointers to names that holds this one
    first = app.index(b"\0PRM_FEATURE_MANAGER_camera_parameters\0") + 1
    best = (0, 0)
    for m in re.finditer(re.escape(struct.pack("<Q", first)), app[loads[1][2]:loads[1][2] + loads[1][5]]):
        va = data + m.start()
        if va % 8:
            continue
        lo = hi = va
        while lo - 8 >= data and (word(u64(lo - 8)) or "").startswith("PRM_"):
            lo -= 8
        while hi < end and word(u64(hi)):
            hi += 8
        best = max(best, (hi - lo, lo))
    size, names = best
    ids = {}
    for k in range(size // 8):
        ids.setdefault(word(u64(names + 8 * k)), k)
    value0 = next(k for n, k in ids.items() if n.startswith("VAL_"))
    # ranges: {first value, last value, a byte} per parameter, rising
    best = (0, 0)
    for m in re.finditer(re.escape(struct.pack("<i", value0)), app):
        o, prev, n = m.start(), -1, 0
        if o % 4 or o + 12 * value0 > len(app):
            continue
        while n < value0:
            a, b, how = struct.unpack_from("<iiI", app, o + 12 * n)
            if how > 1 or not (a == -1 or (a == prev + 1 and b >= a) or prev == -1):
                break
            prev, n = max(prev, b), n + 1
        if n > best[0]:
            seg = next(p for p in loads if p[2] <= o < p[2] + p[5])
            best = (n, o - seg[2] + seg[3])
    ranges = best[1]
    # the rules of each parameter: {list, count}; each rule in a list names its parameter at +12
    probe = [ids["PRM_setting_still_shutter_type"], ids["PRM_setting_flash_mode"]]

    def fits(x, p):
        o = elf.off(x + 16 * p) if x + 16 * p + 16 <= end else None
        if o is None:
            return False
        lst, n = struct.unpack_from("<Qi", app, o)
        if not (data <= lst < end and 0 < n < 3000):
            return False
        rule = u64(lst)
        return data <= rule < end - 16 and struct.unpack_from("<i", app, elf.off(rule) + 12)[0] == p
    by_source = next(x for x in range((data + 7) & ~7, end, 8) if fits(x, probe[0]) and fits(x, probe[1]))
    compare = [elf.loads[0][3] + m.start() - loads[0][2] for k in kinds for m in re.finditer(re.escape(k), app[:loads[0][2] + loads[0][5]]) if m.start() % 4 == 0]
    if len(compare) != 1:
        raise SystemExit("%d places compare an action's kind, one expected" % len(compare))
    return {"names": hex(names), "ranges": hex(ranges), "by_source": hex(by_source), "kinds": hex(compare[0])}


def find(app, body="x"):
    r = load_recipe()
    i = {"design": "brightmag_%s_v2" % body, **tables(app, r.Elf(app), r.KINDS), "rule": None, "slots": [], "key_only": None}
    t = r.Tables(app, i)
    bright = t.id(r.BRIGHT)
    on = next(v for v in t.values(bright) if t.name(v) == r.ON)
    locked, mine, lone = False, [], None
    for p in range(t.parameters):
        about = "focus_magnif" in t.name(p)
        for rule in t.rules(p):
            if t.i32(rule + 8) != bright or not t.values(p):
                continue
            for slot, block in t.entries(rule).items():
                acts = t.actions(block) if block else []
                if about and any(k in t.bars and what == on for k, _, what in acts):
                    mine.append((rule, slot, block, any(k in t.bars and w == 2 for k, w, _ in acts)))
                elif len(acts) == 1 and acts[0][0] in t.bars and acts[0][1:] == (2, bright):
                    locked |= about and "EXPOSURE_MODE_STILL" in t.name(t.values(p)[(slot - t.u64(rule)) // 8])
                    lone = min(lone or block, block)
    if not mine:
        return i
    i["rule"] = hex(mine[0][0])
    i["slots"] = [{"slot": hex(s), "block": hex(b), "actions": hex(t.u64(b))} for _, s, b, _ in mine]
    if mine[0][3] and not locked:
        i["key_only"] = {"block": hex(lone), "actions": hex(t.u64(lone))}
    return i


if __name__ == "__main__":
    inputs = find(Path(sys.argv[2]).read_bytes(), sys.argv[1])
    print(json.dumps(inputs, indent=1) if inputs["rule"] else "no rule about the magnifier bars Bright Monitoring here: nothing to change")
