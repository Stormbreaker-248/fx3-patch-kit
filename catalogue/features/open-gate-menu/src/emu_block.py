# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The Open Gate menu's block in Unicorn, for any body: the block ogmenu.py builds from bodies/<MODEL>-<FIRMWARE>.toml, run against a model
of that camera made from its own files (appFw.so, libObj.so, libmpr.so, av-cam.bin, cpapp-b.bin) and the kit's step tables.

The model: appFw.so's pages the block calls (dlsym, the system mode, the File Format variable, the layout wrapper, Sony's Rec Frame Rate
functions) with stand-ins; libObj.so's text maker; libmpr.so and the av-cam window as the kit's steps write them (/proc/self/mem and
/dev/mem); the coprocessor's memory behind sen_dma_transfer (cpapp-b.bin, the sensor control object, the stored record of the family's
mode, the memory manager and its unit objects, the rear-screen words). The cases: reading and choosing every state in stills and movie,
refusals (mode, Rec Frame Rate greyed, File Format, the raw write buffer's words, guards, unknown bytes, libraries), failed writes and their
undo, the rear screen with the state, the byte the camera sets itself, the half state after the power switch, the raw write buffer's
words put by the block itself, and Sony's dialog handler with and without the block's one-branch change.
A body without stills and with several setting words in place of the File Format (the FX6's branch: appfw.format_words) runs its own cases
(movie_cases): every setting word's refusal, the confirmed row's value written by the leaf's set, the kit's own write order both ways
(order), the item's value in Sony's cache, and the half state after the power switch.

    python catalogue/features/open-gate-menu/src/emu_block.py BODY --firmware DIR --tables DIR[;DIR] [--family ntsc|pal] [--out cases.json]

Prints one line per case (PASS / FAIL) and a count per family; exits 1 when a case fails.
"""

import argparse
import json
import re
import struct
import sys
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ogmenu as O  # noqa: E402

A_CP, A_REC, A_AV, A_LM, A_REC2 = O.A_CP, O.A_REC, O.A_AV, O.A_LM, O.A_REC2
L19, L16, L5 = O.L19, O.L16, O.L5
L = (L19, L16, L5)
AREA = {A_CP: "coprocessor", A_REC: "stored record", A_AV: "av-cam.bin", A_LM: "libmpr.so", A_REC2: "second mode's stored record",
        **{A_REC2 + j: "%s mode's stored record" % w for j, w in enumerate(("third", "fourth", "fifth", "sixth", "seventh"), 1)}}
REC_AREAS = lambda a: a == A_REC or a >= A_REC2      # noqa: E731  a stored record's area
MODES = [0x8C0, 0x880, 0x900, 0x820, 0x830, 0x890, 0x8D0]   # the model's drive-parameter object: these modes' stored records, one after the other (0x820: the ZV-E1's 25p; 0x830, 0x890, 0x8d0: the ZV-E10 II's other 4K modes)
LEVEL_NAME = {L19: "level 19 (encoder side)", L16: "level 16 (output words)", L5: "level 5 (sensor tables and stored record)"}
BLOCK, DATA, STOP = 0x40000000, 0x40100000, 0x40200000
SYSVAR, FAKEFN, MAPVA, LIBOBJ, LMBASE, ANON, AVVA = 0x60000000, 0x61000000, 0x62000000, 0x63000000, 0x64000000, 0x70100000, 0x68000000
LIBMK, LCACHE = 0x66000000, 0x69000000   # the text maker's library when it is not the resource manager's (the FX6's liblibra.so); Sony's leaf cache
STACK = 0x70000000
PHYS = 0x4C0001000                       # the 4 KB transfer buffer dmm_alloc hands out (inside the body's buffer_phys range)
ANON_LEN = 0x1000000
DATA_NAMES = ("staged", "gets", "commits", "last", "label", "dbg", "lv19", "lv16", "lv5", "err", "wrote", "undo_failed", "fmt", "screen", "vis",
              "inst", "tid", "gerr", "unit_prev", "keyst")
SYMS = {"alloc": "_Z9dmm_allocjPj", "free": "_Z8dmm_freej", "xfer": "sen_dma_transfer",
        "inst": "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv"}


def find_file(firmware, name):
    hits = sorted(Path(firmware).rglob(name))
    O.need(len(hits) == 1, "%s: %d copies under %s" % (name, len(hits), firmware))
    return hits[0].read_bytes()


class Body:
    """Everything the model needs of one body and family: the body file, its files, the family's states and the block built from them."""

    def __init__(self, body_path, firmware, table_dirs, fam):
        self.body = b = O.load_body(body_path)
        self.files = O.Files(b, firmware)
        self.tables = O.Tables(table_dirs)
        self.F = F = O.Family(b, fam, self.tables)
        self.fam = fam
        text, _lab, self.av_lo, self.av_len = O.pool(b, F, self.files, self.tables)
        code, self.sym = O.compile_block(text, O.dmm_header_path(b, self.tables))
        self.image = O.block_image(b, code, self.sym)
        self.app, self.delta, self.seg1 = self.files.app, self.files.delta, self.files.seg1_va
        lo = b["libobj"]
        self.libobj = self.files.data[lo.get("lib", "libObj.so")]                       # the resource manager's library
        self.libmk = self.files.data[lo.get("mktext_lib", lo.get("lib", "libObj.so"))]  # the text maker's
        self.mk_own = "mktext_lib" in lo and lo["mktext_lib"] != lo.get("lib", "libObj.so")
        self.fmtw = b["appfw"].get("format_words")                                      # setting words (the FX6's) in place of File Format
        self.no_mode = "system_mode" not in b["appfw"]                                  # no stills mode: always movie
        self.keep_ms = b["appfw"].get("get_cache_ms", 0)                                # the getter's short memory (0: none)
        self.libmpr = self.files.data["libmpr.so"]
        self.cpapp = find_file(firmware, "cpapp-b.bin")
        self.avcam = find_file(firmware, "av-cam.bin")
        self.lm_symval = O.lm_symbol(b, self.files)
        a, cp = b["appfw"], b["coprocessor"]
        self.B = cp["lo"]
        self.has_dmm = bool(F.dmm)                # a body whose states need the raw write buffer's words (the A7S III's do not)
        self.dmm_k = self.tables.dmm_places(b) if self.has_dmm else None
        self.dmm_h = dmm_header(self.tables.text("expected_dmm_%s.h" % b["tables"]["dmm"])) if self.has_dmm else None
        O.need(not self.has_dmm or [(x, c) for x, _s, c in self.dmm_h["sites"]] == list(F.dmm),
               "the kit's table and the block's raw write buffer words differ")
        self.free = {(O.AREAS[x["area"]], x["address"]): (x["value"], tuple(x["states"])) for x in b.get("free", [])}
        self.option0, self.menu_id, self.screen_page = a["item"]["option0"], a["item"]["menu_id"], a["item"].get("screen")
        self.rfr = {"A_COND": a["rec_frame_rate"]["items"][0][0], "A_AVAIL": a["rec_frame_rate"]["items"][0][1],
                    "B_COND": a["rec_frame_rate"]["items"][1][0], "B_AVAIL": a["rec_frame_rate"]["items"][1][1]}
        # the model's own objects in coprocessor memory: past the image and every address the body names
        named = [self.B + len(self.cpapp), cp["imager"] + 8] + ([self.dmm_k["GLOBALS"] + 0x1000] if self.has_dmm else []) + \
                [x for x, _s, _f in F.screen] + \
                [x for x, _g in F.screen_guards] + [k[1] for k in F.order if k[0] == A_CP] + [x for x, _v in F.dmm]
        top = (max(named) + 0x1FFFFF) & ~0xFFFFF
        O.need(top + 0x400000 < cp["hi"], "no room for the model's objects below the coprocessor's top")
        self.ctrl, self.obj, self.ids, self.rec, self.ws = top, top + 0x800, top + 0x900, top + 0x100000, top + 0x20ABF8
        self.rec_base = self.rec - cp["rec"] * MODES.index(F.mode)
        self.rec2 = self.rec_base + cp["rec"] * MODES.index(F.mode2) if F.mode2 else None
        self.recs = {A_REC: self.rec, A_REC2: self.rec2}     # each record area's place in the model
        self.recs.update({A_REC2 + j: self.rec_base + cp["rec"] * MODES.index(m) for j, m in enumerate(F.more)})
        self.names = [s[0] for s in F.states]

    def fmt_ok(self, k):
        """Setting words state k takes (Off: the first gate's): each word's first allowed value."""
        fs = self.F.formats[k] or self.F.formats[1]
        return {w["name"]: fs[w["name"]][0] for w in self.fmtw}

    def page(self, va):
        p = va & ~0xFFF
        src = p - (self.delta if p >= self.seg1 else 0)
        return self.app[src:src + 0x1000].ljust(0x1000, b"\0")

    def level_state_of(self, mem):
        out = {}
        for lv in L:
            keys = [k for k in self.F.order if self.F.level[k] == lv]
            hit = [s for s in range(len(self.F.states))
                   if all(mem[k] == self.F.val[s][k] or (k in self.free and mem[k] == self.free[k][0] and s in self.free[k][1]) for k in keys)]
            out[lv] = hit[0] if hit else None
        return out


def dmm_header(t):
    """The kit's table of the raw write buffer's words (expected_dmm_<step>.h): sites, the records they lie in, their parents, the keys."""
    hx = lambda s: bytes(int(x, 16) for x in s.split(","))
    part = lambda name: t.split(name + "[] = {")[1].split("};")[0]
    sites = [(int(a, 16), hx(s), hx(c)) for a, s, c in re.findall(r"\{ (0x[0-9a-f]+), \{ ([^}]*) \}, \{ ([^}]*) \} \}", part("dmm_sites"))]
    rec = lambda name: [(int(a, 16), int(o, 0), hx(f)) for a, o, f in re.findall(r"\{ (0x[0-9a-f]+), (0x[0-9a-f]+|\d+), \{ ([^}]*) \} \}", part(name))]
    busy = [int(x, 16) for x in re.findall(r"0x[0-9a-f]+", part("dmm_busy_keys"))]
    fit = [int(x) for x in re.findall(r"(\d+)U", t.split("dmm_fit[2] = {")[1].split("};")[0])]
    out = {"sites": sites, "recs": rec("dmm_recs"), "parents": rec("dmm_parents"), "busy": busy, "fit": fit}
    # the A7 IV's and A7C II's tables: 4 words in 4 records, 4 parents, 4 keys; the ZV-E1's: 1 word in 1 record, 2 parents, 1 key
    O.need(sites and out["recs"] and out["parents"] and busy and len(fit) == 2, "the raw write buffer table's shape")
    return out


class CP:
    """Coprocessor memory: cpapp-b.bin at its load address, then whatever the model or a case sets (sparse)."""

    def __init__(self, image, base):
        self.m, self.image, self.base = {}, image, base

    def get(self, a):
        if a in self.m:
            return self.m[a]
        return self.image[a - self.base] if self.base <= a < self.base + len(self.image) else 0

    def read(self, a, n):
        return bytes(self.get(a + i) for i in range(n))

    def write(self, a, b):
        for i, x in enumerate(b):
            self.m[a + i] = x


class Emu:
    def __init__(self, X, state=0, levels=None, sysmode=3, fmt=6, dmm=True, fail=None, lib=None, staged=0, screen="stock", sony=None, units=None):
        self.X, F = X, X.F
        b = X.body
        self.mu = mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.calls, self.fds, self.maps, self.fail = [], {}, {}, dict(fail or {})
        # the kernel's clock (clock_gettime): it moves a minute at every reading unless a case holds it, so the getter's short memory
        # (GET_CACHE_MS) is always too old in the cases that are not about it, and they run as on a body without it
        self.clock_ms, self.clock_step = 0x4A06229DEBD55AB3, 60_000
        self.lib = dict({"dlsym": True, "guard": True, "impl": True, "table": True, "lm": True, "alloc": True}, **(lib or {}))
        if X.fmtw and not isinstance(fmt, dict):
            fmt = X.fmt_ok(1)
        self.next_id, self.anon = 0x01000100, ANON
        a = b["appfw"]
        # Sony's greying items: on a body whose two items share one predicate (the FX6's: "always", 1) that function answers 1 for both
        shared = X.rfr["A_COND"] == X.rfr["B_COND"]
        self.sony = dict({"A_COND": 1 if shared else 0, "A_AVAIL": 0, "B_COND": 1, "B_AVAIL": 0}, **(sony or {}))
        named = [a["dlsym"]] + [a[k] for k in ("system_mode", "file_format", "vdf_layout") if k in a] + [w["at"] for w in X.fmtw or ()]
        pages = {x & ~0xFFF for x in named} | {x & ~0xFFF for x in X.rfr.values()}
        if X.fmtw:
            c = b["appfw"]["cache"]
            pages |= {c["leaf_got"] & ~0xFFF}
        for p in sorted(pages):
            mu.mem_map(p, 0x1000)
            mu.mem_write(p, X.page(p))
        if X.fmtw:                                   # fmt: each setting word's value (a dict by name); Sony's leaf cache behind its GOT entry
            for w in X.fmtw:
                mu.mem_write(w["at"], struct.pack("<I", fmt[w["name"]]))
            mu.mem_write(c["leaf_got"], struct.pack("<Q", LCACHE))
            mu.mem_map(LCACHE, (0x18 * c["leaves"] + 0xFFF) & ~0xFFF)
        else:
            mu.mem_write(a["file_format"], struct.pack("<I", fmt))
        mu.mem_map(SYSVAR, 0x1000)
        mu.mem_write(SYSVAR, struct.pack("<I", sysmode))
        for x in (FAKEFN, MAPVA, STOP):
            mu.mem_map(x, 0x2000)
        mu.mem_map(STACK, 0x100000)
        mu.mem_map(ANON, ANON_LEN)
        mu.mem_map(BLOCK, (len(X.image) + 0xFFF) & ~0xFFF)
        img = bytearray(X.image)
        struct.pack_into("<QQ", img, 8, 0, DATA)
        mu.mem_write(BLOCK, bytes(img))
        mu.mem_map(DATA, 0x1000)
        mu.mem_write(DATA, struct.pack("<I", staged))
        self.lmsize = (len(X.libmpr) + 0xFFF) & ~0xFFF
        mu.mem_map(LMBASE, self.lmsize)
        mu.mem_write(LMBASE, X.libmpr)
        self.av = bytearray(X.avcam[X.av_lo:X.av_lo + X.av_len].ljust(X.av_len, b"\0"))
        mu.mem_map(AVVA, X.av_len)
        lo = b["libobj"]
        self.mkva = (LIBMK if X.mk_own else LIBOBJ) + lo["mktext"]
        span = (max(lo["inst"], lo["impl"], 0 if X.mk_own else lo["mktext"]) + 0x10FFF) & ~0xFFF
        mu.mem_map(LIBOBJ, span + 0x2000)
        mu.mem_write(LIBOBJ + lo["inst"], X.libobj[lo["inst"]:lo["inst"] + 28])
        if X.mk_own:
            mu.mem_map(LIBMK, (lo["mktext"] + 0x1FFF) & ~0xFFF)
        mu.mem_write(self.mkva, X.libmk[lo["mktext"]:lo["mktext"] + 32])
        if not self.lib["guard"]:
            mu.mem_write(self.mkva + 12, b"\0\0\0\0")
        impl, table = LIBOBJ + span, LIBOBJ + span + 0x1000
        mu.mem_write(LIBOBJ + lo["impl"], struct.pack("<Q", impl if self.lib["impl"] else 0))
        mu.mem_write(impl + 0x20, struct.pack("<Q", table if self.lib["table"] else 0))
        # coprocessor memory: the sensor control object and the stored records, the guards, the screen words, the raw write buffer's words
        cp = b["coprocessor"]
        self.cp = CP(X.cpapp, X.B)
        modes, base = MODES, X.rec_base
        self.cp.write(cp["imager"], struct.pack("<I", X.ctrl))
        self.cp.write(X.ctrl + cp["ctrl_drvparam"], struct.pack("<I", X.obj))
        self.cp.write(X.obj, struct.pack("<IIIII", 0, len(modes), X.ids, 0, base))
        self.cp.write(X.obj + 0x10, struct.pack("<I", base))
        self.cp.write(X.ids, struct.pack("<%dI" % len(modes), *modes))
        self.cp.write(base, bytes(cp["rec"] * len(modes)))
        for g, v in F.guards.items():
            self.put(g, v)
        for x, g in F.screen_guards:
            self.cp.write(x, g)
        for x, s, f in F.screen:
            self.cp.write(x, screen[x] if isinstance(screen, dict) and x in screen else f if screen == "fill" else s)
        if X.has_dmm:
            for (x, v), (_x, s, _c) in zip(F.dmm, X.dmm_h["sites"]):
                self.cp.write(x, v if dmm else s)
            self.dmm_model(units if units is not None else ("live" if sysmode == 3 else "none"))
        lv = levels or {L19: state, L16: state, L5: state}
        for key in F.order:
            self.put(key, F.val[lv[F.level[key]]][key])
        self.start = self.snapshot()
        for x, fn in ((a["dlsym"], self.h_dlsym), (a.get("system_mode"), self.h_mode), (FAKEFN, self.h_alloc), (FAKEFN + 0x10, self.h_free),
                      (FAKEFN + 0x20, self.h_xfer), (self.mkva, self.h_mktext), (a.get("vdf_layout"), self.h_layout)):
            if x is not None:
                mu.hook_add(U.UC_HOOK_CODE, fn, begin=x, end=x)
        by_fn = {}
        for k, x in X.rfr.items():
            by_fn.setdefault(x, []).append(k)
        for x, ks in by_fn.items():                  # one function, one answer: a case may not give two names of one function two values
            assert len({self.sony[k] for k in ks}) == 1, "one function of Sony's (%#x) given two answers: %s" % (x, ks)
            mu.hook_add(U.UC_HOOK_CODE, lambda u, ad, sz, _, k=ks[0]: (self.calls.append(("sony", k)), self.ret(self.sony[k])), begin=x, end=x)
        mu.hook_add(U.UC_HOOK_INTR, self.svc)

    def dmm_model(self, kind):
        """The coprocessor's memory manager as the kit's step reads it: its two pointers, the four records and the parents' as in the file,
        and its pool of unit objects (zero: no object). `kind`: none; live (a unit of the raw write buffer whose parent is divided, as in
        movie mode); merged (the same objects left over, the division merged back); orphan (its parent is no object); pointers (not as
        required)."""
        X = self.X
        K, Hd = X.dmm_k, X.dmm_h
        units = X.ws + K["WS_UNITS_AT"]
        O.need(not X.B <= units < X.B + len(X.cpapp), "the model's unit pool lies in the image")
        self.cp.write(K["GLOBALS"] + K["G_WORKSPACE"], struct.pack("<I", X.ws))
        self.cp.write(K["GLOBALS"] + K["G_UNITS"], struct.pack("<I", units + (K["OBJ"] if kind == "pointers" else 0)))
        for addr, off, file in Hd["recs"]:
            for j, x in enumerate(file):
                if not off <= j < off + 4:
                    self.cp.write(addr + j, bytes([x]))
        for addr, _off, file in Hd["parents"]:
            self.cp.write(addr, file)
        if kind in ("live", "merged", "orphan"):
            par, kid = units + 3 * K["OBJ"], units + 5 * K["OBJ"]
            self.cp.write(par + 2, bytes([1 if kind == "live" else 0]))
            self.cp.write(par + 0x14, struct.pack("<I", 73400320))
            self.cp.write(par + 0x24, struct.pack("<I", 0x6FA))
            self.cp.write(kid + 0x14, struct.pack("<I", 27864320))
            self.cp.write(kid + 0x20, struct.pack("<I", par if kind != "orphan" else 0x1234560))
            self.cp.write(kid + 0x24, struct.pack("<I", Hd["busy"][0]))

    # memory of the model, by (area, address)
    def put(self, key, v):
        area, a = key
        if area == A_CP:
            self.cp.write(a, bytes([v]))
        elif REC_AREAS(area):
            self.cp.write(self.X.recs[area] + a, bytes([v]))
        elif area == A_AV:
            self.av[a - self.X.av_lo] = v
        else:
            self.mu.mem_write(LMBASE + a, bytes([v]))

    def at(self, key):
        area, a = key
        if area == A_CP:
            return self.cp.get(a)
        if REC_AREAS(area):
            return self.cp.get(self.X.recs[area] + a)
        if area == A_AV:
            return self.av[a - self.X.av_lo]
        return self.mu.mem_read(LMBASE + a, 1)[0]

    def snapshot(self):
        return {"cp": dict(self.cp.m), "av": bytes(self.av), "lm": bytes(self.mu.mem_read(LMBASE, self.lmsize))}

    def levels(self):
        return self.X.level_state_of({k: self.at(k) for k in self.X.F.order})

    def only_sites_changed(self):
        """Every byte of the model outside the states' sites, the screen words and the raw write buffer's words is as at the start."""
        X, F = self.X, self.X.F
        now = self.snapshot()
        keys = set(F.order)
        cpk = {X.recs[ar] + a if REC_AREAS(ar) else a for ar, a in keys if O.cp_area(ar)}
        cpk |= {a + i for a, _s, _f in F.screen for i in range(4)}
        cpk |= {a + i for a, _v in F.dmm for i in range(4)}
        for a in set(now["cp"]) | set(self.start["cp"]):
            if a not in cpk and now["cp"].get(a, self._file(a)) != self.start["cp"].get(a, self._file(a)):
                return False

        def diffs(x, y):
            out = []
            for c in range(0, len(x), 4096):
                if x[c:c + 4096] != y[c:c + 4096]:
                    out += [i for i in range(c, min(c + 4096, len(x))) if x[i] != y[i]]
            return out
        avk = {a - X.av_lo for ar, a in keys if ar == A_AV}
        if any(i not in avk for i in diffs(now["av"], self.start["av"])):
            return False
        lmk = {a for ar, a in keys if ar == A_LM}
        return all(i in lmk for i in diffs(now["lm"], self.start["lm"]))

    def _file(self, a):
        return self.X.cpapp[a - self.X.B] if self.X.B <= a < self.X.B + len(self.X.cpapp) else 0

    # stand-ins
    def r(self, n):
        return self.mu.reg_read(getattr(A, "UC_ARM64_REG_X%d" % n))

    def ret(self, v=None):
        if v is not None:
            self.mu.reg_write(A.UC_ARM64_REG_X0, v & 0xFFFFFFFFFFFFFFFF)
        self.mu.reg_write(A.UC_ARM64_REG_PC, self.r(30))

    def cstr(self, a):
        b = bytes(self.mu.mem_read(a, 96))
        return b[:b.index(0)].decode()

    def h_dlsym(self, mu, a, s, _):
        name = self.cstr(self.r(1))
        self.calls.append(("dlsym", name))
        lo = self.X.body["libobj"]
        want = {SYMS["alloc"]: FAKEFN if self.lib["alloc"] else 0, SYMS["free"]: FAKEFN + 0x10, SYMS["xfer"]: FAKEFN + 0x20,
                self.X.body["libmpr"]["symbol"]: LMBASE + self.X.lm_symval if self.lib["lm"] else 0,
                SYMS["inst"]: LIBOBJ + lo["inst"] if self.lib["dlsym"] else 0}
        if "mktext_symbol" in lo:
            want[lo["mktext_symbol"]] = self.mkva if self.lib["dlsym"] else 0
        self.ret(want.get(name, 0))

    def h_mode(self, mu, a, s, _):
        self.ret(SYSVAR)

    def h_layout(self, mu, a, s, _):
        req = struct.unpack("<16I", bytes(mu.mem_read(self.r(0), 64)))
        self.calls.append(("layout", all(w == 0 for w in req), self.r(1) - self.r(0)))
        self.ret(0)

    def h_alloc(self, mu, a, s, _):
        self.calls.append(("alloc", self.r(0)))
        mu.mem_write(self.r(1), struct.pack("<I", 0x77))
        self.ret(PHYS)

    def h_free(self, mu, a, s, _):
        self.calls.append(("free", self.r(0)))
        self.ret(0)

    def h_xfer(self, mu, a, s, _):
        d, src, dst, n = self.r(0) & 0xFFFFFFFF, self.r(1), self.r(2), self.r(3) & 0xFFFFFFFF
        self.calls.append(("xfer", d, src if d == 0 else dst, n))
        if getattr(self, "bump_commits", 0):                     # a commit elsewhere, seen by its count in the data page (+8)
            self.bump_commits = 0
            mu.mem_write(DATA + 8, struct.pack("<I", struct.unpack("<I", mu.mem_read(DATA + 8, 4))[0] + 1))
        va = MAPVA + (PHYS & 0xFFF)
        if d == 0:
            assert dst == PHYS and n <= 4096 and src % 64 == 0 and n % 64 == 0
            mu.mem_write(va, self.cp.read(src, n))
        else:
            assert src == PHYS and n <= 4096 and dst % 64 == 0 and n % 64 == 0
            if self.fail.get("cp_write_at") is not None and dst <= self.fail["cp_write_at"] < dst + n:
                if self.fail.get("cp_persist") or not self.fail.get("cp_done"):
                    self.fail["cp_done"] = 1
                    return self.ret(1)
            self.cp.write(dst, bytes(mu.mem_read(va, n)))
        self.ret(0)

    def h_mktext(self, mu, a, s, _):
        self.calls.append(("mktext", self.cstr(self.r(1)), self.r(2)))
        mu.mem_write(self.r(2), struct.pack("<QQ", 0x64000010, 0x64000000))
        self.next_id += 1
        self.ret(self.next_id - 1)

    def svc(self, mu, intno, _):
        X = self.X
        n = self.r(8)
        X0 = A.UC_ARM64_REG_X0
        if n == 56:                                              # openat
            path, flags = self.cstr(self.r(1)), self.r(2)
            self.calls.append(("openat", path, hex(flags)))
            fd = 10 + len(self.fds) + len([c for c in self.calls if c[0] == "openat"])
            if self.fail.get("open") == path:
                return mu.reg_write(X0, (-13) & 0xFFFFFFFFFFFFFFFF)
            self.fds[fd] = (path, flags)
            return mu.reg_write(X0, fd)
        if n == 222:                                             # mmap
            addr, ln, prot, fl, fd, off = (self.r(k) for k in range(6))
            if fl == 0x22:
                a = self.anon
                self.anon += (ln + 0xFFF) & ~0xFFF
                assert self.anon <= ANON + ANON_LEN
                self.mu.mem_write(a, bytes(ln))
                self.maps[a] = ("anon", ln)
                return mu.reg_write(X0, a)
            path, flags = self.fds[fd]
            assert path == "/dev/mem" and fl == 1
            if off == PHYS & ~0xFFF:
                assert flags & 0x101000 == 0x101000
                self.maps[MAPVA] = ("buffer", ln)
                return mu.reg_write(X0, MAPVA)
            assert off == X.body["avcam"]["phys"] + X.av_lo and ln == X.av_len and not flags & 0x1000, (hex(off), hex(ln), hex(flags))
            self.mu.mem_write(AVVA, bytes(self.av))
            self.maps[AVVA] = ("av", ln)
            return mu.reg_write(X0, AVVA)
        if n == 215:                                             # munmap
            a = self.r(0)
            kind, ln = self.maps.pop(a)
            if kind == "av":
                self.av[:] = bytes(mu.mem_read(AVVA, ln))
            return mu.reg_write(X0, 0)
        if n == 57:                                              # close
            self.fds.pop(self.r(0))
            return mu.reg_write(X0, 0)
        if n == 67:                                              # pread64 of /dev/mem: the kernel's view of av-cam.bin
            fd, buf, cnt, off = self.r(0), self.r(1), self.r(2), self.r(3)
            assert self.fds[fd][0] == "/dev/mem"
            i = off - X.body["avcam"]["phys"] - X.av_lo
            data = bytearray(mu.mem_read(AVVA + i, cnt))
            if self.fail.get("kview") is not None and not self.fail.get("kview_done") and i <= self.fail["kview"] - X.av_lo < i + cnt:
                data[self.fail["kview"] - X.av_lo - i] ^= 0xFF
                self.fail["kview_done"] = 1
            mu.mem_write(buf, bytes(data))
            return mu.reg_write(X0, cnt)
        if n == 68:                                              # pwrite64 of /proc/self/mem (libmpr.so)
            fd, buf, cnt, off = self.r(0), self.r(1), self.r(2), self.r(3)
            assert self.fds[fd][0] == "/proc/self/mem"
            data = bytes(mu.mem_read(buf, cnt))
            self.calls.append(("pwrite", hex(off), len(data)))
            if self.fail.get("lm_write") is not None and LMBASE <= off < LMBASE + self.lmsize and off - LMBASE <= self.fail["lm_write"] < off - LMBASE + cnt:
                if self.fail.get("lm_persist") or not self.fail.get("lm_done"):
                    self.fail["lm_done"] = 1
                    return mu.reg_write(X0, 0)
            mu.mem_write(off, data)
            return mu.reg_write(X0, cnt)
        if n == 113:                                             # clock_gettime(CLOCK_BOOTTIME): only a block built with GET_CACHE_MS asks
            assert X.keep_ms and self.r(0) == 7, "a clock reading the block should not make"
            self.calls.append(("clock", self.r(0)))
            if self.fail.get("clock"):
                return mu.reg_write(X0, (-22) & 0xFFFFFFFFFFFFFFFF)
            self.clock_ms += self.clock_step
            mu.mem_write(self.r(1), struct.pack("<qq", self.clock_ms // 1000, self.clock_ms % 1000 * 1_000_000))
            return mu.reg_write(X0, 0)
        raise AssertionError("unexpected system call %d" % n)

    def call(self, entry, *args):
        mu = self.mu
        for k, v in enumerate(args):
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), v)
        keep = {k: 0x1100 + k for k in range(19, 30)}
        for k, v in keep.items():
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), v)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x80000)
        mu.reg_write(A.UC_ARM64_REG_X30, STOP)
        mu.emu_start(BLOCK + self.X.sym[entry], STOP, count=400_000_000)
        assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP and mu.reg_read(A.UC_ARM64_REG_SP) == STACK + 0x80000
        assert all(self.r(k) == v for k, v in keep.items()), "a callee-saved register was not kept"
        return self.r(0) & 0xFFFFFFFF

    def data(self):
        d = dict(zip(DATA_NAMES, struct.unpack("<20I", self.mu.mem_read(DATA, 80))))
        d["wake"], d["busy"], d["wtries"], d["dmmput"] = struct.unpack("<IIII", self.mu.mem_read(DATA + 0x3F0, 16))
        d["seen"] = struct.unpack("<I", self.mu.mem_read(DATA + 0x3EC, 4))[0]
        return d

    def screen_words(self):
        return {a: self.cp.read(a, 4) for a, _s, _f in self.X.F.screen}

    def released(self):
        return not self.fds and not self.maps and self.n("alloc") == self.n("free")

    def n(self, kind):
        return sum(1 for c in self.calls if c[0] == kind)

    def lm_writes(self):
        return sum(1 for c in self.calls if c[0] == "pwrite" and LMBASE <= int(c[1], 16) < LMBASE + self.lmsize)

    def devmem(self):
        return sum(1 for c in self.calls if c[0] == "openat" and c[1] == "/dev/mem")

    def whole_reads(self):
        """How many times the block set itself up to read the camera: each time opens /dev/mem for its transfer buffer once."""
        return sum(1 for c in self.calls if c[0] == "openat" and c[1] == "/dev/mem" and int(c[2], 16) & 0x101000 == 0x101000)


def with_byte(e, key, value):
    """The model with one byte changed from the state it was made in (and that as the start of the run)."""
    e.put(key, value)
    e.start = e.snapshot()
    return e


# ---------------------------------------------------------------- Sony's dialog handler

class Dialog:
    """Sony's dialog ENTER handler (the function that holds the body file's dialog site) in Unicorn over the item's option page, with the
    current menu id `mid`: ("assert", None) when it reaches the branch's old target (the assert), ("screen", the three screen ids it hands
    to its page opener). Its calls are stand-ins found from its own code: the first three (lock, the menu-id variable, unlock), the
    check called on each known path (answers 1) and the page opener (the call after it stores the screen ids)."""

    def __init__(self, X):
        import capstone
        self.X = X
        d = X.body["appfw"]["dialog"]
        app = X.app
        md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
        ins1 = lambda a: next(md.disasm(app[a:a + 4], a))
        fn = d["site"]
        while not (ins1(fn).mnemonic == "stp" and "x29, x30" in ins1(fn).op_str and "]!" in ins1(fn).op_str):
            fn -= 4
        if ins1(fn - 4).mnemonic == "add" and re.fullmatch(r"x\d+, x0, #0x[0-9a-f]+, lsl #12", ins1(fn - 4).op_str):
            fn -= 4                                 # the FX3's handler sets its page register before its frame
        body, a = [], fn
        while True:
            i = ins1(a)
            body.append(i)
            if i.mnemonic == "ret" and a > d["site"]:
                break
            a += 4
        self.fn, self.end = fn, a + 4
        bls = [(i.address, int(i.op_str.lstrip("#"), 16)) for i in body if i.mnemonic == "bl"]
        O.need(len(bls) >= 5, "the dialog handler's calls")
        self.lock, self.mid_fn, self.unlock = bls[0][1], bls[1][1], bls[2][1]
        count = {}
        for _x, t in bls[3:]:
            count[t] = count.get(t, 0) + 1
        self.one = max(count, key=lambda t: count[t])
        if count[self.one] < 3:                     # the FX3's handler calls its check on two paths only: the call whose answer is compared with 1
            at = {i.address: k for k, i in enumerate(body)}
            cmp1 = {t for x, t in bls[3:] if x + 4 in at and (body[at[x + 4]].mnemonic, body[at[x + 4]].op_str) == ("cmp", "w0, #1")}
            O.need(len(cmp1) == 1, "the dialog handler's check")
            self.one = cmp1.pop()
        O.need(count[self.one] >= 2, "the dialog handler's check")
        stp = [i.address for i in body if i.mnemonic == "stp" and i.op_str.startswith("w3, w0, [x29, #0x30]")]
        O.need(len(stp) == 1, "the dialog handler's screen ids")
        self.open = next(t for x, t in bls if x > stp[0])
        self.targets = sorted({t for _x, t in bls})
        self.old, self.new = d["target_old"], d["target_new"]
        self.site, self.old_b, self.new_b = d["site"], O.b_cond(d["site"], d["target_old"], 1), O.b_cond(d["site"], d["target_new"], 1)
        # the dialog object's screen page: the handler's first load from x0 (+0x304 on the A7 IV and A7C II branches, +0x2fc on the ZV-E1),
        # or from a register it set to x0 + pages (the A6700's: add x21, x0, #0x11, lsl #12; ldr w1, [x21, #0xc9c])
        base, ld = {"x0": 0}, []
        for i in body:
            m = re.fullmatch(r"(x\d+), x0, #(0x[0-9a-f]+), lsl #12", i.op_str) if i.mnemonic == "add" else None
            if m:
                base[m.group(1)] = int(m.group(2), 16) << 12
            m = re.fullmatch(r"w1, \[(x\d+), #(0x[0-9a-f]+)\]", i.op_str) if i.mnemonic == "ldr" else None
            if m and m.group(1) in base:
                ld.append(base[m.group(1)] + int(m.group(2), 16))
        O.need(ld, "the dialog handler reads no screen page")
        self.page_at = ld[0]
        O.need(app[self.site:self.site + 4] == self.old_b, "the dialog site is not the body file's branch")

    def enter(self, mid, patched):
        X = self.X
        mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        lo, hi = self.fn & ~0xFFF, (self.end + 0xFFF) & ~0xFFF
        code = bytearray(X.app[lo:hi])
        if patched:
            code[self.site - lo:self.site - lo + 4] = self.new_b
        mu.mem_map(lo, hi - lo)
        mu.mem_write(lo, bytes(code))
        for p in sorted({t & ~0xFFF for t in self.targets} - set(range(lo, hi, 0x1000))):
            mu.mem_map(p, 0x1000)
        obj, var, stop = 0x50000000, 0x50001000, 0x51000000
        mu.mem_map(obj, max(0x2000, (self.page_at + 0x1FFF) & ~0xFFF))
        mu.mem_map(stop, 0x1000)
        mu.mem_map(STACK, 0x100000)
        mu.mem_write(obj + self.page_at, struct.pack("<I", X.screen_page))
        mu.mem_write(var, struct.pack("<I", mid))
        got = {}
        rd = lambda r: mu.reg_read(getattr(A, "UC_ARM64_REG_X%d" % r))

        def hook(uc, addr, size, _):
            if addr == self.old:
                got["kind"] = "assert"
                return uc.emu_stop()
            if addr == self.mid_fn:
                uc.reg_write(A.UC_ARM64_REG_X0, var)
            elif addr == self.one:
                uc.reg_write(A.UC_ARM64_REG_X0, 1)
            elif addr == self.open:
                got["kind"] = "open"
                got["ids"] = struct.unpack("<3I", bytes(uc.mem_read(rd(1), 12)))
                return uc.emu_stop()
            elif addr not in (self.lock, self.unlock):
                got["kind"] = "other"
                return uc.emu_stop()
            uc.reg_write(A.UC_ARM64_REG_PC, rd(30))
        for x in set(self.targets) | {self.old}:
            mu.hook_add(U.UC_HOOK_CODE, hook, begin=x, end=x)
        mu.reg_write(A.UC_ARM64_REG_X0, obj)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x80000)
        mu.reg_write(A.UC_ARM64_REG_X30, stop)
        mu.emu_start(self.fn, stop, count=100000)
        k = got.get("kind")
        return ("screen", got["ids"]) if k == "open" else ("assert", None) if k == "assert" else (k or "none", None)


# ---------------------------------------------------------------- the cases

def cases(X):
    F = X.F
    names = X.names
    n = len(names)
    A0 = X.option0
    out, fails = [], []

    def case(label, cond):
        out.append({"case": label, "ok": bool(cond)})
        if not cond:
            fails.append(label)
    mk = lambda **kw: Emu(X, **kw)
    if X.fmtw:
        movie_cases(X, mk, case, names, n, A0)
        return out, fails
    fmt_ok = lambda k: (F.formats[k] or (6,))[0]
    fmt_bad = lambda k: next((f for f in (6, 7, 8, 9, 10) if F.formats[k] and f not in F.formats[k]), None)
    base_cases(X, mk, case, names, n, A0, fmt_ok)
    screen_cases(X, mk, case, names, n, A0, fmt_ok)
    dialog_cases(X, case)
    wake_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad)
    if X.has_dmm:
        dmm_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad)
    else:
        no_dmm_cases(X, mk, case, names, n, A0, fmt_ok)
    if X.keep_ms:
        keep_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad)
    else:
        e = mk(state=n - 1)
        v = [e.call("og_get") for _ in range(3)]
        case("no short memory on this body: three gets, three whole reads, the clock never asked, the word at +0x3ec left zero",
             v == [n - 1] * 3 and e.whole_reads() == 3 and not e.n("clock") and e.data()["seen"] == 0)
    return out, fails


def keep_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad):
    """The getter's short memory (the body file's appfw.get_cache_ms, menu.c GET_CACHE_MS). The clock stands still here unless a case
    moves it. A whole read is one setting-up of the block to read the camera (Emu.whole_reads)."""
    F = X.F
    ttl = X.keep_ms
    half = lambda k: {L19: k, L16: 0, L5: 0}
    cpw = lambda e: [c for c in e.calls if c[0] == "xfer" and c[1] == 1]

    def still(e):
        e.clock_step = 0
        return e

    def to_state(e, s):                       # the camera changed behind the block: every level's bytes those of state s
        for key in F.order:
            e.put(key, F.val[s][key])
    kept = lambda e: (e.data()["seen"] & 15) - 1
    for s in range(n):
        e = still(mk(state=s))
        first, reads, xf = e.call("og_get"), e.whole_reads(), e.n("xfer")
        more = [e.call("og_get") for _ in range(50)]
        d = e.data()
        case("keep: in %s, 50 more gets inside %d ms: the same answer each time, /dev/mem not opened again, the coprocessor not read again, "
             "nothing written, everything released (one whole read is %d transfers here)" % (names[s], ttl, xf),
             first == s and more == [s] * 50 and reads == 1 and e.whole_reads() == 1 and e.n("xfer") == xf and kept(e) == s and d["gets"] == 51
             and not cpw(e) and not e.lm_writes() and e.released() and e.only_sites_changed())
    k = n - 1
    e = still(mk(state=k))
    e.call("og_get")
    e.clock_ms += ttl - 1
    v1, r1 = e.call("og_get"), e.whole_reads()
    e.clock_ms += 1
    v2, r2 = e.call("og_get"), e.whole_reads()
    v3, r3 = e.call("og_get"), e.whole_reads()
    case("keep: one ms before its age the kept answer is given; at its age the camera is read again, and that answer kept anew",
         (v1, r1, v2, r2, v3, r3) == (k, 1, k, 2, k, 2))
    e = still(mk(state=k))
    e.call("og_get")
    to_state(e, 0)
    v1 = e.call("og_get")
    e.clock_ms += ttl
    v2 = e.call("og_get")
    case("keep: the camera changed behind the block (%s to Off): the old answer for at most %d ms, then Off" % (names[k], ttl),
         (v1, v2) == (k, 0) and e.whole_reads() == 2 and kept(e) == 0)
    e = still(mk(state=k))
    e.mu.mem_write(DATA + 0x10, struct.pack("<I", 1))            # the item installed already: the page's function installs nothing
    e.call("og_get")
    to_state(e, 0)
    vis = e.call("og_page_vis")
    dropped = e.data()["seen"] == 0
    v = e.call("og_get")
    case("keep: Sony builds the main menu (the page's visibility function): the kept answer is dropped, the next get reads the camera",
         vis == 1 and dropped and v == 0 and e.whole_reads() == 2 and e.data()["vis"] == 1)
    for t in range(n):
        s = (t + 1) % n
        e = still(mk(state=s, fmt=fmt_ok(t)))
        e.call("og_get")
        r, reads = e.call("og_commit", A0 + t), e.whole_reads()
        v = [e.call("og_get") for _ in range(5)]
        case("keep: commit %s -> %s: the commit's own state is the kept answer (5 gets, no whole read), every level %s" % (names[s], names[t], names[t]),
             r == 1 and v == [t] * 5 and e.whole_reads() == reads and kept(e) == t and e.levels() == {l: t for l in L})
    e = still(mk(state=0, sysmode=1, fmt=fmt_ok(k)))
    e.call("og_get")
    r, d = e.call("og_commit", A0 + k), e.data()
    reads = e.whole_reads()
    v = e.call("og_get")
    case("keep: a commit that is refused (the mode) drops the kept answer: the next get reads the camera",
         r == 0 and d["err"] != 0 and d["seen"] == 0 and v == 0 and e.whole_reads() == reads + 1)
    e = still(mk(state=0, fmt=fmt_ok(k), fail={"cp_write_at": next(iter(sorted(level_lines(X, L5)))), "cp_persist": 1}))
    e.call("og_get")
    r, d = e.call("og_commit", A0 + k), e.data()
    reads = e.whole_reads()
    v = e.call("og_get")
    case("keep: a commit whose write fails (everything put back) drops the kept answer: the next get reads the camera (Off)",
         r == 0 and d["err"] != 0 and d["seen"] == 0 and v == 0 and e.whole_reads() == reads + 1 and e.levels() == {l: 0 for l in L})
    e = still(mk(state=k))
    e.call("og_get")
    e.call("og_set", 0)
    v, d = e.call("og_get"), e.data()
    case("keep: a value staged while browsing wins over the kept answer, and the kept answer stays", v == 0 and d["staged"] == 1 and kept(e) == k and e.whole_reads() == 1)
    e = still(mk(state=k, fail={"clock": 1}))
    v = [e.call("og_get") for _ in range(4)]
    case("keep: the clock cannot be read: every get reads the camera, nothing is kept", v == [k] * 4 and e.whole_reads() == 4 and e.data()["seen"] == 0)
    e = still(mk(state=k))
    e.call("og_get")
    e.clock_ms -= 5000
    v = e.call("og_get")
    case("keep: the clock went back: the camera is read again", v == k and e.whole_reads() == 2)
    e = still(mk(state=k))
    e.call("og_get")
    e.mu.mem_write(DATA + 0x3F4, struct.pack("<I", 1))
    v, reads, d = e.call("og_get"), e.whole_reads(), e.data()
    case("keep: while a commit runs (the word busy) the kept answer is not given and the read's answer is not kept", v == k and reads == 2 and d["seen"] == 0)
    for lv, what in ((half(k), "the half state after the power switch, where no choice may be made"),
                     ({L19: k, L16: k, L5: 0}, "a mixed state")):
        e = still(mk(levels=lv, sysmode=1, fmt=fmt_ok(k)))
        v = [e.call("og_get") for _ in range(3)]
        case("keep: %s is never kept: three gets, three whole reads" % what, e.whole_reads() == 3 and e.data()["seen"] == 0 and len(set(v)) == 1)
    e = still(mk(levels=half(k), sysmode=2, fmt=fmt_ok(k)))
    v1, d1 = e.call("og_get"), e.data()
    reads = e.whole_reads()
    v2, d2 = e.call("og_get"), e.data()
    v3 = e.call("og_get")
    case("keep: the get that puts the half state right keeps nothing; the next get reads the camera (%s) and keeps that" % names[k],
         v1 == k and d1["seen"] == 0 and d1["wake"] == 0x101 and v2 == k and e.whole_reads() == reads + 1 and kept(e) == k and v3 == k)
    e = still(mk(state=k))
    e.call("og_get")
    e.mu.mem_write(DATA + 0x3EC, struct.pack("<I", (e.data()["seen"] & ~15) | 15))
    v = e.call("og_get")
    case("keep: a kept word that names no state is not believed: the camera is read", v == k and e.whole_reads() == 2 and kept(e) == k)
    e = still(mk(state=k))
    e.bump_commits = 1                        # a commit starts and ends while this get reads the camera (the commit count moves)
    v, d = e.call("og_get"), e.data()
    case("keep: a commit that started while the get was reading: the read's answer is given, not kept", v == k and d["seen"] == 0 and e.whole_reads() == 1)


def level_lines(X, lv):
    """The 64-byte coprocessor lines a level's bytes lie in (a stored record's at its place in the model)."""
    F = X.F
    return {((X.recs[k[0]] + k[1]) if REC_AREAS(k[0]) else k[1]) & ~63 for k in F.order
            if F.level[k] == lv and O.cp_area(k[0])}


def only_lines(X):
    """Lines only level 16 writes and lines only level 5 writes: a line both write (a step on top of another, as the A7R V's fine window
    on its sensor tables) is written in both phases."""
    l16, l5 = level_lines(X, L16), level_lines(X, L5)
    return l16 - l5, l5 - l16


def base_cases(X, mk, case, names, n, A0, fmt_ok):
    F = X.F
    for mode, mname in ((3, "movie"), (2, "stills")):
        for s in range(n):
            e = mk(state=s, sysmode=mode)
            v = e.call("og_get")
            d = e.data()
            case("get (%s) with the camera in %s: %d, every level %s, nothing written, everything released" % (mname, names[s], s, names[s]),
                 v == s and (d["lv19"], d["lv16"], d["lv5"]) == (s, s, s) and not e.lm_writes() and e.released() and e.only_sites_changed()
                 and not [c for c in e.calls if c[0] == "xfer" and c[1] == 1])
    for s in range(n):
        for t in range(n):
            e = mk(state=s, fmt=fmt_ok(t))
            r = e.call("og_commit", A0 + t)
            d = e.data()
            case("commit %s -> %s in movie: returns 1, every level %s, only the sites written, released" % (names[s], names[t], names[t]),
                 r == 1 and d["err"] == 0 and e.levels() == {l: t for l in L} and e.only_sites_changed() and e.released() and (d["wrote"] > 0) == (s != t)
                 and e.call("og_get") == t)
    for t in range(1, n):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(t))
        case("commit Off -> %s in stills: returns 1, every level %s" % (names[t], names[t]), e.call("og_commit", A0 + t) == 1 and e.levels() == {l: t for l in L})
    big = n - 1
    e = mk(state=0, fmt=fmt_ok(big))
    e.call("og_commit", A0 + big)
    seq = [c for c in e.calls if c[0] in ("pwrite", "xfer") and (c[0] == "pwrite" or c[1] == 1)]
    first_cp = next(i for i, c in enumerate(seq) if c[0] == "xfer")
    only16, only5 = only_lines(X)
    cpw = [c[2] for c in seq[first_cp:]]
    last16 = max(i for i, a in enumerate(cpw) if a in only16)
    first5 = min(i for i, a in enumerate(cpw) if a in only5)
    case("Off -> %s: the libmpr.so writes (level 19) before the first coprocessor write; the level 16 words before the level 5 tables" % names[big],
         all(c[0] == "pwrite" for c in seq[:first_cp]) and all(c[0] == "xfer" for c in seq[first_cp:]) and last16 < first5)
    lay = lambda e: [c for c in e.calls if c[0] == "layout"]
    want_layout = X.body["appfw"]["relayout"]
    for s, t_, mode, scr, want, what in ((0, 1, 3, "stock", 1, "Off -> %s in movie (words stock -> fill)" % names[1]),
                                         (1, 0, 3, "fill", 1, "%s -> Off in movie (words fill -> stock)" % names[1]),
                                         (0, 1, 2, "stock", 0, "Off -> %s in stills (the next movie entry lays out)" % names[1])):
        e = mk(state=s, fmt=fmt_ok(t_), sysmode=mode, screen=scr)
        r = e.call("og_commit", A0 + t_)
        want = want * want_layout
        case("layout: commit %s: %d call(s) of appFw's layout wrapper" % (what, want), r == 1 and len(lay(e)) == want)
    e = mk(state=0, fmt=fmt_ok(1), sysmode=3, screen="stock")
    g = F.screen_guards[0]
    e.cp.write(g[0], bytes([g[1][0] ^ 1]) + g[1][1:])
    r = e.call("og_commit", A0 + 1)
    case("layout: a screen guard not as in the file (code 3): the state switched, the words left, no layout call", r == 1 and e.data()["screen"] == 13 and not lay(e))
    e = mk(state=0, fmt=fmt_ok(1), sysmode=3, screen="stock", fail={"cp_write_at": F.screen[min(4, len(F.screen) - 1)][0], "cp_persist": 0})
    r = e.call("og_commit", A0 + 1)
    case("layout: a screen word write fails (code 4): no layout call", r == 1 and e.data()["screen"] == 14 and not lay(e))
    bad1 = next((f for f in (6, 7, 8, 9, 10) if F.formats[1] and f not in F.formats[1]), None)
    if bad1 is not None:
        e = mk(state=0, fmt=bad1, sysmode=3, screen="stock")
        r = e.call("og_commit", A0 + 1)
        case("layout: a refused commit (File Format) makes no layout call", r == 0 and e.data()["err"] == 3 and not lay(e))
    if X.has_dmm:
        e = mk(state=0, fmt=fmt_ok(1), sysmode=3, dmm=False, screen="stock")
        r = e.call("og_commit", A0 + 1)
        case("layout: a refused commit (no raw write buffer words, E_DMM) makes no layout call", r == 0 and e.data()["err"] == 4 and not lay(e))
    for mode in (1, 2, 3, 4):
        case("item availability in system mode %d: 0 (never greyed: Sony's dialog for a greyed item does not know this menu id)" % mode,
             mk(sysmode=mode).call("og_avail") == 0)
    case("cond (the item's predicate): 1", mk().call("og_cond") == 1)
    for mode in (4, 1):
        e = mk(state=0, sysmode=mode)
        case("commit %s in system mode %d (not stills or movie): refused (E_MODE), nothing opened or written" % (names[1], mode),
             e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 1 and not e.devmem() and e.levels() == {l: 0 for l in L})
    for sony, mode, want, what in (({"B_COND": 1, "B_AVAIL": 1}, 3, 0, "movie, Sony's second Rec Frame Rate item listed and greyed (e.g. recording)"),
                                   ({"B_COND": 0, "A_COND": 1, "A_AVAIL": 1}, 3, 0, "movie, Sony's first Rec Frame Rate item listed and greyed"),
                                   ({"B_COND": 1, "B_AVAIL": 0}, 3, 1, "movie, Sony's second Rec Frame Rate item listed and available"),
                                   ({"B_COND": 1, "B_AVAIL": 1}, 2, 1, "stills, Sony's Rec Frame Rate item greyed (not consulted in stills)")):
        e = mk(state=0, sysmode=mode, fmt=fmt_ok(1), sony=sony)
        r = e.call("og_commit", A0 + 1)
        case("commit %s, %s: %s" % (names[1], what, "done" if want else "refused (E_MODE), nothing written"),
             (r == 1 and e.levels() == {l: 1 for l in L}) if want else (r == 0 and e.data()["err"] == 1 and not e.devmem() and e.levels() == {l: 0 for l in L}))
    for t in range(1, n):
        bad = [f for f in (6, 7, 8, 9, 10) if f not in F.formats[t]]
        e = mk(state=0, fmt=bad[0])
        case("commit %s with File Format %d (not one it records in): refused (E_FORMAT), nothing written" % (names[t], bad[0]),
             e.call("og_commit", A0 + t) == 0 and e.data()["err"] == 3 and e.levels() == {l: 0 for l in L})
    if X.has_dmm:
        e = mk(state=0, dmm=False, fmt=fmt_ok(1))
        case("commit %s without the raw write buffer's words: refused (E_DMM), nothing written" % names[1],
             e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 4 and e.levels() == {l: 0 for l in L})
        e = mk(state=1, dmm=False, fmt=fmt_ok(1))
        case("commit Off without the raw write buffer's words: allowed (it only puts back)", e.call("og_commit", A0) == 1 and e.levels() == {l: 0 for l in L})
    for lv in L:
        key = next(k for k in F.order if F.level[k] == lv)
        e = mk(state=1, fmt=fmt_ok(big))
        e.put(key, (F.val[1][key] ^ 0x5A) & 0xFF)
        e.start = e.snapshot()
        case("one byte of %s in no state's bytes: refused (E_UNKNOWN), nothing written" % LEVEL_NAME[lv],
             e.call("og_commit", A0 + big) == 0 and e.data()["err"] == 5 and not e.lm_writes() and e.only_sites_changed())
    for area in (A_CP, A_AV, A_LM):
        g = next((k for k in sorted(F.guards) if k[0] == area), None)
        if g is None:
            continue
        e = mk(state=0, fmt=fmt_ok(1))
        e.put(g, F.guards[g] ^ 1)
        e.start = e.snapshot()
        case("a guard (%s) not as in the file: refused (E_GUARD), nothing written" % AREA[area],
             e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 6 and e.levels() == {l: 0 for l in L})
    for a in (A0 - 1, A0 + n, 200):
        case("an option number that is not a row (%d): refused (E_ALIAS), nothing written" % a, mk().call("og_commit", a) == 0)
    for t in range(1, n):
        e = mk(levels={L19: t, L16: 0, L5: 0}, fmt=fmt_ok(t))
        case("level 19 %s, the coprocessor Off, commit Off: level 19 put back, every level Off" % names[t],
             e.call("og_commit", A0) == 1 and e.levels() == {l: 0 for l in L})
        e = mk(levels={L19: t, L16: 0, L5: 0}, fmt=fmt_ok(t))
        r = e.call("og_commit", A0 + t)
        case("level 19 %s, the coprocessor Off, commit %s: levels 16 and 5 written, every level %s" % (names[t], names[t], names[t]),
             r == 1 and e.levels() == {l: t for l in L})
    for lv in L:
        key = next(k for k in F.order if F.level[k] == lv and F.val[0][k] != F.val[big][k])
        area, a = key
        fail = ({"lm_write": a} if area == A_LM else {"cp_write_at": (a if area == A_CP else X.recs[area] + a)} if area != A_AV else {"kview": a})
        e = mk(state=0, fmt=fmt_ok(big), fail=fail)
        r = e.call("og_commit", A0 + big)
        d = e.data()
        case("a write of %s fails (%s): returns 0 (E_WRITE), everything written put back, released" % (LEVEL_NAME[lv], AREA[area]),
             r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: 0 for l in L} and e.only_sites_changed() and e.released())
    key = next(k for k in F.order if F.level[k] == L5 and k[0] == A_CP and F.val[0][k] != F.val[big][k])
    e = mk(state=0, fmt=fmt_ok(big), fail={"cp_write_at": key[1], "cp_persist": 1})
    r = e.call("og_commit", A0 + big)
    case("a level 5 write keeps failing: returns 0; levels 19 and 16 put back",
         r == 0 and e.data()["err"] in (10, 11) and e.levels()[L19] == 0 and e.levels()[L16] == 0)
    e = mk(state=0, fmt=fmt_ok(1), fail={"open": "/proc/self/mem"})
    case("/proc/self/mem cannot be opened: refused (E_MEM), nothing written", e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 9
         and e.levels() == {l: 0 for l in L})
    for what, lib, code in (("libmpr.so's symbol not found", {"lm": False}, 12), ("dmm_alloc not found", {"alloc": False}, 7)):
        e = mk(state=0, fmt=fmt_ok(1), lib=lib)
        case("%s: refused (code %d), nothing written, released" % (what, code), e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == code
             and e.released() and e.levels() == {l: 0 for l in L})
    e = mk(state=0, fmt=fmt_ok(1))
    e.cp.write(X.ids, struct.pack("<%dI" % len(MODES), *range(0x900, 0x900 + len(MODES))))
    case("the stored record of mode %#x not found: refused (E_RECORD), nothing written" % F.mode, e.call("og_commit", A0 + 1) == 0
         and e.data()["err"] == 8 and e.levels() == {l: 0 for l in L})
    if F.mode2:
        e = mk(state=0, fmt=fmt_ok(1))
        e.cp.write(X.ids + 4 * MODES.index(F.mode2), struct.pack("<I", 0x9FF))
        case("the stored record of the second mode %#x not found: refused (E_RECORD), nothing written" % F.mode2, e.call("og_commit", A0 + 1) == 0
             and e.data()["err"] == 8 and e.levels() == {l: 0 for l in L})
        for area in (A_REC, A_REC2):
            key = next(k for k in F.order if k[0] == area and F.val[0][k] != F.val[1][k])
            e = mk(state=0, fmt=fmt_ok(1), fail={"cp_write_at": X.recs[area] + key[1]})
            r = e.call("og_commit", A0 + 1)
            d = e.data()
            case("a write of the %s fails: returns 0 (E_WRITE), everything written put back, released" % AREA[area],
                 r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: 0 for l in L} and e.only_sites_changed() and e.released())
        e = mk(state=0, fmt=fmt_ok(1))
        r = e.call("og_commit", A0 + 1)
        case("commit %s: both modes' stored records hold its bytes (%#x and %#x)" % (names[1], F.mode, F.mode2),
             r == 1 and all(e.at(k) == F.val[1][k] for k in F.order if k[0] in (A_REC, A_REC2))
             and any(k[0] == A_REC2 for k in F.order) and any(k[0] == A_REC for k in F.order))
    if len(F.more) > 1:                                  # several other modes (the ZV-E10 II's kit writes five records)
        for j, m in enumerate(F.more):
            e = mk(state=0, fmt=fmt_ok(1))
            e.cp.write(X.ids + 4 * MODES.index(m), struct.pack("<I", 0x9FF))
            case("the stored record of mode %#x not found: refused (E_RECORD), nothing written" % m, e.call("og_commit", A0 + 1) == 0
                 and e.data()["err"] == 8 and e.levels() == {l: 0 for l in L})
        for area in [A_REC] + [A_REC2 + j for j in range(len(F.more))]:
            key = next(k for k in F.order if k[0] == area and F.val[0][k] != F.val[1][k])
            e = mk(state=0, fmt=fmt_ok(1), fail={"cp_write_at": X.recs[area] + key[1]})
            r = e.call("og_commit", A0 + 1)
            d = e.data()
            case("a write of the %s fails: returns 0 (E_WRITE), everything written put back, released" % AREA[area],
                 r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: 0 for l in L} and e.only_sites_changed() and e.released())
        e = mk(state=0, fmt=fmt_ok(1))
        r = e.call("og_commit", A0 + 1)
        case("commit %s: every mode's stored record holds its bytes (%s)" % (names[1], ", ".join("%#x" % m for m in (F.mode, *F.more))),
             r == 1 and all(e.at(k) == F.val[1][k] for k in F.order if REC_AREAS(k[0]))
             and all(any(k[0] == ar for k in F.order) for ar in [A_REC] + [A_REC2 + j for j in range(len(F.more))]))
    e = mk(state=0, sysmode=2)
    e.call("og_set", min(2, n - 1))
    case("set(%d): staged; get returns it without reading the camera" % min(2, n - 1), e.call("og_get") == min(2, n - 1) and not e.n("alloc"))
    pack = lambda err, lv, fmt, t, mode: err | lv[2] << 8 | lv[1] << 12 | lv[0] << 16 | fmt << 20 | t << 26 | ((mode - 1) & 3) << 30
    e = mk(state=0, fmt=fmt_ok(1))
    e.call("og_commit", A0 + 1)
    d = e.data()
    case("report after Off -> %s in movie: commits = 1 | option %d << 16, dbg = no error, every level %s, File Format %d, target 1, movie"
         % (names[1], A0 + 1, names[1], fmt_ok(1)), d["commits"] == (1 | (A0 + 1) << 16) and d["dbg"] == pack(0, (1, 1, 1), fmt_ok(1), 1, 3))
    if bad1 is not None:
        e = mk(state=0, fmt=bad1)
        e.call("og_commit", A0 + 1)
        d = e.data()
        case("report after a refusal for the File Format: error E_FORMAT (3) in dbg, target 1", (d["dbg"] & 0xff) == 3 and (d["dbg"] >> 26 & 0xf) == 1)
    e = mk(state=0, sysmode=3)
    e.call("og_commit", 5999)
    d = e.data()
    case("report after an option number that is not a row (5999): error E_ALIAS (2), target 0xf, the number kept in commits",
         (d["dbg"] & 0xff) == 2 and (d["dbg"] >> 26 & 0xf) == 0xF and d["commits"] >> 16 == 5999)
    e = mk(state=big, fmt=fmt_ok(big))
    e.call("og_get")
    case("the getter's error is 0 after a good read", e.data()["gerr"] == 0)
    e = mk(state=big, lib={"alloc": False})
    v = e.call("og_get")
    case("the getter's error is E_SETUP (7) when dmm_alloc is not found, and it then shows Off", e.data()["gerr"] == 7 and v == 0 and e.data()["last"] == 0)
    free_cases(X, mk, case, names, n, A0, fmt_ok)


def free_cases(X, mk, case, names, n, A0, fmt_ok):
    """The bytes the camera sets itself (the body file's [[free]]): read as their state's, left as they were, put back as they were."""
    F = X.F
    for key, (alt, sts) in X.free.items():
        if key not in F.index:
            continue
        others = [k for k in range(n) if k not in sts]
        hold = [k for k in sts if k and F.val[k][key] == F.val[0][key]]                 # states that leave the byte alone
        own = [k for k in others if F.val[k][key] == alt]                               # states that set it to the alternative value
        tag = "the byte at %s %#x" % (AREA[key[0]], key[1])
        f0 = next((f for f in (6, 7) if all(f in (F.formats[k] or (f,)) for k in hold)), fmt_ok(1))
        e = with_byte(mk(state=0, fmt=f0), key, alt)
        v = e.call("og_get")
        case("%s is %d and everything else stock: get shows Off, its level recognised as Off" % (tag, alt),
             v == 0 and e.levels()[F.level[key]] == 0 and e.data()["gerr"] == 0)
        for k in hold:
            e = with_byte(mk(state=0, fmt=(F.formats[k] or (6,))[0]), key, alt)
            r = e.call("og_commit", A0 + k)
            case("... commit Off -> %s: done, the byte stays %d (the state leaves it alone)" % (names[k], alt),
                 r == 1 and e.levels() == {l: k for l in L} and e.at(key) == alt and e.data()["err"] == 0 and e.data()["unit_prev"] == alt)
            e = with_byte(mk(state=k, fmt=(F.formats[k] or (6,))[0]), key, alt)
            r = e.call("og_commit", A0)
            case("... commit %s -> Off: done, the byte stays %d" % (names[k], alt), r == 1 and e.levels() == {l: 0 for l in L} and e.at(key) == alt)
        for k in own:
            e = with_byte(mk(state=0, fmt=fmt_ok(k)), key, alt)
            r = e.call("og_commit", A0 + k)
            case("... commit Off -> %s: done, the byte is %d (the state's own value)" % (names[k], alt), r == 1 and e.levels() == {l: k for l in L}
                 and e.at(key) == alt)
            r = e.call("og_commit", A0)
            case("... then %s -> Off: the byte goes back to %d, what the camera held before" % (names[k], alt),
                 r == 1 and e.levels() == {l: 0 for l in L} and e.at(key) == alt and e.data()["unit_prev"] == alt)
            e = mk(state=0, fmt=fmt_ok(k))
            e.call("og_commit", A0 + k)
            e.call("og_commit", A0)
            case("a camera whose byte is %d: Off -> %s -> Off puts it back to %d" % (F.val[0][key], names[k], F.val[0][key]),
                 e.at(key) == F.val[0][key] and e.levels() == {l: 0 for l in L} and e.data()["unit_prev"] == F.val[0][key])
        other = next(k for k in F.order if F.level[k] == F.level[key] and k != key and k[0] == A_CP and all(F.val[s][k] != 0x55 for s in range(n)))
        e = with_byte(mk(state=0, fmt=f0), key, alt)
        with_byte(e, other, 0x55)
        case("%s is %d but another byte of its level is in no state's bytes: refused (E_UNKNOWN), nothing written" % (tag, alt),
             e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 5 and e.only_sites_changed())
        wrong = next(x for x in range(256) if x != alt and all(F.val[s][key] != x for s in range(n)))
        e = with_byte(mk(state=0, fmt=f0), key, wrong)
        case("%s is %d (neither a state's value nor %d): refused (E_UNKNOWN), nothing written" % (tag, wrong, alt),
             e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 5 and e.only_sites_changed())


def screen_cases(X, mk, case, names, n, A0, fmt_ok):
    """The rear screen with the state: a gate fills 3:2 from the letterbox, Off goes back to the letterbox; another feature's screen
    state is left alone."""
    F = X.F
    stock = {a: s for a, s, _f in F.screen}
    fill = {a: f for a, _s, f in F.screen}
    a0 = next(a for a in stock if stock[a] != fill[a])
    other = dict(stock)
    other[a0] = bytes(x ^ 0x5A for x in stock[a0])
    O.need(other[a0] != fill[a0], "the other screen state")
    big = n - 1
    rows = [(0, 1, "stock", 11, fill), (0, big, "stock", 11, fill), (1, 0, "fill", 11, stock), (big, 0, "fill", 11, stock),
            (0, 0, "stock", 12, stock), (1, 1, "stock", 11, fill), (0, 1, other, 10, other), (1, 0, other, 10, other)]
    if n > 2:
        rows.append((1, big, "fill", 12, fill))
    for s, t, scr, want_code, want in rows:
        e = mk(state=s, fmt=fmt_ok(t), screen=scr)
        r = e.call("og_commit", A0 + t)
        what = scr if isinstance(scr, str) else "in another feature's state"
        case("screen: commit %s -> %s with the screen %s: the state switched, screen code %d, the words %s" % (
             names[s], names[t], what, want_code - 10, "3:2 fill" if want == fill else "16:9 letterbox" if want == stock else "left alone"),
             r == 1 and e.levels() == {l: t for l in L} and e.data()["screen"] == want_code and e.screen_words() == want and e.only_sites_changed()
             and e.released())
    e = mk(state=0, fmt=fmt_ok(1), screen="stock")
    g = F.screen_guards[0]
    e.cp.write(g[0], bytes([g[1][0] ^ 1]) + g[1][1:])
    r = e.call("og_commit", A0 + 1)
    case("screen: a screen guard not as in the file: the state switched, the screen left (code 3)", r == 1 and e.levels() == {l: 1 for l in L}
         and e.data()["screen"] == 13 and e.screen_words() == stock)
    e = mk(state=0, fmt=fmt_ok(1), screen="stock", fail={"cp_write_at": F.screen[min(4, len(F.screen) - 1)][0], "cp_persist": 0})
    r = e.call("og_commit", A0 + 1)
    case("screen: a screen write fails: the state switched, the screen words put back (code 4)", r == 1 and e.levels() == {l: 1 for l in L}
         and e.data()["screen"] == 14 and e.screen_words() == stock)
    for mode in (3, 4):
        e = mk(state=1, sysmode=mode, screen="fill")
        e.call("og_get")
        case("screen: get in system mode %d writes nothing (the screen words untouched)" % mode,
             e.screen_words() == fill and not [c for c in e.calls if c[0] == "xfer" and c[1] == 1])
    e = mk(state=0, sysmode=4, screen="stock")
    case("screen: commit refused in playback: the screen untouched", e.call("og_commit", A0 + 1) == 0 and e.screen_words() == stock)


def dialog_cases(X, case):
    """Sony's dialog handler with the block's one-branch change: the item's menu id returns to a page as a known item does; every menu id
    the file knows gives the same screens with the change or without it."""
    D = Dialog(X)
    known, unknown = {}, []
    for mid in range(0, max(0x800, X.menu_id + 1)):
        got = D.enter(mid, False)
        if got[0] == "screen":
            known[mid] = got
        elif got[0] == "assert":
            unknown.append(mid)
    case("dialog: the handler as in the file knows %d menu ids (screens) and asserts on %d, among them this item's %#x"
         % (len(known), len(unknown), X.menu_id), known and X.menu_id in unknown and all(D.enter(m, False)[0] in ("screen", "assert") for m in (0, 0x5FF)))
    case("dialog: changed, every menu id the file knew gives the same screens", all(D.enter(m, True) == g for m, g in known.items()))
    got = D.enter(X.menu_id, True)
    via = sorted(m for m, g in known.items() if g == got)
    case("dialog: changed, this item's menu id %#x returns to a page (%s), as the known menu id(s) %s" % (
         X.menu_id, [hex(x) for x in (got[1] or [])], [hex(x) for x in via[:6]]), got[0] == "screen" and via)
    after = [m for m in unknown if D.enter(m, True)[0] == "screen"]
    case("dialog: changed, the ids that took the assert branch at the site now return (%d ids), the others still assert" % len(after),
         X.menu_id in after and all(D.enter(m, True)[0] == "assert" for m in unknown if m not in after))


def wake_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad):
    """The half state after the power switch: level 19 holds a state, the coprocessor's levels 16 and 5 are stock."""
    F = X.F
    half = lambda k: {L19: k, L16: 0, L5: 0}
    cpw = lambda e: [c for c in e.calls if c[0] == "xfer" and c[1] == 1]
    pw = lambda e: [c for c in e.calls if c[0] == "pwrite"]
    quiet = lambda e: not cpw(e) and not pw(e) and e.released() and e.only_sites_changed()
    only16, only5 = only_lines(X)
    stock_w = {a: s for a, s, _f in F.screen}
    fill_w = {a: f for a, _s, f in F.screen}
    big = n - 1
    for k in range(1, n):
        for mode, mname in ((2, "stills"), (3, "movie")):
            e = mk(levels=half(k), sysmode=mode, fmt=fmt_ok(k), screen="stock")
            v = e.call("og_get")
            d = e.data()
            case("wake: level 19 still %s, the coprocessor stock, the raw write buffer's words in place, on %s: the getter chooses %s again "
                 "(returns %d, every level %s, levels 16 and 5 written and nothing of level 19, the screen words fill, no layout call, released)"
                 % (names[k], mname, names[k], k, names[k]),
                 v == k and e.levels() == {l: k for l in L} and (d["lv19"], d["lv16"], d["lv5"]) == (k, k, k) and not pw(e) and cpw(e)
                 and e.released() and e.only_sites_changed() and d["wake"] == 0x101 and d["wtries"] == 0 and d["busy"] == 0 and d["screen"] == 11
                 and e.screen_words() == fill_w and not [c for c in e.calls if c[0] == "layout"] and d["gerr"] == 0)
            calls = len(e.calls)
            v2 = e.call("og_get")
            case("wake: the next call of the getter (%s, %s): %d, nothing written, the count stays 1" % (names[k], mname, k),
                 v2 == k and not [c for c in e.calls[calls:] if c[0] == "pwrite" or (c[0] == "xfer" and c[1] == 1)] and e.data()["wake"] == 0x101)
        e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), screen="stock")
        e.call("og_get")
        seq = [c[2] for c in cpw(e)]
        scr = {a & ~63 for a in stock_w}
        tab = [a for a in seq if a not in scr]
        case("wake: %s again: the level 16 words before the level 5 tables, the screen words last" % names[k],
             tab and max(i for i, a in enumerate(tab) if a in only16) < min(i for i, a in enumerate(tab) if a in only5)
             and all(a in scr for a in seq[len(tab):]) and seq[:len(tab)] == tab)
        e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), screen="fill")
        v = e.call("og_get")
        case("wake: %s again with the screen words fill already: left as they are (code 2)" % names[k],
             v == k and e.data()["screen"] == 12 and e.screen_words() == fill_w)
        bad = fmt_bad(k)
        if bad is not None:
            for mode, mname in ((2, "stills"), (3, "movie")):
                e = mk(levels=half(k), sysmode=mode, fmt=bad, screen="fill")
                v = e.call("og_get")
                d = e.data()
                case("wake: level 19 still %s, the words in place, File Format %d (not one it records in), on %s: Off (level 19 put back, the "
                     "coprocessor's levels not written, the screen words stock)" % (names[k], bad, mname),
                     v == 0 and e.levels() == {l: 0 for l in L} and pw(e) and e.released() and e.only_sites_changed() and d["wake"] == 0x102
                     and d["screen"] == 11 and e.screen_words() == stock_w and not [a for a in (c[2] for c in cpw(e)) if a not in {x & ~63 for x in stock_w}])
        if not X.has_dmm:
            continue
        e = mk(levels=half(k), sysmode=3, fmt=fmt_ok(k), dmm=False, screen="stock")
        v = e.call("og_get")
        d = e.data()
        case("wake: level 19 still %s, the raw write buffer's words NOT in place, in movie: Off, level 19 put back, no coprocessor write, released"
             % names[k], v == 0 and e.levels() == {l: 0 for l in L} and pw(e) and not cpw(e) and e.released() and e.only_sites_changed()
             and d["wake"] == 0x102 and d["screen"] == 12)
        e = mk(levels=half(k), sysmode=3, fmt=fmt_ok(k), dmm=False, screen="stock")
        r = e.call("og_commit", A0 + k)
        d = e.data()
        case("wake: level 19 still %s, the words not in place, commit %s in movie: refused (E_DMM) and level 19 put back: every level Off, released"
             % (names[k], names[k]),
             r == 0 and d["err"] == 4 and e.levels() == {l: 0 for l in L} and pw(e) and not cpw(e) and e.released() and e.only_sites_changed()
             and d["wake"] == 0x102 and d["busy"] == 0 and (d["lv19"], d["lv16"], d["lv5"]) == (0, 0, 0))
    k = 1
    for what, kw in (("movie while Sony's Rec Frame Rate item is greyed (recording)", dict(sysmode=3, sony={"B_COND": 1, "B_AVAIL": 1})),
                     ("playback (system mode 4)", dict(sysmode=4)), ("system mode 1", dict(sysmode=1))):
        e = mk(levels=half(k), fmt=fmt_ok(k), screen="stock", **kw)
        v = e.call("og_get")
        case("wake: the half state in %s: where no choice may be made the getter writes nothing (reads Off)" % what,
             v == 0 and e.levels() == half(k) and quiet(e) and e.data()["wake"] == 0)
    e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), screen="stock")
    e.mu.mem_write(DATA + 0x3F4, struct.pack("<I", 1))
    v = e.call("og_get")
    case("wake: the half state while a commit runs (the word busy): the getter writes nothing", v == 0 and e.levels() == half(k) and quiet(e))
    e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), staged=2, screen="stock")
    v = e.call("og_get")
    case("wake: the half state while a value is staged (browsing the rows): the staged value, nothing read or written",
         v == 1 and e.levels() == half(k) and quiet(e) and not e.devmem())
    for lv, what in (({L19: k, L16: k, L5: 0}, "levels 19 and 16 %s, level 5 Off" % names[k]),
                     ({L19: 0, L16: 0, L5: k}, "level 5 %s, levels 19 and 16 Off" % names[k]),
                     ({L19: 0, L16: k, L5: k}, "levels 16 and 5 %s, level 19 Off" % names[k])):
        e = mk(levels=lv, sysmode=2, fmt=fmt_ok(k), screen="stock")
        v = e.call("og_get")
        case("wake: another mixed state (%s) is not the half state: the getter writes nothing" % what,
             v == lv[L5] and e.levels() == lv and quiet(e) and e.data()["wake"] == 0)
    g = next(x for x in sorted(F.guards) if x[0] == A_CP)
    e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), screen="stock")
    e.put(g, F.guards[g] ^ 1)
    e.start = e.snapshot()
    res = []
    for i in range(4):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, e.data()["wake"], e.data()["wtries"], sum(1 for c in e.calls[calls:] if c[0] == "openat" and c[1] == "/proc/self/mem")))
    case("wake: a guard not as in the file: nothing written (outcome 3); three tries, then the getter leaves the half state alone",
         res == [(0, 3, 1, 1), (0, 3, 2, 1), (0, 3, 3, 1), (0, 3, 3, 0)] and e.levels() == half(k) and quiet(e))
    for lvl in (L16, L5):
        key = next(x for x in F.order if F.level[x] == lvl and x[0] == A_CP and F.val[0][x] != F.val[big][x])
        e = mk(levels=half(big), sysmode=2, fmt=fmt_ok(big), screen="stock", fail={"cp_write_at": key[1], "cp_persist": 0})
        v = e.call("og_get")
        d = e.data()
        case("wake: a write of %s fails once while the state is chosen again: everything written put back (the half state, outcome 4, one try), "
             "released" % LEVEL_NAME[lvl],
             v == 0 and e.levels() == half(big) and d["wake"] == 4 and d["wtries"] == 1 and d["undo_failed"] == 0 and e.released() and e.only_sites_changed())
        v = e.call("og_get")
        case("wake: the next call of the getter after that failure: %s again (the count 1, the tries 0)" % names[big],
             v == big and e.levels() == {l: big for l in L} and e.data()["wake"] == 0x101 and e.data()["wtries"] == 0)
    key = next(x for x in F.order if F.level[x] == L16 and x[0] == A_CP and F.val[0][x] != F.val[big][x])
    e = mk(levels=half(big), sysmode=2, fmt=fmt_ok(big), screen="stock", fail={"cp_write_at": key[1], "cp_persist": 1})
    res = []
    for i in range(5):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, e.data()["wtries"], bool([c for c in e.calls[calls:] if c[0] == "xfer" and c[1] == 1])))
    case("wake: a write that fails every time: three tries (each put back), then no more writes; the half state stays, the item reads Off",
         res == [(0, 1, True), (0, 2, True), (0, 3, True), (0, 3, False), (0, 3, False)] and e.levels() == half(big) and e.released())
    e.fail.clear()
    r = e.call("og_commit", A0 + big)
    case("wake: after that a commit of %s that is taken: every level %s, the tries start again at 0" % (names[big], names[big]),
         r == 1 and e.levels() == {l: big for l in L} and e.data()["wtries"] == 0 and e.data()["busy"] == 0)
    key = next(x for x in F.order if F.level[x] == L19 and x[0] == A_LM and F.val[0][x] != F.val[1][x])
    # level 19 is put back to Off at a wake when the raw write buffer's words are not in place, or when File Format is not one it records in
    back = dict(dmm=False, fmt=fmt_ok(1)) if X.has_dmm else dict(fmt=fmt_bad(1)) if fmt_bad(1) is not None else None
    if back is not None:
        e = mk(levels=half(1), sysmode=3, screen="stock", fail={"lm_write": key[1]}, **back)
        v = e.call("og_get")
        d = e.data()
        case("wake: a write of libmpr.so fails while level 19 is put back to Off: everything written put back (the half state, outcome 4), released",
             v == 0 and e.levels() == half(1) and d["wake"] == 4 and d["wtries"] == 1 and d["undo_failed"] == 0 and e.released() and e.only_sites_changed())
    if X.has_dmm:
        e = mk(state=0, sysmode=3, fmt=fmt_ok(1), dmm=False, screen="stock")
        r = e.call("og_commit", A0 + 1)
        case("wake: a commit refused for the raw write buffer's words when the camera is NOT in the half state: nothing written",
             r == 0 and e.data()["err"] == 4 and e.levels() == {l: 0 for l in L} and quiet(e) and e.data()["wake"] == 0)
    if n > 2:
        e = mk(levels=half(1), sysmode=2, fmt=fmt_ok(big), screen="stock")
        r = e.call("og_commit", A0 + big)
        case("wake: the half state (%s), a commit of %s that is taken: every level %s" % (names[1], names[big], names[big]),
             r == 1 and e.levels() == {l: big for l in L} and e.released() and e.only_sites_changed() and e.data()["wake"] == 0)
        bad = fmt_bad(big)
        if bad is not None and bad in (F.formats[1] or ()):
            e = mk(levels=half(1), sysmode=2, fmt=bad, screen="stock")
            r = e.call("og_commit", A0 + big)
            v = e.call("og_get")
            case("wake: the half state (%s), a commit of %s refused for the File Format (%d): nothing written by the commit; the getter then "
                 "chooses %s again" % (names[1], names[big], bad, names[1]),
                 r == 0 and v == 1 and e.levels() == {l: 1 for l in L} and e.data()["wake"] == 0x101)


def no_dmm_cases(X, mk, case, names, n, A0, fmt_ok):
    """A body whose states need no raw write buffer words: the block never reads the memory manager, and a commit is never refused for it."""
    for k in range(1, n):
        for mode, mname in ((2, "stills"), (3, "movie")):
            e = mk(state=0, sysmode=mode, fmt=fmt_ok(k), screen="stock")
            r = e.call("og_commit", A0 + k)
            d = e.data()
            case("no raw write buffer step: commit %s on %s: done, the memory manager not read (answer 0)" % (names[k], mname),
                 r == 1 and d["err"] == 0 and d["dmmput"] == 0 and e.levels() == {l: k for l in L} and e.released())


def dmm_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad):
    """The raw write buffer's words put by the block itself (the kit's step inside the block): four on the A7 IV, one on the ZV-E1."""
    F = X.F
    half = lambda k: {L19: k, L16: 0, L5: 0}
    cpw = lambda e: [c for c in e.calls if c[0] == "xfer" and c[1] == 1]
    pw = lambda e: [c for c in e.calls if c[0] == "pwrite"]
    H, K = X.dmm_h, X.dmm_k
    N = len(H["sites"])
    W = {1: "the word", 4: "the four words"}.get(N, "the %d words" % N)
    STOCK, NEW = [s for _a, s, _c in H["sites"]], [c for _a, _s, c in H["sites"]]
    words = lambda e: [e.cp.read(a, 4) for a, _s, _c in H["sites"]]
    lines_dmm = {a & ~63 for a, _s, _c in H["sites"]}
    untouched = lambda e: not cpw(e) and not pw(e) and e.released() and e.only_sites_changed()
    for k in range(1, n):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        r = e.call("og_commit", A0 + k)
        d = e.data()
        seq = [c[2] for c in cpw(e)]
        case("dmm: commit Off -> %s on stills, the raw write buffer's words not in place, no unit in force: the block puts %s itself, "
             "then the state (returns 1, every level %s, %s first of all coprocessor writes, released)" % (names[k], W, names[k], W),
             r == 1 and d["err"] == 0 and e.levels() == {l: k for l in L} and words(e) == NEW and d["dmmput"] == 0x100 and e.released()
             and e.only_sites_changed() and len(seq) > N and all(a in lines_dmm for a in seq[:N]) and not any(a in lines_dmm for a in seq[N:])
             and e.call("og_get") == k)
        e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        v = e.call("og_get")
        d = e.data()
        case("dmm: the half state (level 19 still %s) on stills, the words not in place, no unit in force: the getter puts the words and chooses "
             "%s again" % (names[k], names[k]),
             v == k and e.levels() == {l: k for l in L} and words(e) == NEW and d["wake"] == 0x101 and d["dmmput"] == 0x100 and d["wtries"] == 0
             and e.released() and e.only_sites_changed() and not pw(e))
        for key in F.order:                                    # a sleep and a wake: the coprocessor's levels, its screen words and the words stock again
            if F.level[key] != L19:
                e.put(key, F.val[0][key])
        for a, s, _f in F.screen:
            e.cp.write(a, s)
        for a, s, _c in H["sites"]:
            e.cp.write(a, s)
        e.start = e.snapshot()
        v = e.call("og_get")
        case("dmm: a sleep and a wake after that (the words stock again): the getter puts them and chooses %s again; both counts are 2" % names[k],
             v == k and e.levels() == {l: k for l in L} and words(e) == NEW and e.data()["wake"] == 0x201 and e.data()["dmmput"] == 0x200)
        e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        r = e.call("og_commit", A0 + k)
        case("dmm: the half state on stills, the words not in place, commit %s: taken (the words, then levels 16 and 5): every level %s"
             % (names[k], names[k]), r == 1 and e.levels() == {l: k for l in L} and words(e) == NEW and e.released() and e.only_sites_changed())
    k = 1
    e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", units="merged")
    v = e.call("og_get")
    case("dmm: unit objects left over from a division that was merged back (movie mode entered and left): not in force; the words are put and "
         "the state chosen again", v == k and words(e) == NEW and e.data()["dmmput"] == 0x100)
    for units, why, code in (("live", "a unit of the raw write buffer under a division still in force (movie mode since)", 2),
                             ("orphan", "a unit whose parent is not a unit object (anything unexpected counts as in force)", 2),
                             ("pointers", "the manager's pointers not as the kit requires", 1)):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", units=units)
        r = e.call("og_commit", A0 + k)
        d = e.data()
        case("dmm: %s: the words are not put (answer %d); the commit is refused (E_DMM), nothing written" % (why, code),
             r == 0 and d["err"] == 4 and d["dmmput"] == code and words(e) == STOCK and e.levels() == {l: 0 for l in L} and untouched(e))
    e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", units="live")
    res = []
    for i in range(4):
        calls = len(e.calls)
        v = e.call("og_get")
        d = e.data()
        res.append((v, d["wake"], d["wtries"], d["dmmput"], sum(1 for c in e.calls[calls:] if c[0] == "openat" and c[1] == "/proc/self/mem")))
    case("dmm: the half state on stills with a unit in force: left as it is (outcome 5, the item reads Off, nothing written); three tries, then "
         "the getter leaves it alone", res == [(0, 5, 1, 2, 1), (0, 5, 2, 2, 1), (0, 5, 3, 2, 1), (0, 5, 3, 2, 0)] and e.levels() == half(k)
         and words(e) == STOCK and untouched(e))
    rec0, par0 = H["recs"][0], H["parents"][0]
    size, units = H["fit"]
    short = struct.pack("<I", size * units - 1)                 # the parent's size one byte short of the units the kit's step requires
    two = {1: "one unit", 2: "two units"}.get(units, "%d units" % units)
    for what, addr, code in (("a byte of a record the words lie in not as in the file", rec0[0] + (0 if rec0[1] else 16), 3),
                             ("a byte of the parent's record not as in the file", par0[0] + 4, 4),
                             ("the parent too small for %s of the new size" % two, par0[0] + 12, 4)):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        if addr == par0[0] + 12:
            e.cp.write(addr, short)
        else:
            e.cp.write(addr, bytes([e.cp.get(addr) ^ 0x01]))
        e.start = e.snapshot()
        r = e.call("og_commit", A0 + k)
        case("dmm: %s: the words are not put (answer %d), the commit refused, nothing written" % (what, code),
             r == 0 and e.data()["err"] == 4 and e.data()["dmmput"] == code and words(e) == STOCK and untouched(e))
    e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
    e.cp.write(H["sites"][min(1, N - 1)][0], b"\x11\x22\x33\x44")
    e.start = e.snapshot()
    r = e.call("og_commit", A0 + k)
    case("dmm: %s holds neither its file value nor the new one: nothing is written (answer 5), the commit refused"
         % ("one of " + W if N > 1 else W), r == 0 and e.data()["dmmput"] == 5 and untouched(e))
    if N > 1:
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        for a, _s, c in H["sites"][:N // 2]:
            e.cp.write(a, c)
        e.start = e.snapshot()
        r = e.call("og_commit", A0 + k)
        case("dmm: %s of %s already the new ones: the other %s written; the state is taken" % ("two" if N == 4 else N // 2, W,
                                                                                               "two are" if N == 4 else "%d are" % (N - N // 2)),
             r == 1 and words(e) == NEW and e.data()["dmmput"] == 0x100 and sum(1 for c in cpw(e) if c[2] in lines_dmm) == N - N // 2
             and e.levels() == {l: k for l in L})
    last = min(2, N - 1)                                        # the third word of four; the only one of one
    for persist, code, what in ((0, 6, "fails once: every word written is put back (answer 6)"), (1, 7, "fails every time: the putting back fails too (answer 7)")):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", fail={"cp_write_at": H["sites"][last][0], "cp_persist": persist})
        r = e.call("og_commit", A0 + k)
        d = e.data()
        case("dmm: the write of %s %s; the commit refused (E_DMM), no level written" % ("the third word" if N == 4 else "word %d" % (last + 1), what),
             r == 0 and d["err"] == 4 and d["dmmput"] == code and e.levels() == {l: 0 for l in L} and not pw(e) and e.released()
             and (words(e) == STOCK if not persist else words(e)[:last] == STOCK[:last]))
    e = mk(state=0, sysmode=3, fmt=fmt_ok(k), dmm=False, screen="stock")
    r = e.call("og_commit", A0 + k)
    case("dmm: in movie mode (a unit of the raw write buffer is in force there): the words are not put (answer 2), the commit refused (E_DMM)",
         r == 0 and e.data()["err"] == 4 and e.data()["dmmput"] == 2 and words(e) == STOCK and untouched(e))
    e = mk(state=0, sysmode=2, fmt=fmt_ok(k), screen="stock")
    r = e.call("og_commit", A0 + k)
    case("dmm: the words in place already: the block does not look at the memory manager at all (dmmput stays 0)",
         r == 1 and e.data()["dmmput"] == 0 and not [c for c in e.calls if c[0] == "xfer" and c[1] == 0 and c[2] == (K["GLOBALS"] + K["G_UNITS"]) & ~63])
    bad = fmt_bad(k)
    if bad is not None:
        e = mk(levels=half(k), sysmode=2, fmt=bad, dmm=False, screen="fill")
        v = e.call("og_get")
        case("dmm: the half state on stills, the words not in place, File Format %d (not one %s records in): Off, and the words are left alone" % (bad, names[k]),
             v == 0 and e.levels() == {l: 0 for l in L} and words(e) == STOCK and e.data()["wake"] == 0x102 and e.data()["dmmput"] == 0)


def movie_cases(X, mk, case, names, n, A0):
    """A body without stills whose states need several setting words (the FX6's branch: appfw.format_words). The camera is always in
    movie mode; the leaf's set writes the confirmed row's value (no browsing stage); the steps are written in the kit's own order toward a
    gate and in the reverse order toward Off (pool.h RANKED); the item's value is kept in Sony's leaf cache once the item is installed."""
    F = X.F
    big = n - 1
    ok = X.fmt_ok
    half = lambda k: {L19: k, L16: 0, L5: 0}
    cpw = lambda e: [c for c in e.calls if c[0] == "xfer" and c[1] == 1]
    pw = lambda e: [c for c in e.calls if c[0] == "pwrite"]
    quiet = lambda e: not cpw(e) and not pw(e) and e.released() and e.only_sites_changed()
    every = lambda e, t: e.levels() == {l: t for l in L}
    inst_at = DATA + 4 * DATA_NAMES.index("inst")
    cache_at = LCACHE + 0x18 * X.menu_id + 8
    cache = lambda e: struct.unpack("<I", e.mu.mem_read(cache_at, 4))[0]
    words = [w["name"] for w in X.fmtw]
    # the kit's steps by their place in its order: each coprocessor line and libmpr.so of exactly one step
    rank_of = {}
    for key in F.order:
        area, a = key
        where = ("lm",) if area == A_LM else ("av",) if area == A_AV else ("cp", ((X.recs[area] + a) if REC_AREAS(area) else a) & ~63)
        rank_of.setdefault(where, set()).add(F.rank[key])
    O.need(all(len(v) == 1 for v in rank_of.values()), "a coprocessor line or a library of two steps")
    rank_of = {k: min(v) for k, v in rank_of.items()}
    seqr = lambda e: [rank_of.get(("lm",) if c[0] == "pwrite" else ("cp", c[2])) for c in e.calls if c[0] == "pwrite" or (c[0] == "xfer" and c[1] == 1)]
    steps = F.step_order

    for s in range(n):
        e = mk(state=s, fmt=ok(s))
        v = e.call("og_get")
        d = e.data()
        case("get with the camera in %s: %d, every level %s, nothing written, everything released" % (names[s], s, names[s]),
             v == s and (d["lv19"], d["lv16"], d["lv5"]) == (s, s, s) and quiet(e) and e.call("og_val") == s)
    for s in range(n):
        for t in range(n):
            e = mk(state=s, fmt=ok(t))
            r = e.call("og_commit", A0 + t)
            d = e.data()
            case("commit %s -> %s: returns 1, every level %s, only the sites written, released" % (names[s], names[t], names[t]),
                 r == 1 and d["err"] == 0 and every(e, t) and e.only_sites_changed() and e.released() and (d["wrote"] > 0) == (s != t)
                 and e.call("og_get") == t and e.call("og_val") == t)
            e = mk(state=s, fmt=ok(t))
            e.call("og_set", t)
            d = e.data()
            case("set(%d) (Sony's leaf set with the confirmed row's value) in %s: the state written as a commit of row %d (every level %s)"
                 % (t, names[s], A0 + t, names[t]),
                 d["err"] == 0 and d["commits"] == (1 | (A0 + t) << 16) and every(e, t) and e.only_sites_changed() and e.released()
                 and d["staged"] == 0 and e.call("og_get") == t)
    e = mk(state=0, fmt=ok(1))
    e.call("og_set", n + 5)
    case("set(%d), a value that is no row's: refused (E_ALIAS), nothing opened or written" % (n + 5),
         e.data()["err"] == 2 and every(e, 0) and quiet(e) and not e.devmem())
    # the kit's order
    e = mk(state=0, fmt=ok(big))
    e.call("og_commit", A0 + big)
    sq = seqr(e)
    case("Off -> %s: the writes in the kit's order (%s), each step whole before the next" % (names[big], ", ".join(steps)),
         None not in sq and sq == sorted(sq) and set(sq) == set(range(len(steps))))
    e = mk(state=big, fmt=ok(big))
    e.call("og_commit", A0)
    sq = seqr(e)
    case("%s -> Off: the writes in the reverse order (the kit's put back: %s)" % (names[big], ", ".join(reversed(steps))),
         None not in sq and sq == sorted(sq, reverse=True) and set(sq) == set(range(len(steps))))
    # the setting words
    for i, w in enumerate(words):
        allowed = F.formats[1][w]
        bad = next(x for x in range(32) if x not in allowed)
        e = mk(state=0, fmt=dict(ok(1), **{w: bad}))
        r = e.call("og_commit", A0 + 1)
        d = e.data()
        case("commit %s with %s = %d (it takes %s): refused (E_FORMAT, the data page's fmt bit %d), nothing opened or written"
             % (names[1], w, bad, allowed, i), r == 0 and d["err"] == 3 and d["fmt"] == 1 << i and every(e, 0) and quiet(e) and not e.devmem())
        e = mk(state=1, fmt=dict(ok(1), **{w: bad}))
        case("commit Off with %s = %d: allowed (Off takes every setting)" % (w, bad), e.call("og_commit", A0) == 1 and every(e, 0))
    e = mk(state=0, fmt=dict(ok(1), **{words[0]: 40}))
    case("commit %s with %s = 40 (past the masks' 32 values): refused (E_FORMAT)" % (names[1], words[0]),
         e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 3 and every(e, 0))
    shared = X.rfr["A_COND"] == X.rfr["B_COND"]
    first = {"A_COND": 1, "A_AVAIL": 1} if shared else {"B_COND": 0, "A_COND": 1, "A_AVAIL": 1}
    for sony, want, what in (({"B_COND": 1, "B_AVAIL": 1}, 0, "Sony's second greying item listed and greyed (e.g. recording)"),
                             (first, 0, "Sony's first greying item listed and greyed"),
                             ({"B_COND": 1, "B_AVAIL": 0}, 1, "Sony's items listed and available")):
        e = mk(state=0, fmt=ok(1), sony=sony)
        r = e.call("og_commit", A0 + 1)
        case("commit %s, %s: %s" % (names[1], what, "done" if want else "refused (E_MODE), nothing written"),
             (r == 1 and every(e, 1)) if want else (r == 0 and e.data()["err"] == 1 and not e.devmem() and every(e, 0)))
    case("item availability: 0 (never greyed)", mk(fmt=ok(1)).call("og_avail") == 0)
    case("cond (the item's predicate): 1", mk(fmt=ok(1)).call("og_cond") == 1)
    for lv in L:
        key = next(k for k in F.order if F.level[k] == lv)
        e = mk(state=1, fmt=ok(big))
        e.put(key, (F.val[1][key] ^ 0x5A) & 0xFF)
        e.start = e.snapshot()
        case("one byte of %s in no state's bytes: refused (E_UNKNOWN), nothing written" % LEVEL_NAME[lv],
             e.call("og_commit", A0 + big) == 0 and e.data()["err"] == 5 and not e.lm_writes() and e.only_sites_changed())
    for area in (A_CP, A_AV, A_LM):
        g = next((k for k in sorted(F.guards) if k[0] == area), None)
        if g is None:
            continue
        e = mk(state=0, fmt=ok(1))
        e.put(g, F.guards[g] ^ 1)
        e.start = e.snapshot()
        case("a guard (%s) not as in the file: refused (E_GUARD), nothing written" % AREA[area],
             e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 6 and every(e, 0))
    for a in (A0 - 1, A0 + n, 200):
        case("an option number that is not a row (%d): refused (E_ALIAS), nothing written" % a, mk(fmt=ok(1)).call("og_commit", a) == 0)
    for lv in L:
        key = next(k for k in F.order if F.level[k] == lv and F.val[0][k] != F.val[big][k])
        area, a = key
        fail = ({"lm_write": a} if area == A_LM else {"cp_write_at": (a if area == A_CP else X.recs[area] + a)} if area != A_AV else {"kview": a})
        e = mk(state=0, fmt=ok(big), fail=fail)
        r = e.call("og_commit", A0 + big)
        d = e.data()
        case("a write of %s fails (%s): returns 0 (E_WRITE), everything written put back, released" % (LEVEL_NAME[lv], AREA[area]),
             r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and every(e, 0) and e.only_sites_changed() and e.released())
    last = max(F.rank.values())
    key = next(k for k in F.order if F.rank[k] == last and k[0] == A_CP and F.val[0][k] != F.val[big][k])
    e = mk(state=0, fmt=ok(big), fail={"cp_write_at": key[1], "cp_persist": 0})
    r = e.call("og_commit", A0 + big)
    case("a write of the kit's last step (%s) fails: every step before it put back, in the reverse order" % steps[last],
         r == 0 and e.data()["err"] == 10 and every(e, 0) and e.only_sites_changed() and e.released()
         and (lambda q: q[:q.index(last)] == sorted(q[:q.index(last)]) and q[q.index(last) + 1:] == sorted(q[q.index(last) + 1:], reverse=True))(seqr(e)))
    key = next(k for k in F.order if F.level[k] == L5 and k[0] == A_CP and F.val[0][k] != F.val[big][k])
    e = mk(state=0, fmt=ok(big), fail={"cp_write_at": key[1], "cp_persist": 1})
    r = e.call("og_commit", A0 + big)
    case("a level 5 write keeps failing: returns 0 (E_WRITE or E_UNDO); the other levels put back",
         r == 0 and e.data()["err"] in (10, 11) and e.levels()[L19] == 0 and e.levels()[L16] == 0)
    e = mk(state=0, fmt=ok(1), fail={"open": "/proc/self/mem"})
    case("/proc/self/mem cannot be opened: refused (E_MEM), nothing written", e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == 9 and every(e, 0))
    for what, lib, code in (("libmpr.so's symbol not found", {"lm": False}, 12), ("dmm_alloc not found", {"alloc": False}, 7)):
        e = mk(state=0, fmt=ok(1), lib=lib)
        case("%s: refused (code %d), nothing written, released" % (what, code), e.call("og_commit", A0 + 1) == 0 and e.data()["err"] == code
             and e.released() and every(e, 0))
    e = mk(state=0, fmt=ok(1))
    e.cp.write(X.ids, struct.pack("<%dI" % len(MODES), *range(0x900, 0x900 + len(MODES))))
    case("the stored record of mode %#x not found: refused (E_RECORD), nothing written" % F.mode, e.call("og_commit", A0 + 1) == 0
         and e.data()["err"] == 8 and every(e, 0))
    pack = lambda err, lv, fmt, t: err | lv[2] << 8 | lv[1] << 12 | lv[0] << 16 | fmt << 20 | t << 26 | 2 << 30
    e = mk(state=0, fmt=ok(1))
    e.call("og_commit", A0 + 1)
    d = e.data()
    case("report after Off -> %s: commits = 1 | option %d << 16, dbg = no error, every level %s, no setting word against it, target 1, movie"
         % (names[1], A0 + 1, names[1]), d["commits"] == (1 | (A0 + 1) << 16) and d["dbg"] == pack(0, (1, 1, 1), 0, 1))
    e = mk(state=big, fmt=ok(big), lib={"alloc": False})
    v = e.call("og_get")
    case("the getter's error is E_SETUP (7) when dmm_alloc is not found, and it then shows Off", e.data()["gerr"] == 7 and v == 0 and e.data()["last"] == 0)
    # Sony's leaf cache: the item's value kept there once the item is installed (the data page's inst)
    e = mk(state=0, fmt=ok(1))
    e.mu.mem_write(cache_at, struct.pack("<I", 0x55))
    e.call("og_get")
    e.call("og_commit", A0 + 1)
    case("not installed (inst 0): Sony's cache is left alone", cache(e) == 0x55)
    e = mk(state=0, fmt=ok(big))
    e.mu.mem_write(inst_at, struct.pack("<I", 1))
    e.mu.mem_write(cache_at, struct.pack("<I", 0x55))
    got = [cache(e)]
    e.call("og_get")
    got.append(cache(e))
    e.call("og_commit", A0 + big)
    got.append(cache(e))
    e.call("og_set", 0)
    got.append(cache(e))
    e.mu.mem_write(cache_at, struct.pack("<I", 0x55))
    e.call("og_commit", A0 + n)
    got.append(cache(e))
    case("installed: Sony's cached value follows the item (get Off: 0, commit %s: %d, set(0): 0; a refused commit writes the state it "
         "left, 0)" % (names[big], big), got == [0x55, 0, big, 0, 0])
    # the half state after the power switch (always movie here)
    for k in range(1, n):
        e = mk(levels=half(k), fmt=ok(k))
        v = e.call("og_get")
        d = e.data()
        sq = seqr(e)
        case("wake: level 19 still %s, the coprocessor stock, the settings allowing it: the getter chooses %s again (returns %d, every level %s, "
             "nothing of level 19, the coprocessor's steps in the kit's order, released)" % (names[k], names[k], k, names[k]),
             v == k and every(e, k) and (d["lv19"], d["lv16"], d["lv5"]) == (k, k, k) and not pw(e) and cpw(e) and sq == sorted(sq)
             and e.released() and e.only_sites_changed() and d["wake"] == 0x101 and d["wtries"] == 0 and d["busy"] == 0 and d["gerr"] == 0)
        calls = len(e.calls)
        v2 = e.call("og_get")
        case("wake: the next call of the getter (%s): %d, nothing written, the count stays 1" % (names[k], k),
             v2 == k and not [c for c in e.calls[calls:] if c[0] == "pwrite" or (c[0] == "xfer" and c[1] == 1)] and e.data()["wake"] == 0x101)
        w = words[1]
        bad = dict(ok(k), **{w: next(x for x in range(32) if x not in F.formats[k][w])})
        e = mk(levels=half(k), fmt=bad)
        v = e.call("og_get")
        d = e.data()
        case("wake: level 19 still %s, %s not one it takes: Off (level 19 put back, the coprocessor not written)" % (names[k], w),
             v == 0 and every(e, 0) and pw(e) and not cpw(e) and e.released() and e.only_sites_changed() and d["wake"] == 0x102)
    k = 1
    e = mk(levels=half(k), fmt=ok(k), sony={"B_COND": 1, "B_AVAIL": 1})
    v = e.call("og_get")
    case("wake: the half state while Sony's greying item is greyed (recording): the getter writes nothing (reads Off)",
         v == 0 and e.levels() == half(k) and quiet(e) and e.data()["wake"] == 0)
    e = mk(levels=half(k), fmt=ok(k))
    e.mu.mem_write(DATA + 0x3F4, struct.pack("<I", 1))
    v = e.call("og_get")
    case("wake: the half state while a commit runs (the word busy): the getter writes nothing", v == 0 and e.levels() == half(k) and quiet(e))
    for lv, what in (({L19: k, L16: k, L5: 0}, "levels 19 and 16 %s, level 5 Off" % names[k]),
                     ({L19: 0, L16: 0, L5: k}, "level 5 %s, levels 19 and 16 Off" % names[k]),
                     ({L19: 0, L16: k, L5: k}, "levels 16 and 5 %s, level 19 Off" % names[k])):
        e = mk(levels=lv, fmt=ok(k))
        v = e.call("og_get")
        case("wake: another mixed state (%s) is not the half state: the getter writes nothing" % what,
             v == lv[L5] and e.levels() == lv and quiet(e) and e.data()["wake"] == 0)
    g = next(x for x in sorted(F.guards) if x[0] == A_CP)
    e = mk(levels=half(k), fmt=ok(k))
    e.put(g, F.guards[g] ^ 1)
    e.start = e.snapshot()
    res = []
    for i in range(4):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, e.data()["wake"], e.data()["wtries"], sum(1 for c in e.calls[calls:] if c[0] == "openat" and c[1] == "/proc/self/mem")))
    case("wake: a guard not as in the file: nothing written (outcome 3); three tries, then the getter leaves the half state alone",
         res == [(0, 3, 1, 1), (0, 3, 2, 1), (0, 3, 3, 1), (0, 3, 3, 0)] and e.levels() == half(k) and quiet(e))
    for lvl in (L16, L5):
        key = next(x for x in F.order if F.level[x] == lvl and x[0] == A_CP and F.val[0][x] != F.val[big][x])
        e = mk(levels=half(big), fmt=ok(big), fail={"cp_write_at": key[1], "cp_persist": 0})
        v = e.call("og_get")
        d = e.data()
        case("wake: a write of %s fails once while the state is chosen again: everything written put back (the half state, outcome 4, one try), "
             "released" % LEVEL_NAME[lvl],
             v == 0 and e.levels() == half(big) and d["wake"] == 4 and d["wtries"] == 1 and d["undo_failed"] == 0 and e.released() and e.only_sites_changed())
        v = e.call("og_get")
        case("wake: the next call of the getter after that failure: %s again (the count 1, the tries 0)" % names[big],
             v == big and every(e, big) and e.data()["wake"] == 0x101 and e.data()["wtries"] == 0)
    key = next(x for x in F.order if F.level[x] == L16 and x[0] == A_CP and F.val[0][x] != F.val[big][x])
    e = mk(levels=half(big), fmt=ok(big), fail={"cp_write_at": key[1], "cp_persist": 1})
    res = []
    for i in range(5):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, e.data()["wtries"], bool([c for c in e.calls[calls:] if c[0] == "xfer" and c[1] == 1])))
    case("wake: a write that fails every time: three tries (each put back), then no more writes; the half state stays, the item reads Off",
         res == [(0, 1, True), (0, 2, True), (0, 3, True), (0, 3, False), (0, 3, False)] and e.levels() == half(big) and e.released())
    e.fail.clear()
    r = e.call("og_commit", A0 + big)
    case("wake: after that a commit of %s that is taken: every level %s, the tries start again at 0" % (names[big], names[big]),
         r == 1 and every(e, big) and e.data()["wtries"] == 0 and e.data()["busy"] == 0)
    key = next(x for x in F.order if F.level[x] == L19 and x[0] == A_LM and F.val[0][x] != F.val[1][x])
    e = mk(levels=half(1), fmt=dict(ok(1), **{words[1]: next(x for x in range(32) if x not in F.formats[1][words[1]])}), fail={"lm_write": key[1]})
    v = e.call("og_get")
    d = e.data()
    case("wake: a write of libmpr.so fails while level 19 is put back to Off: everything written put back (the half state, outcome 4), released",
         v == 0 and e.levels() == half(1) and d["wake"] == 4 and d["wtries"] == 1 and d["undo_failed"] == 0 and e.released() and e.only_sites_changed())
    for k in range(1, n):
        e = mk(state=0, fmt=ok(k))
        r = e.call("og_commit", A0 + k)
        d = e.data()
        case("no raw write buffer step: commit %s: done, the memory manager not read (answer 0)" % names[k],
             r == 1 and d["err"] == 0 and d["dmmput"] == 0 and every(e, k) and e.released())


def run(body_path, firmware, table_dirs, families=None, verbose=True):
    body = O.load_body(body_path)
    report = {"body": "%s %s" % (body["model"], body["firmware"]), "families": {}}
    failed = 0
    for fam in families or list(body["families"]):
        X = Body(body_path, firmware, table_dirs, fam)
        res, fails = cases(X)
        if verbose:
            for r in res:
                print(("PASS  " if r["ok"] else "FAIL  ") + "%s: %s" % (fam, r["case"]))
        print("%s %s, %s (%s): %d cases, %d failed" % (body["model"], body["firmware"], fam, O.design_name(body, fam), len(res), len(fails)))
        report["families"][fam] = {"design": O.design_name(body, fam), "block_bytes": len(X.image), "states": X.names, "cases": res}
        failed += len(fails)
    return report, failed


def main(argv=None):
    ap = argparse.ArgumentParser(prog="emu_block.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--tables", required=True)
    ap.add_argument("--family", action="append")
    ap.add_argument("--out")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    try:
        report, failed = run(a.body, a.firmware, [Path(x) for x in a.tables.split(";") if x], a.family, not a.quiet)
    except O.Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    if a.out:
        Path(a.out).write_bytes((json.dumps(report, indent=1) + "\n").encode("utf-8"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
