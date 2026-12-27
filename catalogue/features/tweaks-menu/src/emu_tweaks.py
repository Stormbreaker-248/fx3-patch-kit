# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (FX3 Patch Kit, 2026-12-27), not in Arcane Lantern's original. Based on Arcane Lantern's work.
"""Runs the "Tweaks" block (tweaks.c) on the camera's own appFw.so in an emulator, and Sony's own code that lists the main menu on the result.

Sony's list builder (0x1dbea9c) runs as it is: the tabs, groups and entries it lists with the block in place are compared with what it
lists without. Stood in for: the product number, the settings Sony keeps in shared memory (all zero, but stills or movie), the text maker,
dlsym and the system calls. The Open Gate menu's item is put there as its block leaves it (its own emulation shows that).

    python catalogue/features/tweaks-menu/src/emu_tweaks.py --firmware DIR
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tweaksmenu as T  # noqa: E402
import unicorn as U  # noqa: E402
import unicorn.arm64_const as A  # noqa: E402

BASE, BLOCK, DATA, STACK, HEAP, STOP, LIBOBJ, OUT = 0x7000000000, 0x7100000000, 0x7100100000, 0x7200000000, 0x7300000000, 0x7400000000, 0x7500000000, 0x7600000000
UTIL, BUILD, LOCK, UNLOCK, PRODUCT, MODAL, MOVIE = 0x4316888, 0x1DBEA9C, 0x2AA1EA8, 0x2AA1AB4, 0x16F0B58, 0x293CD58, 0x2931074
MEMCPY, MEMSET = 0x1591C40, 0x1591B10                  # appFw.so's imports
SETTINGS = (0x2900000, 0x2A00000)                      # the readers of Sony's shared settings
SONYS = (8, 31, 68, 139, 283, 335, 601, 872)           # some of Sony's own sub-pages (31, Movie Settings, lists nothing with every setting zero)
OG_DESC = HEAP + 0x40000
FIELDS = ("label", "vis", "moved", "staged", "commits", "err", "wrote", "undo_failed")
reg = lambda k: getattr(A, "UC_ARM64_REG_X%d" % k)


class World:
    def __init__(self, firmware):
        self.body = T.ogmenu.load_body(T.BODY)
        self.files = f = T.ogmenu.Files(self.body, firmware)
        self.image, self.sym = T.compile_block(T.pool(self.body, f))
        self.H = T.header(f, self.image, self.sym)
        self.rooms, self.sites = T.battery(f.app)
        e = T.catalib.Elf(f.app)
        img = bytearray((max(p[3] + p[6] for p in e.loads) + 0xFFF) & ~0xFFF)
        for p in e.loads:
            img[p[3]:p[3] + p[5]] = f.app[p[2]:p[2] + p[5]]
        for va, v in T.ogmenu.rela(f.app).items():
            struct.pack_into("<Q", img, va, BASE + v)
        self.stock = bytes(img)


class Cam:
    def __init__(self, W, movie=1, og=True, extra=0, module=True, fail=None):
        self.W, self.fail, self.pokes, self.fds, self.next, self.written = W, dict(fail or {}), 0, 0, 0x01000100, []
        self.mu = mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        mu.mem_map(BASE, len(W.stock) + 0x100000 & ~0xFFFF, U.UC_PROT_ALL)
        mu.mem_write(BASE, W.stock)
        for at, n in ((BLOCK, 0x10000), (DATA, 0x1000), (STACK, 0x100000), (HEAP, 0x100000), (STOP, 0x1000), (LIBOBJ, 0x400000), (OUT, 0x100000)):
            mu.mem_map(at, n, U.UC_PROT_ALL)
        lo, so = W.body["libobj"], W.files.data["libObj.so"]
        self.lo = lo
        for at, n in ((lo["inst"], 28), (lo["mktext"], 32)):
            mu.mem_write(LIBOBJ + at, so[at:at + n])
        self.w64(LIBOBJ + lo["impl"], 0 if "table" in self.fail else HEAP + 0x1000)
        self.w64(HEAP + 0x1020, HEAP + 0x2000)
        self.w64(HEAP, BASE + UTIL)                                       # Sony's object of the menu's functions
        img = bytearray(W.image)
        struct.pack_into("<QQ", img, 8, BASE, DATA)
        mu.mem_write(BLOCK, bytes(img))
        if module:
            for s in W.H["s0"] + W.H["ds"]:
                assert bytes(mu.mem_read(BASE + s["off"], len(s["stock"]))) == s["stock"], "a guard does not hold: %#x" % s["off"]
            for s in W.H["s0"]:
                if s["kind"] == 1:
                    mu.mem_write(BASE + s["off"], s["changed"])
            self.w64(BASE + T.HOOK + 0x20, BLOCK + W.sym["tw_hook"])
        if og:
            self.open_gate(extra)
        self.movie = movie
        self.start = bytes(mu.mem_read(BASE, len(W.stock)))
        a = W.body["appfw"]
        self.fn(BASE + a["dlsym"], lambda: self.ret(0 if "dlsym" in self.fail else LIBOBJ + lo["inst"]))
        self.fn(LIBOBJ + lo["mktext"], self.mktext)
        self.texts = {}
        for at in (LOCK, UNLOCK):
            self.fn(BASE + at, lambda: self.ret(0))
        self.fn(BASE + PRODUCT, lambda: self.ret(2))                      # the product whose column the FX3's records are read by
        self.fn(BASE + MEMCPY, self.memcpy)
        self.fn(BASE + MEMSET, self.memset)
        mu.hook_add(U.UC_HOOK_CODE, self.setting, begin=BASE + SETTINGS[0], end=BASE + SETTINGS[1])
        mu.hook_add(U.UC_HOOK_INTR, self.svc)
        mu.mem_write(HEAP + 0x3000, struct.pack("<III", 0, 1, movie))

    def open_gate(self, extra):
        """Movie Settings as the Open Gate menu's block leaves it; extra: more items behind it (another menu's)."""
        a = self.W.body["appfw"]
        tk, page, n = a["takeover"], BASE + a["page"], a["page_count0"]
        self.w32(OG_DESC + 0x14, a["page_menu_id"])
        self.mu.mem_write(OG_DESC + 0x14 + 0x17, bytes(c == a["column"] for c in range(9)))
        self.mu.mem_write(OG_DESC + 0x20, struct.pack("<III", 0x289, 0xB1, 0x101))
        self.w64(OG_DESC + 0x50, BLOCK + self.W.sym["tw_one"])
        self.w64(BASE + tk["leaf_array"] + 8 * 792, OG_DESC)
        for k in range(1 + extra):
            self.w64(page + 0x50 + 16 * (n + k), 792 if not k else 900 + k)
            self.w64(page + 0x58 + 16 * (n + k), OG_DESC if not k else HEAP + 0x50000 + 0x100 * k)
        self.w32(page + a["page_count_off"], n + 1 + extra)
        self.w32(BASE + tk["group_table"] + 4 * 792, 0)

    # memory and calls
    def w32(self, at, v): self.mu.mem_write(at, struct.pack("<I", v))
    def w64(self, at, v): self.mu.mem_write(at, struct.pack("<Q", v))
    def r32(self, at): return struct.unpack("<I", self.mu.mem_read(at, 4))[0]
    def r64(self, at): return struct.unpack("<Q", self.mu.mem_read(at, 8))[0]
    def data(self): return dict(zip(FIELDS, struct.unpack("<8I", self.mu.mem_read(DATA, 32))))

    def ret(self, v):
        self.mu.reg_write(reg(0), v)
        self.mu.reg_write(A.UC_ARM64_REG_PC, self.mu.reg_read(A.UC_ARM64_REG_X30))

    def fn(self, at, f):
        def h(mu, ad, s, _):
            f()
            for k in range(1, 18):
                mu.reg_write(reg(k), 0xDEAD0000DEAD0000 + k)
        self.mu.hook_add(U.UC_HOOK_CODE, h, begin=at, end=at)

    def memcpy(self):
        d, a, n = (self.mu.reg_read(reg(k)) for k in range(3))
        self.mu.mem_write(d, bytes(self.mu.mem_read(a, n)))
        self.ret(d)

    def memset(self):
        d, v, n = (self.mu.reg_read(reg(k)) for k in range(3))
        self.mu.mem_write(d, bytes([v & 0xFF]) * n)
        self.ret(d)

    def setting(self, mu, ad, size, _):
        self.ret(HEAP + 0x3000 + {MODAL: 4, MOVIE: 8}.get(ad - BASE, 0))

    def mktext(self):
        s = bytes(self.mu.mem_read(self.mu.reg_read(reg(1)), 64)).split(b"\0")[0].decode()
        if self.fail.get("text") == len(self.texts):
            return self.ret(0xFFFFFFFF)
        self.next += 1
        self.texts[self.next] = s
        self.ret(self.next)

    def svc(self, mu, no, _):
        n, x = mu.reg_read(reg(8)), [mu.reg_read(reg(k)) for k in range(4)]
        if n == 56:
            assert bytes(mu.mem_read(x[1], 15)) == b"/proc/self/mem\0" and x[2] == 2
            r = -13 if "open" in self.fail else 5
            self.fds += r > 0
        elif n == 68:
            assert x[0] == 5 and self.fds == 1
            self.pokes += 1
            k = self.fail.get("poke")
            if k == self.pokes or (self.fail.get("dead") and k and self.pokes >= k):
                r = -5
            else:
                mu.mem_write(x[3], bytes(mu.mem_read(x[1], x[2])))
                self.written.append((x[3] - BASE, x[2]))
                r = x[2]
        elif n == 57:
            self.fds -= 1
            r = 0
        else:
            raise AssertionError("system call %d" % n)
        mu.reg_write(reg(0), r & 0xFFFFFFFFFFFFFFFF)

    def run(self, at, *args):
        mu = self.mu
        for k in range(31):
            mu.reg_write(reg(k) if k < 31 else 0, args[k] if k < len(args) else 0x1100 + k)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0xF0000)
        mu.reg_write(A.UC_ARM64_REG_X30, STOP)
        try:
            mu.emu_start(at, STOP, count=50_000_000)
        except U.UcError as err:
            pc = mu.reg_read(A.UC_ARM64_REG_PC)
            raise AssertionError("%s at appFw %#x / block %#x" % (err, pc - BASE, pc - BLOCK))
        assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP and mu.reg_read(A.UC_ARM64_REG_SP) == STACK + 0xF0000, "did not come back"
        assert all(mu.reg_read(reg(k)) == (args[k] if k < len(args) else 0x1100 + k) for k in range(19, 30)), "a register was not kept"
        assert self.fds == 0, "/proc/self/mem left open"
        return mu.reg_read(reg(0)) & 0xFFFFFFFF

    def call(self, name, *args):
        return self.run(BLOCK + self.W.sym[name], *args)

    def menu(self):
        """What Sony's builder lists: {tab: [(title, group, [numbers])]}."""
        self.mu.mem_write(OUT, bytes(0x10000))
        self.run(BASE + BUILD, HEAP, 0, OUT)
        out = {}
        for t in range(self.r32(OUT + 4)):
            at = OUT + t * 0x96C
            tab = self.r32(OUT + 4 * (t + 0x12D8) + 8)
            groups = [(self.r32(at + 0xC + g * 0xAC), self.r32(at + 0x10 + g * 0xAC),
                       [self.r32(at + 0x18 + g * 0xAC + 8 * k) for k in range(self.r32(at + 0x14 + g * 0xAC))]) for g in range(self.r32(at + 8))]
            out[tab] = groups
        return out

    def slot(self, off, *args):                          # one of Sony's functions of the menu, by its place in their table
        return self.run(self.r64(BASE + UTIL + off), HEAP, *args)

    def listed(self, page):
        """The entries Sony lists when a sub-page is opened (slot +0x260 of the menu's functions: number, list, room)."""
        self.mu.mem_write(OUT + 0x20000, bytes(0x100))
        n = self.slot(0x260, page, OUT + 0x20000, 40)
        return [self.r32(OUT + 0x20000 + 4 * k) for k in range(n)]

    def look(self):
        """0-2: the choice all sites hold; None otherwise."""
        now = [self.r32(BASE + at) for at, _w in self.W.sites]
        return next((c for c in range(3) if now == [w[c] for _a, w in self.W.sites]), None)

    def changed(self):
        now = bytes(self.mu.mem_read(BASE, len(self.start)))
        return [i for p in range(0, len(now), 0x1000) if now[p:p + 0x1000] != self.start[p:p + 0x1000] for i in range(p, p + 0x1000) if now[i] != self.start[i]]


def put_records(c, feature, pick, code, data):
    """The records of a feature's file in the catalogue, as the loader would put them: every guard and every old byte must hold."""
    cell = json.loads((T.REPO / "catalogue/cameras/ILME-FX3/7.02" / (feature + ".json")).read_text(encoding="utf-8"))
    m = next(x for x in cell["target"]["modules"] if pick in x["name"])
    slot = {"code": code, "data": data}
    at = lambda o: slot[o["alloc"]] if "alloc" in o else BASE if o.get("file") else 0
    for o in m["ops"]:
        if o["op"] == "when":
            continue
        where, old = at(o) + int(o["addr"], 16), o.get("old", o.get("bytes"))
        ptr = lambda v: struct.pack("<Q", at(v) + int(v["off"], 16))
        old, new = (ptr(old), ptr(o["new"])) if o["op"] == "ptr" else (bytes.fromhex(old), bytes.fromhex(o.get("new", "")))
        assert o["op"] in ("ptr", "write", "guard") and bytes(c.mu.mem_read(where, len(old))) == old, "%s: a record does not hold at %s" % (m["name"], o["addr"])
        if new:
            c.mu.mem_write(where, new)


CACHED = 0x43171D0                                      # the functions of the class made from it, which keeps what is visible


def every_function(W, case):
    """Every function of Sony's menu table, and of the caching class made from it, with the number of each of our pages and items: none may fail
    where it works with Sony's own. The first version's pages did (the screen's number, +0xf8), and the camera restarted when Sensor was opened."""
    def sweep(c, numbers, table):
        bad = {n: set() for n in numbers}
        c.mu.mem_write(HEAP, struct.pack("<Q", BASE + table))
        for o in range(0, 0x918, 8):
            f = c.r64(BASE + table + o)
            if not BASE < f < BASE + 0x2F80000:
                continue
            for n in numbers:
                c.mu.mem_write(OUT + 0x20000, bytes(0x100))
                try:
                    c.run(f, HEAP, n, OUT + 0x20000, 40)
                except Exception:                                                # a stop of the emulated camera, whatever its kind
                    bad[n].add(o)
        return bad
    PAGES, ITEMS = (139, 250, 1158, 204, 116, 124), (140, 251, 205, 33, 36)
    for table, name in ((UTIL, "the menu"), (CACHED, "the caching menu")):
        c = Cam(W, 1)
        c.menu()
        ours = sweep(c, (208, 209, 482, 2030, 2031, 2032), table)
        sonys = sweep(Cam(W, 1, og=False, module=False), (*PAGES, *ITEMS), table)
        # a function that stops with one of Sony's own here takes another kind of number, or a part of the camera this emulator has not
        pages, items = (set().union(*(sonys[n] for n in k)) for k in (PAGES, ITEMS))
        for n in (208, 209):
            case("%s: every function takes our page %d as it takes Sony's pages" % (name, n), ours[n] <= pages, sorted(map(hex, ours[n] - pages)))
        case("%s: every function takes our switch as it takes Sony's items" % name, ours[482] <= items, sorted(map(hex, ours[482] - items)))
        stock = sweep(Cam(W, 1, og=False, module=False), (2030, 2031, 2032), table)
        case("%s: and its three choices as before" % name, all(ours[n] <= stock[n] for n in stock), {n: sorted(map(hex, ours[n] - stock[n])) for n in stock})
    c = Cam(W, 1)
    c.menu()
    def screen(n):
        try:
            return c.slot(0xF8, n)
        except AssertionError:
            return None
    case("our pages open on Sony's plain list", [screen(n) for n in (208, 209, 1158)] == [0x276] * 3)
    case("the switch opens on the same screen as the Open Gate item", screen(482) == screen(792) != None)          # noqa: E711


def both(W, case):
    """The Open Gate menu's own module and this one, from the catalogue's files, in the order of the card: Sony's builder runs both hooks."""
    code, data = 0x7700000000, 0x7700100000
    for pick in ("_pal_", "ogmenu_fx3"):
        for first in (True, False):
            c = Cam(W, og=False, module=False)
            plain = c.menu()
            c.mu.mem_map(code, 0x10000, U.UC_PROT_ALL)
            c.mu.mem_map(data, 0x10000, U.UC_PROT_ALL)
            c.mu.mem_write(BLOCK, bytes(0x4000))
            for f in ((0, 1) if first else (1, 0)):
                put_records(c, *(("open-gate-menu", pick, code, data) if f == 0 else ("tweaks-menu", "tweaks", BLOCK, DATA)))
            m = c.menu()
            d, og = c.data(), c.r32(data + 16)
            name = "both modules (%s, %s first): " % (pick.strip("_"), "Open Gate" if first else "Tweaks")
            sp, mv = c.r64(BASE + T.PAGE_ARRAY + 8 * 208), BASE + W.body["appfw"]["page"]
            leaf = c.r64(sp + 0x58)
            case(name + "both installed", d["label"] == 1 and d["moved"] == 1 and og & 0xFF == 1)
            case(name + "Tweaks lists Sensor and Battery Management, the rest as before", [g[2] for g in m[2] if g[1] == 4] == [[208, 209]] and
                 {t: [g for g in v if (t, g[1]) != (2, 4)] for t, v in m.items()} == plain)
            case(name + "Sensor holds the item under its new name", c.r32(sp + 0x44) == 1 and data <= leaf < data + 0x10000 and
                 c.texts.get(c.r32(leaf)) == "Open Gate Settings" and c.r32(leaf + 0x14) == 208 and c.slot(0x1A0, 792) & 0xFF == 1)
            case(name + "opened, each lists its item", c.listed(208) == [792] and c.listed(209) == [482] and 792 not in c.listed(31))
            case(name + "Movie Settings as Sony made it", bytes(c.mu.mem_read(mv + 0x28, 0x508)) == W.stock[mv - BASE + 0x28:mv - BASE + 0x530])
            case(name + "a second time the same", c.menu() == m)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    W = World(a.firmware)
    out = []

    def case(name, ok, why=""):
        out.append({"case": name, "ok": bool(ok)})
        if not ok:
            print("FAILED", name, why, file=sys.stderr)
    app = W.body["appfw"]
    movie = BASE + app["page"]
    for mode, mname in ((0, "stills"), (1, "movie")):
        c = Cam(W, mode, og=False, module=False)
        plain, own = c.menu(), [c.listed(p) for p in SONYS]
        case("%s: Sony's list without the module has tabs and no group 4" % mname, len(plain) >= 7 and sum(map(bool, own)) >= 3 and all(g[1] != 4 for g in plain[2]))
        for og in (True, False):
            c = Cam(W, mode, og=og)
            m = c.menu()
            d = c.data()
            name = "%s, %s Open Gate: " % (mname, "with" if og else "without")
            case(name + "installed", d["label"] == 1 and d["moved"] == (1 if og else 2) and d["vis"] >= 1 and not d["undo_failed"])
            mine = [g for g in m[2] if g[1] == 4]
            case(name + "Sony lists Tweaks with its sub-pages", len(mine) == 1 and c.texts.get(mine[0][0]) == "Tweaks" and mine[0][2] == ([208, 209] if og else [209]))
            case(name + "every other tab, group and entry as before", {t: [g for g in v if (t, g[1]) != (2, 4)] for t, v in m.items()} == plain)
            case(name + "a second time the same", c.menu() == m)
            for no in ((208, 209) if og else (209,)):
                case(name + "%d is a visible sub-page for Sony" % no, c.slot(0x470, no) & 0xFF == 1 and c.slot(0x1A0, no) & 0xFF == 1)
            page = c.slot(0x600, 209) and c.r64(BASE + T.PAGE_ARRAY + 8 * 209)
            kid = c.r64(page + 0x58)
            case(name + "Battery Management holds the switch", c.texts.get(c.r32(page)) == "Battery Management" and c.r32(page + 0x44) == 1 and
                 c.r32(page + 0x50) == 482 and c.texts.get(c.r32(kid)) == "Third Battery Patch" and c.r64(BASE + app["takeover"]["leaf_array"] + 8 * 482) == kid and
                 c.slot(0x1A0, 482) & 0xFF == 1 and c.r32(kid + 0x14) == 209 and c.r32(BASE + app["takeover"]["group_table"] + 4 * 482) == 4)
            case(name + "opened, the sub-pages list their items, Sony's own pages theirs", c.listed(209) == [482] and (not og or c.listed(208) == [792]) and
                 [c.listed(p) for p in SONYS] == own)
            rows = c.r64(kid + 0x38)
            case(name + "its rows: Off, OEM Style, CUSTOM Style", c.r32(kid + 0x34) == 3 and c.r32(rows + 4) == app["off_text"] and
                 [c.texts.get(c.r32(rows + 0x98 * k + 4)) for k in (1, 2)] == ["OEM Style", "CUSTOM Style"] and
                 [c.r32(rows + 0x98 * k) for k in range(3)] == [2030, 2031, 2032] and [c.r32(rows + 0x98 * k + 0x40) for k in range(3)] == [0, 1, 2])
            if og:
                sp = c.r64(BASE + T.PAGE_ARRAY + 8 * 208)
                case(name + "Sensor holds the Open Gate item, Movie Settings no longer", c.texts.get(c.r32(sp)) == "Sensor" and c.r32(sp + 0x44) == 1 and
                     c.r32(sp + 0x50) == 792 and c.r64(sp + 0x58) == OG_DESC and c.r32(OG_DESC + 0x14) == 208 and c.r32(movie + 0x44) == 36 and
                     bytes(c.mu.mem_read(movie, 0x530)) == W.stock[app["page"]:app["page"] + 0x530])
    c = Cam(W, extra=3)
    c.menu()
    case("other items behind Open Gate move up in their order", c.data()["moved"] == 1 and c.r32(movie + 0x44) == 39 and
         [c.r32(movie + 0x50 + 16 * (36 + k)) for k in range(4)] == [901, 902, 903, 0])
    # the switch: every way from one choice to another
    for x in range(3):
        for y in range(3):
            c = Cam(W)
            c.call("tw_hook")
            c.call("tw_commit", 2030 + x)
            n, before = c.data()["wrote"], c.call("tw_get")
            c.call("tw_set", y)
            staged = c.call("tw_get")
            r = c.call("tw_commit", 2030 + y)
            want = sum(w[x] != w[y] for _a, w in W.sites)
            case("switch %s -> %s" % (T.CHOICES[x], T.CHOICES[y]), before == x and staged == y and r == 1 and c.look() == y and c.call("tw_get") == y and
                 c.data()["wrote"] - n == want)
    c = Cam(W, og=False)
    case("the start: CUSTOM Style", c.look() == 2)
    c.call("tw_hook")
    c.call("tw_commit", 2030)
    keep = {i for at, b in W.rooms for i in range(at, at + len(b))}
    text = bytes(c.mu.mem_read(BASE, 0x2F88BC8))
    case("Off: Sony's program byte for byte, but the resting routines and the translator's call",
         all(i in keep or 0x3089C30 <= i for p in range(0, len(text), 0x1000) if text[p:p + 0x1000] != W.stock[p:p + 0x1000] for i in range(p, min(p + 0x1000, len(text))) if text[i] != W.stock[i]))
    for no in (0, 2029, 2033, 2363, 0xFFFFFFFF):
        c = Cam(W)
        c.call("tw_hook")
        case("an option that is not the switch's (%d): refused" % no, c.call("tw_commit", no) == 0 and c.look() == 2 and c.data()["err"] == 1)
    c = Cam(W)
    c.call("tw_hook")
    c.w32(BASE + W.sites[7][0], 0xD503201F)
    n = c.pokes
    case("a foreign instruction at a site: nothing written", c.call("tw_commit", 2030) == 0 and c.data()["err"] == 3 and c.pokes == n)
    total = sum(w[1] != w[2] for _a, w in W.sites)
    for k in range(1, total + 1):
        c = Cam(W)
        c.call("tw_hook")
        c.fail = {"poke": c.pokes + k}
        case("write %d of %d fails: the look as it was" % (k, total), c.call("tw_commit", 2031) == 0 and c.look() == 2 and c.data()["err"] == 4)
    # what can go wrong while the page is made: Sony's menu as before
    for what, code in (({"dlsym": 1}, 2), ({"table": 1}, 3), ({"text": 0}, 3), ({"text": 5}, 3), ({"open": 1}, 11), ({"poke": 1}, 12), ({"poke": 2}, 12)):
        c = Cam(W, og=False, fail=what)
        m = c.menu()
        case("setting up fails (%s): the menu as Sony's" % json.dumps(what), c.data()["label"] == code and not c.data()["undo_failed"] and
             m == Cam(W, og=False, module=False).menu() and not c.changed())
    c = Cam(W, og=False)
    c.w32(BASE + T.GROUP + 4, 0x1234)
    c.call("tw_hook")
    case("the group is not Sony's: nothing done", c.data()["label"] == 6)
    c = Cam(W, og=False)
    c.w64(BASE + T.PAGE_ARRAY + 8 * 209, 1)
    c.call("tw_hook")
    case("a number is taken: nothing done", c.data()["label"] == 8)
    every_function(W, case)
    both(W, case)
    bad = [x["case"] for x in out if not x["ok"]]
    if a.json:
        print(json.dumps(out, indent=1))
    print("%s: %d cases, %d failed; block %d B" % (T.DESIGN, len(out), len(bad), len(W.image)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
