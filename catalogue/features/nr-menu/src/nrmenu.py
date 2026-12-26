# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple (contributor; see NOTICE)

"""nrmenu.py: build the Noise Reduction and Roll Lock menu's block (nr.c) for one body, and make it a card module.

    python catalogue/features/nr-menu/src/nrmenu.py build bodies/ILCE-7M4-6.02.toml --firmware DIR --out inputs.json
    python catalogue/features/nr-menu/src/nrmenu.py pool  bodies/ILCE-7M4-6.02.toml --firmware DIR --out pool.h

A body file here holds the places in the coprocessor's program and the places of the hooks; the menu's own places (Movie Settings' page record,
the containers, a row's template) come from the Open Gate menu's body file for the same camera, through its builder (../../open-gate-menu/src/
ogmenu.py), so both features stand on one set of checked places. --firmware is the body's extracted update: appFw.so, libObj.so, and the
coprocessor's program cpapp-b.bin, which the camera loads into its coprocessor's RAM at CP_BASE.

THE FOUR SWITCHES, each one instruction of the coprocessor's program (Thumb-2), checked here against the camera's own file:
  temporal    `cmp r2, #3` becomes `movs r2, #1`, right after the byte Sony tests there was loaded: 1 is Sony's own "off" for it.
  luminance   the test of the movie job's own on/off word becomes `movs r1, #1`: Sony's path for "off" (the word is 0 or 2 otherwise).
  color       `ldrb r2, [r1, r2]` (the row's enable byte) becomes `movs r2, #0`: Sony's value for a row that is off.
  high_iso    the gain the second pass looks its tables up with is cut to its low byte (`uxtb`), which lies before the tables' first
              point, so the pass works as at the lowest ISO, where its strengths are 0.
THE ROLL LOCK (a body file with [roll]; the change is Maximapple's, "4-Axis Anamorphic IBIS Roll Lock"), five instructions of the stabiliser's
part of the same program, in the order they are written:
  gate              `beq` after the filter's first check becomes `nop`: the roll filter always takes the path Sony's own code has for a held
                    axis, which sets its results to 0 and clears its memory.
  xy_a, xy_b        `ldrh` becomes `movs #0`: the function that hands out the filter's first two values gives 0 for both.
  angle_1, angle_2  `ldrsh.w r0, [r0]` becomes `mov.w r0, #0` (its first half; the second is the same in both): the two functions that hand
                    out the roll angle give 0.
Pitch, yaw, X and Y have filters and functions of their own, which are not touched. check_roll compares the whole of Sony's code around the
places, the hold path and the three functions, with what it is on every body, and the filter's results the two name with each other.

AFTER A MODE CHANGE the block takes one word of the class of Sony's mode change step: the one its thread deletes the step through, right after
it ran (step_end checks both the class, by Sony's own name for it, and the thread). The word of the class's run function is the Open Gate
menu's, so the two menus go on one card.

The changed bytes were run through the camera's own code on all bodies (the coprocessor's jobs, emulated): the same registers and block
as with Sony's own "off" value; for the roll lock, Sony's own hold and 0 from the three functions (emu_nr_block.py, group roll). What has run
on a camera: see the README.
"""

import argparse
import hashlib
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
OG = REPO / "catalogue" / "features" / "open-gate-menu" / "src"
for p in (REPO / "catalogue" / "tools", REPO / "loader" / "tools", OG):
    sys.path.insert(0, str(p))
import catalib  # noqa: E402
import ogmenu  # noqa: E402
from ogmenu import Refused, need  # noqa: E402,F401

CP_BASE = 0x108000                                     # where cpapp-b.bin lies in the coprocessor's RAM
PARTS = ("temporal", "luminance", "color", "high_iso")
TITLES = ("Noise Reduction", "NR: Temporal", "NR: Luminance", "NR: Color", "NR: High ISO")
ROWS = (3, 2, 2, 2, 2)                                 # On, Off, Custom; On, Off
ROLL_TITLE = "Roll Lock"                               # one more item, On and Off, on a body with [roll]
ROLL = {"gate": ("5ed0", "00bf"), "xy_a": ("1288", "0022"), "xy_b": ("0088", "0020"), "angle_1": ("b0f9", "4ff0"), "angle_2": ("b0f9", "4ff0")}
ROLL_AT = {"xy_b": 0x0C, "angle_1": 0x1A, "angle_2": 0x28}   # the places after xy_a, in the three functions that lie one behind the other
ROLL_SHAPE = {                                         # shape() of Sony's code: how far before the gate or xy_a it begins, its length, its digest
    "filter": (0x14, 212, "a332d57f76e312695925e56c43054b56c7b72901cff5c8004edded5097325081"),
    "getters": (0x08, 54, "c83909dac92160f3e0e20103603c8e40629b0eb864225857857688b98f935c28")}
LEFT = 0xFF                                            # nr.c: a place whose line is no line of the program's
TINY = ["-mcmodel=tiny", "-fomit-frame-pointer"]       # the block is within a page: one instruction per address
IMAGE_AT = 0x100                                       # the items' records in the block's first data page
FEATURE = "catalogue/features/nr-menu/src/nrmenu.py"


def load_body(path):
    """The body file here, with the Open Gate menu's body file for the same camera under "menu" (its item replaced by ours)."""
    b = catalib.load_toml(path)
    m = ogmenu.load_body(OG / "bodies" / Path(path).name)
    need((b["model"], b["firmware"]) == (m["model"], m["firmware"]), "the two body files are not of one camera")
    b["menu"] = m
    if "page" in b:                                      # the items go to another page of Sony's than the Open Gate item, with its own hook
        a, pg = m["appfw"], b["page"]
        need(ogmenu.LAYOUTS[a["layout"]].get("subpage"), "[page] is for a menu of sub-pages")
        a.update({k: pg[k] for k in ("page", "page_count0", "kids0", "last_kid", "page_menu_id")})
        a["item"]["group"], a["hook"] = pg["group"], {"leaf": b["hook"]["record"], "at": b["hook"]["at"], "old": b["hook"]["old"]}
    return b


class Files(ogmenu.Files):
    """The Open Gate builder's files, and the coprocessor's program."""

    def __init__(self, body, firmware):
        super().__init__(body, firmware)
        fwt = catalib.load_toml(REPO / "catalogue" / "cameras" / body["model"] / body["firmware"] / "firmware.toml")
        f = fwt["files"].get("cpapp-b.bin")
        need(f, "firmware.toml names no cpapp-b.bin")
        self.cp = (Path(firmware) / f["update_path"]).read_bytes()

    def cp_at(self, va, n):
        need(CP_BASE <= va and va + n <= CP_BASE + len(self.cp), "a place outside the coprocessor's program: %#x" % va)
        return self.cp[va - CP_BASE:va - CP_BASE + n]


def switches(body, files):
    """[(line, place in the line, off bytes, the line's stock bytes)] of the four parts, checked against cpapp-b.bin."""
    out = []
    for name in PARTS:
        s = body["switch"][name]
        old, new, at = bytes.fromhex(s["old"]), bytes.fromhex(s["new"]), s["at"]
        need(len(old) == len(new) and 2 <= len(old) <= 6 and not len(old) % 2 and not at % 2 and old != new, "%s: whole Thumb instructions" % name)
        need(files.cp_at(at, len(old)) == old, "%s: cpapp-b.bin does not hold %s at %#x" % (name, s["old"], at))
        line = at & ~63
        need(at + len(old) <= line + 64, "%s: the change crosses a 64-byte line" % name)
        out.append((line, at - line, new, files.cp_at(line, 64)))
        check_switch(name, old, new, files, at)
    need(len({o[0] for o in out}) == 4, "two switches in one line")
    return out


def check_switch(name, old, new, files, at):
    """The instruction before and after is the one the part's rule names (module text), on every body."""
    h = struct.unpack("<%dH" % (len(old) // 2), old)
    n = struct.unpack("<%dH" % (len(new) // 2), new)
    if name == "temporal":
        need(h == (0x2A03,) and n == (0x2201,), "temporal: cmp r2, #3 to movs r2, #1")
        need(files.cp_at(at - 4, 4) == bytes.fromhex("92f8ad20"), "temporal: ldrb.w r2, [r2, #0xad] comes just before")
    elif name == "luminance":
        need(n == (0x2101,) and (h == (0x2902,) or (h[0] & 0xFD07) == 0xB101 and files.cp_at(at + 2, 2) == b"\x02\x29"),
             "luminance: cmp r1, #2 (or the cbz r1 just before it) to movs r1, #1")
    elif name == "color":
        need(h == (0x5C8A,) and n == (0x2200,), "color: ldrb r2, [r1, r2] to movs r2, #0")
    elif len(h) == 1:
        need(h == (0x5A51,) and n == (0xB2C9,), "high_iso: ldrh r1, [r2, r1] to uxtb r1, r1")
    else:                                              # with the constant before it: movw r1, #offset; ldrh r1, [r2, r1]
        need(len(h) == 3 and h[2] == 0x5A51 and h[0] & 0xFBF0 == 0xF240 and h[1] >> 8 & 0x8F == 1, "high_iso: movw r1, #offset; ldrh r1, [r2, r1]")
        need(n[0] & 0xFBF0 == 0xF240 and n[1] >> 8 & 0x8F == 1 and n[2] == 0xB2C9, "high_iso: to movw r1, #gain; uxtb r1, r1")


def lefts(body):
    """[(address, count, part, the camera's value, the earlier step's)]; each within one line. None on a body no kit had such a step for."""
    out = []
    for x in body.get("left", []):
        need(x["part"] in PARTS and 1 <= x["count"] <= 10 and (x["address"] & 63) + x["count"] <= 64, "a [[left]] entry within one line")
        need(0 <= x["stock"] < 256 and 0 <= x["value"] < 256 and x["stock"] != x["value"], "a [[left]] entry's two values")
        out.append((x["address"], x["count"], PARTS.index(x["part"]), x["stock"], x["value"]))
    need(len(out) <= 8, "at most 8 [[left]] entries")
    return out


def items(body):
    """(titles, rows) of the body's items: the five of the noise reduction, and the roll lock's where the body file has its places."""
    return (TITLES + (ROLL_TITLE,), ROWS + (2,)) if "roll" in body else (TITLES, ROWS)


def rolls(body, files, taken):
    """[(line, place in the line, on bytes, the line's stock bytes)] of the roll lock's places, in the order they are written (ROLL's), checked against
    cpapp-b.bin; none on a body without [roll]. `taken`: the lines of the noise reduction's switches."""
    if "roll" not in body:
        return []
    need(set(body["roll"]) == set(ROLL), "[roll] has the five places %s" % ", ".join(ROLL))
    out, at = [], {}
    for name, (old, new) in ROLL.items():
        s = body["roll"][name]
        at[name] = a = s["at"]
        need((s["old"], s["new"]) == (old, new) and not a % 2, "roll %s: %s becomes %s" % (name, old, new))
        need(files.cp_at(a, 2) == bytes.fromhex(old), "roll %s: cpapp-b.bin does not hold %s at %#x" % (name, old, a))
        need(a & ~63 not in taken, "roll %s: its line is one of the noise reduction's" % name)
        out.append((a & ~63, a & 63, bytes.fromhex(new), files.cp_at(a & ~63, 64)))
    check_roll(files, at)
    return out


def shape(code):
    """(a digest of Thumb-2 code with its addresses left out, the addresses it builds in the order they are whole): what movw and movt load and where bl
    and b.w go is not in the digest, all else is."""
    h, out, low, built, k = struct.unpack("<%dH" % (len(code) // 2), code), [], {}, [], 0
    while k < len(h):
        a, wide = h[k], h[k] >> 11 >= 0x1D
        b = h[k + 1] if wide else 0
        if a & 0xFB70 == 0xF240 and not b & 0x8000:          # movw, movt: i:imm4:imm3:imm8
            v, r = (a & 15) << 12 | (a >> 10 & 1) << 11 | (b >> 12 & 7) << 8 | b & 0xFF, b >> 8 & 15
            if a & 0x80:
                built.append(v << 16 | low.get(r, 0))
            else:
                low[r] = v
            a, b = a & ~0x040F, b & ~0x70FF
        elif a & 0xF800 == 0xF000 and b & 0x9000 == 0x9000:   # bl, b.w
            a, b = 0xF000, b & 0xD000
        out += [a, b] if wide else [a]
        k += 2 if wide else 1
    return hashlib.sha256(struct.pack("<%dH" % len(out), *out)).hexdigest(), built


def check_roll(files, at):
    """The code around the five places is the one the rules name (module text), on every body: the filter's first 212 bytes (its check, the gate, the
    path for a held axis to its jump to the end) and the three functions, all but the addresses in them; and both name the same results."""
    need(all(at[n] == at["xy_a"] + o for n, o in ROLL_AT.items()), "the roll lock's places are not at their distances in the three functions")
    built = {}
    for name, (back, n, want) in ROLL_SHAPE.items():
        got, built[name] = shape(files.cp_at(at["gate" if name == "filter" else "xy_a"] - back, n))
        need(got == want, "roll lock: Sony's %s is not the code the change was made for" % name)
    v = built["getters"][0]
    need(built["getters"] == [v, v + 2, v + 4, v + 4], "roll lock: the three functions do not hand out one record")
    need(built["filter"][0] == v and built["filter"][2] == v + 4, "roll lock: the held path does not clear what the functions hand out")


def step_end(body, files):
    """Where Sony's mode change step ends: {slot, old: the word of its class the step is deleted through and Sony's function there; table, run: the
    class's function table (steps.py: found by the class's name) and its run function; first, last, reg: the piece of Sony's step thread that runs
    a step, and where it notes that none is at work, with the register that holds the step}.

    The thread notes the step it has taken as the one at work (its own field +0x88), runs it, deletes it and clears the note, both calls through
    the class of the step itself. So the word is called once for each mode change, on the same thread, when Sony's routine has ended."""
    try:
        s = ogmenu.sony(body["menu"], files)
    except ogmenu.steps.Wrong as e:
        raise Refused(str(e))
    table = s.t["mode"]
    end, gone = (s.rv.get(table + ogmenu.steps.END + o) for o in (0, 8))
    code = lambda pc, n: [files.u32(pc + 4 * k) for k in range(n)]
    # the deleting function: the class's destructor, then the memory given back as its last jump
    w = code(gone, 16) if gone and gone < files.seg0_end else []
    jump = next((k for k, x in enumerate(w) if x >> 26 == 0x05), 0)
    calls = [s.call(gone + 4 * k) for k in range(jump + 1) if w[k] >> 26 in (0x25, 0x05)]
    need(jump and len(calls) == 2 and calls[0] == end, "the mode change step's class: +0x18 is not the function that deletes a step")
    found = []
    for r in range(19, 29):
        call = lambda o: struct.pack("<4I", 0xF9400000 | r << 5, 0xF9400001 | o // 8 << 10, 0xAA0003E0 | r << 16, 0xD63F0020)
        at = -1                                          # ldr x0, [xR]; ldr x1, [x0, #run or #delete]; mov x0, xR; blr x1
        while (at := files.app.find(call(ogmenu.steps.RUN - ogmenu.steps.END), at + 1, files.seg0_end)) >= 0:
            gone_at = files.app.find(call(8), at + 16, at + 0x100)
            if at % 4 or gone_at < 0:
                continue
            taken = [x >> 5 & 31 for x in code(at - 0x60, 0x18) if x & 0xFFFFFC1F == 0xF9000000 | 0x88 // 8 << 10 | r]         # str xR, [xT, #0x88]
            clear = [k for k, x in enumerate(code(gone_at + 16, 4)) if taken and x == 0xF9000000 | 0x88 // 8 << 10 | taken[-1] << 5 | 31]
            through = 0xD65F03C0 not in code(at + 16, (gone_at - at) // 4 - 4)           # no return between the two
            if taken and clear and through:
                found.append((at, gone_at + 16 + 4 * clear[0], r))
    need(len(found) == 1, "Sony's step thread: %d places that run a step and delete it" % len(found))
    return {"slot": table + ogmenu.steps.END + 8, "old": gone, "table": table, "run": s.run["mode"], "first": found[0][0], "last": found[0][1], "reg": found[0][2]}


class Image:
    """The items' records as they will lie in the block's own data pages (from IMAGE_AT on), and what the block fills in: fix entries (offset, kind,
    value): "page" the pages' address + an offset, "block" the block's + a symbol, "label" a label's number."""

    def __init__(self):
        self.b, self.fix = bytearray(), []

    def add(self, data):
        at = IMAGE_AT + len(self.b)
        self.b += data + bytes(-len(data) % 8)
        return at

    def put(self, at, fmt, *v):
        struct.pack_into(fmt, self.b, at - IMAGE_AT, *v)


def menu_of(body, files):
    """What the block needs of the menu: (the #define lines, the Image, the install list's bytes and length, the options' numbers)."""
    m = body["menu"]
    a, it = m["appfw"], body["item"]
    lay = ogmenu.LAYOUTS[a["layout"]]
    sub, take, sh = bool(lay.get("subpage")), bool(lay.get("takeover")), lay["shift"]
    desc, rows = (ogmenu.fx6_images if sub else ogmenu.item_images)(m, files, len(a["takeover"]["rows"]) if take else 2)
    rb = lay["row_bytes"]
    d, r = bytearray(desc), bytearray(rows[rb:2 * rb])                  # row 1: no text of Sony's in it
    titles, counts = items(body)
    if not sub:
        # the key events: those of Movie Settings' own items, which stand for "no key" there (the Open Gate item's are its custom key's)
        kids = [files_ptr(files, a["page"] + 0x78 + sh + 16 * k) for k in range(8)]
        ev = {files.at(k + 0x18, 8) for k in kids}
        need(len(ev) == 1 and len(set(struct.unpack("<II", next(iter(ev))))) == 1, "Movie Settings' first items have no one pair of empty key events")
        d[0x18:0x20] = next(iter(ev))
    n = sum(counts)
    if take:
        host = hosts(body, files, a["takeover"], lay)
        leaf_no = [h["leaf"] for h in host]
        opts = [h["option0"] + k for h, c in zip(host, counts) for k in range(c)]
    else:
        leaf_no, opts = list(range(it["data_index"], it["data_index"] + len(counts))), list(range(it["option0"], it["option0"] + n))
    need(a["item"]["data_index"] not in leaf_no, "the items' numbers are the Open Gate item's")
    need(not set(opts) & set(range(a["item"]["option0"], a["item"]["option0"] + (8 if not take else len(a["takeover"]["rows"])))), "the options are the Open Gate item's")
    on, off = it.get("on_text"), it.get("off_text", a["off_text"])
    need(all(t is None or t >> 24 == 2 for t in (on, off)), "on_text, off_text: texts of Sony's")
    # the labels' order: the items' titles, Custom, On
    im = Image()
    page = lambda at, to: im.fix.append((at, 0, to))
    block = lambda at, name: im.fix.append((at, 1, name))
    label = lambda at, k: im.fix.append((at, 2, k))
    descs = [im.add(bytes(d)) for _ in counts]
    rows_at = [im.add(bytes(r)) for _ in range(n)]
    help_at, rows_ptr, fn = (0x04, lay["rows_at"], 0x68) if sub else (0x0C, 0x58 + sh, 0x70 + sh)
    j = 0
    for i, c in enumerate(counts):
        label(descs[i], i)
        label(descs[i] + help_at, i)
        im.put(descs[i] + lay["leaf_count_at"], "<I", c)
        page(descs[i] + rows_ptr, rows_at[j])
        fns = ((0x00, "nr_one"), (0x08, "nr_get%d" % i), (0x10, "nr_set%d" % i)) + \
              (((0x18, "nr_get%d" % i), (0x20, "nr_get%d" % i), (0x60, "nr_zero")) if sub else ((0x18, "nr_commit"), (0x38, "nr_zero")))
        for o, name in fns:
            block(descs[i] + fn + o, name)
        for k in range(c):
            w = rows_at[j]
            im.put(w, "<I", opts[j])
            if lay["alias"]:
                im.put(w + 4, "<I", opts[j])
            im.put(w + lay.get("value_at", 0x34), "<I", k)
            for o in (lay["text_at"], lay["help_at"]):
                if k == 1 or (k == 0 and on):
                    im.put(w + o, "<I", off if k else on)
                else:
                    label(w + o, len(titles) + (0 if k else 1))
            if lay["row_ptrs"]:
                block(w + lay["cond_at"], "nr_one")
                block(w + lay["inhibit_at"], "nr_zero")
            j += 1
    # install()'s list
    ins = b""
    if take:
        tk = a["takeover"]
        need(tk["group_table"] < files.seg0_end, "the page table is in the first segment")
        ins += b"".join(struct.pack("<4I", tk["group_table"] + 4 * h["leaf"], h["group"], a["item"]["group"], 0) for h in host)
        j = 0
        for i, h in enumerate(host):
            for k in range(counts[i]):
                ins += struct.pack("<4I", tk["option_array"] + 8 * opts[j], h["rows"] + rb * k, rows_at[j], 0)
                j += 1
        ins += b"".join(struct.pack("<4I", tk["leaf_array"] + 8 * h["leaf"], h["leaf_va"], descs[i], 0) for i, h in enumerate(host))
    else:
        same = [(o, o) for o in opts]
        item_of = [no for no, c in zip(leaf_no, counts) for _ in range(c)]
        lists = {"leaf": list(zip(leaf_no, descs)), "opt": list(zip(opts, rows_at)), "om": list(zip(opts, item_of)), "oa": same,
                 "al": same + [(it.get("sep_alias"), a["item"].get("sep_option"))], "dm": [(x, x) for x in leaf_no], "md": [(x, x) for x in leaf_no],
                 "dg": [(x, a["item"]["group"]) for x in leaf_no]}
        if lay["alias"]:
            need(it["sep_alias"] not in opts, "the separator's alias is one of the options")
        for name in (k for k in ogmenu.CONTAINERS if k in a["containers"]):
            wide = name in ("leaf", "opt")
            at = im.add(b"".join(struct.pack("<iIQ", k, 0, 0) if wide else struct.pack("<ii", k, v) for k, v in lists[name]))
            if wide:
                for k, (_no, to) in enumerate(lists[name]):
                    page(at + 16 * k + 8, to)
            ins += struct.pack("<IIHHHH", a["inserters"][name], a["containers"][name], at, len(lists[name]), wide, 0)
    kids_at = im.add(b"".join(struct.pack("<QQQ" if sub else "<QQ", no, *([0] * (2 if sub else 1))) for no in leaf_no))
    for i in range(len(counts)):
        page(kids_at + (24 if sub else 16) * i + 8, descs[i])
    # the page's children with all menus' items: Sony's, up to three of the other menus', ours. The block's own pages hold the records (and
    # on a sub-page the whole list of children); the constant pages come after them
    most = a["page_count0"] + 3 + len(counts)
    konst_at = -(-max(IMAGE_AT + len(im.b), kids_at + (24 * most if sub else 0)) // 0x1000) * 0x1000
    need(konst_at <= 0x2000, "the items do not fit two data pages")
    out = ["#define HAVE_TAKEOVER %d" % take, "#define HAVE_SUBPAGE %d" % sub, "#define PAGE_VA 0x%xUL" % a["page"], "#define PAGE_COUNT0 %dU" % a["page_count0"],
           "#define PAGE_COUNT_OFF 0x%xUL" % a["page_count_off"], "#define PAGE_MAX %dU" % most, "#define KONST_AT 0x%xUL" % konst_at,
           "#define PAGE_KIDS_AT 0x%xUL" % (0x10 if sub else 0x70 + sh), "#define KIDS_AT 0x%xUL" % kids_at,
           "#define IMAGE_AT 0x%xUL" % IMAGE_AT, "#define IMAGE_LEN 0x%xUL" % len(im.b), "#define NFIX %du" % len(im.fix), "#define NINS %du" % (len(ins) // 16)]
    if sub:
        c, kid = a["cache"], lambda i: (files.u32(a["kids0"] + 24 * i), files_ptr(files, a["kids0"] + 24 * i + 8))
        need("page" in body and files.u32(a["page"]) == a["page_menu_id"] and files_ptr(files, a["page"] + 0x10) == a["kids0"], "the page is not the body file's")
        need(kid(0)[1] == body["hook"]["record"] and kid(a["page_count0"] - 1)[0] == a["last_kid"], "the page's first or last child is not the body file's")
        need(leaf_no[-1] < c["leaves"] and opts[-1] < c["rows"], "the items' numbers are past the caches' ends")
        out += ["#define LC_GOT 0x%xUL" % c["leaf_got"], "#define LC_VA 0x%xUL" % c["leaf"], "#define RC_GOT 0x%xUL" % c["row_got"],
                "#define RC_VA 0x%xUL" % c["row"], "#define LEAF_NO0 %dU" % leaf_no[0]]
    else:
        out += ["#define PAGE_VIS_AT 0x%xUL        /* the page's own visibility function, called once before the items are added */" % (a["page"] + 0x20)]
        need(not any(files.at(a["page"] + 0x70 + sh + 16 * a["page_count0"], 16 * (most - a["page_count0"]))), "Movie Settings' next child slots are not free")
    return out, im, ins, opts, konst_at


def files_ptr(files, va):
    """The relocation of appFw.so at `va` (a pointer in a record)."""
    if not hasattr(files, "_rel"):
        files._rel = ogmenu.rela(files.app)
    need(va in files._rel, "no pointer at %#x" % va)
    return files._rel[va]


def hosts(body, files, tk, lay):
    """The FX3's branch: leaves the body never shows, one for each item, whose numbers and rows' numbers the items take: checked in the two plain arrays."""
    out, seen = [], set()
    counts = items(body)[1]
    need(len(body["host"]) == len(counts), "%d [[host]] entries" % len(counts))
    for h, n in zip(body["host"], counts):
        no, leaf = h["leaf"], files_ptr(files, tk["leaf_array"] + 8 * h["leaf"])
        need(no not in seen, "a hidden leaf twice")
        seen.add(no)
        need(not any(files.at(leaf + lay["leaf_cols_at"], lay["leaf_columns"])) and files.u32(leaf + lay["leaf_count_at"]) >= n,
             "leaf %d is shown on a body of this branch, or has too few rows" % no)
        rows = files_ptr(files, leaf + 0x58 + lay["shift"])
        for k in range(n):
            need(files_ptr(files, tk["option_array"] + 8 * (h["option0"] + k)) == rows + lay["row_bytes"] * k and
                 files.u32(rows + lay["row_bytes"] * k) == h["option0"] + k, "leaf %d: row %d is not option %d" % (no, k, h["option0"] + k))
        out.append({"leaf": no, "option0": h["option0"], "group": files.u32(tk["group_table"] + 4 * no), "leaf_va": leaf, "rows": rows})
    return out


def pool(body, files):
    """(pool.h, a function of the block's symbols that gives the constant data pages, where they begin in the block's data)."""
    m = body["menu"]
    a, lo, cp = m["appfw"], m["libobj"], m["coprocessor"]
    place = lambda line, at, old, new, part, ref: struct.pack("<I4B10s10s", line, at, len(new), part, ref, old, new)
    so, mo = files.data[lo.get("lib", "libObj.so")], files.data[lo.get("mktext_lib", lo.get("lib", "libObj.so"))]
    if "mktext_symbol" in lo:
        v, d_, _t = files.symbol(lo["mktext_lib"], lo["mktext_symbol"])
        need(d_ and v == lo["mktext"], "%s does not define the text maker at %#x" % (lo["mktext_lib"], lo["mktext"]))
    menu, im, ins, opts, konst_at = menu_of(body, files)
    sw, lf, run, end, rfr = switches(body, files), lefts(body), body["mode_change"], step_end(body, files), a["rec_frame_rate"]["items"]
    rl = rolls(body, files, {ln for ln, *_ in sw})
    need(not {ln for ln, *_ in rl} & {ad & ~63 for ad, *_ in lf}, "a line of the roll lock's holds an earlier step's byte")
    lines = list(dict.fromkeys((ln, st) for ln, _at, _new, st in sw + rl))    # each line once: the switches' four first, in their order
    names = list(items(body)[0]) + ["Custom"] + ([] if body["item"].get("on_text") else ["On"])
    # the constant pages: the block reads them, nothing writes them after the loader
    text = lambda t: t.encode("ascii") + b"\0"
    parts = [("S_ALLOC", text("_Z9dmm_allocjPj")), ("S_FREE", text("_Z8dmm_freej")), ("S_XFER", text("sen_dma_transfer")),
             ("S_INST", text("_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv")), ("S_MEM", text("/dev/mem")), ("S_SELF", text("/proc/self/mem")),
             *([("S_MKTEXT", text(lo["mktext_symbol"]))] if "mktext_symbol" in lo else []), ("K_RFR", b"".join(struct.pack("<II", *x) for x in rfr)), ("K_OPTS", struct.pack("<%dI" % len(opts), *opts)),
             ("K_GTEXT", so[lo["inst"]:lo["inst"] + 28] + mo[lo["mktext"]:lo["mktext"] + 32]), ("K_LABELS", b"".join(map(text, names))),
             ("K_INS", ins), ("K_LINES", b"".join(st for _ln, st in lines)),
             # the coprocessor's places: the four parts' instructions, then what an earlier step may have left, then the roll lock's instructions
             ("K_PLACES", b"".join(place(ln, at, st[at:at + len(new)], new, p, lines.index((ln, st))) for p, (ln, at, new, st) in enumerate(sw)) +
                          b"".join(place(ad & ~63, ad & 63, bytes([was]) * n, bytes([left]) * n, p, LEFT) for ad, n, p, was, left in lf) +
                          b"".join(place(ln, at, st[at:at + len(new)], new, len(PARTS), lines.index((ln, st))) for ln, at, new, st in rl)),
             ("K_IMAGE", bytes(im.b)), ("K_FIX", bytes(8 * len(im.fix)))]
    off, konst = {}, bytearray()
    for name, data in parts:
        off[name] = len(konst)
        konst += data + bytes(-len(data) % 8)

    def constants(sym):
        out = bytearray(konst)
        out[off["K_FIX"]:] = b"".join(struct.pack("<HHI", at, kind, sym[v] if kind == 1 else v) for at, kind, v in im.fix)
        need(len(out) == len(konst), "the fix list's length")
        return bytes(out)
    pool_h = ["/* Generated by %s for the %s %s. Do not edit. */" % (FEATURE, body["model"], body["firmware"]),
           "#define MAGIC 0x%08xu" % body["magic"], "#define APPFW_DLSYM 0x%xUL" % a["dlsym"],
           "#define APPFW_SYSTEM_MODE 0x%xUL" % a["system_mode"] if "system_mode" in a else "#define NO_SYSMODE 1",
           "#define END_OLD 0x%xUL             /* the function that deletes a mode change step, and the two getters of the mode it leaves */" % end["old"],
           "#define MODE_SUB 0x%xUL" % run["sub"], "#define MODE_OUTER 0x%xUL" % run["outer"],
           "#define NRFR %du" % len(rfr), "#define NLABELS %du" % len(names),
           "#define BUF_PHYS_LO 0x%xUL" % cp["buffer_phys"][0], "#define BUF_PHYS_HI 0x%xUL" % cp["buffer_phys"][1],
           "#define LIBOBJ_INST 0x%xUL" % lo["inst"], "#define LIBOBJ_MKTEXT 0x%xUL" % lo["mktext"], "#define LIBOBJ_IMPL 0x%xUL" % lo["impl"],
           "#define HAVE_MKTEXT_SYM %d" % ("mktext_symbol" in lo),
           "#define HAVE_ROLL %d" % bool(rl), "#define NROLL %du" % len(rl), "#define NPLACE %du" % (len(sw) + len(lf) + len(rl)),
           *menu, "/* the constant data pages, from H.data + KONST_AT (K_LINES: the lines as in the camera's own cpapp-b.bin) */", *("#define %s 0x%xUL" % x for x in off.items())]
    return "\n".join(pool_h) + "\n", constants, konst_at


def compile_block(pool_text):
    """nr.c with this pool.h: (text bytes, {symbol: address})."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "nr.c").write_bytes((HERE / "nr.c").read_bytes())
        (td / "pool.h").write_bytes(pool_text.encode("ascii"))
        (td / "link.ld").write_text(ogmenu.LINK.replace("ENTRY(og_get)", "ENTRY(nr_hook)"), encoding="ascii")
        obj, elf = td / "nr.o", td / "nr.elf"
        for cmd in (ogmenu.zig() + ogmenu.CFLAGS + TINY + ["-c", str(td / "nr.c"), "-o", str(obj)],
                    ogmenu.zig() + ["-target", "aarch64-linux-gnu", "-nostdlib", "-static", "-Wl,-T," + str(td / "link.ld"), str(obj), "-o", str(elf)]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            need(r.returncode == 0, "the block does not compile:\n" + r.stderr[-3000:])
        return ogmenu.elf_text(elf.read_bytes())


def block_image(body, code):
    img = bytearray(code)
    img += bytes((-len(img)) % 16)
    need(struct.unpack_from("<II", img, 0) == (body["magic"], 1) and not any(img[8:24]), "the header is not first")
    return bytes(img)


def dialog_jump(m, files):
    """(address, its instruction, ours), or None. Sony explains a row that can not be chosen with a dialog; the handler of Enter on it knows
    the entries of Sony's own that can open it, and for any other it runs into an assert, which stops the camera. The Open Gate module turns
    the last branch to that assert to the handler's page-return path. This module must not write the same place, so it puts a jump to that
    path on the assert's first instruction: with either of the two, or both, an unknown entry returns to its page. Every branch to the
    assert in the program is one of this handler's own (looked through on all bodies), and the path sets all it uses itself."""
    d = m["appfw"].get("dialog")
    if not d:
        return None
    at, old = d["target_old"], files.u32(d["target_old"])
    need(files.at(d["site"], 4) == ogmenu.b_cond(d["site"], at, 1) and old & 0x9F000000 == 0x90000000, "the dialog's assert is not where the body file has it")
    return at, struct.pack("<I", old), struct.pack("<I", 0x14000000 | (d["target_new"] - at) >> 2 & 0x3FFFFFF)


def module_header(body, files, image, sym):
    """What pb2mod.module takes: the Open Gate module's guards on Movie Settings' record, the dialog's jump where the body needs it, the
    block, and two pointers: the hook's and the mode change step's."""
    m = body["menu"]
    lay = ogmenu.LAYOUTS[m["appfw"]["layout"]]
    H = ogmenu.module_header({**m, "appfw": {k: v for k, v in m["appfw"].items() if k != "dialog"}}, files, image,
                             {"og_page_vis": 0, **{"og_run_" + k: 0 for k in ogmenu.steps.CLASSES}})   # its pointers are not used here
    dlg = dialog_jump(m, files)
    if dlg:
        at, old, new = dlg
        H["s0"] += [{"off": at - 16, "kind": 0, "stock": files.at(at - 16, 16), "changed": b""}, {"off": at, "kind": 1, "stock": old, "changed": new},
                    {"off": at + 4, "kind": 0, "stock": files.at(at + 4, 16), "changed": b""}]
    hk, end, e = body["hook"], step_end(body, files), catalib.Elf(files.app)
    rel = ogmenu.relocated(files.app)
    # the hook's record before the pointer: the 16-byte halves, or what of them is no pointer
    clean = lambda o, n: not rel & set(range(hk["record"] + o, hk["record"] + o + n))
    parts = [x for o in (0x00, 0x10) for x in ([(o, 16)] if clean(o, 16) else [(q, 8) for q in (o, o + 8) if clean(q, 8)])]
    guards = [{"off": hk["record"] + o, "kind": 0, "stock": files.at(hk["record"] + o, n), "changed": b""} for o, n in parts]
    need(sum(n for _o, n in parts) >= 16, "the hook's record holds too little that can be checked")
    ptr = []
    for va, old, new in ((hk["record"] + hk["at"], hk["old"], sym["nr_hook"]), (end["slot"], end["old"], sym["nr_end"])):
        need(e.relative(va) == old, "the pointer at %#x is not the one the body file names" % va)
        ptr.append({"va": va, "old": old, "new": new})
    if lay.get("subpage"):                               # the page is the items' own: its hook, whose record is guarded already
        need(ptr[0]["va"] == H["ptr"][0]["va"] != ogmenu.load_body(OG / "bodies" / ("%s-%s.toml" % (m["model"], m["firmware"])))["appfw"]["hook"]["leaf"] + hk["at"],
             "the hook is not the page's, or is the Open Gate menu's own")
    else:
        need(ptr[0]["va"] != H["ptr"][0]["va"], "the hook is the Open Gate menu's own")
        need(hk["old"] == m["appfw"]["page_vis_old"], "the hook's function is not Sony's \"always\"")
        # of Movie Settings' record what this module goes by: its number, title and flags. The columns after them say on which products
        # Sony shows the page; they are the Open Gate module's own last guard
        pg = m["appfw"]["page"]
        H["ds"] = [x for x in H["ds"] if x["off"] in (pg, pg + 0x10)] + guards
        need([(x["off"], len(x["stock"])) for x in H["ds"][:2]] == [(pg, 16), (pg + 0x10, 16)], "the page's guards")
    H["ptr"] = ptr
    return H


def build(body_path, firmware):
    """The feature's inputs (catalogue/tools/records.py) for one body: one module, for NTSC and PAL alike."""
    import import_design
    import pb2mod
    import records
    body = load_body(body_path)
    files = Files(body["menu"], firmware)
    text, constants, konst_at = pool(body, files)
    code, sym = compile_block(text)
    image, konst = block_image(body, code), constants(sym)
    m = pb2mod.module(module_header(body, files, image, sym), body["design"], "code")
    # the constant data pages, before anything of Sony's points at the block
    k = next(i for i, o in enumerate(m["ops"]) if o["op"] == "ptr" and o["file"] == "appFw.so")
    m["ops"][k:k] = [{"op": "write", "space": "app", "file": ".data", "addr": hex(konst_at + o), "old": bytes(len(konst[o:o + 4096])).hex(),
                      "new": konst[o:o + 4096].hex()} for o in range(0, len(konst), 4096)]
    modules, allocs = import_design.convert({"targets": [{"modules": [m]}]}, records.Stock(files.app))
    # core interface 3: the first whose data slot has room for this block's three or four pages beside the other menus' (platform/core_api.json)
    inputs = {"design": body["design"], "design_build": body.get("design_build"),
              "from": "%s: nr.c with %s and the Open Gate menu's body file" % (FEATURE, Path(body_path).name),
              "core_api_min": 3, "allocs": allocs, "modules": modules, "note": body.get("note", "")}
    records.check_inputs(inputs)
    return inputs, ["%s: block %d B, constants %d B" % (body["design"], len(image), len(konst))]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nrmenu.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("pool", "build"))
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True, help="the body's extracted update (the folder that holds 0700_part_image)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "pool":
            body = load_body(a.body)
            catalib.write_text(a.out, pool(body, Files(body["menu"], a.firmware))[0])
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
