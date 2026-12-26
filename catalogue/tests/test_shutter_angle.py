# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The shutter angle's camera files and its page (standard library only, no firmware file).

The card's records: one routine, and the words of Sony's that lead to it, which come last. The page: its table of angles and speeds, worked out here again,
and its table of places, held to the camera files.
What the routine does is another matter: src/emu_shutter.py runs it inside the camera's own program."""

import json
import re
import struct
import tomllib
import unittest
from fractions import Fraction
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1]
FEATURE = CATALOGUE / "features" / "shutter-angle"
PLACES = tomllib.loads((FEATURE / "src" / "places.toml").read_text(encoding="utf-8"))
HAVE_SONYS = {"ILME-FX2", "ILME-FX3", "ILME-FX3A", "ILME-FX30", "ILME-FX6"}             # a shutter angle in the camera's own menu
THIRDS = (4, 5, 6, 8, 10, 13, 15, 20, 25, 30, 40, 50, 60, 80, 100, 125, 160, 200, 250, 320, 400, 500, 640, 800, 1000, 1250, 1600, 2000, 2500, 3200, 4000,
          5000, 6400, 8000)
RATES = {"24p": "23.98", "25p": "25", "30p": "29.97", "50p": "50", "60p": "59.94"}
WAYS = {"movie_rate": (1,), "format": (1,), "sq_rate": (2,), "dci_sq_rate": (1, 2), "rec_rate": (2,)}          # Sony's functions for another frame rate
NO_DCI = {"ILCE-6700/2.00"}                                                             # no XAVC S-I DCI 4K: the last two do not matter there
STR_OFF, STR_MAGIC = 0xB900041F, 0xB9000002                                             # str wzr, [x0, #4]; str w2, [x0]


def target(name):
    return json.loads((CATALOGUE / "cameras" / name / "shutter-angle.json").read_text(encoding="utf-8"))["target"]


def sonys(places):
    """-> the places of Sony's whose instruction leads to the routine: the wheel, C1, the screen, and every way to another frame rate"""
    j, c = places["joins"], places["calls"]
    return [places["functions"]["sony_step"], *(a for v in places["ways"].values() for a in v), *c["call_key"], *c["call_layer"], j["sony_update_draw"] - 8,
            *(j[k] for k in ("sony_text", "sony_view", "sony_live1", "sony_live2", "sony_live3", "sony_belt"))]


def reach(at, word):
    """-> (is it a call, where a B or BL leads), or None for any other instruction."""
    if word >> 26 not in (0x05, 0x25):
        return None
    way = (word & 0x3FFFFFF) - ((word & 0x2000000) << 1)
    return word >> 31 == 1, at + 4 * way


class ShutterAngle(unittest.TestCase):
    def cards(self):
        for name, places in PLACES.items():
            modules = target(name)["modules"]
            self.words = len(sonys(places))
            self.assertEqual([(m["kind"], len(m["ops"]) > self.words) for m in modules], [("app-code", True)], name)
            yield name, places, modules[0]["ops"]

    def split(self, ops):
        """-> guards, the pieces of the routine, the words of Sony's"""
        kinds = [op["op"] for op in ops]
        first = kinds.index("write")
        self.assertEqual(set(kinds[:first]), {"guard"})
        self.assertEqual(set(kinds[first:]), {"write"}, "a guard after a write")
        self.assertTrue(all((op["space"], op["file"]) == ("app", "appFw.so") for op in ops))
        return ops[:first], ops[first:-self.words], ops[-self.words:]

    def routine(self, ops):
        pieces = self.split(ops)[1]
        at = start = int(pieces[0]["addr"], 16)
        for op in pieces:
            self.assertEqual(int(op["addr"], 16), at, "a hole in the routine")
            at += len(op["new"]) // 2
        return start, b"".join(bytes.fromhex(op["new"]) for op in pieces)

    def test_the_cameras(self):
        have = {p.parent.parent.name + "/" + p.parent.name for p in (CATALOGUE / "cameras").glob("*/*/shutter-angle.json")}
        self.assertEqual(have, set(PLACES))
        self.assertFalse({n.split("/")[0] for n in have} & HAVE_SONYS)
        for name, places in PLACES.items():
            ways = list(WAYS)[:3 if name in NO_DCI else 5]
            self.assertEqual(list(places["ways"]), ways, name)
            self.assertTrue(all(len(places["ways"][k]) in WAYS[k] for k in ways), name)
            self.assertEqual("DCI_FORMAT" in places["numbers"], name not in NO_DCI, name)

    def test_the_words_lead_into_the_routine_and_come_last(self):
        for name, places, ops in self.cards():
            start, code = self.routine(ops)
            words = self.split(ops)[2]
            entries = set()
            for op in words:
                at, old, new = int(op["addr"], 16), bytes.fromhex(op["old"]), bytes.fromhex(op["new"])
                self.assertEqual((len(old), len(new), at % 4), (4, 4, 0))
                call, to = reach(at, struct.unpack("<I", new)[0])
                self.assertTrue(start <= to < start + len(code) and to % 4 == 0, "%#x leads to %#x" % (at, to))
                was = reach(at, struct.unpack("<I", old)[0])
                self.assertEqual(call, bool(was and was[0]), "%#x: a call stays a call, everything else a branch" % at)
                entries.add(to)
            self.assertEqual(len(entries), self.words - 1)                              # Sony's layer is asked at two places by one entry
            self.assertEqual(sorted(int(op["addr"], 16) for op in words), sorted(sonys(places)))

    def test_the_routine_stays_in_its_room_and_starts_switched_off(self):
        for name, places, ops in self.cards():
            start, code = self.routine(ops)
            self.assertEqual(start, places["room"][0])
            self.assertLessEqual(start + len(code), places["room"][1])
            word = [w for (w,) in struct.iter_unpack("<I", code)]
            self.assertEqual(word.count(STR_MAGIC), 1)
            self.assertEqual(word[word.index(STR_MAGIC) + 1], STR_OFF)

    def test_nothing_else_on_the_card_uses_its_room_or_its_state(self):
        for name, places, ops in self.cards():
            state = places["state"]
            self.assertFalse([op for op in ops if op["op"] == "write" and int(op["addr"], 16) + len(op["new"]) // 2 > state])
            for path in (CATALOGUE / "cameras" / name).glob("*.json"):
                if path.name == "shutter-angle.json":
                    continue
                for module in json.loads(path.read_text(encoding="utf-8")).get("target", {}).get("modules", ()):
                    for op in module["ops"]:
                        if op.get("space") == "app" and op.get("file") == "appFw.so":
                            at = int(op["addr"], 16)
                            end = at + (len(op.get("new", op.get("bytes", ""))) // 2 if op["op"] in ("write", "guard") else 8)
                            for lo, hi in (places["room"], (state, state + 0x20)):
                                self.assertTrue(end <= lo or at >= hi, "%s: %s uses %#x" % (name, path.name, at))

    def test_the_page_names_the_right_speeds(self):
        rows = re.findall(r"(?m)^\| ([\d.]+°(?:, [\d.]+°)*) \| (.*) \|$", (FEATURE / "README.md").read_text(encoding="utf-8"))
        told = []
        for angles, speeds in rows:
            speeds = [int(re.fullmatch(r"1/(\d+)", s)[1]) for s in speeds.split(" | ")]
            for angle in angles.replace("°", "").split(", "):
                told.append(angle)
                for (rate, exact), speed in zip(RATES.items(), speeds, strict=True):
                    want = 360 * Fraction(exact) / Fraction(angle)                      # 1/want seconds
                    best = min(THIRDS, key=lambda n: max(n / want, want / n))
                    self.assertEqual(speed, best, "%s° at %s" % (angle, rate))
        for name, places, ops in self.cards():
            self.assertEqual([int(Fraction(a) * 1000) for a in told], list(struct.unpack_from("<19I", self.routine(ops)[1])))

    def test_the_page_names_the_right_places(self):
        rows = re.findall(r"(?m)^\| [^|]+ \| `(0x[0-9a-f]+)`, ([\d,]+) bytes \| `(0x[0-9a-f]+)` \| (\d+) \|$", (FEATURE / "README.md").read_text(encoding="utf-8"))
        have = []
        for name, places, ops in self.cards():
            start, code = self.routine(ops)
            have.append((start, len(code), places["state"], self.words))
        self.assertEqual(sorted((int(a, 16), int(n.replace(",", "")), int(s, 16), int(w)) for a, n, s, w in rows), sorted(have))


if __name__ == "__main__":
    unittest.main()
