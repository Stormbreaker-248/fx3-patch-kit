# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern

"""The brightmag recipe and its finder on a made-up appFw.so with a small rule engine of the same shape (standard library only)."""

import copy
import importlib.util
import struct
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CATALOGUE / "tools"))

import catalib  # noqa: E402

FEATURE = CATALOGUE / "features" / "brightmag"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = load("recipe_brightmag", FEATURE / "recipe.py")
F = load("find_rule_brightmag", FEATURE / "src" / "find_rule.py")
SHUTTER, FLASH = "PRM_setting_still_shutter_type", "PRM_setting_flash_mode"
OPEN = "%s_ON_%s_NOT_DURING_STILL_IMAGE_SHOOTING_EXPOSURE_MODE_STILL"
TEXT, DATA = 0x1000, 0x10000                    # the text segment holds names, actions and code; the data segment the tables


class Made:
    """A file with the engine's tables. `n`: the first of the two higher kinds that bar (6, or 5 as on two bodies); `other_lock`: a second
    rule locks the key while the magnifier is open, as on most bodies; `change(self)`: a fault put in before the file is closed."""

    def __init__(self, n=6, other_lock=True, change=None):
        self.text, self.data, self.rel = bytearray(DATA - TEXT), bytearray(0x4000), {}
        self.t, self.d = 0x100, 0x100
        parameters = {"PRM_FEATURE_MANAGER_camera_parameters": ["A"], R.BRIGHT: ["BRIGHT_MONITORING_STATE_OFF", "BRIGHT_MONITORING_STATE_ON"],
                      R.WITH_FLAG: ["OFF", OPEN % ("", "MAG"), OPEN % ("", "AUTO")], R.MAGNIFIER: ["OFF", OPEN % ("", "MAG"), OPEN % ("", "AUTO")],
                      SHUTTER: ["X", "Y"], FLASH: ["X", "Y"]}
        names = list(parameters) + ["VAL_%s_%s" % (p[4:], v) for p, vs in parameters.items() for v in vs]
        self.id = {s: k for k, s in enumerate(names)}
        table = self.put(b"".join(bytes(8) for _ in names) + bytes(16))
        for k, s in enumerate(names):
            self.point(table + 8 * k, self.string(s))
        ranges, first = b"", len(parameters)
        for vs in parameters.values():
            ranges += struct.pack("<iiI", first, first + len(vs) - 1, 0)
            first += len(vs)
        self.i = {"design": "brightmag_x_v2", "names": hex(table), "ranges": hex(self.word(ranges))}
        self.by_source = self.put(bytes(16 * len(parameters)))
        bright, on = self.id[R.BRIGHT], self.id[R.ON]
        self.actions = [self.word(struct.pack("<BBxxiiBBxxii", 0, 1, on, on, n, 2, bright, bright)) for _ in range(2)]
        self.blocks = [self.block(a, 2) for a in self.actions]
        self.rule = self.rule_of(R.WITH_FLAG, R.BRIGHT, [0] + self.blocks)
        lone = [self.word(struct.pack("<BBxxii", n, 2, bright, bright)) for _ in range(2)]
        self.lone = [(self.block(a, 1), a) for a in lone]
        other = [self.block(self.word(struct.pack("<BBxxii", 1, 1, on, on)), 1)]
        lists = {R.WITH_FLAG: [self.rule], SHUTTER: [self.rule_of(SHUTTER, FLASH, other + [0])], FLASH: [self.rule_of(FLASH, R.BRIGHT, [self.lone[0][0], 0])]}
        if other_lock:
            lists[R.MAGNIFIER] = [self.rule_of(R.MAGNIFIER, R.BRIGHT, [0, self.lone[0][0], self.lone[1][0]])]
        for p, rules in lists.items():
            self.point(self.by_source + 16 * self.id[p], self.pointers(rules))
            self.set(self.by_source + 16 * self.id[p] + 8, struct.pack("<i", len(rules)))
        kinds = self.word(next(k for k, v in R.KINDS.items() if v == (0, n, n + 1)))
        entry = self.table_of(self.rule)
        self.i.update(by_source=hex(self.by_source), kinds=hex(kinds), rule=hex(self.rule),
                      slots=[{"slot": hex(entry + 8 * (k + 1)), "block": hex(b), "actions": hex(a)} for k, (b, a) in enumerate(zip(self.blocks, self.actions))],
                      key_only=None if other_lock else {"block": hex(self.lone[0][0]), "actions": hex(self.lone[0][1])})
        if change:
            change(self)
        self.file = self.close()

    # -- building
    def string(self, s):
        return self.word(s.encode() + b"\0")

    def word(self, b):                                  # in the text segment, 4-byte aligned
        self.t = (self.t + 7) & ~7
        at = TEXT + self.t
        self.text[self.t:self.t + len(b)] = b
        self.t += len(b)
        return at

    def put(self, b):                                   # in the data segment
        self.d = (self.d + 15) & ~15
        at = DATA + self.d
        self.data[self.d:self.d + len(b)] = b
        self.d += len(b)
        return at

    def set(self, at, b):
        area, base = (self.data, DATA) if at >= DATA else (self.text, TEXT)
        area[at - base:at - base + len(b)] = b

    def point(self, at, to):                            # a pointer: in the file, and in its relocations
        self.set(at, struct.pack("<Q", to))
        self.rel[at] = to

    def pointers(self, to):
        at = self.put(bytes(8 * len(to)))
        for k, x in enumerate(to):
            if x:
                self.point(at + 8 * k, x)
        return at

    def block(self, actions, n):
        at = self.put(struct.pack("<Qii", 0, n, 0))
        self.point(at, actions)
        return at

    def rule_of(self, source, target, blocks):
        table = self.pointers(blocks)
        at = self.put(struct.pack("<Qii", 0, self.id[target], self.id[source]))
        self.point(at, table)
        return at

    def table_of(self, rule):
        return self.rel[rule]

    def close(self):
        rela = self.word(b"".join(struct.pack("<QQq", a, 0x403, to) for a, to in sorted(self.rel.items())))
        dyn = self.put(struct.pack("<qQqQqQ", 7, rela, 8, 24 * len(self.rel), 0, 0))
        head = bytearray(TEXT)
        head[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
        struct.pack_into("<HHIQQQIHHHHHH", head, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 3, 0, 0, 0)
        for k, p in enumerate([(1, 5, 0, 0, 0, DATA, DATA, 0x1000), (1, 6, DATA, DATA, DATA, len(self.data), len(self.data), 0x1000), (2, 6, dyn, dyn, dyn, 48, 48, 8)]):
            struct.pack_into("<IIQQQQQQ", head, 0x40 + 56 * k, *p)
        return bytes(head + self.text + self.data)


def of_file(app):
    e = catalib.Elf(app)
    return lambda name, va, n: e.at(va, n)


def of_records(ops):
    known = {(op["file"], int(op["addr"], 16), len(op["bytes"]) // 2): bytes.fromhex(op["bytes"]) for op in ops if op["op"] == "guard"}
    return lambda name, va, n: known[(name, va, n)]


class TestBrightmag(unittest.TestCase):
    def refused(self, made, words, **inputs):
        with self.assertRaises(catalib.Refused) as x:
            R.verify({**made.i, **inputs}, {"appFw.so": made.file})
        self.assertIn(words, str(x.exception))

    def test_takes_the_two_entries_away(self):
        for n in (6, 5):
            m = Made(n)
            R.verify(m.i, {"appFw.so": m.file})
            mods = R.modules(m.i, of_file(m.file))
            self.assertEqual(mods, R.modules(m.i, of_records(mods[0]["ops"])))
            ptr = [o for o in mods[0]["ops"] if o["op"] == "ptr"]
            self.assertEqual([(o["addr"], o["old"], o["new"]) for o in ptr],
                             [(s["slot"], {"file": "appFw.so", "off": s["block"]}, {"off": "0x0"}) for s in m.i["slots"]])
            self.assertEqual({o["op"] for o in mods[0]["ops"]}, {"guard", "ptr"})

    def test_keeps_the_key_locked_where_only_this_rule_locks_it(self):
        m = Made(other_lock=False)
        R.verify(m.i, {"appFw.so": m.file})
        mods = R.modules(m.i, of_file(m.file))
        self.assertEqual(mods, R.modules(m.i, of_records(mods[0]["ops"])))
        self.assertEqual([o["new"] for o in mods[0]["ops"] if o["op"] == "ptr"], [{"file": "appFw.so", "off": hex(m.lone[0][0])}] * 2)
        self.refused(m, "would not be locked", key_only=None)
        self.refused(Made(), "not needed here", key_only=m.i["key_only"])
        self.refused(m, "does not lock the key alone", key_only={"block": hex(m.blocks[0]), "actions": hex(m.actions[0])})

    def test_the_finder_finds_the_same(self):
        for m in (Made(), Made(5), Made(other_lock=False)):
            self.assertEqual(F.find(m.file, "x"), m.i)

    def test_refuses_another_rule_or_other_entries(self):
        m = Made()
        self.refused(m, "is not about Bright Monitoring", rule=hex(next(a for a, to in m.rel.items() if struct.unpack_from("<ii", m.file, a + 8) == (m.id[FLASH], m.id[SHUTTER]))))
        self.refused(m, "the rule bars On in", slots=m.i["slots"][:1])
        self.refused(m, "the entry at", slots=m.i["slots"][::-1])
        wrong = copy.deepcopy(m.i["slots"])
        wrong[0]["block"] = hex(m.blocks[1])
        self.refused(m, "the rule bars On in", slots=wrong)
        wrong = copy.deepcopy(m.i["slots"])
        wrong[0]["actions"] = hex(m.actions[1])
        self.refused(m, "relocations do not write", slots=wrong)
        self.refused(m, "compare of an action's kind", kinds=hex(int(m.i["kinds"], 16) + 4))

    def test_refuses_a_file_that_differs(self):
        self.refused(Made(change=lambda m: m.set(m.blocks[0] + 8, struct.pack("<i", 1))), "holds other actions")
        self.refused(Made(change=lambda m: m.set(m.actions[0] + 12, b"\x01")), "treat the key differently")
        self.refused(Made(change=lambda m: m.set(m.actions[1] + 4, struct.pack("<i", m.id[R.ON] - 1))), "the rule bars On in")
        self.refused(Made(change=lambda m: m.rel.update({int(m.i["slots"][0]["slot"], 16): m.blocks[1]})), "relocations do not write")
        # a second rule about the magnifier that bars On as well: taking this one's entries away would not be enough
        self.refused(Made(change=lambda m: m.set(m.lone[1][1], struct.pack("<BBxxi", 0, 1, m.id[R.ON]))), "bars On too")


if __name__ == "__main__":
    unittest.main()
