# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""dsqmenu.py: build the De-Squeeze Display menu's block (dsq.c) for one body, and make it a card module.

    python catalogue/features/desqueeze-menu/src/dsqmenu.py build bodies/ILCE-7CR-2.01.toml --firmware DIR --out inputs.json
    python catalogue/features/desqueeze-menu/src/dsqmenu.py pool  bodies/ILCE-7CR-2.01.toml --firmware DIR --out pool.h

A body file here names the hidden item of Sony's that is shown again, the rows it gets and the coprocessor's places; what the menu has in
common (the product's column, the text library, Rec Frame Rate's functions, the numbers for "no setting") comes from the Open Gate menu's
body file for the same camera, through its builder (../../open-gate-menu/src/ogmenu.py). --firmware is the body's extracted update:
appFw.so, libObj.so and cpapp-b.bin, which the camera loads into its coprocessor's RAM at CP_BASE. (The bodies whose records came from the
USB kits' designs have no file here; the feature's README says where those come from.)

THE ITEM. Sony's menu is one program for many cameras: each item and each row of an item has a column per product that says whether it is
shown there. The item used here has its column off on this body. It is turned on, its functions are pointed at the block, and it gets nine
rows: its own and, for the rest, those of another item that is hidden on this body too. The rows are Sony's records in their own places
(found by number in Sony's index of options); a second copy in the block's data page, in the order they are shown, is the list the item
points at.

WHAT THE CAMERA MAY SAVE. The item and its rows carry the number Sony's items without a setting carry, so Sony's menu saves nothing for a
choice. The camera also saves numbers of menu items, among them the item under the cursor when the menu is left. All of them go through one
table of Sony's (saved_codes); our item's entry gets the one of the item listed before it, so a number this body's own menu could not have
saved is never saved: after the next start the cursor is on the item before ours.

THE COPROCESSOR'S PLACES, checked here against the camera's own file. Two small functions work out the preview's shape; they are the same,
byte for byte, on every body this file was written for (FIT_SHA, RATIO_SHA) and on the A7C II, where changing them works on a camera:
  fit(screen, picture)    how a picture is fitted: 0 fills the screen, 3 as wide as the screen, 2 as high as the screen
    +0x04  a jump that gives 3:2 stills on a 3:2 screen "fills the screen"; taken always, the table below counts (SS)
    +0x50  the movie table's words for the 4:3 screens and the 3:2 screen (FW)
    +0x68  the 3:2 stills table: 4:3 screens, 3:2 screen, HDMI (SF)
    +0x4a  the answer for 17:9 pictures, where the camera records them (S5)
  ratio(...)              a picture's height and width as a fraction
    +0x34  the movie picture's, 9 / 16 (B)
    +0x46  the 17:9 picture's, 135 / 256 (SK); +0x17 the jump that says where 3:2 stills get theirs, turned to it (SJ)
and three equal tables of where a picture lies on each screen, for the focus frames, in units of 640 x 480.
"""

import argparse
import hashlib
import json
import struct
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
OG = REPO / "catalogue" / "features" / "open-gate-menu" / "src"
for p in (REPO / "catalogue" / "tools", REPO / "loader" / "tools", OG):
    sys.path.insert(0, str(p))
import catalib  # noqa: E402
import ogmenu  # noqa: E402
from ogmenu import Refused, need  # noqa: E402,F401

FEATURE = "catalogue/features/desqueeze-menu/src/dsqmenu.py"
CP_BASE = 0x108000                                     # where cpapp-b.bin lies in the coprocessor's RAM
ROWS_AT = 0x100                                        # the list of the nine rows in the block's data page
TINY = ["-mcmodel=tiny", "-fomit-frame-pointer"]       # the block is small: one instruction per address
FIT_LEN, FIT_SHA = 0x98, "93b63e4591e8fe95e3961fb43fe8759761ce5b355f9d7c5ee025be6e346938e9"
RATIO_LEN, RATIO_SHA = 0x104, "72f7e6a93e5ef95ab82efd4c4278c850a2da62fb06b8d553e1f7d0ebb1243c05"
# The choices: the label, and the finished picture's height / width. The first four are 3:2 pictures from lenses that squeeze by 1.33, 1.5,
# 1.6 and 1.7 with the camera upright, the V ones the same lenses with the camera on its side.
CHOICES = (("Off", None), ("2:1", (1, 2)), ("2.25:1", (4, 9)), ("2.39:1", (5, 12)), ("2.55:1", (20, 51)),
           ("1.33V", (8, 9)), ("1.5V", (1, 1)), ("1.6V", (16, 15)), ("1.7V", (17, 15)))
FILL, HIGH, WIDE = 0, 2, 3                             # Sony's three answers of fit()
# Where the pictures lie on the screens in Sony's tables: x, y, width, height. Pictures: 3:2, 4:3, 1:1, 16:9, 17:9.
P32, P169, P179 = 0, 3, 4
FRAMES = {"rear 4:3": ((0, 0, 640, 428), (36, 0, 568, 428), (106, 0, 428, 428), (0, 60, 640, 360), (0, 71, 640, 338)),
          "rear 3:2": ((0, 0, 640, 480), (36, 0, 568, 480), (107, 0, 426, 480), (0, 38, 640, 404), (0, 50, 640, 380)),
          "finder": ((0, 26, 640, 428), (35, 26, 570, 428), (106, 26, 428, 428), (0, 60, 640, 360), (0, 71, 640, 338))}
SCREENS = tuple(FRAMES)                                # a table's rows, in this order
SHAPE = {"rear 4:3": Fraction(4, 3), "rear 3:2": Fraction(3, 2), "finder": Fraction(4, 3), "HDMI": Fraction(16, 9)}


def load_body(path):
    """The body file here, with the Open Gate menu's body file for the same camera under "menu"."""
    b = catalib.load_toml(path)
    b["menu"] = m = ogmenu.load_body(OG / "bodies" / Path(path).name)
    need((b["model"], b["firmware"]) == (m["model"], m["firmware"]), "the two body files are not of one camera")
    need(len(b["item"]["rows"]) == len(CHOICES) == len(set(b["item"]["rows"])), "nine rows, each once")
    need(b["coprocessor"]["rear"] in ("3:2", "4:3"), "the rear screen's shape")
    return b


class Files(ogmenu.Files):
    """The Open Gate builder's files, and the coprocessor's program."""

    def __init__(self, body, firmware):
        super().__init__(body["menu"], firmware)
        f = catalib.load_toml(REPO / "catalogue" / "cameras" / body["model"] / body["firmware"] / "firmware.toml")["files"].get("cpapp-b.bin")
        need(f, "firmware.toml names no cpapp-b.bin")
        self.cp = (Path(firmware) / f["update_path"]).read_bytes()
        self.rel, self.written = ogmenu.rela(self.app), ogmenu.relocated(self.app)

    def cp_at(self, va, n):
        need(CP_BASE <= va and va + n <= CP_BASE + len(self.cp), "a place outside the coprocessor's program: %#x" % va)
        return self.cp[va - CP_BASE:va - CP_BASE + n]


# ---------------------------------------------------------------- the coprocessor's places

def rect(screen, ratio):
    """Where a picture of this height / width lies on a screen: as wide as the screen, or, when it is higher then, as high as the screen.
    In the tables' units of 640 x 480, which cover the whole screen; whole and even sizes, centred."""
    n, d = ratio
    high = 480 * Fraction(n, d) * SHAPE[screen]
    even = lambda x: 2 * int(x / 2 + Fraction(1, 2))
    if high <= 480:
        h = even(high)
        return 0, (480 - h) // 2, 640, h
    w = even(640 * Fraction(d, n) / SHAPE[screen])
    return (640 - w) // 2, 0, w, 480


def fit_of(ratio):
    """WIDE or HIGH: what fit() must answer for this shape, on every screen here (a V shape is higher than all of them)."""
    got = {WIDE if rect(s, ratio)[2] == 640 else HIGH for s in SHAPE}
    need(len(got) == 1, "a shape that is wide on one screen and high on another")
    return got.pop()


def coprocessor(body, files):
    """[(name, order, group, address, [bytes for each state])]. Group 0: movie, states: the camera's own, the Open Gate menu's, choices 1 to
    8; group 1: stills, states: the choices. order: 0 a table entry, 1 a constant, 2 a switch that makes stills use the constants."""
    c = body["coprocessor"]
    fit, ratio, small = c["fit"], c["ratio"], c["rear"] == "4:3"
    for at, n, sha, what in ((fit, FIT_LEN, FIT_SHA, "fit"), (ratio, RATIO_LEN, RATIO_SHA, "ratio")):
        need(hashlib.sha256(files.cp_at(at, n)).hexdigest() == sha, "the function at %#x is not Sony's %s()" % (at, what))
    b = lambda n, d: bytes((0x4F, 0xF0, n, 0x0E, 0x08, 0xBF, d, 0x20))      # mov.w lr, #n; it eq; moveq r0, #d
    sk = lambda n, d: bytes((0x4F, 0xF0, n, 0x0E, 0x4F, 0xF0, d, 0x00))     # mov.w lr, #n; mov.w r0, #d
    words = lambda *v: struct.pack("<%dI" % len(v), *v)
    box = lambda r: struct.pack("<4H", *r)
    shapes = [r for _t, r in CHOICES[1:]]
    # the camera's tables, whole
    for t in c["frames"]:
        want = b"".join(box(r) for s in SCREENS for r in FRAMES[s][:c["shapes"]])
        need(files.cp_at(t, len(want)) == want, "the table at %#x is not Sony's table of the pictures' places" % t)
    entries = lambda s, p: [t + 8 * (c["shapes"] * SCREENS.index(s) + p) for t in c["frames"]]
    rear = "rear 4:3" if small else "rear 3:2"
    out = []
    table = lambda name, group, s, p, own, states: out.extend((name, 0, group, at, own + [box(rect(s, r)) for r in states]) for at in entries(s, p))
    # movie: the rear screen and the finder. The Open Gate menu shows its 3:2 picture on the whole of a 3:2 rear screen; where the rear
    # screen is 4:3 it changes the picture's own fraction to 2 / 3, for every screen
    gate = (2, 3) if small else (9, 16)
    if small:
        out.append(("FW", 1, 0, fit + 0x50, [words(WIDE)] * 2 + [words(fit_of(r)) for r in shapes]))
    else:
        out.append(("FW", 1, 0, fit + 0x50, [words(WIDE, WIDE), words(WIDE, FILL)] + [words(fit_of(r), fit_of(r)) for r in shapes]))
    out.append(("B", 1, 0, ratio + 0x34, [b(9, 16), b(*gate)] + [b(*r) for r in shapes]))
    table("rear frames, movie", 0, rear, P169, [box(FRAMES[rear][P169]), box(FRAMES["finder"][P32] if small else FRAMES[rear][P32])], shapes)
    table("finder frames, movie", 0, "finder", P169, [box(FRAMES["finder"][P169]), box(FRAMES["finder"][P32 if small else P169])], shapes)
    # stills
    if not small:
        out.append(("SS", 2, 1, fit + 0x04, [words(0x2000D101)] + [words(0x2000E001)] * 8))      # bne +2; movs r0, #0: the jump taken always
        table("rear frames, stills", 1, rear, P32, [box(FRAMES[rear][P32])], shapes)
    out.append(("SF", 1, 1, fit + 0x68, [words(WIDE, FILL, HIGH)] + [words(*[fit_of(r)] * 3) for r in shapes]))
    out.append(("SK", 1, 1, ratio + 0x46, [bytes.fromhex("4ff0870e4ff48070")] + [sk(*r) for r in shapes]))
    out.append(("SJ", 2, 1, ratio + 0x17, [b"\x03"] + [b"\x18"] * 8))
    table("finder frames, stills", 1, "finder", P32, [box(FRAMES["finder"][P32])], shapes)
    if c.get("dci"):                                   # 17:9 movies take the constants the stills use
        out.append(("S5", 1, 1, fit + 0x4A, [bytes((WIDE,))] + [bytes((fit_of(r),)) for r in shapes]))
        for s in (rear, "finder"):
            table("%s frames, 17:9" % s, 1, s, P179, [box(FRAMES[s][P179])], shapes)
    taken = set()
    for name, _order, group, at, states in out:
        need(files.cp_at(at, len(states[0])) == states[0], "%s at %#x: the file does not hold the camera's own bytes" % (name, at))
        need(len({len(s) for s in states}) == 1 and len(states) == len(CHOICES) + (not group), "%s: its states" % name)
        here = set(range(at, at + len(states[0])))
        need(not here & taken, "%s at %#x: two places share a byte" % (name, at))
        taken |= here
    check_gate(body, out, open_gate_blocks(body))
    return out


OWN_SIZE = (3840, 2160)                                # the output size's word as the coprocessor fills it: width, height


def open_gate_blocks(body):
    """The Open Gate menu's block in this camera's file of the catalogue: {video system: (its code, its tables in the data slot)}."""
    path, gate, out = REPO / "catalogue" / "cameras" / body["model"] / body["firmware"] / "open-gate-menu.json", body["menu"], {}
    modules = json.loads(path.read_text(encoding="utf-8"))["target"]["modules"]
    need([m["name"] for m in modules] == [ogmenu.design_name(gate, f) for f in gate["families"]], "the Open Gate menu's camera file is not its body file's")
    for fam, m in zip(gate["families"], modules):
        ops = {slot: [o for o in m["ops"] if o["op"] == "write" and o.get("alloc") == slot] for slot in ("code", "data")}
        need([int(o["addr"], 16) for o in ops["data"]] == [0x1000 * (k + 1) for k in range(len(ops["data"]))], "the tables are not in pages behind the item's own")
        out[fam] = tuple(b"".join(bytes.fromhex(o["new"]) for o in ops[slot]) for slot in ("code", "data"))
    return out


def number(b, at):
    """A number in the Open Gate menu's tables, seven bits a byte, the low ones first: (the number, where the next one is)."""
    v = shift = 0
    while True:
        v, shift, at = v | (b[at] & 127) << shift, shift + 7, at + 1
        if b[at - 1] < 128:
            return v, at


def gate_sizes(code, tables, place, labels, wide=()):
    """What each state of the Open Gate menu's item but Off puts at the output size's place, [(width, height)], read out of its tables as its
    menu.c does it. `wide`: the numbers (Off is 0) of the states that keep Sony's own 16:9 picture. Those must leave the camera's own size as
    it is and are not in the answer; every other one must have a size of its own. In the tables, in this order, each from a multiple of eight on (ogmenu.py, pool): a record {address, length, area, level} for
    every place; the camera's own bytes of all of them; for each state its runs of {gap, length, bytes}, put over the bytes of a state
    before it; a record {address, length, area, bytes before it} for every guard; the guards' bytes; the labels. How many places there are
    and where a state's runs begin are numbers in the block's code. They are looked for here, and everything must fit in just one way."""
    n, up, names = len(labels) - 1, lambda v: v + 7 & ~7, b"".join(s.encode("ascii").ljust(ogmenu.LABEL_BYTES, b"\0") for s in labels)
    record, own = struct.pack("<IHBB", place, 4, ogmenu.A_CP, ogmenu.L16), struct.pack("<HH", *OWN_SIZE)
    need(tables.count(record) == 1 == tables.count(names) and tables.find(record) % 8 == 0, "the output size's word is not the Open Gate menu's: %#x" % place)
    mine, end, found = tables.find(record) // 8, tables.find(names), []
    lengths = [struct.unpack_from("<H", tables, 8 * k + 4)[0] for k in range(end // 8)]
    at = sum(lengths[:mine])                           # the place's four bytes among those of all places

    def runs_of(k, to, room):                          # of one state: what they put at the place
        off, got = 0, {}
        while k < to:
            gap, k = number(tables, k)
            length, k = number(tables, k)
            off += gap
            got.update({b - at: tables[k + b - off] for b in range(max(off, at), min(off + length, at + 4))})
            off, k = off + length, k + length
            if not length or off > room:
                raise ValueError
        if k != to:
            raise ValueError
        return got

    def guards_fit(k):
        there = total = 0
        while k + 8 * there < end:
            _at, length, _area, before = struct.unpack_from("<IBBH", tables, k + 8 * there)
            if not length or before != total:
                return False
            there, total = there + 1, total + length
            if k + 8 * there + up(total) == end:
                return True
        return False
    for places in range(mine + 1, len(lengths)):
        room = sum(lengths[:places])
        first = up(8 * places + room)
        if first >= end:
            break
        if tables[8 * places + at:8 * places + at + 4] != own:
            continue
        for k in range(0, len(code) - 4 * n, 4):
            starts = struct.unpack_from("<%dI" % (n + 1), code, k)
            if starts[:2] != (0, 0) or any(a >= b for a, b in zip(starts[1:], starts[2:])) or first + starts[-1] >= end:
                continue
            try:
                states = [runs_of(first + a, first + b, room) for a, b in zip(starts, starts[1:])]
            except (IndexError, ValueError):
                continue
            if guards_fit(up(first + starts[-1])):
                found.append(states)
    need(len(found) == 1, "the Open Gate menu's tables can be read in %d ways" % len(found))
    need(all(0 < k < n for k in wide), "a state with a 16:9 picture that is none of the item's")
    could = [{own}]
    for k, got in enumerate(found[0][1:], 1):          # which state's bytes the runs are put over is in the code too: it must make no difference
        if k in wide:                                  # (but for these: the item's builder gives them no step that writes the size)
            need(bytes(got.get(b, own[b]) for b in range(4)) == own, "a state of the Open Gate menu's with a 16:9 picture and an output size")
            could.append({own})
            continue
        could.append({bytes(got.get(b, old[b]) for b in range(4)) for before in could for old in before})
        need(len(could[-1]) == 1 and own not in could[-1], "a state of the Open Gate menu's without an output size of its own")
    return [struct.unpack("<HH", *x) for k, x in enumerate(could) if k and k not in wide]


def check_gate(body, places, blocks):
    """Both menus go by the same words: the Open Gate menu's block writes the output size at the place the body file here names, and its rear
    screen step has every word in which state 1 of our movie places differs from the camera's own, with the same bytes, and no other. Returns
    {video system: {"sizes": what the item's 3:2 states put at that place, "screen": [(address, the camera's bytes, the step's)], "guards":
    [(address, the bytes the step looks for first)]}}. (The output size is data the coprocessor fills when it starts, so it is not in
    cpapp-b.bin.)"""
    screen = sorted((at + k, s[0][k:k + 4], s[1][k:k + 4]) for _n, _o, g, at, s in places if g == 0 for k in range(0, len(s[0]), 4) if s[0][k:k + 4] != s[1][k:k + 4])
    gate, up, out = body["menu"], lambda v: v + 7 & ~7, {}
    lay = ogmenu.LAYOUTS[gate["appfw"]["layout"]]
    need(screen and list(blocks) == list(gate["families"]), "the Open Gate menu's block, one for each video system")
    for fam, (code, tables) in blocks.items():
        labels = ogmenu.labels(gate["appfw"], [s["label"] for s in gate["families"][fam]["states"][1:]])      # one more than there are states
        wide = [k for k, s in enumerate(gate["families"][fam]["states"]) if s.get("shape") == "16:9"]
        sizes = gate_sizes(code, tables, body["coprocessor"]["outsize"], labels, wide)
        # behind the labels: the step's words, its guards {address, length, 16 bytes, 0}, and last the item's record and its rows
        at = up(tables.find(b"Open Gate\0") + ogmenu.LABEL_BYTES * len(labels))
        words = [struct.unpack_from("<I4s4s", tables, at + 12 * k) for k in range(len(screen))]
        at, end = up(at + 12 * len(words)), len(tables) - gate["appfw"]["item"]["desc_len"] - lay["row_bytes"] * (len(labels) - 1)
        guards = [struct.unpack_from("<IB19s", tables, k) for k in range(at, end, 24)]
        need(sorted(words) == screen and at + 24 * len(guards) == end and all(1 <= n <= 16 and not any(b[n:]) for _a, n, b in guards),
             "the rear screen's words are not the Open Gate menu's")
        out[fam] = {"sizes": sizes, "screen": words, "guards": [(a, b[:n]) for a, n, b in guards]}
    return out


def lines_of(body, files, places):
    """The 64-byte lines the places lie in, in the order they are written when a choice is made, and the places cut at the lines' ends:
    ([(line, stock bytes, the bytes to be found as they are)], [(line's number, at, count, group, [bytes for each state])], names)."""
    c = body["coprocessor"]
    cut = []
    for name, order, group, at, states in places:
        o = 0
        while o < len(states[0]):
            n = min(len(states[0]) - o, 64 - (at + o & 63))
            cut.append((name, order, group, at + o, [s[o:o + n] for s in states]))
            o += n
    order = {}
    for _n, o, _g, at, _s in cut:
        order[at & ~63] = max(order.get(at & ~63, 0), o)
    lines = sorted(order, key=lambda ln: (order[ln], ln))
    # which bytes must be the file's: all of a line of the two functions; of the tables' lines the tables' own
    lo, hi = min(c["frames"]), max(c["frames"]) + 8 * c["shapes"] * len(SCREENS)
    need(sorted(c["frames"]) == list(range(lo, hi, 8 * c["shapes"] * len(SCREENS))), "the tables do not follow each other")
    out = []
    for ln in lines:
        ours = {at + k for _n, _o, _g, at, s in cut for k in range(len(s[0]))}
        code = order[ln] > 0
        need(code != (lo - 63 <= ln < hi), "a line with a table and code")
        out.append((ln, files.cp_at(ln, 64), [k for k in range(64) if ln + k not in ours and (code or lo <= ln + k < hi)]))
    return out, [(lines.index(at & ~63), at & 63, len(s[0]), g, s) for _n, _o, g, at, s in cut], [x[0] for x in cut]


# ---------------------------------------------------------------- the menu's records

class Menu:
    """The item and its rows in the camera's own appFw.so: every record found through Sony's own indexes, and what is changed in it."""

    def __init__(self, body, files):
        self.body, self.f, self.it = body, files, body["item"]
        self.a, self.lay = body["menu"]["appfw"], ogmenu.LAYOUTS[body["menu"]["appfw"]["layout"]]
        self.shift, self.col = self.lay["shift"], self.a["column"]
        self.leaf = self.leaf_of(self.it["leaf"])
        self.leaf_fn = {k: self.leaf + o + self.shift for k, o in (("rows", 0x58), ("vis", 0x70), ("get", 0x78), ("set", 0x80), ("commit", 0x88), ("avail", 0xA8))}
        self.rows = [self.row_of(x) for x in self.it["rows"]]
        self.check()

    def indexed(self, table, count, no):
        """The record of number `no` in one of Sony's indexes: 16-byte entries of a number and a pointer."""
        f = self.f
        got = [f.rel.get(table + 16 * k + 8) for k in range(count) if f.u32(table + 16 * k) == no]
        need(len(got) == 1 and got[0], "number %d is not once in the index at %#x" % (no, table))
        return got[0]

    def leaf_of(self, no):
        return self.indexed(*self.it["leaf_index"], no)

    def row_of(self, no):
        return self.indexed(*self.it["option_index"], no)

    def menu_id(self, no):
        """The item an option belongs to: Sony's table of (option, the item's number in the menu)."""
        t, n = self.it["option_items"], self.it["option_index"][1]
        got = [self.f.u32(t + 8 * k + 4) for k in range(n) if self.f.u32(t + 8 * k) == no]
        need(len(got) == 1, "option %d is not once in the table at %#x" % (no, t))
        return got[0]

    def check(self):
        f, it, lay, a = self.f, self.it, self.lay, self.a
        flag = lambda leaf: f.u16(leaf + 0x2C + 2 * self.col)
        need(flag(self.leaf) == 0, "the item is shown on this body")
        own = [self.menu_id(x) for x in it["rows"]]
        need(own[0] == it["menu_id"] and set(own) <= {it["menu_id"], it["donor_menu_id"]}, "the rows are not the item's and the other item's")
        self.donors = [x for x, m in zip(it["rows"], own) if m == it["donor_menu_id"]]
        n_own = f.u32(self.leaf + lay["leaf_count_at"])
        first = f.rel.get(self.leaf_fn["rows"])
        need([self.rows[k] for k in range(n_own)] == [first + lay["row_bytes"] * k for k in range(n_own)] and own[:n_own] == [it["menu_id"]] * n_own
             and len(self.donors) == len(CHOICES) - n_own, "the item's own rows are not the first choices")
        donor = self.leaf_of(it["donor"])
        need(flag(donor) == 0, "the item the other rows come from is shown on this body")
        lo, n = f.rel.get(donor + 0x58 + self.shift), f.u32(donor + lay["leaf_count_at"])
        need(all(lo <= self.row_of(x) < lo + lay["row_bytes"] * n for x in self.donors), "a borrowed row is not one of the hidden item's")
        for x, r in zip(it["rows"], self.rows):
            need(f.u32(r) == x and (not lay["alias"] or f.u32(r + 4) == x), "row %d's record" % x)
            need(tuple(k for k in range(0, lay["row_bytes"], 8) if r + k in f.rel) == lay["row_ptrs"], "row %d's pointers are not those of this branch" % x)
        always = f.rel.get(self.leaf_fn["vis"])
        need(always == a["page_vis_old"] and f.at(always, 8) == bytes.fromhex("20008052c0035fd6"), "Sony's \"always\"")
        # the My Menu list: Sony asks an item for its visibility there after it saw that list 2 is wanted
        ret, vis = it["mymenu_return"], 0x70 + self.shift
        need(struct.unpack("<10I", f.at(ret - 0x20, 40))[0] == 0x7100085F and f.u32(ret - 12) == 0xF9400660 and f.u32(ret - 8) == 0xF9400000 | vis // 8 << 10 and
             f.u32(ret - 4) == 0xD63F0000 and f.u32(ret) == 0x53001C00, "the call for My Menu's list is not as expected at %#x" % ret)
        need(f.u32(it["layout_request"] + 0x18) == 0x52800421, "the layout request (message 0x21) is not at %#x" % it["layout_request"])   # mov w1, #0x21
        # the numbers items are saved under: the table is, for every item, what the pairs read back as that item
        (pairs, n), codes, (leaf, item) = it["saved_items"], it["saved_codes"], it["before"]
        back = {}
        for k in range(n):
            back.setdefault(f.u32(pairs + 8 * k + 4), set()).add(f.u32(pairs + 8 * k))
        need(sorted(back) == list(range(len(back))) and len(back) > 2000 and all(f.u32(codes + 4 * i) in back[i] for i in back),
             "the table at %#x is not Sony's table of the numbers items are saved under" % codes)
        need(flag(self.leaf_of(leaf)) == 1 and leaf - item == it["leaf"] - it["menu_id"], "the item before ours is not shown on this body")

    def text(self, k):
        """(text, help) of choice k: Sony's text numbers, or None where the block makes a label."""
        return tuple(self.it["texts"][k]) or None

    def row_changes(self, k):
        """[(offset, new bytes)] of row k's record, less its pointers: shown in this body's column, its value, no setting, its texts."""
        lay, a, t = self.lay, self.a, self.text(k)
        no = a["item"]["no_setting"]
        out = [(lay["cols_at"] + 2 * self.col, struct.pack("<H", 1))]
        if lay["row_ptrs"]:
            out.append((lay["value_at"], struct.pack("<II", k, no)))
        else:                                          # its condition and what greys it are numbers of functions: 0 always shown, and "none"
            out += [(0x30, struct.pack("<III", 0, k, no)), (0x74, struct.pack("<H", a["item"]["row_tables"][4]))]
        if t:
            out += [(lay["text_at"], struct.pack("<I", t[0])), (lay["help_at"], struct.pack("<I", t[1]))]
        return sorted(out + [(o, b"\xff\xff\xff\xff") for o in self.it.get("row_texts_off", [])])

    def image(self):
        """The nine rows in the order they are shown, as the loader writes them into the data page. The pointers are 0 here: they are records of
        their own. The two texts of a row that gets a label are 0 too: the block puts them there before the item is listed for the first time."""
        out = b""
        for k, r in enumerate(self.rows):
            b = bytearray(self.f.at(r, self.lay["row_bytes"]))
            for o, new in self.row_changes(k):
                b[o:o + len(new)] = new
            for o in self.lay["row_ptrs"]:
                b[o:o + 8] = bytes(8)
            for o in self.label_words(k):
                b[o:o + 4] = bytes(4)
            out += bytes(b)
        return out

    def label_words(self, k):
        """Where row k's record holds the texts that the block itself changes (dsq.c, label_make: it looks at the old ones first)."""
        return () if self.text(k) else (self.lay["text_at"], self.lay["help_at"])

    def saved_change(self):
        """(place, new bytes): our item's number is saved as that of the item before it, whatever the camera saves an item's number for."""
        it = self.it
        return it["saved_codes"] + 4 * it["menu_id"], struct.pack("<I", self.f.u32(it["saved_codes"] + 4 * it["before"][1]))

    def leaf_changes(self):
        """[(offset, new bytes)] of the item's record, less its pointers; the count of rows comes last."""
        sh, it, a = self.shift, self.it, self.a["item"]
        out = [(0x64 + sh, struct.pack("<I", a["no_setting"]))]
        if "title" in it:
            out += [(0x00, struct.pack("<I", it["title"][0])), (0x0C, struct.pack("<I", it["title"][1])), (0x60 + sh, b"\xff\xff\xff\xff")]
        return out + [(0x2C + 2 * self.col, struct.pack("<H", 1)), (self.lay["leaf_count_at"], struct.pack("<I", len(CHOICES)))]


# ---------------------------------------------------------------- pool.h and the block

def pool(body, files, menu):
    """pool.h: every number dsq.c needs."""
    a, lo, cp, lay = body["menu"]["appfw"], body["menu"]["libobj"], body["menu"]["coprocessor"], menu.lay
    need("mktext_symbol" not in lo and lo.get("lib", "libObj.so") == "libObj.so", "the text maker is not in libObj.so")
    so = files.data["libObj.so"]
    stated = coprocessor(body, files)
    sizes = list(dict.fromkeys([OWN_SIZE] + [s for g in check_gate(body, stated, open_gate_blocks(body)).values() for s in g["sizes"]]))
    lines, places, names = lines_of(body, files, stated)
    lens, frm = [0, 0], []
    for _ln, _at, n, g, _s in places:
        frm.append(lens[g])
        lens[g] += n
    states = lambda g, count: [b"".join(s[t] for _l, _a, _n, gg, s in places if gg == g) for t in range(count)]
    hx = lambda b: "{ " + ", ".join("0x%02x" % x for x in b) + " }"
    made = [k for k in range(len(CHOICES)) if menu.text(k) is None]
    rfr = a["rec_frame_rate"]["items"]
    gtext = struct.unpack("<15I", so[lo["inst"]:lo["inst"] + 28] + so[lo["mktext"]:lo["mktext"] + 32])
    old = lambda k: (files.u32(menu.rows[k] + lay["text_at"]), files.u32(menu.rows[k] + lay["help_at"]))
    need(len(lines) <= 32 and len(places) < 256, "too many lines")
    return "\n".join([
        "/* Generated by %s for the %s %s. Do not edit. */" % (FEATURE, body["model"], body["firmware"]),
        "#define MAGIC 0x%08xu" % body["magic"], "#define APPFW_DLSYM 0x%xUL" % a["dlsym"], "#define APPFW_SYSTEM_MODE 0x%xUL" % a["system_mode"],
        "#define APPFW_LAYOUT 0x%xUL             /* Sony's request for a new layout of the preview */" % menu.it["layout_request"],
        "#define MYMENU_RET 0x%xUL               /* where the call for My Menu's list comes back to */" % menu.it["mymenu_return"],
        "#define BUF_PHYS_LO 0x%xUL" % cp["buffer_phys"][0], "#define BUF_PHYS_HI 0x%xUL" % cp["buffer_phys"][1],
        "#define LIBOBJ_INST 0x%xUL" % lo["inst"], "#define LIBOBJ_MKTEXT 0x%xUL" % lo["mktext"], "#define LIBOBJ_IMPL 0x%xUL" % lo["impl"],
        "#define ROWS_AT 0x%xu" % ROWS_AT, "#define ROW_BYTES 0x%xu" % lay["row_bytes"], "#define ROW_TEXT 0x%xu" % lay["text_at"],
        "#define ROW_HELP 0x%xu" % lay["help_at"],
        "#define NRFR %du" % len(rfr), "static const u32 RFR[NRFR][2] = { %s };" % ", ".join("{ 0x%x, 0x%x }" % tuple(x) for x in rfr),
        "static const u32 ALIAS[NCHOICE] = { %s };" % ", ".join(map(str, menu.it["rows"])),
        "#define NLABEL %du" % len(made),
        "/* the rows whose text the block makes: the row's place in appFw.so, its two text numbers there, its choice, the label */",
        "static const struct { u32 row, old[2], k; char s[8]; } LABELS[NLABEL] = {",
        *["    { 0x%x, { 0x%x, 0x%x }, %d, \"%s\" }," % (menu.rows[k], *old(k), k, CHOICES[k][0]) for k in made], "};",
        "static const u32 G_TEXT[15] = { %s };" % ", ".join("0x%08x" % x for x in gtext),
        "/* the output size's word, height << 16 | width, read only: the camera's own size, or, while the Open Gate menu's item is on, one of the",
        " * sizes that item writes there. (volatile: the block holds this list as it stands here, not worked into its instructions, so that a",
        " * test can look for it) */",
        "#define OUTSIZE_AT 0x%xu" % body["coprocessor"]["outsize"], "#define NSIZE %du" % len(sizes),
        "static const volatile u32 SIZES[NSIZE] = { %s };   /* %s */" % (", ".join("0x%08x" % (h << 16 | w) for w, h in sizes), ", ".join("%d x %d" % s for s in sizes)),
        "#define NLINE %du" % len(lines), "static const struct line LINES[NLINE] = {",
        *["    { 0x%x, 0, 0x%016xUL, %s }," % (ln, sum(1 << k for k in keep), hx(b)) for ln, b, keep in lines], "};",
        "#define NPLACE %du" % len(places), "static const struct place PLACES[NPLACE] = {",
        *["    { %d, %d, %d, %d, %d, 0 },   /* %s, 0x%x */" % (ln, at, n, g, o, nm, lines[ln][0] + at) for (ln, at, n, g, _s), o, nm in zip(places, frm, names)], "};",
        "#define KEY_MOVIE %du" % names.index("B"), "#define KEY_STILLS %du" % names.index("SK"),
        "/* the places' bytes: the camera's own, the Open Gate menu's, then choices 1 to 8; and for stills the camera's own, then the choices */",
        "static const u8 MOVIE[NCHOICE + 1][%d] = {" % lens[0], *["    %s," % hx(s) for s in states(0, len(CHOICES) + 1)], "};",
        "static const u8 STILLS[NCHOICE][%d] = {" % lens[1], *["    %s," % hx(s) for s in states(1, len(CHOICES))], "};", ""])


def compile_block(pool_text, source=None):
    """dsq.c (or, for the emulation, a changed text of it) with this pool.h: (text bytes, {symbol: address})."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "dsq.c").write_bytes(source.encode("utf-8") if source else (HERE / "dsq.c").read_bytes())
        (td / "pool.h").write_bytes(pool_text.encode("ascii"))
        (td / "link.ld").write_text(ogmenu.LINK.replace("ENTRY(og_get)", "ENTRY(dsq_get)"), encoding="ascii")
        obj, elf = td / "dsq.o", td / "dsq.elf"
        for cmd in (ogmenu.zig() + ogmenu.CFLAGS + TINY + ["-c", str(td / "dsq.c"), "-o", str(obj)],
                    ogmenu.zig() + ["-target", "aarch64-linux-gnu", "-nostdlib", "-static", "-Wl,-T," + str(td / "link.ld"), str(obj), "-o", str(elf)]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            need(r.returncode == 0, "the block does not compile:\n" + r.stderr[-3000:])
        return ogmenu.elf_text(elf.read_bytes())


def block_image(body, code):
    img = bytearray(code)
    img += bytes((-len(img)) % 16)
    need(struct.unpack_from("<II", img, 0) == (body["magic"], 1) and not any(img[8:24]), "the header is not first")
    return bytes(img)


# ---------------------------------------------------------------- the card module

def module(body, files, menu, image, sym):
    """The card records, in the order they are applied: the guards; the borrowed rows' entries in Sony's container of options, from the
    hidden item to ours; the block, with its list of rows; the pointers; the number the item is saved under; the rows' records; the item's,
    its count of rows last.

    The loader may look at a camera a second time in one battery session, and must then find every record done. So no two records write the
    same byte (loader/tests/test_records.py), and none covers what the block changes when the menu is opened: the texts of the rows that get a
    label. The block looks at those itself before it changes them, and without its labels the item is not listed."""
    import pb2mod
    f, lay, it, app = files, menu.lay, menu.it, {"space": "app", "file": "appFw.so"}
    guards = [(0, 16), (it["mymenu_return"] - 0x20, 40), (it["layout_request"], 44), (it["saved_codes"] + 4 * it["before"][1], 4)]
    sites = [menu.saved_change()]
    guards += [(menu.leaf + 0x04, 8), (menu.leaf + 0x10, 0x1A)] if "title" in it else [(menu.leaf, 0x2A)]
    guards.append((menu.leaf + 0x68 + menu.shift, 8))
    for k, r in enumerate(menu.rows):
        guards.append((r, lay["text_at"]))
        for o, new in menu.row_changes(k):
            sites.append((r + o, new))
    sites += [(menu.leaf + o, new) for o, new in menu.leaf_changes()]
    sites = [(va, f.at(va, len(new)), new) for va, new in sites]
    H = {"lib": "appFw.so", "s0": [], "block": image,
         "ds": [{"off": va, "kind": 0, "stock": f.at(va, n), "changed": b""} for va, n in guards] +
               [{"off": va, "kind": 1, "stock": old, "changed": new} for va, old, new in sites if old != new],
         "trees": [{"va": body["menu"]["appfw"]["containers"]["om"], "key": x, "old": it["donor_menu_id"], "new": it["menu_id"]} for x in menu.donors]}
    for x in H["ds"]:
        need(not f.written & set(range(x["off"], x["off"] + len(x["stock"]))), "a guard or change lies on a pointer: %#x" % x["off"])
    pointers = [(menu.leaf_fn[k], "dsq_" + n) for k, n in (("vis", "vis"), ("get", "get"), ("set", "set"), ("commit", "commit"), ("avail", "zero"))]
    always = f.rel[menu.leaf_fn["vis"]]
    if lay["row_ptrs"]:
        pointers += [(r + lay["cond_at"], "dsq_one") for r in menu.rows if f.rel[r + lay["cond_at"]] != always]
        pointers += [(r + lay["inhibit_at"], "dsq_zero") for r in menu.rows]
    H["ptr"] = [{"va": va, "old": f.rel[va], "new": sym[n]} for va, n in pointers]
    m = pb2mod.module(H, body["design"], "code")
    # the list of the nine rows, before anything of Sony's points at the block: its bytes in pieces, around the pointers and the labels' texts.
    # Bytes that are all 0 need no record: the page starts as zeros.
    rows, own, rb = menu.image(), {"space": "app", "file": ".data"}, lay["row_bytes"]
    cells = {rb * k + lay[o]: n for k in range(len(CHOICES)) for o, n in (("cond_at", "dsq_one"), ("inhibit_at", "dsq_zero")) if lay["row_ptrs"]}
    left = sorted([(c, 8) for c in cells] + [(rb * k + o, 4) for k in range(len(CHOICES)) for o in menu.label_words(k)])
    need(not any(any(rows[c:c + n]) for c, n in left), "a pointer or a label's text is not left out of the list's own bytes")
    edges = [0, *(x for c, n in left for x in (c, c + n)), len(rows)]
    pieces = [(a, rows[a:b]) for a, b in zip(edges[::2], edges[1::2]) if any(rows[a:b])]
    first = next(i for i, o in enumerate(m["ops"]) if o["op"] == "ptr" and o["file"] == "appFw.so")
    m["ops"][first:first] = [{"op": "write", **own, "addr": hex(ROWS_AT + a), "old": bytes(len(b)).hex(), "new": b.hex()} for a, b in pieces] + \
        [{"op": "ptr", **own, "addr": hex(ROWS_AT + c), "old": {"off": 0}, "new": {"file": ".code", "off": sym[n]}} for c, n in cells.items()] + \
        [{"op": "ptr", **app, "addr": hex(menu.leaf_fn["rows"]), "old": {"file": "appFw.so", "off": f.rel[menu.leaf_fn["rows"]]}, "new": {"file": ".data", "off": ROWS_AT}}]
    return m


def build(body_path, firmware):
    """The feature's inputs (catalogue/tools/records.py) for one body: one module, for NTSC and PAL alike."""
    import import_design
    import records
    body = load_body(body_path)
    files = Files(body, firmware)
    menu = Menu(body, files)
    code, sym = compile_block(pool(body, files, menu))
    image = block_image(body, code)
    need(len(image) <= 8192 and ROWS_AT + len(menu.image()) <= 4096, "the block's room: two pages of code, one of data")
    m = module(body, files, menu, image, sym)
    modules, allocs = import_design.convert({"targets": [{"modules": [m]}]}, records.Stock(files.app))
    inputs = {"design": body["design"], "design_build": body.get("design_build"),
              "from": "%s: dsq.c with %s and the Open Gate menu's body file" % (FEATURE, Path(body_path).name),
              "core_api_min": 1, "allocs": allocs, "modules": modules, "note": body["note"]}
    records.check_inputs(inputs)
    return inputs, ["%s: block %d B, %d records" % (body["design"], len(image), len(m["ops"]))]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dsqmenu.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("pool", "build"))
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True, help="the body's extracted update (the folder that holds 0700_part_image)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "pool":
            body = load_body(a.body)
            files = Files(body, a.firmware)
            catalib.write_text(a.out, pool(body, files, Menu(body, files)))
        else:
            inputs, report = build(a.body, a.firmware)
            catalib.write_text(a.out, catalib.dumps(inputs))
            print("\n".join(report))
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
