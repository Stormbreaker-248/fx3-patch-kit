# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern
"""Bright Monitoring stays on when the Focus Magnifier opens: two entries of one of Sony's rules.

Sony's rule engine (exclusion::exclusion_manager in appFw.so) reads its rules from tables. One rule asks for the magnifier's state. For two
of its values (the magnifier open, set by hand or by MF Assist, in a stills mode) the rule's table names a block whose actions bar Bright
Monitoring's value "On", and the engine then switches it off. The feature takes that block away: the table's entry becomes 0, "nothing to
do", as it is for the rule's other values. On a body whose block also locks the Bright Monitoring key, and no other rule does, the entry
names a block of Sony's that locks the key alone (key_only), so the key behaves as before.

inputs {design, names, ranges, by_source, kinds, rule, slots: [{slot, block, actions}, ...], key_only: null or {block, actions}}
  names, ranges, by_source   where the engine's tables are: a name per id; the first and last value of each parameter; the rules of each parameter
  kinds                      the engine's own compare that says which kinds of action bar something (6 and 7, on two bodies 5 and 6, and 0)
  rule                       the rule's record {table, target parameter, source parameter}
  slots                      the two table entries, the block each names, and the block's actions
Every one is proved from the file: by the names Sony gives its parameters and values, and by the file's own relocations."""

import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused

RECIPE = {
    "feature": "brightmag",
    "version": 3,
    "build": "98830f2c5ae59a90e8d2a88369e321ac",
}

FILES = ["appFw.so"]
INPUTS = ["design", "names", "ranges", "by_source", "kinds", "rule", "slots", "key_only"]
BRIGHT = "PRM_setting_bright_monitoring_state"
ON = "VAL_setting_bright_monitoring_state_BRIGHT_MONITORING_STATE_ON"
MAGNIFIER = "PRM_HAITA_focus_magnification_mode_still_image_shooting_status_exposure_mode_still_movie_sq"
WITH_FLAG = MAGNIFIER + "_exclusive_focus_mag_during_bright_monitoring"
# ldrb w0, [x1, x0]; sub w1, w0, #N; cmp w0, #0; uxtb w1, w1; ccmp w1, #1, #0, ne; b.hi +0x20: the kinds 0, N and N + 1 bar a value or a parameter
KINDS = {struct.pack("<6I", 0x38606820, 0x51000001 | n << 10, 0x7100001F, 0x53001C21, 0x7A411820, 0x54000108): (0, n, n + 1) for n in (5, 6)}
ACTION, HEX = 12, re.compile(r"0x[0-9a-f]+")


def need(ok, message):
    if not ok:
        raise Refused(message)


def at(v, where):
    need(isinstance(v, str) and HEX.fullmatch(v), "inputs.%s must be a 0x... address in lower case" % where)
    return int(v, 16)


class Tables:
    """The rule engine's tables in appFw.so."""

    def __init__(self, app, i):
        self.e = Elf(app)
        self.names, self.ranges, self.by_source = at(i["names"], "names"), at(i["ranges"], "ranges"), at(i["by_source"], "by_source")
        self.bars = KINDS.get(bytes(self.e.at(at(i["kinds"], "kinds"), 24)))
        need(self.bars, "inputs.kinds: not the engine's compare of an action's kind")
        self.parameters = self.range(0)[0]                                 # the values' ids come after the parameters'
        need(0 < self.parameters < 10000, "inputs.ranges: parameter 0's first value is %d" % self.parameters)
        self._ids = None

    def u64(self, va):
        return struct.unpack("<Q", self.e.at(va, 8))[0]

    def i32(self, va):
        return struct.unpack("<i", self.e.at(va, 4))[0]

    def name(self, i):
        o = self.e.off(self.u64(self.names + 8 * i))
        return self.e.d[o:self.e.d.index(b"\0", o)].decode("ascii", "replace")

    def id(self, name, *otherwise):
        if self._ids is None:
            self._ids = {self.name(p): p for p in range(self.parameters)}
        if name not in self._ids and otherwise:
            return otherwise[0]
        need(name in self._ids, "the engine has no parameter " + name)
        return self._ids[name]

    def range(self, parameter):
        return struct.unpack("<ii", self.e.at(self.ranges + 12 * parameter, 8))

    def values(self, parameter):
        first, last = self.range(parameter)
        return range(first, last + 1) if first >= 0 else range(0)

    def rules(self, source):
        entry = self.by_source + 16 * source
        first = self.u64(entry)
        return [self.u64(first + 8 * k) for k in range(self.i32(entry + 8))] if first else []

    def actions(self, block):
        """[(kind, what kind 'what' is, what)]: what the engine bars, or does otherwise, while the source has the entry's value."""
        first, n = self.u64(block), self.i32(block + 8)
        need(0 < n < 1000, "the block at %#x counts %d actions" % (block, n))
        return [struct.unpack_from("<BBxxi", self.e.at(first + ACTION * k, ACTION)) for k in range(n)]

    def entries(self, rule):
        """{table entry: the block it names} of a rule, one entry per value of its source."""
        table = self.u64(rule)
        return {table + 8 * k: self.u64(table + 8 * k) for k in range(len(self.values(self.i32(rule + 12))))}

    def relocated(self, places):
        """{place: address} for those of `places` that the file's relocations fill with an address inside the file."""
        d, dyn = self.e.d, next(p for p in self.e.ph if p[0] == 2)
        tags = {}
        for k in range(dyn[5] // 16):
            tag, value = struct.unpack_from("<qQ", d, dyn[2] + 16 * k)
            tags.setdefault(tag, value)
        base = self.e.off(tags[7])
        return {o: a for o, info, a in struct.iter_unpack("<QQq", d[base:base + tags[8]]) if o in places and info == 0x403}


def verify(i, data):
    need(isinstance(i, dict) and list(i) == INPUTS, "inputs: keys must be exactly %s, in that order" % ", ".join(INPUTS))
    need(isinstance(i["design"], str) and re.fullmatch(r"brightmag_[a-z0-9]+_v[0-9]+", i["design"]), "inputs.design: brightmag_<body>_v<number>")
    need(isinstance(i["slots"], list) and i["slots"] and all(isinstance(s, dict) and list(s) == ["slot", "block", "actions"] for s in i["slots"]),
         "inputs.slots: each {slot, block, actions}")
    need(i["key_only"] is None or (isinstance(i["key_only"], dict) and list(i["key_only"]) == ["block", "actions"]), "inputs.key_only: null, or {block, actions}")
    t, rule = Tables(data["appFw.so"], i), at(i["rule"], "rule")
    need(t.e.first_is_flat, "appFw.so's first segment is not mapped from the file's start")
    slots = [(at(s["slot"], "slots.slot"), at(s["block"], "slots.block"), at(s["actions"], "slots.actions")) for s in i["slots"]]

    # the rule: about the magnifier, on Bright Monitoring
    bright, source = t.i32(rule + 8), t.i32(rule + 12)
    need(0 <= bright < t.parameters and t.name(bright) == BRIGHT, "the rule at %#x is not about Bright Monitoring" % rule)
    need(0 <= source < t.parameters and t.name(source) in (MAGNIFIER, WITH_FLAG), "the rule at %#x does not ask for the magnifier's state" % rule)
    need(rule in t.rules(source), "the rule at %#x is not in the list of %s" % (rule, t.name(source)))
    on = [v for v in t.values(bright) if t.name(v) == ON]
    need(len(on) == 1, "Bright Monitoring has no single value On")
    on = on[0]

    # its entries that bar On are the two given, each with nothing in it but "On is barred" and the key's action
    want = {}
    for slot, block in t.entries(rule).items():
        if block and any(kind in t.bars and what == on for kind, _, what in t.actions(block)):
            want[slot] = block
            need([(w, what) for _, w, what in t.actions(block)] == [(1, on), (2, bright)], "the block at %#x holds other actions" % block)
    need(want == {s: b for s, b, _ in slots} and len(slots) == len(want) == 2, "the rule bars On in %s" % ", ".join(map(hex, want)))
    for n, (slot, _, _) in enumerate(slots):
        value = t.name(t.values(source)[(slot - t.u64(rule)) // 8])
        need("NOT_DURING_STILL_IMAGE_SHOOTING" in value and "EXPOSURE_MODE_STILL" in value and "_ON_%s_" % ("MAG", "AUTO")[n] in value,
             "the entry at %#x is for %s" % (slot, value))

    # no other rule about the magnifier bars On; is the key locked without this rule's help?
    locked = {s: False for s in range(2)}
    for p in range(t.parameters):
        if "focus_magnif" not in t.name(p):
            continue
        for other in t.rules(p):
            if t.i32(other + 8) != bright or other == rule:
                continue
            for entry, block in t.entries(other).items():
                acts = t.actions(block) if block else []
                need(not any(kind in t.bars and what == on for kind, _, what in acts), "another rule, at %#x, bars On too" % other)
                if any(kind in t.bars and w == 2 and what == bright for kind, w, what in acts):
                    value = t.name(t.values(p)[(entry - t.u64(other)) // 8])
                    for n in range(2):
                        locked[n] |= "_ON_%s_" % ("MAG", "AUTO")[n] in value and "EXPOSURE_MODE_STILL" in value
    locks = [any(kind in t.bars and w == 2 for kind, w, _ in t.actions(b)) for _, b, _ in slots]
    need(all(locks) or not any(locks), "the two blocks treat the key differently")
    need(bool(i["key_only"]) == (locks[0] and not all(locked.values())), "key_only: %s" % ("not needed here" if i["key_only"] else "the key would not be locked any more"))

    # the addresses, as the file's relocations will write them
    blocks = [(b, a) for _, b, a in slots]
    if i["key_only"]:
        block, actions = at(i["key_only"]["block"], "key_only.block"), at(i["key_only"]["actions"], "key_only.actions")
        need([(kind in t.bars, w, what) for kind, w, what in t.actions(block)] == [(True, 2, bright)], "the block at %#x does not lock the key alone" % block)
        blocks.append((block, actions))
    places = {**{s: b for s, b, _ in slots}, **dict(blocks)}
    got = t.relocated(set(places))
    need(got == places, "the file's relocations do not write these addresses: %s" % ", ".join(hex(p) for p in places if got.get(p) != places[p]))


def modules(i, read):
    def guard(va, n):
        return {"op": "guard", "space": "app", "file": "appFw.so", "addr": hex(va), "bytes": read("appFw.so", va, n).hex()}

    key, ops = i["key_only"], [guard(0, 16), guard(at(i["rule"], "rule") + 8, 8)]
    for s in i["slots"]:
        ops += [guard(at(s["block"], "slots.block") + 8, 4), guard(at(s["actions"], "slots.actions"), 2 * ACTION)]
    if key:
        ops += [guard(at(key["block"], "key_only.block") + 8, 4), guard(at(key["actions"], "key_only.actions"), ACTION)]
    for s in i["slots"]:
        ops.append({"op": "ptr", "space": "app", "file": "appFw.so", "addr": s["slot"], "old": {"file": "appFw.so", "off": s["block"]},
                    "new": {"file": "appFw.so", "off": key["block"]} if key else {"off": "0x0"}})
    return [{"name": i["design"], "kind": "patchset", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
