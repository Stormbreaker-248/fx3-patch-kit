# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the Noise Reduction and Roll Lock menu's builder and its camera files (standard library only; no firmware file is needed).

The camera files hold the block as it was built, so what a body file says can be looked for in them: the four switches and the roll lock's
five places with Sony's own bytes beside ours, what an earlier step may have left, the labels, the hooks. The rules the builder checks a
camera's own files by are tried on made-up ones."""

import json
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
SRC = CATALOGUE / "features" / "nr-menu" / "src"
sys.path.insert(0, str(SRC))

import nrmenu as N  # noqa: E402

BODIES = sorted((SRC / "bodies").glob("*.toml"))
NO_ROLL = {"ILME-FX2", "ZV-E10M2", "ILME-FX6"}           # the first two's stabiliser code is newer, the FX6's sensor does not move


def cell_of(body, feature="nr-menu"):
    path = CATALOGUE / "cameras" / body["model"] / body["firmware"] / (feature + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


def ops_of(cell):
    return [op for m in cell["target"]["modules"] for op in m["ops"]]


def place(address, old, new, part, lines):
    """One of the block's places in the coprocessor's program, as nr.c reads it; its line is one of `lines`, or none of the program's."""
    line = address & ~63
    return struct.pack("<I4B10s10s", line, address & 63, len(new), part, lines.index(line) if line in lines else N.LEFT, old, new)


def constants(cell):
    """The constant data pages a camera file writes for the block."""
    return b"".join(bytes.fromhex(op["new"]) for op in ops_of(cell) if op["op"] == "write" and op.get("alloc") == "data")


def numbers(b):
    """(the items' leaf numbers, their rows' option numbers) by the body file."""
    rows = N.items(b)[1]
    if "host" in b:
        return [h["leaf"] for h in b["host"]], [h["option0"] + k for h, n in zip(b["host"], rows) for k in range(n)]
    return [b["item"]["data_index"] + k for k in range(len(rows))], [b["item"]["option0"] + k for k in range(sum(rows))]


def spans(ops):
    """The bytes of appFw.so a cell writes: {address: the bytes there}, for writes and pointers."""
    out = {}
    for op in ops:
        if op.get("file") == "appFw.so" and op["op"] in ("write", "ptr"):
            out[int(op["addr"], 16)] = 8 if op["op"] == "ptr" else len(op["new"]) // 2
    return out


class MadeUp:
    """A coprocessor's program and an application of our own, at the addresses the builder asks for."""

    def __init__(self, cp=None, app=None):
        self.cp, self.app = cp or {}, app or {}

    def cp_at(self, va, n):
        return self.cp[va][:n]

    def at(self, va, n):
        return self.app[va][:n]

    def u32(self, va):
        return struct.unpack("<I", self.app[va][:4])[0]


class CameraFiles(unittest.TestCase):
    def test_every_body_file_has_its_camera_file_and_the_other_way_round(self):
        named = {(b["model"], b["firmware"]) for b in map(N.load_body, BODIES)}
        cells = {(p.parts[-3], p.parts[-2]) for p in (CATALOGUE / "cameras").glob("*/*/nr-menu.json")}
        self.assertEqual(named, cells)
        self.assertEqual(len(named), 13)

    def test_designs_and_first_words_are_each_body_s_own(self):
        bodies = [N.load_body(p) for p in BODIES]
        self.assertEqual(len({b["design"] for b in bodies}), len(bodies))
        self.assertEqual(len({b["magic"] for b in bodies}), len(bodies))
        for b in bodies:
            self.assertEqual(cell_of(b)["inputs"]["design"], b["design"])

    def test_the_block_holds_the_places_of_the_body_file_with_the_camera_s_own_bytes(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                konst, roll = constants(cell_of(b)), b.get("roll", {})
                parts = [(b["switch"][p], k) for k, p in enumerate(N.PARTS)] + [(roll[p], len(N.PARTS)) for p in N.ROLL if roll]       # in the order they go in
                lines = list(dict.fromkeys(x["at"] & ~63 for x, _k in parts))
                each = [place(x["at"], bytes.fromhex(x["old"]), bytes.fromhex(x["new"]), k, lines) for x, k in parts]
                each[4:4] = [place(at, bytes([stock]) * n, bytes([left]) * n, part, lines) for at, n, part, stock, left in N.lefts(b)]
                self.assertEqual(konst.count(b"".join(each)), 1)
                for title in N.items(b)[0] + ("Custom",):
                    self.assertEqual(konst.count(b"\0" + title.encode("ascii") + b"\0"), 1, title)

    def test_the_roll_lock_is_on_the_bodies_its_change_was_made_for(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                self.assertEqual("roll" in b, b["model"] not in NO_ROLL)
                self.assertEqual(constants(cell_of(b)).count(N.ROLL_TITLE.encode("ascii")), int("roll" in b))
                self.assertEqual((len(N.items(b)[0]), sum(N.items(b)[1])), (6, 13) if "roll" in b else (5, 11))
                if "roll" in b:
                    at = {n: x["at"] for n, x in b["roll"].items()}
                    self.assertEqual({n: (x["old"], x["new"]) for n, x in b["roll"].items()}, N.ROLL)
                    self.assertEqual({n: at[n] - at["xy_a"] for n in N.ROLL_AT}, N.ROLL_AT)
                    self.assertFalse({a & ~63 for a in at.values()} & {b["switch"][p]["at"] & ~63 for p in N.PARTS})

    def test_the_items_numbers_are_not_the_open_gate_item_s(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                leaves, options = numbers(b)
                item, rows = b["menu"]["appfw"]["item"], b["menu"]["appfw"].get("takeover", {}).get("rows", range(8))
                self.assertEqual((len(set(leaves)), len(set(options))), (len(leaves), len(options)))
                self.assertNotIn(item["data_index"], leaves)
                self.assertFalse(set(options) & set(range(item["option0"], item["option0"] + len(rows))))
                self.assertNotIn(b["item"].get("sep_alias"), options)
                if "host" in b:                          # leaf 806's options are kept free too: a longer Open Gate item may need them
                    self.assertFalse(set(options) & set(range(2397, 2402)))

    def test_the_block_knows_every_item_that_says_the_camera_records(self):
        """The list of Sony's Rec Frame Rate items is the one of the Open Gate menu's body file. When that list gets longer, this block has to be built again."""
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                data = constants(cell_of(b))
                table = b"".join(struct.pack("<II", *x) for x in b["menu"]["appfw"]["rec_frame_rate"]["items"])
                self.assertEqual(data.count(table), 1)
                self.assertLess(struct.unpack_from("<I", data, data.index(table) + len(table))[0], 0x10000)      # the rows' numbers come next, not one more item

    def test_no_byte_is_shared_with_the_open_gate_menu(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                ours, theirs = spans(ops_of(cell_of(b))), spans(ops_of(cell_of(b, "open-gate-menu")))
                self.assertGreaterEqual(len(ours), 2)
                for a, n in ours.items():
                    for x, m in theirs.items():
                        self.assertFalse(a < x + m and x < a + n, "%#x and %#x" % (a, x))

    def test_an_unknown_entry_never_reaches_the_dialog_s_assert(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                d = b["menu"]["appfw"].get("dialog")
                code = [op for op in ops_of(cell_of(b)) if op["op"] == "write" and op.get("file") == "appFw.so"]
                if d is None:                            # the FX6: no such dialog
                    self.assertEqual(code, [])
                    continue
                self.assertEqual([int(op["addr"], 16) for op in code], [d["target_old"]])
                word = int.from_bytes(bytes.fromhex(code[0]["new"]), "little")
                self.assertEqual(word >> 26, 0b000101)   # b, with its distance in instructions
                self.assertEqual(d["target_old"] + 4 * (word & 0x3FFFFFF), d["target_new"])

    def test_only_two_pointers_of_sony_s_are_changed(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                pointers = lambda cell: {int(op["addr"], 16): int(op["old"]["off"], 16) for op in ops_of(cell) if op["op"] == "ptr" and op.get("file") == "appFw.so"}
                got, theirs = pointers(cell_of(b)), pointers(cell_of(b, "open-gate-menu"))
                hook, step = b["hook"]["record"] + b["hook"]["at"], b["menu"]["appfw"]["steps"]["mode"]        # the class of Sony's mode change step:
                self.assertEqual(set(got), {hook, step + 0x18})                                               # ours is the word it is deleted through,
                self.assertEqual(got[hook], b["hook"]["old"])
                self.assertIn(step + 0x20, theirs)                                                            # the Open Gate menu's the one that runs it

    def test_the_block_is_one_page_where_the_code_slot_is_nearly_full(self):
        for path in BODIES:
            b = N.load_body(path)
            code = next(a for a in cell_of(b)["target"]["allocs"] if a["slot"] == "code")
            if b["model"] != "ILME-FX6":
                self.assertEqual(code["bytes"], 4096, path.stem)


class Rules(unittest.TestCase):
    def test_the_digest_of_a_piece_of_code_leaves_its_addresses_out_and_nothing_else(self):
        movw = lambda r, v: struct.pack("<2H", 0xF240 | v >> 12 | (v >> 11 & 1) << 10, (v >> 8 & 7) << 12 | r << 8 | v & 0xFF)
        movt = lambda r, v: struct.pack("<2H", 0xF2C0 | v >> 12 | (v >> 11 & 1) << 10, (v >> 8 & 7) << 12 | r << 8 | v & 0xFF)
        code = lambda v, far=0xF800, r=3, end="7047": movw(r, v & 0xFFFF) + movt(r, v >> 16) + struct.pack("<2H", 0xF000, far) + bytes.fromhex(end)
        want, built = N.shape(code(0x14AE642))
        self.assertEqual(built, [0x14AE642])
        self.assertEqual(N.shape(code(0x0098F7FF, 0xFBCD)), (want, [0x98F7FF]))      # another address, another call
        for other in (code(0x14AE642, r=4), code(0x14AE642, 0xB800), code(0x14AE642, end="00bf")):
            self.assertNotEqual(N.shape(other)[0], want)

    def test_the_roll_lock_s_places_are_refused_where_sony_s_code_is_another(self):
        v, xy, gate = 0x14AE642, 0x2008, 0x4014
        movw = lambda r, x: struct.pack("<2H", 0xF240 | x >> 12 | (x >> 11 & 1) << 10, (x >> 8 & 7) << 12 | r << 8 | x & 0xFF)
        load = lambda r, x: movw(r, x & 0xFFFF) + struct.pack("<2H", 0xF2C0 | x >> 28 | (x >> 27 & 1) << 10, (x >> 24 & 7) << 12 | r << 8 | x >> 16 & 0xFF)
        nops = lambda b, n: b + bytes.fromhex("00bf") * ((n - len(b)) // 2)

        def files(record=v, held=v, tail="00bf"):         # made-up code with the addresses the check looks at, in their order
            getters = nops(b"".join(load(0, record + o) for o in (0, 2, 4, 4)), 52) + bytes.fromhex(tail)
            return MadeUp({xy - 8: getters, gate - 0x14: nops(b"".join(load(1, x) for x in (held, 0x100000, held + 4)), 212)})
        good, at = files(), {"gate": gate, "xy_a": xy, **{n: xy + o for n, o in N.ROLL_AT.items()}}
        want = {n: (back, size, N.shape(good.cp_at((gate if n == "filter" else xy) - back, size))[0]) for n, (back, size, _d) in N.ROLL_SHAPE.items()}
        with self.assertRaises(N.Refused):                # and the camera's own digests are not those of made-up code
            N.check_roll(good, at)
        with mock.patch.dict(N.ROLL_SHAPE, want):
            N.check_roll(good, at)
            for name, f, where in (("another instruction", files(tail="7047"), at), ("a held path that clears something else", files(held=v + 6), at),
                                   ("a place at another distance", good, {**at, "angle_2": xy + 0x2A})):
                with self.subTest(name), self.assertRaises(N.Refused):
                    N.check_roll(f, where)

    def test_a_body_file_names_all_five_places_with_the_change_s_own_bytes_or_none(self):
        self.assertEqual(N.rolls({}, MadeUp(), set()), [])
        roll = {n: {"at": 0x9B54B6 if n == "gate" else 0x9B5FA4 + N.ROLL_AT.get(n, 0), "old": old, "new": new} for n, (old, new) in N.ROLL.items()}
        lines = {x["at"] & ~63: bytearray(64) for x in roll.values()}
        for x in roll.values():
            lines[x["at"] & ~63][x["at"] & 63:(x["at"] & 63) + 2] = bytes.fromhex(x["old"])

        class Lines(MadeUp):
            def cp_at(self, va, n):
                return bytes(self.cp[va & ~63][va & 63:(va & 63) + n])
        with mock.patch.object(N, "check_roll"):
            got = N.rolls({"roll": roll}, Lines(lines), {0x1000})
            self.assertEqual([ln + at for ln, at, _new, _st in got], [x["at"] for x in roll.values()])
            self.assertEqual([new.hex() for _ln, _at, new, _st in got], [x["new"] for x in roll.values()])
            for name, bad, taken in (("four places", {k: x for k, x in roll.items() if k != "xy_b"}, set()), ("other bytes", {**roll, "gate": {**roll["gate"], "new": "00be"}}, set()),
                                     ("not Sony's bytes there", {**roll, "gate": {**roll["gate"], "at": 0x9B54B8}}, set()), ("a switch's line", roll, {0x9B5480})):
                with self.subTest(name), self.assertRaises(N.Refused):
                    N.rolls({"roll": bad}, Lines(lines), taken)

    def test_switches_accept_the_instructions_they_are_for_and_refuse_others(self):
        good = [("temporal", "032a", "0122", {0x1000 - 4: bytes.fromhex("92f8ad20")}), ("luminance", "0229", "0121", {}),
                ("color", "8a5c", "0022", {}), ("high_iso", "515a", "c9b2", {}), ("high_iso", "41f2a801515a", "40f28001c9b2", {})]
        for name, old, new, cp in good:
            N.check_switch(name, bytes.fromhex(old), bytes.fromhex(new), MadeUp(cp), 0x1000)
        for name, old, new, cp in (("temporal", "032a", "0122", {0x1000 - 4: bytes.fromhex("92f8ae20")}),     # another byte was loaded
                                   ("temporal", "042a", "0122", {0x1000 - 4: bytes.fromhex("92f8ad20")}),
                                   ("temporal", "032a", "0022", {0x1000 - 4: bytes.fromhex("92f8ad20")}),
                                   ("luminance", "0329", "0121", {}), ("luminance", "0229", "0221", {}), ("color", "8a5c", "0122", {}),
                                   ("high_iso", "515a", "c9b1", {}), ("high_iso", "41f2a801525a", "40f28001c9b2", {})):
            with self.subTest(name=name, old=old, new=new), self.assertRaises(N.Refused):
                N.check_switch(name, bytes.fromhex(old), bytes.fromhex(new), MadeUp(cp), 0x1000)

    def test_what_an_earlier_step_left_must_lie_in_one_line_and_differ_from_the_camera_s(self):
        entry = {"part": "color", "address": 0x12B4160, "count": 10, "stock": 1, "value": 0}
        self.assertEqual(N.lefts({"left": [entry]}), [(0x12B4160, 10, 2, 1, 0)])
        self.assertEqual(N.lefts({}), [])
        for bad in ({"address": 0x12B4138}, {"value": 1}, {"count": 11}, {"count": 0}, {"part": "chroma"}, {"stock": 256}):
            with self.subTest(bad), self.assertRaises(N.Refused):
                N.lefts({"left": [{**entry, **bad}]})
        with self.assertRaises(N.Refused):
            N.lefts({"left": [entry] * 9})

    def test_the_dialog_s_jump_is_refused_where_the_assert_is_not_what_the_body_file_says(self):
        site, assert_at, page = 0x2100, 0x2040, 0x2080
        d = {"appfw": {"dialog": {"site": site, "target_old": assert_at, "target_new": page}}}
        app = {site: N.ogmenu.b_cond(site, assert_at, 1), assert_at: struct.pack("<I", 0x90019002)}
        self.assertEqual(N.dialog_jump(d, MadeUp(app=app)), (assert_at, app[assert_at], struct.pack("<I", 0x14000010)))
        for bad in ({site: N.ogmenu.b_cond(site, page, 1)}, {assert_at: struct.pack("<I", 0xD503201F)}):
            with self.assertRaises(N.Refused):
                N.dialog_jump(d, MadeUp(app={**app, **bad}))
        self.assertIsNone(N.dialog_jump({"appfw": {}}, MadeUp()))


if __name__ == "__main__":
    unittest.main()
