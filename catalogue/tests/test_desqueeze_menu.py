# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the De-Squeeze Display menu's builder and the camera files made with it (standard library only; no firmware file is needed).

The camera files hold the block as it was built, so what a body file says can be looked for in them: the bytes of every choice, the nine rows,
the labels, and that nothing of it can be saved by the camera. The rules the builder checks a camera's own files by are tried on a made-up
camera. (The bodies whose records came from the USB kits' designs have no body file; test_records.py and test_shared_bytes.py are about all.)"""

import hashlib
import json
import struct
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
SRC = CATALOGUE / "features" / "desqueeze-menu" / "src"
NR = CATALOGUE / "features" / "nr-menu" / "src"
sys.path[:0] = [str(SRC), str(NR)]

import dsqmenu as D  # noqa: E402
import nrmenu  # noqa: E402

BODIES = sorted((SRC / "bodies").glob("*.toml"))
N = len(D.CHOICES)


def cell_of(body, feature="desqueeze-menu"):
    path = CATALOGUE / "cameras" / body["model"] / body["firmware"] / (feature + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


def ops_of(cell):
    return [op for m in cell["target"]["modules"] for op in m["ops"]]


def slot(cell, name):
    """The bytes a cell writes into one of its own places in the loader's slots."""
    out = {}
    for op in ops_of(cell):
        if op["op"] == "write" and op.get("alloc") == name:
            out.update({int(op["addr"], 16) + k: x for k, x in enumerate(bytes.fromhex(op["new"]))})
    return bytes(out.get(k, 0) for k in range(max(out) + 1))


def in_app(cell, *kinds):
    """The records of these kinds in appFw.so: [(address, record)], in the cell's order."""
    return [(int(op["addr"], 16), op) for op in ops_of(cell) if op.get("file") == "appFw.so" and op["op"] in kinds]


def rows_of(cell, lay):
    """{option number: where Sony's record of that row is}, by the guards on the rows' records."""
    return {struct.unpack("<I", bytes.fromhex(op["bytes"])[:4])[0]: va for va, op in in_app(cell, "guard") if len(op["bytes"]) // 2 == lay["text_at"]}


def undone(module):
    """The records of a module whose place holds something else once all of them are applied, by number: a second look of the loader finds neither
    their old nor their new bytes there, and refuses the module (loader/core/interp.c)."""
    left, wrote = {}, []
    for i, op in enumerate(module["ops"]):
        if op["op"] in ("write", "ptr") and not op.get("check"):
            new = bytes.fromhex(op["new"]) if op["op"] == "write" else [(i, k) for k in range(8)]          # a pointer's bytes are like no others
            at = [(op["space"], op.get("file"), op.get("alloc"), int(op["addr"], 16) + k) for k in range(len(new))]
            wrote.append((i, at, new))
            left.update(zip(at, new))
    return [i for i, at, new in wrote if any(left[a] != x for a, x in zip(at, new))]


class MadeUpCoprocessor:
    """The two functions, with Sony's constants at the places dsqmenu.py names and zeros elsewhere, and the three tables of a body."""

    def __init__(self, body):
        c = body["coprocessor"]
        fit, ratio = bytearray(D.FIT_LEN), bytearray(D.RATIO_LEN)
        for f, at, was in ((fit, 0x04, "01d10020"), (fit, 0x4A, "03"), (fit, 0x50, "0300000003000000"), (fit, 0x68, "030000000000000002000000"),
                           (ratio, 0x17, "03"), (ratio, 0x34, "4ff0090e08bf1020"), (ratio, 0x46, "4ff0870e4ff48070")):
            f[at:at + len(bytes.fromhex(was))] = bytes.fromhex(was)
        table = b"".join(struct.pack("<4H", *r) for s in D.SCREENS for r in D.FRAMES[s][:c["shapes"]])
        self.parts = {c["fit"]: fit, c["ratio"]: ratio, **{t: bytearray(table) for t in c["frames"]}}
        self.known = mock.patch.multiple(D, FIT_SHA=hashlib.sha256(fit).hexdigest(), RATIO_SHA=hashlib.sha256(ratio).hexdigest())

    def cp_at(self, va, n):
        out = bytearray(n)
        for at, b in self.parts.items():
            for k in range(max(at, va), min(at + len(b), va + n)):
                out[k - va] = b[k - at]
        return bytes(out)


class MadeUpCamera:
    """The records of an appFw.so the builder looks at, at the body file's own addresses: the hidden item, the hidden one the other rows come
    from, the item before ours, their rows, Sony's indexes, the calls, the table of saved numbers. Everything else reads as ff."""
    LEAF, DONOR, BEFORE, OWN, LENT = 0x100000, 0x101000, 0x102000, 0x110000, 0x120000

    def __init__(self, body):
        self.b, self.rel = {}, {}
        it, lay, a = body["item"], D.ogmenu.LAYOUTS[body["menu"]["appfw"]["layout"]], body["menu"]["appfw"]
        sh, rb = lay["shift"], lay["row_bytes"]
        self.flag = {name: leaf + 0x2C + 2 * a["column"] for name, leaf in (("ours", self.LEAF), ("donor", self.DONOR), ("before", self.BEFORE))}
        for k, (no, at) in enumerate(((it["leaf"], self.LEAF), (it["donor"], self.DONOR), (it["before"][0], self.BEFORE))):
            self.put(it["leaf_index"][0] + 16 * k, "<I", no)
            self.rel[it["leaf_index"][0] + 16 * k + 8] = at
        for name in self.flag:
            self.put(self.flag[name], "<H", name == "before")
        lent = [x for x in it["rows"] if x in range(min(it["rows"][-3:]) - 6, max(it["rows"][-3:]) + 7)]           # the last rows are the other item's
        own = [x for x in it["rows"] if x not in lent]
        self.row = {**{x: self.OWN + rb * k for k, x in enumerate(own)}, **{x: self.LENT + rb * k for k, x in enumerate(lent)}}
        self.item_of = {}
        for k, (x, at) in enumerate(self.row.items()):
            self.put(it["option_index"][0] + 16 * k, "<I", x)
            self.rel[it["option_index"][0] + 16 * k + 8] = at
            self.item_of[x] = it["option_items"] + 8 * k + 4
            self.put(it["option_items"] + 8 * k, "<II", x, it["menu_id"] if x in own else it["donor_menu_id"])
            self.put(at, "<II", x, x)
            self.rel.update({at + o: 0x130000 for o in lay["row_ptrs"]})
        self.rel[self.LEAF + 0x58 + sh], self.rel[self.DONOR + 0x58 + sh] = self.OWN, self.LENT
        self.put(self.LEAF + lay["leaf_count_at"], "<I", len(own))
        self.put(self.DONOR + lay["leaf_count_at"], "<I", len(lent))
        self.rel[self.LEAF + 0x70 + sh] = a["page_vis_old"]
        self.put(a["page_vis_old"], "<II", 0x52800020, 0xD65F03C0)                                                       # mov w0, #1; ret
        self.put(it["mymenu_return"] - 0x20, "<10I", 0x7100085F, 0, 0, 0, 0, 0xF9400660, 0xF9400000 | (0x70 + sh) // 8 << 10, 0xD63F0000, 0x53001C00, 0)
        self.put(it["layout_request"] + 0x18, "<I", 0x52800421)                                                          # mov w1, #0x21
        (pairs, n), codes = it["saved_items"], it["saved_codes"]
        self.b.update({pairs + k: x for k, x in enumerate(struct.pack("<%dI" % (2 * n), *(v for k in range(n) for v in (k + 3, k))))})
        self.b.update({codes + k: x for k, x in enumerate(struct.pack("<%dI" % n, *(k + 3 for k in range(n))))})

    def put(self, va, fmt, *v):
        self.b.update({va + k: x for k, x in enumerate(struct.pack(fmt, *v))})

    def at(self, va, n):
        return bytes(self.b.get(va + k, 0xFF) for k in range(n))

    def u16(self, va):
        return struct.unpack("<H", self.at(va, 2))[0]

    def u32(self, va):
        return struct.unpack("<I", self.at(va, 4))[0]


def with_gate(path):
    """A body file, and what the builder reads out of the Open Gate item's camera file for it."""
    b = D.load_body(path)
    files = MadeUpCoprocessor(b)
    with files.known:
        return b, D.check_gate(b, D.coprocessor(b, files), D.open_gate_blocks(b))


def made_up_labels(states):
    return ["Open Gate"] + ["state %d" % n for n in range(1, states + 1)] + ["Open Gate: go to stills"]


def made_up_item(states, own=struct.pack("<HH", 3840, 2160), guards=((8, 0), (4, 8)), more=b""):
    """(code, tables, the output size's place) of an Open Gate block made up here as its builder lays them out: three places of 20, 4 and 600
    bytes, the second the output size. states: for each state but Off its runs, [(where, bytes)]."""
    even = lambda x: x + bytes(-len(x) % 8)
    seven = lambda v: bytes([v & 127 | 128]) + seven(v >> 7) if v > 127 else bytes([v])
    streams, starts = b"", [0, 0]
    for runs in states:
        end = 0
        for at, new in runs:
            streams, end = streams + seven(at - end) + seven(len(new)) + new, at + len(new)
        starts.append(len(streams))
    spans = b"".join(struct.pack("<IHBB", at, n, 0, 1) for at, n in ((0x200000, 20), (0x300000, 4), (0x400000, 600)))
    labels = b"".join(x.encode("ascii").ljust(28, b"\0") for x in made_up_labels(len(states)))
    tables = even(spans) + even(bytes(range(20)) + own + bytes(600)) + even(streams) + b"".join(struct.pack("<IBBH", 0x500000, n, 0, at) for n, at in guards) + \
        even(bytes(sum(n for n, _at in guards))) + more + labels
    return b"\1\2\3\4" * 5 + struct.pack("<%dI" % len(starts), *starts) + b"\5\6\7\x08" * 5, tables, 0x300000


class CameraFiles(unittest.TestCase):
    def test_every_body_file_has_its_camera_file_and_the_other_way_round(self):
        named = {(b["model"], b["firmware"]) for b in map(D.load_body, BODIES)}
        cells = {(p.parts[-3], p.parts[-2]): json.loads(p.read_text(encoding="utf-8")) for p in (CATALOGUE / "cameras").glob("*/*/desqueeze-menu.json")}
        self.assertEqual(named, {k for k, c in cells.items() if c["inputs"]["from"].startswith(D.FEATURE)})
        self.assertEqual(named, {("ILCE-7CR", "2.01"), ("ILCE-7SM3", "5.01"), ("ILCE-6700", "2.00")})
        designs = [c["inputs"]["design"] for c in cells.values()]
        self.assertEqual(len(set(designs)), len(designs))

    def test_the_camera_file_says_what_the_body_file_says(self):
        bodies = [D.load_body(p) for p in BODIES]
        self.assertEqual(len({b["magic"] for b in bodies}), len(bodies))
        for b in bodies:
            with self.subTest(b["design"]):
                cell = cell_of(b)
                self.assertEqual((cell["inputs"]["design"], cell["inputs"]["design_build"], cell["inputs"]["note"]), (b["design"], b["design_build"], b["note"]))
                self.assertEqual(struct.unpack_from("<II", slot(cell, "code")), (b["magic"], 1))
                self.assertEqual({a["name"]: a["bytes"] for a in cell["target"]["allocs"]}, {"code": 8192, "data": 4096})
                self.assertEqual([m["name"] for m in cell["target"]["modules"]], [b["design"]])      # one module, for NTSC and PAL alike

    def test_the_block_holds_the_bytes_of_every_choice(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = D.load_body(path)
                files = MadeUpCoprocessor(b)
                with files.known:
                    places = D.coprocessor(b, files)                                                 # it checks the Open Gate menu's block here too
                _lines, cut, _names = D.lines_of(b, files, places)
                code = slot(cell_of(b), "code")
                for group, count in ((0, N + 1), (1, N)):
                    table = b"".join(s[t] for t in range(count) for _l, _a, _n, g, s in cut if g == group)
                    self.assertEqual(code.count(table), 1)
                # the fractions read back from Sony's instructions: mov.w lr, #height; ... #width
                for name, own in (("B", 2), ("SK", 1)):
                    states = next(s for nm, _o, _g, _at, s in places if nm == name)
                    self.assertEqual([Fraction(s[2], s[6]) for s in states[own:]], [Fraction(*r) for _t, r in D.CHOICES[1:]])

    def test_the_block_knows_every_item_that_says_the_camera_records(self):
        """The list of Sony's Rec Frame Rate items is the one of the Open Gate menu's body file. When that list gets longer, this block has to be built again."""
        for path in BODIES:
            b = D.load_body(path)
            table = b"".join(struct.pack("<II", *x) for x in b["menu"]["appfw"]["rec_frame_rate"]["items"])
            self.assertEqual(slot(cell_of(b), "code").count(table), 1, path.stem)

    def test_the_labels_sony_has_no_text_for_are_in_the_block(self):
        for path in BODIES:
            b = D.load_body(path)
            code = slot(cell_of(b), "code")
            for (label, _r), text in zip(D.CHOICES, b["item"]["texts"]):
                self.assertEqual(code.count(b"\0" + label.encode("ascii") + b"\0"), 0 if text else 1, "%s %s" % (path.stem, label))

    def test_the_noise_reduction_menu_has_none_of_our_lines(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b, other = D.load_body(path), nrmenu.load_body(NR / "bodies" / path.name)
                files = MadeUpCoprocessor(b)
                with files.known:
                    ours = {ln for ln, _b, _k in D.lines_of(b, files, D.coprocessor(b, files))[0]}
                theirs = {s["at"] & ~63 for s in other["switch"].values()} | {at & ~63 for at, *_ in nrmenu.lefts(other)}
                self.assertFalse(ours & theirs)

    def test_the_three_menus_use_numbers_of_their_own(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = D.load_body(path)
                gate, noise = b["menu"]["appfw"]["item"], nrmenu.load_body(NR / "bodies" / path.name)["item"]
                items, options = b["item"]["leaf_index"][1], b["item"]["option_index"][1]
                self.assertTrue(all(x < options for x in b["item"]["rows"]) and max(b["item"]["leaf"], b["item"]["donor"], b["item"]["menu_id"]) < items)
                self.assertTrue(options <= gate["option0"] < noise["option0"] and items <= gate["data_index"] < noise["data_index"])


class NothingIsSaved(unittest.TestCase):
    """The camera must never keep a value its own menu could not have saved."""

    def test_the_item_and_its_rows_carry_the_number_for_no_setting(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b, cell = D.load_body(path), cell_of(D.load_body(path))
                lay, none = D.ogmenu.LAYOUTS[b["menu"]["appfw"]["layout"]], b["menu"]["appfw"]["item"]["no_setting"]
                rb, at, rows = lay["row_bytes"], lay.get("value_at", 0x34), slot(cell, "data")[D.ROWS_AT:]
                self.assertEqual(len(rows), rb * N)
                writes = dict((va, bytes.fromhex(op["new"])) for va, op in in_app(cell, "write"))
                after = lambda va, n: next(new[va - w:va - w + n] for w, new in writes.items() if w <= va and va + n <= w + len(new))
                guards = rows_of(cell, lay)
                for k, option in enumerate(b["item"]["rows"]):
                    self.assertEqual(struct.unpack_from("<I", rows, rb * k)[0], option)               # the list the item points at: value k, no setting
                    self.assertEqual(struct.unpack_from("<II", rows, rb * k + at), (k, none))
                    self.assertEqual(after(guards[option] + at + 4, 4), struct.pack("<I", none))       # and Sony's own record of that row
                self.assertIn(struct.pack("<I", none), [new for new in writes.values() if len(new) == 4])  # the item itself

    def test_the_item_s_number_is_saved_as_that_of_the_item_before_it(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b, cell = D.load_body(path), cell_of(D.load_body(path))
                it = b["item"]
                ours, before = it["saved_codes"] + 4 * it["menu_id"], it["saved_codes"] + 4 * it["before"][1]
                write, guard = dict(in_app(cell, "write"))[ours], dict(in_app(cell, "guard"))[before]
                self.assertEqual(write["new"], guard["bytes"])
                self.assertNotEqual(write["new"], write["old"])

    def test_the_item_is_shown_last(self):
        for path in BODIES:
            with self.subTest(path.stem):
                cell = cell_of(D.load_body(path))
                ops = [op for op in ops_of(cell) if op["op"] != "guard"]
                self.assertEqual((ops[-1]["op"], ops[-1]["new"]), ("write", struct.pack("<I", N).hex()))  # its count of rows, after everything else
                self.assertEqual((ops[-2]["op"], ops[-2]["new"]), ("write", "0100"))                       # its column
                block = max(k for k, op in enumerate(ops) if op.get("alloc"))
                self.assertLess(block, min(k for k, op in enumerate(ops) if op["op"] == "ptr" and op.get("file") == "appFw.so"))


class ASecondLook(unittest.TestCase):
    """The loader can look at the same card twice in one battery session, for example when a try from the computer follows a start from the card."""

    def test_every_record_is_found_done(self):
        cells = sorted(CATALOGUE.glob("cameras/*/*/desqueeze-menu.json"))
        self.assertGreaterEqual(len(cells), len(BODIES))
        for path in cells:
            for m in json.loads(path.read_text(encoding="utf-8"))["target"]["modules"]:
                with self.subTest(path.parent.parent.name, module=m["name"]):
                    self.assertEqual(undone(m), [])

    def test_rows_written_over_their_pointers_would_not_be(self):
        found = 0
        for path in BODIES:
            b = D.load_body(path)
            cell = cell_of(b)
            m = cell["target"]["modules"][0]
            own = [k for k, op in enumerate(m["ops"]) if op.get("alloc") == "data"]
            pointers = [m["ops"][k] for k in own if m["ops"][k]["op"] == "ptr"]
            if not pointers:                                                     # the A7S III's rows hold none
                continue
            rows = slot(cell, "data")[D.ROWS_AT:]
            whole = dict(m["ops"][own[0]], addr=hex(D.ROWS_AT), old=bytes(len(rows)).hex(), new=rows.hex())
            with self.subTest(path.stem):
                self.assertEqual(undone({"ops": m["ops"][:own[0]] + [whole] + pointers + m["ops"][own[-1] + 1:]}), [own[0]])
                found += 1
        self.assertEqual(found, 2)

    def test_no_record_lies_on_a_text_that_the_block_changes(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b, cell = D.load_body(path), cell_of(D.load_body(path))
                lay = D.ogmenu.LAYOUTS[b["menu"]["appfw"]["layout"]]
                sony, texts, option = rows_of(cell, lay), (lay["text_at"], lay["help_at"]), b["item"]["rows"]
                labels = [k for k in range(N) if not b["item"]["texts"][k]]
                self.assertGreaterEqual(len(labels), 4)
                held = {(op.get("alloc"), int(op["addr"], 16) + i) for op in ops_of(cell) if op["op"] in ("guard", "write", "ptr")
                        for i in range(8 if op["op"] == "ptr" else len(op.get("bytes") or op["new"]) // 2)}
                for k in range(N):
                    for o in texts:                      # in our list, and in Sony's record of the row
                        self.assertEqual({("data", D.ROWS_AT + lay["row_bytes"] * k + o + i) in held for i in range(4)}, {k not in labels}, "row %d" % k)
                        if k in labels:
                            self.assertFalse(any((None, sony[option[k]] + o + i) in held for i in range(4)), "row %d" % k)


class Rules(unittest.TestCase):
    def test_the_choices_are_what_their_names_say(self):
        squeeze = [Fraction(4, 3), Fraction(3, 2), Fraction(8, 5), Fraction(17, 10)]
        self.assertEqual([Fraction(*r) for _t, r in D.CHOICES[1:5]], [Fraction(2, 3) / s for s in squeeze])    # a 3:2 picture made wider,
        self.assertEqual([Fraction(*r) for _t, r in D.CHOICES[5:]], [Fraction(2, 3) * s for s in squeeze])     # or higher, with the camera on its side
        for (label, r) in D.CHOICES[1:5]:
            self.assertLess(abs(float(label.split(":")[0]) - r[1] / r[0]), 0.011)

    def test_where_a_picture_lies_is_worked_out_as_sony_s_tables_have_it(self):
        for screen in D.SCREENS:                                                                         # Sony's numbers are rounded to 2 or 4
            for r, p in (((9, 16), D.P169), ((135, 256), D.P179)) + ((((2, 3), D.P32),) if screen != "rear 4:3" else ()):
                self.assertTrue(all(abs(a - x) <= 2 for a, x in zip(D.rect(screen, r), D.FRAMES[screen][p])), "%s %s" % (screen, r))
        for screen in D.SHAPE:
            for _t, r in D.CHOICES[1:]:
                x, y, w, h = D.rect(screen, r)
                self.assertTrue((w == 640) != (h == 480) and abs(2 * x + w - 640) <= 1 and abs(2 * y + h - 480) <= 1)
                self.assertEqual(D.fit_of(r), D.WIDE if w == 640 else D.HIGH)
        with self.assertRaises(D.Refused):
            D.fit_of((3, 5))                                                                             # wide on a 3:2 screen, high on HDMI's 16:9

    def test_a_coprocessor_that_is_not_the_one_the_body_file_is_for_is_refused(self):
        for path in BODIES:
            b = D.load_body(path)
            c = b["coprocessor"]
            with self.subTest(path.stem), self.assertRaises(D.Refused):                                  # made up: not Sony's functions
                D.coprocessor(b, MadeUpCoprocessor(b))
            for at, k in ((c["fit"], 0x50), (c["ratio"], 0x34), (c["frames"][0], 0), (c["frames"][-1], 8 * c["shapes"] * 3 - 1)):
                files = MadeUpCoprocessor(b)
                files.parts[at][k] ^= 1
                with self.subTest(path.stem, at=hex(at)), files.known, self.assertRaises(D.Refused):
                    D.coprocessor(b, files)

    def test_the_block_knows_every_output_size_of_the_open_gate_item(self):
        sizes = {"ILCE-7CR": [(3840, 2560)], "ILCE-7SM3": [(3840, 2560), (4224, 2816)], "ILCE-6700": [(3840, 2560), (5760, 3840)]}
        for path in BODIES:
            with self.subTest(path.stem):
                b, gate = with_gate(path)
                self.assertEqual({fam: g["sizes"] for fam, g in gate.items()}, {"ntsc": sizes[b["model"]], "pal": sizes[b["model"]]})
                table = struct.pack("<%dI" % (1 + len(sizes[b["model"]])), *(h << 16 | w for w, h in [(3840, 2160)] + sizes[b["model"]]))
                self.assertEqual(slot(cell_of(b), "code").count(table), 1)
                wide = {fam: [s["label"] for s in f["states"] if s.get("shape") == "16:9"] for fam, f in b["menu"]["families"].items()}     # Sony's own size: not in the table
                self.assertEqual(wide, {"ntsc": ["HD from 6K (60p)"], "pal": ["HD from 6K (50p)"]} if b["model"] == "ILCE-6700" else {"ntsc": [], "pal": []})

    def test_an_open_gate_block_that_goes_by_other_words_is_refused(self):
        for path in BODIES:
            b, gate = with_gate(path)
            files, blocks = MadeUpCoprocessor(b), D.open_gate_blocks(b)
            with files.known:
                places = D.coprocessor(b, files)
            self.assertEqual(D.check_gate(b, places, blocks), gate)
            code, tables = blocks["pal"]
            record = struct.pack("<IHBB", b["coprocessor"]["outsize"], 4, D.ogmenu.A_CP, D.ogmenu.L16)
            word, last = (struct.pack("<I4s4s", *gate["pal"]["screen"][k]) for k in (0, -1))
            other = lambda old, new: tables[:tables.index(old)] + new + tables[tables.index(old) + len(old):]
            bad = {
                "no block": {},
                "no block for PAL": {"ntsc": blocks["ntsc"]},
                "the output size is elsewhere": other(record, struct.pack("<I", b["coprocessor"]["outsize"] + 4) + record[4:]),
                "the output size is there twice": other(record, record) + record,
                "a rear screen word is elsewhere": other(word, struct.pack("<I", 0x123456) + word[4:]),
                "a rear screen word has other bytes": other(last, last[:8] + bytes(4)),
                "a rear screen word more": other(last, last + struct.pack("<I4s4s", 0x123450, b"abcd", b"efgh")),
                "another label": other(b"Open Gate\0", b"Open Door\0"),
                "a state less": other(b["menu"]["families"]["pal"]["states"][1]["label"].encode("ascii"), b"4K"),
                "a guard is cut off": tables[:-D.ogmenu.LAYOUTS[b["menu"]["appfw"]["layout"]]["row_bytes"]],
            }
            for text, change in bad.items():
                with self.subTest(path.stem, change=text), self.assertRaises(D.Refused):
                    D.check_gate(b, places, change if isinstance(change, dict) else {**blocks, "pal": (code, change)})
            for text, change in (("where the states' bytes begin is not in the code", bytes(len(code))), ("it is there twice", code + code)):
                with self.subTest(path.stem, change=text), self.assertRaises(D.Refused):
                    D.check_gate(b, places, {**blocks, "ntsc": (change, blocks["ntsc"][1])})

    def test_the_output_sizes_are_read_as_the_open_gate_item_reads_them(self):
        own, a, b = (struct.pack("<HH", *s) for s in ((3840, 2160), (3840, 2560), (5760, 3840)))
        read = lambda *states, wide=(), **k: D.gate_sizes(*made_up_item(states, **k), made_up_labels(len(states)), wide)
        whole = lambda size: [(20, size)]
        self.assertEqual(read(whole(a)), [(3840, 2560)])
        self.assertEqual(read([(3, b"abcdefg"), (20, a), (300, bytes(200))], whole(b)), [(3840, 2560), (5760, 3840)])       # other places' bytes around it
        self.assertEqual(read([(22, a[2:])], whole(b)), [(3840, 2560), (5760, 3840)])                      # the height alone, over the camera's own
        self.assertEqual(read([(10, bytes(10) + b + bytes(9))]), [(5760, 3840)])                           # in the middle of a run
        self.assertEqual(read([(20, a[:3]), (23, a[3:])]), [(3840, 2560)])                                 # in two runs
        other = [(30, b"xyz")]                                                                             # a state with Sony's own 16:9 picture: no size
        self.assertEqual(read(whole(a), other, wide=(2,)), [(3840, 2560)])
        self.assertEqual(read(whole(a), other, whole(b), wide=(2,)), [(3840, 2560), (5760, 3840)])         # one between two others
        self.assertEqual(read(whole(a), whole(own), wide=(2,)), [(3840, 2560)])                            # over another state's bytes: the camera's own come back
        for text, states, change in (("a state writes the camera's own size", [whole(own)], {}), ("a state writes no size", [whole(a), [(30, b"xyz")]], {}),
                                     ("the size depends on which state's bytes are below", [whole(b), [(22, a[2:])]], {}),
                                     ("a state with a 16:9 picture writes a size", [whole(a), whole(b)], {"wide": (2,)}),
                                     ("the wrong state is called 16:9", [whole(a), [(30, b"xyz")]], {"wide": (1,)}),
                                     ("Off is called 16:9", [whole(a)], {"wide": (0,)}), ("a state that is not there is", [whole(a)], {"wide": (2,)}),
                                     ("the guards' records do not add up", [whole(a)], {"guards": ((8, 0), (8, 9))}),
                                     ("something stands before the labels", [whole(a)], {"more": bytes(8)}), ("the camera's own size is another", [whole(a)], {"own": b})):
            with self.subTest(text), self.assertRaises(D.Refused):
                read(*states, **change)

    def test_a_menu_that_is_not_as_the_body_file_says_is_refused(self):
        for path in BODIES:
            b = D.load_body(path)
            it, lay, sh = b["item"], D.ogmenu.LAYOUTS[b["menu"]["appfw"]["layout"]], D.ogmenu.LAYOUTS[b["menu"]["appfw"]["layout"]]["shift"]
            made = MadeUpCamera(b)
            menu = D.Menu(b, made)
            self.assertEqual(menu.rows, [made.row[x] for x in it["rows"]])
            self.assertEqual(menu.saved_change(), (it["saved_codes"] + 4 * it["menu_id"], struct.pack("<I", it["before"][1] + 3)))
            first, last = it["rows"][0], it["rows"][-1]
            changes = {
                "the item is shown already": lambda c: c.put(c.flag["ours"], "<H", 1),
                "the item the other rows come from is shown": lambda c: c.put(c.flag["donor"], "<H", 1),
                "the item before ours is hidden": lambda c: c.put(c.flag["before"], "<H", 0),
                "a row is another item's": lambda c: c.put(c.item_of[last], "<I", 5),
                "a row is not where the index says": lambda c: c.put(c.row[first], "<I", first + 1),
                "a pointer more in a row": lambda c: c.rel.update({c.row[last] + 0x28: 0x130000}),
                "another function says whether the item is there": lambda c: c.rel.update({c.LEAF + 0x70 + sh: 0x130000}),
                "Sony's \"always\" is not that": lambda c: c.put(b["menu"]["appfw"]["page_vis_old"], "<I", 0x52800000),
                "the call for My Menu's list is another": lambda c: c.put(it["mymenu_return"] - 8, "<I", 0xF9400000 | (0x78 + sh) // 8 << 10),
                "another message than the layout's": lambda c: c.put(it["layout_request"] + 0x18, "<I", 0x52800441),
                "the table of saved numbers does not fit what is read back": lambda c: c.put(it["saved_codes"] + 4 * 1500, "<I", 7),
                "one of our numbers twice in the index": lambda c: c.put(it["leaf_index"][0] + 16 * 9, "<I", it["leaf"]),
            }
            for text, change in changes.items():
                made = MadeUpCamera(b)
                change(made)
                with self.subTest(path.stem, change=text), self.assertRaises(D.Refused):
                    D.Menu(b, made)


if __name__ == "__main__":
    unittest.main()
