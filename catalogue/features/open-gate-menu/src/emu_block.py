# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Stormbreaker-248 (contributor; see NOTICE)

"""The Open Gate menu's block in Unicorn, for any body: the block ogmenu.py builds from bodies/<MODEL>-<FIRMWARE>.toml, run against a model
of that camera made from its own files (appFw.so, libObj.so, libmpr.so, av-cam.bin, cpapp-b.bin) and the kit's step tables.

The model: appFw.so's pages the block calls or reads (dlsym, the system mode, the settings a gate depends on, Sony's Rec Frame Rate
functions, the run functions of the steps the block stands in for) with stand-ins; libObj.so's text maker; libmpr.so and the av-cam window
as the kit's steps write them (/proc/self/mem and /dev/mem); the coprocessor's memory behind sen_dma_transfer (cpapp-b.bin, the sensor
control object, the stored record of the family's mode, the memory manager and its unit objects, the rear-screen words). The settings are
set by Sony's own names of their values. The object of a mode step is made by Sony's own function (Body.mode_step), so the mode it enters lies
where Sony puts it, whatever the body file says. A step's stand-in does what the block can see of the step: the mode step stores the mode it has
entered; entering Movie, and a format or rec step in it, opens the recorder, and the model keeps what was in place at that moment and
whether the settings take it (Emu.open_, worked out from the names, apart from the block's own rule).
The cases: reading and choosing every state on stills, a choice in Movie (remembered, put in place after it), refusals (mode, Rec Frame
Rate greyed, every setting that is against a state, the raw write buffer's words, guards, unknown bytes, libraries), failed writes and
their undo, the rear screen with the state, a byte an earlier step left behind, Sony's steps from every mode, the half state after the
power switch, the raw write buffer's words put by the block itself, Sony's dialog handler with and without the block's one-branch change,
and a person and a camera at random (walk_cases): whatever is chosen, changed and switched in whatever order, the recorder is never
opened on a gate the settings do not take, and the chosen gate is back on the next way from stills into Movie with settings that take it.
A body whose state also changes instructions of the running av-cam.bin (its clips then play in the camera) has a model of those pages: the
kernel's memory, the mapping at the kernel address's offset, every store into it, and the way of a new instruction to the processors (data
cache cleaned, instruction cache invalidated, the barriers); code_cases runs it.
A body whose gates go in from the playback screen (appfw.way_in, menu.c FROM_PLAYBACK) runs all of these on a build of its block with the usual
way in: the same states, tables and writes. The block as it goes on the card runs the back_* groups: every choice made on stills and in Movie, every
step of Sony's from every situation of the choice, the settings, the power switch, failures, the player's instructions in every mixture, and a
person and a camera at random.
A body without stills and with several setting words in place of the File Format (the FX6's branch: appfw.format_words) runs its own cases
(movie_cases): every setting word's refusal, the confirmed row's value written by the leaf's set, the kit's own write order both ways
(order), the item's value in Sony's cache, and the half state after the power switch.

    python catalogue/features/open-gate-menu/src/emu_block.py BODY --firmware DIR --tables DIR[;DIR] [--family ntsc|pal] [--jobs N] [--out cases.json]

Prints one line per case (PASS / FAIL) and a count per family; exits 1 when a case fails.
"""

import argparse
import concurrent.futures
import json
import random
import re
import struct
import sys
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ogmenu as O  # noqa: E402

A_CP, A_REC, A_AV, A_LM, A_REC2, A_CODE = O.A_CP, O.A_REC, O.A_AV, O.A_LM, O.A_REC2, O.A_CODE
L19, L16, L5 = O.L19, O.L16, O.L5
L = (L19, L16, L5)
AREA = {A_CP: "coprocessor", A_REC: "stored record", A_AV: "av-cam.bin", A_LM: "libmpr.so", A_REC2: "second mode's stored record",
        A_CODE: "av-cam.bin's instructions",
        **{A_REC2 + j: "%s mode's stored record" % w for j, w in enumerate(("third", "fourth", "fifth", "sixth", "seventh"), 1)}}
REC_AREAS = lambda a: a == A_REC or A_REC2 <= a < A_CODE      # noqa: E731  a stored record's area
MODES = [0x8C0, 0x880, 0x900, 0x820, 0x830, 0x890, 0x8D0, 0x2820, 0x28C0, 0xAE0]   # the model's drive-parameter object: these modes' stored records, one after the other (0x820: the ZV-E1's 25p; 0x830, 0x890, 0x8d0: the ZV-E10 II's other 4K modes; 0xae0: Full HD at 100p)
LEVEL_NAME = {L19: "level 19 (encoder side)", L16: "level 16 (output words)", L5: "level 5 (sensor tables and stored record)"}
BLOCK, DATA, STOP = 0x40000000, 0x40100000, 0x40200000
SYSVAR, FAKEFN, MAPVA, LIBOBJ, LMBASE, ANON, AVVA = 0x60000000, 0x61000000, 0x62000000, 0x63000000, 0x64000000, 0x70100000, 0x68000000
LIBMK, LCACHE = 0x66000000, 0x69000000   # the text maker's library when it is not the resource manager's (the FX6's liblibra.so); Sony's leaf cache
STACK = 0x70000000
STEPOBJ = 0x6A000000                     # the object of a step of Sony's
STEPOBJ_BYTES = 0x11000                  # a mode step is over 0x10000 bytes long, and the mode it enters stands near its end
STEP_RET = {"mode": 0x5E57E90000000001, "format": 0x5E57E90000000002, "rec": 0x5E57E90000000003, "crop": 0x5E57E90000000004}    # what the stand-ins return
RESERVE = 0x90123000                     # where the block's address reservation for the instruction pages lands (no multiple of 2 MB)
CTR_VIPT = 0x84448004                    # CTR_EL0 of a Cortex-A core: L1Ip (bits 15:14) 2 = VIPT, 64-byte lines
# where the 4 KB transfer buffer that dmm_alloc hands out may begin, one after the other: at a page's start, as an A7 IV had it twice, and in a
# page's last line (all inside every body's buffer_phys range). BESIDE: what the pages round it hold, somebody else's
BUFFERS, BESIDE = (0x4C0001000, 0x47E67B080, 0x4C0001FC0), bytes((7 * i + 1) & 0xFF for i in range(0x2000))
TITLE, WAITS = 0x010000F0, 0x010000F1    # the text ids of the item's two titles, of an item listed before the case (Emu.listed)
ANON_LEN = 0x1000000
DATA_NAMES = ("staged", "gets", "commits", "last", "label", "dbg", "lv19", "lv16", "lv5", "err", "wrote", "undo_failed", "fmt", "screen", "vis",
              "inst", "tid", "gerr", "want", "keyst", "wid")
E_OK, E_MODE, E_ALIAS, E_FORMAT, E_DMM, E_UNKNOWN, E_GUARD, E_SETUP, E_RECORD, E_MEM, E_WRITE, E_UNDO, E_LIBMPR, E_BUSY, E_TABLES = range(15)     # menu.c
KONST = DATA + 0x1000                    # the block's tables: the data slot's pages behind the item's own
NONE, MIXED, PEND = 0xFF, 0xFE, 0x100
BY_ENTER, BY_FORMAT, BY_REC, BY_CROP, BY_LEAVE, BY_GET = range(1, 7)
STAGE = DATA + 0x3E4                    # local addition (FX3 Patch Kit): menu.c THE DETOUR: 0 none, 1 OUT_ASKED, 2 BACK_ASKED, 3 ONCE_MORE
CAME, WAKE, BUSY, TRIES = DATA + 0x3E8, DATA + 0x3F0, DATA + 0x3F4, DATA + 0x3F8
PATIENCE = 400
STILLS, MOVIE, PLAY = 2, 3, 5            # (PLAY: the playback of clips; 4 is that of stills, 6 on some bodies the thumbnails)
SYMS = {"alloc": "_Z9dmm_allocjPj", "free": "_Z8dmm_freej", "xfer": "sen_dma_transfer",
        "inst": "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv"}


def find_file(firmware, name):
    hits = sorted(Path(firmware).rglob(name))
    O.need(len(hits) == 1, "%s: %d copies under %s" % (name, len(hits), firmware))
    return hits[0].read_bytes()


class Body:
    """Everything the model needs of one body and family: the body file, its files, the family's states and the block built from them."""

    def __init__(self, body_path, firmware, table_dirs, fam, usual=False):
        """usual: the block of a body whose gates go in from playback, built with the way in of the others."""
        self.args = (body_path, firmware, table_dirs, fam)
        self.body = b = O.load_body(body_path)
        if usual:
            O.need(b["appfw"].pop("way_in") == "playback", "this body has the usual way in already")
            b.pop("player", None)
            for k in ("ask_neutral", "ask_none", "option_to"):       # local addition: the detour is for the way in from playback
                b["appfw"]["steps"].pop(k, None)
        self.from_playback = "way_in" in b["appfw"]
        self.files = O.Files(b, firmware)
        self.tables = O.Tables(table_dirs)
        self.F = F = O.Family(b, fam, self.tables)
        self.fam = fam
        text, self.konst, _lab, self.av_lo, self.av_len = O.pool(b, F, self.files, self.tables)
        code, self.sym = O.compile_block(text, O.dmm_header_path(b, self.tables))
        self.image = O.block_image(b, code, self.sym)
        self.app, self.delta, self.seg1 = self.files.app, self.files.delta, self.files.seg1_va
        lo = b["libobj"]
        self.libobj = self.files.data[lo.get("lib", "libObj.so")]                       # the resource manager's library
        self.libmk = self.files.data[lo.get("mktext_lib", lo.get("lib", "libObj.so"))]  # the text maker's
        self.mk_own = "mktext_lib" in lo and lo["mktext_lib"] != lo.get("lib", "libObj.so")
        self.fmtw = b["appfw"].get("format_words")                                      # setting words (the FX6's) in place of File Format
        self.no_mode = "system_mode" not in b["appfw"]                                  # no stills mode: always movie
        self.title_at = [b["appfw"]["item"]["desc_off"] + o for o in (0, 4 if O.LAYOUTS[b["appfw"]["layout"]].get("subpage") else 12)]    # title, help
        self.sony = O.sony(b, self.files)                                               # Sony's settings and steps, each place found by its name
        self.crop, self.steps, self.made = self.sony.crop, list(self.sony.run), {}
        self.set_at, self.set_num = {}, {}                                              # each setting's word; its values' numbers by their names
        self.modes = list(range(7)) if self.fmtw else sorted(self.sony.values("system_mode"))
        self.rate_word, self.rate0, self.takes = {}, {}, [None] * len(F.states)
        if not self.fmtw:
            # the three 4K File Formats and their frame rates, all of them whatever the body's gates take, and XAVC S HD where a row takes it;
            # `takes`: what each state takes, {the format's number: (its rates)}, from the body file and Sony's names
            three = {"XAVC HS 4K": ("hs", "XAVC_HS_4K"), "XAVC S 4K": ("s4", "XAVC_S_4K"), "XAVC S-I 4K": ("si", "XAVC_SI_4K")}
            if any("XAVC S HD" in (x or ()) for x in F.takes):
                three["XAVC S HD"] = ("hd", "XAVC_S_HD")
            number = {n: next(v for v, t in self.sony.values("setting_file_format").items() if t.endswith(end)) for n, (_w, end) in three.items()}
            self.rate_word = {number[n]: w for n, (w, _end) in three.items()}
            self.fmt_name = {number[n]: n for n in three}
            self.takes = [{number[n]: r for n, r in x.items()} if x else {} for x in F.takes]
            named = {"hs": ("setting_movie_rec_frame_rate_xavc_hs_4k", "REC_FRAME_RATE_"), "s4": ("setting_movie_rec_frame_rate_xavc_s_4k", "REC_FRAME_RATE_"),
                     "si": ("setting_movie_rec_frame_rate_xavc_s_i_4k", "REC_FRAME_RATE_"), "exposure": ("exposure_mode", "EXPOSURE_MODE_")}
            if "XAVC S HD" in three:
                named["hd"] = ("setting_movie_rec_frame_rate_xavc_s_hd", "REC_FRAME_RATE_")
            if self.crop:
                named.update(super35=("setting_super_35mm", "SUPER_35MM_"), lens=("lens_size", "LENS_SIZE_"),
                             override=("apsc_full_frame_temporary_auto", "APSC_FULL_FRAME_TEMPORARY_AUTO_"))
            for k, (name, front) in named.items():
                self.set_at[k], self.set_num[k] = self.sony.word(name), {t[len(front):]: v for v, t in self.sony.values(name).items()}
            for k in self.rate_word.values():
                self.set_at[k + "_kept"], self.set_num[k + "_kept"] = self.set_at[k] + self.sony.s["kept"], self.set_num[k]
                self.rate0[k] = next(r for r in (O.steps.RATE[fam][0], "50P") if r in self.set_num[k])      # what it holds unless a case says more
            self.set_at["fmt"] = b["appfw"]["file_format"]
        self.raw = self.sony.raw                                                        # RAW output to a recorder: the setting, and whether one is connected
        if self.raw:
            for k, name, values in (("raw", "setting_raw_output", {"ON": 0, "OFF": 1}), ("recorder", "connect_with_raw_compatible_device", {"NONE": 0, "CONNECTED": 1})):
                self.set_at[k], self.set_num[k] = self.sony.word(name), values
        self.idle = 6 if self.no_mode else STILLS                                       # a mode whose way into Movie puts the chosen gate in place
        self.puts = (2, 4, 5, 6) if self.no_mode else (2,)                              # all of them
        self.keep_ms = b["appfw"].get("get_cache_ms", 0)                                # the getter's short memory (0: none)
        # the family's hooks (ogmenu.py Family.hooks): the bytes of each code step and of its hook step, and what every run of every case
        # showed of them (Emu.hook_check): how many writes were looked at, and each moment a hook stood without its code
        self.hook_keys = [([k for k in F.order if F.rank[k] == F.step_order.index(code)], [k for k in F.order if F.rank[k] == F.step_order.index(hook)],
                           code, hook) for code, hook in F.hooks]
        self.hook_writes, self.hook_bad = 0, []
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
        self.left = F.leftover
        self.option0, self.menu_id, self.screen_page = a["item"]["option0"], a["item"]["menu_id"], a["item"].get("screen")
        self.opts = O.option_numbers(b, len(F.states))                                  # each row's option number
        # Sony's greying items (its Rec Frame Rate items, one per File Format): item j's predicate and availability, by its letter
        self.rfr_n = "ABCDEFGH"[:len(a["rec_frame_rate"]["items"])]
        self.rfr = {c + s: v for c, x in zip(self.rfr_n, a["rec_frame_rate"]["items"]) for s, v in zip(("_COND", "_AVAIL"), x)}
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
        # the states with a 3:2 picture: they turn the rear screen and need the raw write buffer's words; the others (Off, a row whose
        # `shape` is 16:9) do neither. big: the last of them, which the cases that need every step of a gate use
        self.tall = [bool(k) and not w for k, w in enumerate(F.wide)]
        self.big = max(k for k, x in enumerate(self.tall) if x)
        # the states that change the encoder's tables alone (a row for another bit rate): the coprocessor holds Off's own bytes in them
        self.enc = [bool(k) and not s[2][5] and not s[2][16] for k, s in enumerate(F.states)]
        # ... and that changes nothing on the main processor's side (HD from 6K): the coprocessor's own memory is all of it
        self.cop = [bool(k) and not s[2][19] for k, s in enumerate(F.states)]

    def usual(self):
        """This body's block built with the usual way in (made once)."""
        if not hasattr(self, "_usual"):
            self._usual = Body(*self.args, usual=True)
        return self._usual

    def fmt_ok(self, k):
        """Settings state k is made for (Off: the first gate's): the first File Format it takes with the first of its rates there; with
        setting words each word's first allowed value."""
        if self.fmtw:
            fs = self.F.formats[k] or self.F.formats[1]
            return {w["name"]: fs[w["name"]][0] for w in self.fmtw}
        return next((f, r[0]) for f, r in (self.takes[k] or self.takes[1]).items())

    def all_rates(self, rate):
        """Every format's frame rate (where the format has it), in use and the person's own."""
        return {x: rate for w in self.rate0 if rate in self.set_num[w] for x in (w, w + "_kept")}

    def bad_rate(self, k):
        """A frame rate every File Format of state k offers and the state takes in none of them (Off: the first gate's)."""
        own = self.takes[k] or self.takes[1]
        return next(r for r in ("60P", "30P", "24P") if all(r in self.set_num[self.rate_word[f]] and r not in x for f, x in own.items()))

    def fmt_bad(self, k):
        """A File Format state k does not take, or None."""
        return next((f for f in (6, 7, 8, 9, 10) if self.takes[k] and f not in self.takes[k]), None)

    def against(self, k):
        """Every way the settings can be against state k: [(what, the settings by Sony's names, menu.c unfit's bits)], and the ones beside
        them that are not: bits 0. Each is put over settings the state takes."""
        out = []
        if self.fmtw:                                                           # one word after the other; the masks end at 31
            ok, own = self.fmt_ok(k), self.F.formats[k]
            for i, w in enumerate(ok):
                out += [("%s %d" % (w, v), dict(fmt=dict(ok, **{w: v})), 0 if v in own[w] else 1 << i) for v in (*range(34), 40, 0xFFFFFFFF)]
            return out + self.raw_ways(1 << len(ok)) + [("all of it at once", dict(fmt={w: 31 for w in ok}, **self.raw_on()), (1 << len(ok) + self.raw) - 1)]
        own = self.takes[k]
        for f in (5, 6, 7, 8, 9, 10, 12):                                       # a format it does not take, whatever its rate is
            if f not in own:
                w = self.rate_word.get(f)
                for r in dict.fromkeys(r for r in (self.rate0[w], "30P", "60P") if r in self.set_num[w]) if w else [None]:
                    out.append(("%s%s" % (self.fmt_name.get(f, "File Format %d" % f), " at " + r if w else ""), {"fmt": f, **({w: r, w + "_kept": r} if w else {})}, 1))
        wrong = self.bad_rate(k)
        for f, rates in own.items():                                            # every rate of each it takes: the word in use, or empty and the person's own
            w = self.rate_word[f]
            for r in self.set_num[w]:
                if r != "INVALID":
                    bits = 0 if r in rates else 2
                    out.append(("%s at %s" % (self.fmt_name[f], r), {"fmt": f, w: r, w + "_kept": r}, bits))
                    out.append(("the same, the word in use empty and %s the person's own" % r, {"fmt": f, w: "INVALID", w + "_kept": r}, bits))
            out.append(("%s without a frame rate" % self.fmt_name[f], {"fmt": f, w: "INVALID", w + "_kept": "INVALID"}, 2))
            out.append(("%s at %s, the other formats' rate %s" % (self.fmt_name[f], rates[0], wrong.lower()), {"fmt": f, **self.all_rates(wrong), w: rates[0], w + "_kept": rates[0]}, 0))
        for m in self.set_num["exposure"]:
            out.append(("exposure mode %s" % m, {"exposure": m}, 4 * m.startswith(("SQ_", "TIMELAPSE_"))))
        for a, b, c in ((a, b, c) for a in ("ON", "AUTO", "OFF") for b in ("INVALID", "ON", "OFF") for c in ("FULL", "APSC")) if self.crop else ():
            cut = a == "ON" or a == "AUTO" and (b == "ON" or b == "INVALID" and c == "APSC")
            out.append(("Super 35 %s, the button's override %s, lens %s" % (a, b, c), dict(super35=a, override=b, lens=c), 8 * cut))
        out += self.raw_ways(16)
        f, rest = next(iter(own)), dict(exposure="SQ_M", **({"super35": "ON"} if self.crop else {}), **self.raw_on())
        more = 8 * self.crop + 16 * self.raw
        out.append(("all of it at once but the File Format", {"fmt": f, **self.all_rates(wrong), **rest}, 6 + more))
        return out + [("all of it at once", {"fmt": 8 if 8 not in own else 10, **self.all_rates(wrong), **rest}, 5 + more)]

    def raw_on(self):
        return dict(raw="ON", recorder="CONNECTED") if self.raw else {}

    def raw_ways(self, bit):
        """RAW output's two words: only both together send RAW (Sony's own question, steps.py)."""
        return [("RAW Output %s, a RAW recorder %s" % (a, c), dict(raw=a, recorder=c), bit * (a == "ON" and c == "CONNECTED"))
                for a in ("ON", "OFF") for c in ("NONE", "CONNECTED")] if self.raw else []

    def mode_step(self, to, on):
        """The object of a mode step that enters `to` while the camera is in `on`, as Sony's own function makes it (steps.mode_new): run on the pages
        of appFw.so it reaches. Each call in it is stood in for: a function that gives the address of one of Sony's words does that, any other
        does nothing and answers 0, or an address where the answer is read through at once. What Sony leaves alone is 0xA5."""
        if (to, on) in self.made:
            return self.made[to, on]
        sony, mu = self.sony, U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        word = {sony.word("system_mode"): to, sony.place(sony.number("system_mode")): to, sony.mode_in: on}

        def reached(_mu, access, va, size, value, _):
            p = va & ~0xFFF
            if not 0 <= p < 0x10000000:
                return False
            b = bytearray(self.page(p))
            for k in range(0, 0x1000, 8):
                if p + k in sony.rv:
                    struct.pack_into("<Q", b, k, sony.rv[p + k])
            for a, v in word.items():
                if a & ~0xFFF == p:
                    struct.pack_into("<I", b, a & 0xFFF, v)
            mu.mem_map(p, 0x1000)
            mu.mem_write(p, bytes(b))
            return True

        def code(_mu, pc, size, _):
            w = sony.u32(pc)
            if w >> 26 == 0x25 or w & 0xFFFFFC1F == 0xD63F0000:                      # bl, blr; the next one reads through x0: ldr or ldrb wN, [x0]
                got = sony.hands_on(sony.call(pc)) if w >> 26 == 0x25 else None
                mu.reg_write(A.UC_ARM64_REG_X0, got if got is not None else FAKEFN if sony.u32(pc + 4) & 0x3E0003E0 == 0x38000000 else 0)
                mu.reg_write(A.UC_ARM64_REG_PC, pc + 4)
        for a, size in ((STEPOBJ, STEPOBJ_BYTES), (STACK, 0x20000), (STOP, 0x1000), (FAKEFN, 0x1000)):
            mu.mem_map(a, size)
        mu.mem_write(STEPOBJ, b"\xA5" * STEPOBJ_BYTES)
        mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, reached)
        mu.hook_add(U.UC_HOOK_CODE, code)
        for r, v in ((A.UC_ARM64_REG_CPACR_EL1, 3 << 20), (A.UC_ARM64_REG_SP, STACK + 0x18000), (A.UC_ARM64_REG_X30, STOP), (A.UC_ARM64_REG_X0, STEPOBJ)):
            mu.reg_write(r, v)
        mu.emu_start(sony.mode_new, STOP, count=20000)
        obj = bytes(mu.mem_read(STEPOBJ, STEPOBJ_BYTES))
        O.need(mu.reg_read(A.UC_ARM64_REG_PC) == STOP and obj[:8] == struct.pack("<Q", self.body["appfw"]["steps"]["mode"] + 0x10), "Sony's mode step was not made")
        self.made[to, on] = obj
        return obj

    def page(self, va):
        p = va & ~0xFFF
        src = p - (self.delta if p >= self.seg1 else 0)
        return self.app[src:src + 0x1000].ljust(0x1000, b"\0")

    def level_state_of(self, mem):
        """{level: the state whose bytes it holds (Held: every one, where states share a level's bytes), None when it holds no state's}."""
        out = {}
        for lv in L:
            keys = [k for k in self.F.order if self.F.level[k] == lv]
            hit = [s for s in range(len(self.F.states))
                   if all(mem[k] == self.F.val[s][k] or mem[k] == self.left.get(k) for k in keys)]
            out[lv] = Held(hit) if hit else None
        return out


class Held(int):
    """The states whose bytes a level holds: as a number the first of them, equal to each of them."""

    def __new__(cls, states):
        me = super().__new__(cls, states[0])
        me.states = frozenset(states)
        return me

    def __eq__(self, other):
        return other in self.states if type(other) is int else NotImplemented

    __hash__ = int.__hash__


SAVED_IDS = struct.pack("<8I", 0x30072, 0x30074, 0x300AF, 0x30137, 0x3015A, 0x30019, 0x30089, 0x3008A)


def saved_areas(cpapp):
    """The coprocessor's RAM areas the camera keeps in its own storage (written there at a normal switch-off, loaded at each start): its
    table in the file is 15 addresses, a zero, one more address, a zero, then the 15 items' numbers; the same shape on every body.
    [(start, end)]: 256 bytes each (the settings block's length), or up to the next area."""
    at = cpapp.find(SAVED_IDS)
    O.need(at >= 72, "the coprocessor's table of saved areas is not found")
    words = struct.unpack_from("<18I", cpapp, at - 72)
    starts = sorted({x for x in words if x})
    O.need([k for k, x in enumerate(words) if not x] == [15, 17] and len(starts) == 16 and starts[0] > 0x1000000 and starts[-1] < 0x4000000,
           "the coprocessor's table of saved areas is not of the known shape")
    return [(a, min([a + 0x100] + [x for x in starts if x > a])) for a in starts]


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
    made = 0

    def __init__(self, X, state=0, levels=None, sysmode=None, mode_in=None, fmt=None, dmm=True, fail=None, lib=None, staged=0, screen="stock", sony=None,
                 units=None, want=None, **settings):
        """The camera with `state` in place (or `levels`), asked for the mode `sysmode` (stills; a body without stills: Movie) and in the
        mode `mode_in` (the same); settings: fmt (set()) and set()'s names, by default the ones that state takes. `want`: the item's own
        memory of the choice: by default what level 19 holds was chosen there (Off: nothing chosen since the battery was put in)."""
        self.X, F = X, X.F
        b = X.body
        self.mu = mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.phys, Emu.made = BUFFERS[Emu.made % len(BUFFERS)], Emu.made + 1
        self.calls, self.fds, self.maps, self.fail, self.tell = [], {}, {}, dict(fail or {}), False     # tell: open_() says what level 19 holds
        # the kernel's clock (clock_gettime): it moves a minute at every reading unless a case holds it, so the getter's short memory
        # (GET_CACHE_MS) is always too old in the cases that are not about it, and they run as on a body without it
        self.clock_ms, self.clock_step = 0x4A06229DEBD55AB3, 60_000
        self.lib = dict({"dlsym": True, "guard": True, "impl": True, "table": True, "lm": True, "alloc": True}, **(lib or {}))
        lv = levels or {L19: state, L16: state, L5: state}
        held = lv[L19]
        sysmode = sysmode if sysmode is not None else MOVIE if X.no_mode else STILLS
        self.next_id, self.anon, self.mode_in, self.session, self.opened, self.naps = 0x01000100, ANON, sysmode if mode_in is None else mode_in, None, [], 0
        self.settings = {"fmt": None, "exposure": "MOVIE_P" if self.mode_in == MOVIE else "STILL_P", "super35": "OFF", "override": "INVALID",
                         "lens": "FULL", "raw": "OFF", "recorder": "NONE", **{x: r for w, r in X.rate0.items() for x in (w, w + "_kept")}}
        made_for = held or max((want or 0) % 256 - 1, 0)                 # the state in place, else the chosen one
        self.settings.update(self.with_rate(X.fmt_ok(made_for) if fmt is None else fmt))
        a = b["appfw"]
        # Sony's greying items: on a body whose two items share one predicate (the FX6's: "always", 1) that function answers 1 for both
        shared = X.rfr["A_COND"] == X.rfr["B_COND"]
        self.sony = dict({c + s: 0 for c in X.rfr_n for s in ("_COND", "_AVAIL")}, **{"A_COND": 1 if shared else 0, "B_COND": 1}, **{})
        self.sony.update(sony if isinstance(sony, dict) else {})
        step_fns = [*X.sony.run.values(), *([X.sony.rec_new, X.sony.rec_end] if X.crop else [])]
        self.queue, self.on_ask = [], None                       # local addition: Sony's mode steps that wait to run, (mode, option)
        if X.sony.detour:
            step_fns += [X.sony.opt_asked, X.sony.opt_in, X.sony.t["ask_neutral"], X.sony.t["ask_none"]]
        named = [a["dlsym"], X.sony.mode_in, *step_fns, *X.set_at.values()] + [a[k] for k in ("system_mode",) if k in a] + [w["at"] for w in X.fmtw or ()]
        pages = {x & ~0xFFF for x in named} | {x & ~0xFFF for x in X.rfr.values()}
        if X.fmtw:
            c = b["appfw"]["cache"]
            pages |= {c["leaf_got"] & ~0xFFF}
        for p in sorted(pages):
            mu.mem_map(p, 0x1000)
            mu.mem_write(p, X.page(p))
        self.set(**dict(self.settings, **settings))
        mu.mem_write(X.sony.mode_in, struct.pack("<I", self.mode_in))
        self.option(0, 0)
        if X.fmtw:                                   # Sony's leaf cache behind its GOT entry
            mu.mem_write(c["leaf_got"], struct.pack("<Q", LCACHE))
            mu.mem_map(LCACHE, (0x18 * c["leaves"] + 0xFFF) & ~0xFFF)
        mu.mem_map(STEPOBJ, STEPOBJ_BYTES)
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
        mu.mem_map(KONST, (len(X.konst) + 0xFFF) & ~0xFFF, U.UC_PROT_READ)               # nothing of the block writes its tables: the model stops it
        mu.mem_write(KONST, X.konst)
        mu.mem_write(DATA, struct.pack("<I", staged))
        want = want if want is not None else held + 1 if held else 0
        for name, v in (("want", want), ("last", held if want else 0)):
            mu.mem_write(DATA + 4 * DATA_NAMES.index(name), struct.pack("<I", v))
        self.lmsize = (len(X.libmpr) + 0xFFF) & ~0xFFF
        mu.mem_map(LMBASE, self.lmsize)
        mu.mem_write(LMBASE, X.libmpr)
        self.av = bytearray(X.avcam[X.av_lo:X.av_lo + X.av_len].ljust(X.av_len, b"\0"))
        # the pages of av-cam.bin whose instructions a state changes: `code` the memory, `pou` what an instruction cache is filled from,
        # `icache` what the processors may still hold of the page (all of it: the player has run)
        self.code = {p: bytearray(X.avcam[p:p + 4096]) for p in F.code_file}
        self.code_map, self.stores, self.lost, self.ctr = {}, [], [], self.fail.get("ctr", CTR_VIPT)
        self.to_clean, self.to_inval, self.isb_due, self.synced = set(), set(), False, set()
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
        self.coprocessor(dmm, units if units is not None else "live" if self.mode_in == MOVIE else "none", screen)
        for key in F.order:
            self.put(key, F.val[lv[F.level[key]]][key])
        self.pou, self.icache = {p: bytearray(m) for p, m in self.code.items()}, {p: bytearray(m) for p, m in self.code.items()}
        self.start = self.snapshot()
        if self.code:
            self.code_hooks()
        mu.hook_add(U.UC_HOOK_MEM_WRITE, self.h_av, begin=AVVA, end=AVVA + X.av_len - 1)
        for x, fn in ((a["dlsym"], self.h_dlsym), (a.get("system_mode"), self.h_mode), (FAKEFN, self.h_alloc), (FAKEFN + 0x10, self.h_free),
                      (FAKEFN + 0x20, self.h_xfer), (self.mkva, self.h_mktext), *([(X.sony.rec_new, self.h_new), (X.sony.rec_end, self.h_end)] if X.crop else [])):
            if x is not None:
                mu.hook_add(U.UC_HOOK_CODE, fn, begin=x, end=x)
        by_fn = {}
        for k, x in X.rfr.items():
            by_fn.setdefault(x, []).append(k)
        if sony == "own":                            # Sony's own functions run, on the pages of appFw.so they reach; only its model lock is stood in for
            fn = X.body["appfw"]["rec_frame_rate"]["items"][0][1]
            calls = [t for t in (X.sony.call(fn + 4 * k) for k in range(next(k for k in range(40) if X.sony.u32(fn + 4 * k) == O.steps.RET))) if t]
            for x in (calls[0], calls[-1]):
                mu.hook_add(U.UC_HOOK_CODE, lambda u, ad, sz, _: self.ret(), begin=x, end=x)
            mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, self.h_sony_page)
            by_fn = {}
        for x, ks in by_fn.items():                  # one function, one answer: a case may not give two names of one function two values
            assert len({self.sony[k] for k in ks}) == 1, "one function of Sony's (%#x) given two answers: %s" % (x, ks)
            mu.hook_add(U.UC_HOOK_CODE, lambda u, ad, sz, _, k=ks[0]: (self.calls.append(("sony", k)), self.ret(self.sony[k])), begin=x, end=x)
        if X.sony.detour:
            for key, opt in (("ask_neutral", X.sony.neutral), ("ask_none", X.sony.none)):
                mu.hook_add(U.UC_HOOK_CODE, self.h_ask, user_data=opt, begin=X.sony.t[key], end=X.sony.t[key])
        for kind, x in X.sony.run.items():
            mu.hook_add(U.UC_HOOK_CODE, self.h_run, user_data=kind, begin=x, end=x)
        mu.hook_add(U.UC_HOOK_INTR, self.svc)

    # the camera around the block
    def with_rate(self, fmt):
        """A File Format as set() takes it: its number, a pair (its number, its frame rate), or a dict of the setting words."""
        if not isinstance(fmt, tuple):
            return {"fmt": fmt}
        w = self.X.rate_word[fmt[0]]
        return {"fmt": fmt[0], w: fmt[1], w + "_kept": fmt[1]}

    def set(self, **kw):
        """The settings, by Sony's own names of their values. fmt: with_rate(); a pair's rate goes over one named beside it."""
        X = self.X
        if "fmt" in kw:
            kw.update(self.with_rate(kw["fmt"]))
        for k, v in kw.items():
            assert k in self.settings, k
            self.settings[k] = v
            if k == "fmt" and X.fmtw:
                for w in X.fmtw:
                    self.mu.mem_write(w["at"], struct.pack("<I", v[w["name"]]))
            elif k in X.set_at:
                self.mu.mem_write(X.set_at[k], struct.pack("<I", v if k == "fmt" else X.set_num[k][v]))

    def takes(self, s):
        """Whether the settings are the ones state s is made for: from their names, apart from the block's own rule (menu.c unfit)."""
        X, w = self.X, self.settings
        if not s:
            return True
        if X.raw and w["raw"] == "ON" and w["recorder"] == "CONNECTED":
            return False
        if X.fmtw:
            return all(w["fmt"][k] in v for k, v in X.F.formats[s].items())
        if w["fmt"] not in X.takes[s]:
            return False
        which = X.rate_word[w["fmt"]]
        rate = w[which] if w[which] != "INVALID" else w[which + "_kept"]
        cut = X.crop and (w["super35"] == "ON" or w["super35"] == "AUTO" and (w["override"] == "ON" or w["override"] == "INVALID" and w["lens"] == "APSC"))
        return rate in X.takes[s][w["fmt"]] and w["exposure"].split("_")[0] not in ("SQ", "TIMELAPSE") and not cut

    def whole(self):
        """The state that is in place on every level, or None."""
        lv = list(self.levels().values())
        both = frozenset.intersection(*[x.states for x in lv]) if None not in lv else ()
        O.need(len(both) < 2, "two states with the same bytes")
        return next(iter(both), None)

    def open_(self, why):
        """Sony opens its recorder: what is in place at that moment, and whether that is Off, or a whole gate the settings take with the raw
        write buffer's words in place."""
        X, s = self.X, self.whole()
        words = not X.has_dmm or s is None or not X.tall[s] or all(self.cp.read(a, 4) == c for a, _s, c in X.dmm_h["sites"])
        self.session = s
        self.opened.append((why, s, s == 0 or s is not None and self.takes(s) and words, *([self.levels()[L19]] if self.fail or self.tell else [])))
        return self.opened[-1][2]

    def not_ours(self, change):
        """A change of the coprocessor's memory that is Sony's own: it is as at the start for only_sites_changed()."""
        before = dict(self.cp.m)
        change()
        self.start["cp"].update({a: v for a, v in self.cp.m.items() if before.get(a) != v})

    # local addition (FX3 Patch Kit): Sony's option beside the mode, and the queue of its mode steps (0x27beb84, 0x2c0d3f0 on the FX3 7.02)
    def option(self, asked=None, now=None):
        if self.X.sony.detour:
            for at, v in ((self.X.sony.opt_asked, asked), (self.X.sony.opt_in, now)):
                if v is not None:
                    self.mu.mem_write(at, struct.pack("<I", v))

    def options(self):
        return tuple(struct.unpack("<I", self.mu.mem_read(at, 4))[0] for at in (self.X.sony.opt_asked, self.X.sony.opt_in))

    def request(self, mode, option):
        """Sony is asked for a mode and an option: a mode step that waits is dropped, one that runs goes on, and the new one waits."""
        self.mu.mem_write(SYSVAR, struct.pack("<I", mode))
        self.option(asked=option)
        self.queue[:] = [(mode, option)]
        return self

    def h_ask(self, mu, a, s, option):
        """The block asks for an option in the mode that is asked for. It may not hold its own lock then: Sony's step may run at once."""
        assert self.fail.get("other") or struct.unpack("<I", mu.mem_read(BUSY, 4))[0] == 0, "Sony is asked while the camera's memory is worked on"
        self.calls.append(("ask", option, self.levels()[L5]))
        self.request(struct.unpack("<I", mu.mem_read(SYSVAR, 4))[0], option)
        self.ret()

    def run_one(self):
        mode, option = self.queue.pop(0)
        return self.step("mode", mode, option)

    def drain(self, most=12):
        while self.queue:
            assert most, "Sony's mode steps do not come to an end"
            most -= 1
            self.run_one()
        return self

    def step(self, kind, to=None, option=0):
        """Sony runs one of the steps the block stands in for: the block's function is called with the step's object, and it must call
        Sony's own run function with that object, once, and give back what that returned."""
        assert (to is not None) == (kind == "mode")
        obj = b"\xA5" * STEPOBJ_BYTES if to is None else self.X.mode_step(to, self.mode_in)
        if to is not None and self.X.sony.detour:
            k = self.X.sony.opt_to
            obj = obj[:k] + struct.pack("<I", option) + obj[k + 4:]
        self.mu.mem_write(STEPOBJ, obj)
        self.enters, n = to, len(self.calls)
        self.call("og_run_" + kind, STEPOBJ)
        assert bytes(self.mu.mem_read(STEPOBJ, STEPOBJ_BYTES)) == obj, "the block wrote into the object of Sony's step"
        mine = [c for c in self.calls[n:] if c[0] == "step" and c[2] == STEPOBJ]
        assert self.x0 == STEP_RET[kind] and [c[1] for c in mine] == [kind], "Sony's own step was not run once as it is: %s, %#x" % (mine, self.x0)
        return self

    def be(self, mode):
        """The camera is in this mode (without a step)."""
        self.mode_in = mode
        self.mu.mem_write(self.X.sony.mode_in, struct.pack("<I", mode))
        return self.ask(mode)

    def ask(self, to):
        """A mode is asked for: Sony stores it before the step that enters it runs."""
        self.mu.mem_write(SYSVAR, struct.pack("<I", to))
        self.option(asked=0)
        self.queue.clear()                                       # (a mode step that waited is dropped)
        return self

    def go(self, to):
        """The camera goes to a mode: 2 stills, 3 Movie, 4 to 6 playback, 0 to sleep, 1 waking."""
        if to == STILLS or to == MOVIE and self.settings["exposure"].startswith("STILL_"):
            self.set(exposure="STILL_P" if to == STILLS else "MOVIE_P")
        return self.ask(to).step("mode", to)

    def sleep(self):
        """The power switch: Sony's step to the mode 0, then the coprocessor stops and starts again later with its own memory. The main
        processor's side stays, the block's data page with it."""
        F = self.X.F
        self.go(0)
        self.coprocessor(False, "none")
        for key in F.order:
            if O.cp_area(key[0]):
                self.put(key, F.val[0][key])
        self.start["cp"] = dict(self.cp.m)
        return self

    def wake(self, dial):
        self.go(1)
        return self.go(dial)

    def h_sony_page(self, mu, access, va, size, value, _):
        """A page of appFw.so that Sony's own functions reach, as the loader of programs leaves it (its pointers filled in)."""
        p = va & ~0xFFF
        if not 0 <= p < 0x10000000 or access in (U.UC_MEM_WRITE_UNMAPPED,):
            return False
        b = bytearray(self.X.page(p))
        for k in range(0, 0x1000, 8):
            if p + k in self.X.sony.rv:
                struct.pack_into("<Q", b, k, self.X.sony.rv[p + k])
        mu.mem_map(p, 0x1000)
        mu.mem_write(p, bytes(b))
        return True

    def grey(self, *formats):
        """Sony greys its Rec Frame Rate items of these File Formats, and no other."""
        for n, at in self.X.sony.grey.items():
            if (at & ~0xFFF) not in {lo for lo, _hi, _p in self.mu.mem_regions()}:
                self.h_sony_page(self.mu, U.UC_MEM_READ_UNMAPPED, at, 1, 0, None)
            self.mu.mem_write(at, bytes([n in formats]))
        return self

    def h_run(self, mu, a, s, kind):
        """Sony's own run function of a step, called by the block's."""
        obj = self.r(0)
        self.calls.append(("step", kind, obj, self.levels()))
        if kind == "mode":
            to, was = self.enters, self.mode_in
            if self.X.has_dmm and MOVIE in (to, was):          # (held: a case's camera that gives its raw write buffer back later than that)
                self.not_ours(lambda: self.dmm_model("live" if to == MOVIE or self.fail.get("held") else "merged"))
            self.mode_in = to
            mu.mem_write(self.X.sony.mode_in, struct.pack("<I", to))
            if self.X.sony.detour:
                self.option(now=struct.unpack("<I", mu.mem_read(obj + self.X.sony.opt_to, 4))[0])
                if self.options()[1]:                              # an option: Movie has ended, no recorder is opened
                    if self.on_ask:
                        self.on_ask()
                    return self.ret(STEP_RET[kind])
        if self.mode_in == MOVIE and kind != "crop":
            self.open_("mode step" if kind == "mode" else kind + " step")
        self.ret(STEP_RET[kind])

    def h_new(self, mu, a, s, _):
        """Sony makes a rec step: an object of its full size at the place given."""
        self.calls.append(("rec_new", self.r(0)))
        mu.mem_write(self.r(0), b"\xA5" * self.X.body["appfw"]["steps"]["rec_bytes"])
        self.ret()

    def h_end(self, mu, a, s, _):
        self.calls.append(("rec_end", self.r(0)))
        self.ret(0)

    def coprocessor(self, dmm, units, screen="stock"):
        """The coprocessor's memory as it starts, but for the bytes of the states: the sensor control object and the stored records, the
        guards, the screen words, the raw write buffer's words (dmm: already the new ones), the memory manager's units."""
        X, F, cp = self.X, self.X.F, self.X.body["coprocessor"]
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
            self.dmm_model(units)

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
        elif area == A_CODE:
            self.code[a & ~0xFFF][a & 0xFFF] = v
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
        if area == A_CODE:
            return self.code[a & ~0xFFF][a & 0xFFF]
        return self.mu.mem_read(LMBASE + a, 1)[0]

    def snapshot(self):
        return {"cp": dict(self.cp.m), "av": bytes(self.av), "lm": bytes(self.mu.mem_read(LMBASE, self.lmsize)), "code": {p: bytes(m) for p, m in self.code.items()}}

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
        if any((A_CODE, p + i) not in keys for p, m in now["code"].items() for i in diffs(m, self.start["code"][p])):
            return False
        lmk = {a for ar, a in keys if ar == A_LM}
        return all(i in lmk for i in diffs(now["lm"], self.start["lm"]))

    def _file(self, a):
        return self.X.cpapp[a - self.X.B] if self.X.B <= a < self.X.B + len(self.X.cpapp) else 0

    # the instruction pages
    def code_hooks(self):
        """The block's own cache instructions, found by their words in its image, and every store into a mapped instruction page. What a
        processor fetches follows the architecture's rule: a store reaches the instruction cache's source with `dc cvau` of its line and a
        `dsb ish` after it; a held line goes with `ic ivau` and a `dsb ish` after that; `isb` makes this processor fetch anew."""
        mu, img = self.mu, self.X.image
        for o in range(0, len(img) - 3, 4):
            w = struct.unpack_from("<I", img, o)[0]
            rt, kind = w & 31, {0xD50B7B20: "dc", 0xD50B7520: "ic", 0xD53B0020: "ctr"}.get(w & ~31)
            kind = kind or {0xD5033B9F: "dsb", 0xD5033FDF: "isb"}.get(w)
            if kind:
                mu.hook_add(U.UC_HOOK_CODE, self.h_cache, user_data=(kind, rt), begin=BLOCK + o, end=BLOCK + o)
        mu.hook_add(U.UC_HOOK_MEM_WRITE, self.h_store, begin=RESERVE, end=RESERVE + self.X.F.code_align + 0x1000)

    def code_place(self, va):
        """(page, offset) of an address in a mapped instruction page"""
        page = next((p for v, p in self.code_map.items() if v <= va < v + 0x1000), None)
        assert page is not None, "cache maintenance or a store outside the mapped instruction pages: %#x" % va
        return page, va & 0xFFF

    def h_cache(self, mu, a, s, what):
        kind, rt = what
        if kind == "ctr":
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % rt), self.ctr)
            return mu.reg_write(A.UC_ARM64_REG_PC, a + 4)
        if kind in ("dc", "ic"):
            p, o = self.code_place(self.r(rt))
            (self.to_clean if kind == "dc" else self.to_inval).add((p, o & ~63))
            if kind == "ic":
                assert (p, o & ~63) not in self.to_clean, "ic ivau before the dsb of its line's clean"
                self.synced.add((p, o & ~3))
        elif kind == "dsb":
            self.pages_back()
            for p, o in self.to_clean:
                self.pou[p][o:o + 64] = self.code[p][o:o + 64]
            for p, o in self.to_inval:
                self.icache[p][o:o + 64] = self.pou[p][o:o + 64]
                self.isb_due = True
            self.to_clean, self.to_inval = set(), set()
        else:
            assert not self.to_clean and not self.to_inval, "isb before the dsb"
            self.isb_due = False

    def h_store(self, mu, access, va, size, value, _):
        p, o = self.code_place(va)
        assert size == 4 and o % 4 == 0, "a store into instructions that is not one aligned word: %d bytes at %#x" % (size, va)
        k = len(self.stores)
        self.stores.append((p + o, value & 0xFFFFFFFF))
        self.calls.append(("code", p + o))
        if k in self.fail.get("code_lost", ()) or p + o in self.fail.get("code_lost_at", ()):
            self.lost.append((va, bytes(mu.mem_read(va, 4))))      # this store never reaches memory

    def h_av(self, mu, access, va, size, value, _):
        """A store of the block's into av-cam.bin's tables, through its mapping: each place (its file offset) is a call of the model."""
        assert self.maps.get(AVVA), "a store into av-cam.bin's tables while they are not mapped"
        self.alone()
        self.calls += [("av", self.X.av_lo + va - AVVA + i) for i in range(size)]

    def pages_back(self):
        """The model's memory as the mapping has it now, less the stores that were lost."""
        for va, old in self.lost:
            self.mu.mem_write(va, old)
        self.lost = []
        for va, p in self.code_map.items():
            self.code[p][:] = bytes(self.mu.mem_read(va, 0x1000))

    def fresh(self):
        """No processor can still run an old instruction of the pages, and nothing of the sequence is left undone."""
        return self.icache == self.code and not (self.to_clean or self.to_inval or self.isb_due or self.lost)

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

    def h_alloc(self, mu, a, s, _):
        self.calls.append(("alloc", self.r(0)))
        if self.fail.get("alloc"):
            self.calls.append(("free", 0))                       # no buffer: nothing to give back
            return self.ret(0)
        mu.mem_write(self.r(1), struct.pack("<I", 0x77))
        self.ret(self.phys)

    def h_free(self, mu, a, s, _):
        self.calls.append(("free", self.r(0)))
        self.ret(0)

    def h_xfer(self, mu, a, s, _):
        d, src, dst, n = self.r(0) & 0xFFFFFFFF, self.r(1), self.r(2), self.r(3) & 0xFFFFFFFF
        self.calls.append(("xfer", d, src if d == 0 else dst, n))
        self.alone()
        va = MAPVA + (self.phys & 0xFFF)
        if d == 0:
            assert dst == self.phys and n <= 4096 and src % 64 == 0 and n % 64 == 0
            mu.mem_write(va, self.cp.read(src, n))
        else:
            assert src == self.phys and n <= 4096 and dst % 64 == 0 and n % 64 == 0
            if self.fail.get("cp_write_at") is not None and dst <= self.fail["cp_write_at"] < dst + n:
                if self.fail.get("cp_persist") or not self.fail.get("cp_done"):
                    self.fail["cp_done"] = 1
                    return self.ret(1)
            self.cp.write(dst, bytes(mu.mem_read(va, n)))
            self.hook_check()
        self.ret(0)

    def alone(self):
        """Whatever works on the camera's memory holds the lock."""
        assert struct.unpack("<I", self.mu.mem_read(BUSY, 4))[0] == 1, "the camera's memory is worked on without the lock"

    def hook_check(self):
        """After every write to the coprocessor and to libmpr.so: no byte of a hook step is other than stock unless every byte of its code
        step is in place (as one of the states has it). What is seen is kept on the body (X.hook_writes, X.hook_bad) for one case at the end."""
        X, F = self.X, self.X.F
        for code_keys, hook_keys, code, hook in X.hook_keys:
            X.hook_writes += 1
            if any(self.at(k) != F.stock[k] for k in hook_keys) and \
                    not any(all(self.at(k) == F.val[s][k] for k in code_keys) for s in range(1, len(F.states))):
                X.hook_bad.append("%s in place without the whole of %s (write %d of a run)" % (hook, code, self.n("xfer")))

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
            fd &= 0xFFFFFFFF
            if fl == 0x22 and prot == 0:                         # addresses only, for the instruction pages
                assert ln == X.F.code_align + 0x1000 and not self.code_map and RESERVE not in self.maps
                self.calls.append(("reserve", ln))
                if self.fail.get("reserve"):
                    return mu.reg_write(X0, (-12) & 0xFFFFFFFFFFFFFFFF)
                self.maps[RESERVE] = ("reserve", ln)
                return mu.reg_write(X0, RESERVE)
            if fl == 0x11:                                       # an instruction page over the reservation, at the kernel address's offset
                path, flags = self.fds[fd]
                p = off - X.body["avcam"]["phys"]
                assert path == "/dev/mem" and not flags & 0x1000 and prot == 3 and ln == 0x1000 and p in self.code, (hex(off), hex(ln), prot)
                assert RESERVE <= addr and addr + ln <= RESERVE + self.maps[RESERVE][1] and (addr - X.F.code_kva - p) % X.F.code_align == 0
                self.calls.append(("codemap", p))
                if self.fail.get("codemap"):
                    return mu.reg_write(X0, (-1) & 0xFFFFFFFFFFFFFFFF)
                mu.mem_map(addr, 0x1000)
                mu.mem_write(addr, bytes(self.code[p]))
                self.code_map[addr] = p
                return mu.reg_write(X0, addr)
            if fl == 0x22:
                a = self.anon
                self.anon += (ln + 0xFFF) & ~0xFFF
                assert self.anon <= ANON + ANON_LEN
                self.mu.mem_write(a, bytes(ln))
                self.maps[a] = ("anon", ln)
                return mu.reg_write(X0, a)
            path, flags = self.fds[fd]
            assert path == "/dev/mem" and fl == 1
            if off == self.phys & ~0xFFF:
                assert flags & 0x101000 == 0x101000 and (self.phys & 0xFFF) + 4096 <= ln <= len(BESIDE)
                self.mu.mem_write(MAPVA, BESIDE)
                self.maps[MAPVA] = ("buffer", ln)
                return mu.reg_write(X0, MAPVA)
            assert off == X.body["avcam"]["phys"] + X.av_lo and ln == X.av_len and not flags & 0x1000, (hex(off), hex(ln), hex(flags))
            self.mu.mem_write(AVVA, bytes(self.av))
            self.maps[AVVA] = ("av", ln)
            return mu.reg_write(X0, AVVA)
        if n == 215:                                             # munmap
            a = self.r(0)
            kind, ln = self.maps.pop(a)
            assert self.r(1) == ln or kind != "reserve", "the reservation is not given back whole"
            if kind == "reserve":
                self.pages_back()
                for va in self.code_map:
                    mu.mem_unmap(va, 0x1000)
                self.code_map = {}
            if kind == "buffer":
                lead, held = self.phys & 0xFFF, bytes(mu.mem_read(MAPVA, len(BESIDE)))
                assert held[:lead] + held[lead + 4096:] == BESIDE[:lead] + BESIDE[lead + 4096:], "memory beside the transfer buffer was changed"
            if kind == "av":
                self.av[:] = bytes(mu.mem_read(AVVA, ln))
            return mu.reg_write(X0, 0)
        if n == 57:                                              # close
            self.fds.pop(self.r(0))
            return mu.reg_write(X0, 0)
        if n == 67:                                              # pread64 of /dev/mem: the kernel's view of av-cam.bin
            fd, buf, cnt, off = self.r(0), self.r(1), self.r(2), self.r(3)
            assert self.fds[fd][0] == "/dev/mem"
            p = off - X.body["avcam"]["phys"]
            if p & ~0xFFF in self.code:                          # an instruction page
                self.pages_back()
                o = p & 0xFFF
                assert o + cnt <= 0x1000
                data = bytearray(self.code[p & ~0xFFF][o:o + cnt])
                if self.fail.get("code_view") is not None and p <= self.fail["code_view"] < p + cnt and not self.fail.get("code_view_done") \
                        and len(self.stores) >= self.fail.get("code_view_from", 0):
                    data[self.fail["code_view"] - p] ^= 0xFF
                    self.fail["code_view_done"] = 1
                mu.mem_write(buf, bytes(data))
                return mu.reg_write(X0, cnt)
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
            self.alone()
            if self.fail.get("lm_write") is not None and LMBASE <= off < LMBASE + self.lmsize and off - LMBASE <= self.fail["lm_write"] < off - LMBASE + cnt:
                if self.fail.get("lm_persist") or not self.fail.get("lm_done"):
                    self.fail["lm_done"] = 1
                    return mu.reg_write(X0, 0)
            mu.mem_write(off, data)
            self.hook_check()
            return mu.reg_write(X0, cnt)
        if n == 101:                                             # nanosleep: a thread waits for the lock
            assert struct.unpack("<qq", mu.mem_read(self.r(0), 16)) == (0, 5_000_000) and self.r(1) == 0, "a wait that is not 5 ms"
            self.naps += 1
            if self.naps == self.fail.get("free_after"):         # the other thread is done
                mu.mem_write(BUSY, bytes(4))
            return mu.reg_write(X0, 0)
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
        busy = struct.unpack("<I", mu.mem_read(BUSY, 4))[0]
        mu.emu_start(BLOCK + self.X.sym[entry], STOP, count=400_000_000)
        assert struct.unpack("<I", mu.mem_read(BUSY, 4))[0] <= busy, "the lock was kept"
        assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP and mu.reg_read(A.UC_ARM64_REG_SP) == STACK + 0x80000
        assert all(self.r(k) == v for k, v in keep.items()), "a callee-saved register was not kept"
        self.x0 = self.r(0)
        return self.x0 & 0xFFFFFFFF

    def data(self):
        d = dict(zip(DATA_NAMES, struct.unpack("<21I", self.mu.mem_read(DATA, 84))))
        w, d["busy"], d["tries"], d["dmmput"] = struct.unpack("<IIII", self.mu.mem_read(DATA + 0x3F0, 16))
        d["came"] = struct.unpack("<I", self.mu.mem_read(CAME, 4))[0]
        d["wake"], d["fixed"], d["by"], d["why"] = w, w >> 8, w >> 4 & 15, w & 15       # how many times something was put right, who asked last, its first error
        d["seen"] = struct.unpack("<I", self.mu.mem_read(DATA + 0x3EC, 4))[0]
        return d

    def listed(self):
        """The item as the block leaves it once it is in Sony's menu: both titles made, its own name in the descriptor's title and help."""
        for name, v in (("label", 1), ("inst", 1), ("tid", TITLE), ("wid", WAITS)):
            self.mu.mem_write(DATA + 4 * DATA_NAMES.index(name), struct.pack("<I", v))
        for at in self.X.title_at:
            self.mu.mem_write(DATA + at, struct.pack("<I", TITLE))
        return self

    def title(self):
        """What Sony's menu would show as the item's title now: 0 its name, 1 where to go; None when title and help are not one text of the two."""
        ids = {struct.unpack("<I", self.mu.mem_read(DATA + at, 4))[0] for at in self.X.title_at}
        return {TITLE: 0, WAITS: 1}.get(ids.pop()) if len(ids) == 1 else None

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

WALKS = 4                                # groups of random walks, each in a process of its own with --jobs
USUAL = "with the usual way in: "        # the mark of a case that ran on such a build (Body, usual)
ALL = lambda k: {l: k for l in L}        # noqa: E731  every level in state k
HALF = lambda k: {L19: k, L16: 0, L5: 0}     # noqa: E731  after the power switch: level 19 holds state k, the coprocessor its own memory
wrote = lambda calls: [c for c in calls if c[0] in ("pwrite", "code", "av") or (c[0] == "xfer" and c[1] == 1)]     # noqa: E731  what changes the camera


def groups_of(X):
    """The groups of cases this body and family has, in their order. Each builds its own models, so they may run in processes of their
    own (--jobs); only the last word on the hooks (hooks_case) needs what every one of them saw."""
    if X.from_playback:
        return groups_of(X.usual()) + ["back", "back_title", "back_ways", "back_fit", "back_wake", "back_fail", *(["back_detour", *["back_detour_walk%d" % k for k in range(3)]] if X.sony.detour else []), *(["back_player"] if "player" in X.body else []),
                                       *["back_walk%d" % k for k in range(WALKS)], "back_faults"]
    if X.fmtw:
        return ["live", "live_fit", "live_wake", *(["live_left"] if X.left else []), "texts", "title", "tables", "steps", "no_crop", "lock", *["walk%d" % k for k in range(WALKS)], "faults"]
    return ["base", "fit", "texts", "title", "tables", "screen", "dialog", "wake", "dmm" if X.has_dmm else "no_dmm", *(["order"] if X.F.step_order else []),
            *(["code"] if X.F.code_file else []), "keep" if X.keep_ms else "no_keep", "steps", "crop" if X.crop else "no_crop", "lock",
            *["walk%d" % k for k in range(WALKS)], "faults"]


def cases(X, groups=None):
    """Runs the groups named (all of them when none is): the cases in order, and the labels of those that failed."""
    F = X.F
    names = X.names
    n = len(names)
    A0 = X.option0
    out, fails = [], []
    todo = groups or groups_of(X)
    if X.from_playback:                                              # the groups that need the usual way in, on a block built with it
        old = [g for g in todo if not g.startswith("back")]
        if old:
            res, bad = cases(X.usual(), old)
            out, fails = [dict(r, case=USUAL + r["case"]) for r in res], [USUAL + x for x in bad]
            X.hook_writes, X.hook_bad = X.hook_writes + X.usual().hook_writes, X.hook_bad + X.usual().hook_bad
            X.usual().hook_writes, X.usual().hook_bad = 0, []
        todo = [g for g in todo if g.startswith("back")]

    def case(label, cond):
        out.append({"case": label, "ok": bool(cond)})
        if not cond:
            fails.append(label)
    mk = lambda **kw: Emu(X, **kw)
    fmt_ok, fmt_bad = X.fmt_ok, X.fmt_bad
    run_ = {"live": lambda: live_cases(X, mk, case, names, n, A0),
            "live_fit": lambda: live_fit_cases(X, mk, case, names, n, A0),
            "live_wake": lambda: live_wake_cases(X, mk, case, names, n, A0),
            "live_left": lambda: live_left_cases(X, mk, case, names, n, A0),
            "base": lambda: base_cases(X, mk, case, names, n, A0, fmt_ok),
            "screen": lambda: screen_cases(X, mk, case, names, n, A0, fmt_ok),
            "dialog": lambda: dialog_cases(X, case),
            "wake": lambda: wake_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad),
            "dmm": lambda: dmm_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad),
            "no_dmm": lambda: no_dmm_cases(X, mk, case, names, n, A0, fmt_ok),
            "order": lambda: order_cases(X, mk, case, names, n, A0, fmt_ok),
            "code": lambda: code_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad),
            "keep": lambda: keep_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad),
            "no_keep": lambda: no_keep_cases(X, mk, case, names, n),
            "fit": lambda: fit_cases(X, mk, case, names, n, A0),
            "texts": lambda: text_cases(X, mk, case, n),
            "title": lambda: title_cases(X, mk, case, names, n),
            "back_title": lambda: title_cases(X, mk, case, names, n),
            "tables": lambda: table_cases(X, mk, case, names, n),
            "steps": lambda: step_cases(X, mk, case, names, n, A0),
            "crop": lambda: crop_cases(X, mk, case, names, n),
            "no_crop": lambda: no_crop_cases(X, case),
            "lock": lambda: lock_cases(X, mk, case, names, n, A0),
            "back": lambda: back_cases(X, mk, case, names, n, A0),
            "back_ways": lambda: back_ways_cases(X, mk, case, names, n),
            "back_fit": lambda: back_fit_cases(X, mk, case, names, n, A0),
            "back_wake": lambda: back_wake_cases(X, mk, case, names, n),
            "back_fail": lambda: back_fail_cases(X, mk, case, names, n),
            "back_detour": lambda: detour_cases(X, mk, case, names, n, A0),
            **{"back_detour_walk%d" % k: lambda k=k: detour_walk(X, mk, case, names, n, k) for k in range(3)},
            "back_player": lambda: player_cases(X, case),
            **{w + "walk%d" % k: lambda k=k: walk_cases(X, case, names, k) for k in range(WALKS) for w in ("", "back_")},
            **{w + "faults": lambda: fault_cases(X, case, names) for w in ("", "back_")}}
    for g in todo:
        run_[g]()
    if not groups:
        hooks_case(X, case)
    return out, fails


def no_keep_cases(X, mk, case, names, n):
    e = mk(state=n - 1)
    v = [e.call("og_get") for _ in range(3)]
    case("no short memory on this body: three gets, three whole reads, the clock never asked, the word at +0x3ec left zero",
         v == [n - 1] * 3 and e.whole_reads() == 3 and not e.n("clock") and e.data()["seen"] == 0)


def hooks_case(X, case):
    """What every run of every case of this family showed of its hooks (Emu.hook_check): the last case."""
    if X.hook_keys and not X.fmtw:
        case("hooks: in every run of every case of this family, after each of %d looks at a write, no hook stood without the "
             "whole of its code (%s)" % (X.hook_writes, "; ".join("%s then %s" % (c, h) for _a, _b, c, h in X.hook_keys)),
             X.hook_writes > 0 and not X.hook_bad)


def order_cases(X, mk, case, names, n, A0, fmt_ok):
    """A family that keeps its kit's step order (the body file's `order`, menu.c RANKED) on a body with stills and movie: the writes
    toward a gate in that order and toward Off in the reverse. And its hooks (`hooks`: a code step, then the step whose words send the
    camera's own code into it): whatever fails, the hook is never in place without the whole of its code. That is looked at after
    every write to the coprocessor and to libmpr.so of every run of every case of this family (Emu.hook_check); the last case here says
    what was seen."""
    F = X.F
    big = X.big
    steps = F.step_order
    # the steps that change between Off and the last state, by where they write: a coprocessor line, or libmpr.so as a whole. The
    # sequence of writes can be held to the order only where each such place is one step's (on a body whose steps share 64-byte lines,
    # as a fine window on its sensor tables does, a line is written in two phases: there the hooks' cases below are the check)
    rank_of = {}
    for key in F.order:
        if F.val[0][key] == F.val[big][key]:
            continue
        area, a = key
        where = ("lm", a) if area == A_LM else ("av", a) if area == A_AV else ("code", a & ~3) if area == A_CODE else ("cp", ((X.recs[area] + a) if REC_AREAS(area) else a) & ~63)
        rank_of.setdefault(where, set()).add(F.rank[key])
    if all(len(v) == 1 for v in rank_of.values()):
        rank_of = {k: min(v) for k, v in rank_of.items()}
        # the writes that change the camera, by their step: libmpr.so through /proc/self/mem, av-cam.bin's instructions and its tables,
        # coprocessor lines
        lmr = lambda c: next((rank_of[("lm", int(c[1], 16) - LMBASE + i)] for i in range(c[2]) if ("lm", int(c[1], 16) - LMBASE + i) in rank_of), None)
        seqr = lambda e: [lmr(c) if c[0] == "pwrite" else rank_of.get((c[0], c[1]) if c[0] in ("code", "av") else ("cp", c[2])) for c in wrote(e.calls)]
        known = lambda sq: [r for r in sq if r is not None]              # the screen's words and the raw write buffer's are no step of the order
        e = mk(state=0, fmt=fmt_ok(big))
        r = e.call("og_commit", X.opts[big])
        sq = known(seqr(e))
        case("order: Off -> %s: the steps' writes in the kit's order (%s), each step whole before the next"
             % (names[big], ", ".join(s for s in steps if steps.index(s) in set(sq))), r == 1 and sq == sorted(sq) and len(set(sq)) >= 2)
        e = mk(state=big, fmt=fmt_ok(big))
        r = e.call("og_commit", A0)
        sq = known(seqr(e))
        case("order: %s -> Off: the steps' writes in the reverse order (the kit's put back)" % names[big],
             r == 1 and sq == sorted(sq, reverse=True) and len(set(sq)) >= 2)
    stock = lambda e, keys: all(e.at(k) == F.stock[k] for k in keys)
    for code_keys, hook_keys, code, hook in X.hook_keys:
        areas = {k[0] for k in code_keys + hook_keys}
        O.need(areas in ({A_CP}, {A_LM}), "%s, %s: a pair lies in the coprocessor's memory or in libmpr.so" % (code, hook))
        lm = areas == {A_LM}
        # where a pair's writes can be made to fail: a coprocessor line, a byte of libmpr.so
        places = (lambda keys: sorted(k[1] for k in keys)) if lm else (lambda keys: sorted({k[1] & ~63 for k in keys}))
        what = "place" if lm else "line"
        fail = lambda at, always: dict({"lm_write" if lm else "cp_write_at": at}, **({"lm_persist" if lm else "cp_persist": 1} if always else {}))
        touched = lambda e, keys: [c for c in e.calls if (c[0] == "pwrite" and any(int(c[1], 16) <= LMBASE + a < int(c[1], 16) + c[2] for a in places(keys)) if lm
                                                         else c[0] == "xfer" and c[1] == 1 and c[2] in places(keys))]
        for which, at in (("first", places(hook_keys)[0]), ("last", places(hook_keys)[-1])):
            e = mk(state=0, fmt=fmt_ok(big), fail=fail(at, True))
            r, d = e.call("og_commit", X.opts[big]), e.data()
            case("hooks: Off -> %s, the write of %s's %s %s fails every time: refused, %s put back to stock after it, every level Off, released"
                 % (names[big], hook, which, what, code),
                 r == 0 and d["err"] != 0 and stock(e, hook_keys) and stock(e, code_keys) and e.levels() == {l: 0 for l in L} and e.released())
        for which, at in (("first", places(code_keys)[0]), ("last", places(code_keys)[-1])):
            e = mk(state=0, fmt=fmt_ok(big), fail=fail(at, False))
            r, d = e.call("og_commit", X.opts[big]), e.data()
            case("hooks: Off -> %s, the write of %s's %s %s fails once: refused, nothing of %s ever written, everything put back"
                 % (names[big], code, which, what, hook),
                 r == 0 and d["err"] != 0 and stock(e, hook_keys) and stock(e, code_keys) and e.levels() == {l: 0 for l in L} and not touched(e, hook_keys))
        e = mk(state=big, fmt=fmt_ok(big), fail=fail(places(code_keys)[0], True))
        r, d = e.call("og_commit", A0), e.data()
        case("hooks: %s -> Off, the write that takes %s out fails every time: %s is out by then (it goes first), and what was written is put back"
             % (names[big], code, hook), r == 0 and d["err"] != 0 and not X.hook_bad)
        if not lm:
            e = mk(levels=HALF(big), dmm=False)
            v = e.call("og_get")
            case("hooks: after the power switch (level 19 still %s, the coprocessor stock) the getter puts the state back: %s before %s again"
                 % (names[big], code, hook), v == big and e.levels() == {l: big for l in L} and not stock(e, hook_keys))


def code_cases(X, mk, case, names, n, A0, fmt_ok, fmt_bad):
    """Instructions of the running av-cam.bin in a state (its clips then play in the camera): the pages' model is Emu.code_hooks. That a
    store is one aligned word, that a page is mapped at the kernel address's offset from the boundary, and that no line is invalidated
    before it is cleaned, the model asserts in every run."""
    F = X.F
    words = sorted({a & ~3 for ar, a in F.order if ar == A_CODE})
    word = lambda s, w: bytes(F.val[s][(A_CODE, w + i)] for i in range(4))

    def diff(s, t):
        """The words a commit s -> t stores, in its order: the block's spans (toward Off from the last to the first), each upward."""
        spans = [sp for sp in F.spans if sp[0] == A_CODE]
        return [w for _ar, a, ln, _lv in (spans if t else spans[::-1]) for w in range(a, a + ln, 4) if word(s, w) != word(t, w)]

    def kinds(s, t):
        """The kinds of write of a commit s -> t in its order, repeats as one: libmpr.so, instructions, the coprocessor (av-cam.bin's
        tables are left out: they are plain stores)."""
        ks = [{A_LM: "pwrite", A_CODE: "code"}.get(ar, "xfer") for ar, a, ln, _lv in (F.spans if t else F.spans[::-1])
              if ar != A_AV and any(F.val[s][(ar, a + i)] != F.val[t][(ar, a + i)] for i in range(ln))]
        return [k for i, k in enumerate(ks) if not i or ks[i - 1] != k]

    def seen(e):
        ks = [c[0] for c in e.calls if c[0] in ("pwrite", "code") or (c[0] == "xfer" and c[1] == 1)]
        return [k for i, k in enumerate(ks) if not i or ks[i - 1] != k]
    page = lambda s, p: bytes(F.val[s].get((A_CODE, p + i), F.code_file[p][i]) for i in range(4096))
    code_is = lambda e, s: all(bytes(m) == page(s, p) for p, m in e.code.items())
    all_off = {l: 0 for l in L}
    play = [s for s in range(1, n) if diff(0, s)]            # the states that change instructions
    plain = [s for s in range(1, n) if not diff(0, s)]
    O.need(play and all(p in {w & ~0xFFF for w in words} for p in F.code_file), "a page without a word of the states")
    probe = lambda e: next((i for i, c in enumerate(e.calls) if c[0] == "code"), len(e.calls))
    for s in range(n):
        for t in range(n):
            e = mk(state=s, sysmode=2, fmt=fmt_ok(t))
            r = e.call("og_commit", X.opts[t])
            want = [(w, int.from_bytes(word(t, w), "little")) for w in diff(s, t)]
            case("instructions: commit %s -> %s: %s; the caches fresh, the pages otherwise as in the file, released"
                 % (names[s], names[t], "%d words stored, each once, in the order of the steps (toward Off the reverse)" % len(want) if want else "none stored"),
                 r == 1 and e.stores == want and code_is(e, t) and e.fresh() and e.released() and e.only_sites_changed() and set(e.synced) >= {(w & ~0xFFF, w & 0xFFF) for w in words})
    for s in range(n):
        e = mk(state=s)
        v = e.call("og_get")
        case("instructions: the getter in %s reads the pages through the kernel's view only: no address reserved, no page mapped, no cache "
             "instruction, no store" % names[s], v == s and not e.n("reserve") and not e.n("codemap") and not e.synced and not e.stores and e.released())
    s = play[-1]
    e = mk(state=0, sysmode=2, fmt=fmt_ok(s))
    first = []
    e.mu.hook_add(U.UC_HOOK_MEM_WRITE, lambda *_a: first or first.append(set(e.synced)), begin=RESERVE, end=RESERVE + F.code_align + 0x1000)
    e.call("og_commit", X.opts[s])
    case("instructions: Off -> %s: the cache sequence ran over every word before the first store (were it not allowed, nothing would be changed)" % names[s],
         first and first[0] >= {(w & ~0xFFF, w & 0xFFF) for w in words})
    want = kinds(0, s)
    case("instructions: Off -> %s: the writes in the order of the steps (%s): the instructions after the encoder's step and before the first "
         "coprocessor write" % (names[s], ", ".join({"pwrite": "libmpr.so", "code": "instructions", "xfer": "coprocessor"}[k] for k in want)),
         seen(e) == want and want[0] == "pwrite" and want[-2:] == ["code", "xfer"] and want.count("xfer") == 1)
    e = mk(state=s, sysmode=2, fmt=fmt_ok(s))
    e.call("og_commit", A0)
    case("instructions: %s -> Off: the reverse: put back after the last of the sensor's and output words, the encoder's step last" % names[s],
         seen(e) == kinds(s, 0) == want[::-1])
    e = mk(state=0, sysmode=2)
    ok = True
    for t in [*play, *plain, *play[::-1], 0]:
        e.set(fmt=fmt_ok(t))
        ok = ok and e.call("og_commit", X.opts[t]) == 1 and code_is(e, t) and e.fresh()
    case("instructions: through every state and back to Off: the pages as in the file, byte for byte", ok and all(bytes(m) == F.code_file[p] for p, m in e.code.items()))
    for a, b, what in ((0, s, "Off -> %s" % names[s]), (s, 0, "%s -> Off" % names[s])):
        ws = diff(a, b)
        for j, w in enumerate(ws):
            e = mk(state=a, sysmode=2, fmt=fmt_ok(s), fail={"code_lost": {j}})
            r, d = e.call("og_commit", X.opts[b]), e.data()
            case("instructions: %s, store %d of %d never reaches memory: returns 0 (E_WRITE), everything put back, the caches fresh, released" % (what, j + 1, len(ws)),
                 r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: a for l in L} and code_is(e, a) and e.fresh() and e.only_sites_changed() and e.released())
            e = mk(state=a, sysmode=2, fmt=fmt_ok(s), fail={"code_lost_at": {w}})
            r, d = e.call("og_commit", X.opts[b]), e.data()
            case("instructions: %s, no store to word %d ever reaches memory: returns 0, everything put back, the caches fresh" % (what, j + 1),
                 r == 0 and d["err"] in (10, 11) and e.levels() == {l: a for l in L} and code_is(e, a) and e.fresh() and e.only_sites_changed() and e.released())
            e = mk(state=a, sysmode=2, fmt=fmt_ok(s), fail={"code_view": w + 1, "code_view_from": j + 1})
            r, d = e.call("og_commit", X.opts[b]), e.data()
            case("instructions: %s, the kernel's view of word %d differs from the mapping: returns 0 (E_WRITE), everything put back" % (what, j + 1),
                 r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: a for l in L} and code_is(e, a) and e.fresh() and e.released())
    ws = diff(0, s)
    if len(ws) > 1:
        e = mk(state=0, sysmode=2, fmt=fmt_ok(s), fail={"code_lost": {1, 2}})
        r, d = e.call("og_commit", X.opts[s]), e.data()
        case("instructions: Off -> %s, the second store is lost and so is the first one's put back: returns 0, the undo's failure reported (E_UNDO), the caches fresh" % names[s],
             r == 0 and d["err"] == 11 and d["undo_failed"] == 1 and e.fresh() and e.released())
        at_, places = sorted({a & ~3 for ar, a in F.order if ar == A_CODE}), []           # the words in the runs the block reads them in
        for w in at_:
            places[-1].append(w) if places and places[-1][-1] == w - 4 else places.append([w])
        for j in range(1, len(ws)):
            for goal in (0, s):
                e = mk(state=0, sysmode=2, fmt=fmt_ok(s))
                for w in ws[:j]:
                    for i in range(4):
                        e.put((A_CODE, w + i), word(s, w)[i])
                e.start = e.snapshot()
                known = all(any(all(bytes(e.at((A_CODE, w + i)) for i in range(4)) == word(k, w) for w in p) for k in range(n)) for p in places)
                r = e.call("og_commit", X.opts[goal])
                if known and not goal:
                    case("instructions: the camera found with only the first %d of %d words changed, each of its %d places whole, commit Off: every word Sony's, "
                         "the caches fresh" % (j, len(ws), len(places)), r == 1 and code_is(e, 0) and e.fresh() and e.levels() == all_off and e.released())
                    continue
                case("instructions: the camera found with only the first %d of %d words changed, commit %s: refused (E_UNKNOWN), nothing written" % (j, len(ws), names[goal]),
                     r == 0 and e.data()["err"] == 5 and not e.stores and not e.lm_writes() and e.only_sites_changed() and e.released())
    for p in F.code_file:
        mine = {a & 0xFFF for ar, a in F.order if ar == A_CODE and a & ~0xFFF == p}
        for o in sorted({0, min(mine) - 1, max(mine) + 1, 0xFFF, 0xFF, 0x100, (min(mine) + 0x7F0) & 0xFFF} - mine):
            for b in (0, s):
                e = mk(state=b, sysmode=2, fmt=fmt_ok(s))
                e.code[p][o] ^= 0x10
                e.start = e.snapshot()
                case("instructions: one other byte of page %#x (+%#x) not as in the file, %s -> %s: refused (E_GUARD), nothing written" % (p, o, names[b], names[s - b]),
                     e.call("og_commit", X.opts[s - b]) == 0 and e.data()["err"] == 6 and not e.stores and not e.lm_writes() and e.only_sites_changed() and e.released())
    for l1ip, what, want in ((0, "neither (VPIPT)", 0), (1, "neither (AIVIVT)", 0), (3, "PIPT", 1)):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(s), fail={"ctr": CTR_VIPT & ~0xC000 | l1ip << 14})
        r = e.call("og_commit", X.opts[s])
        case("instructions: an instruction cache that CTR_EL0 calls %s: %s" % (what, "done" if want else "refused (E_SETUP), nothing written, no page mapped"),
             (r == 1 and code_is(e, s) and e.fresh()) if want else
             (r == 0 and e.data()["err"] == 7 and not e.stores and not e.lm_writes() and not e.n("codemap") and e.levels() == all_off and e.released()))
    for f, what in (("reserve", "the address reservation"), ("codemap", "the page's mapping")):
        for t in (s, *plain[:1]):
            e = mk(state=0, sysmode=2, fmt=fmt_ok(t), fail={f: 1})
            case("instructions: %s is refused, commit %s: refused (E_MEM), nothing written, released" % (what, names[t]),
                 e.call("og_commit", X.opts[t]) == 0 and e.data()["err"] == 9 and not e.stores and not e.lm_writes() and e.levels() == all_off and e.released())
        v = mk(state=s, fail={f: 1}).call("og_get")
        case("instructions: %s is refused: the getter still reads the state (it maps none)" % what, v == s)
    e = mk(levels=HALF(s), dmm=False)
    v = e.call("og_get")
    case("instructions: after the power switch (%s still in level 19, the coprocessor stock) the getter puts the state back and stores no instruction" % names[s],
         v == s and not e.stores and code_is(e, s) and e.fresh() and e.levels() == {l: s for l in L} and e.released())
    for what, kw in (("a frame rate it is not made for", X.all_rates(X.bad_rate(s))), *([("File Format %d" % fmt_bad(s), dict(fmt=fmt_bad(s)))] if fmt_bad(s) else [])):
        e = mk(levels=HALF(s), dmm=False, **kw)
        v = e.call("og_get")
        case("instructions: after the power switch, where %s cannot come back (%s): level 19 goes to Off, the instructions before the encoder's step"
             % (names[s], what),
             v == 0 and [w for w, _x in e.stores] == diff(s, 0) and code_is(e, 0) and e.fresh() and e.levels() == all_off and e.released()
             and [k for k in seen(e) if k != "xfer"] == [k for k in kinds(s, 0) if k != "xfer"])
    # the player's instructions and Sony's steps: from playback a state is never put in place, and one that fits is not touched
    for m in X.modes[4:]:
        e = mk(state=s, sysmode=m).go(MOVIE)
        case("instructions: from playback (mode %d) into movie with %s in place and the settings for it: no store, no page mapped, the state stays"
             % (m, names[s]), not e.stores and not wrote(e.calls) and e.levels() == ALL(s) and e.fresh() and e.opened == [("mode step", s, True)])
        e = mk(state=0, sysmode=m, want=s + 1).go(MOVIE)
        case("instructions: from playback (mode %d) into movie with %s chosen but not in place: it is not put in place there (no store, Off)" % (m, names[s]),
             not e.stores and not wrote(e.calls) and e.levels() == all_off and e.opened == [("mode step", 0, True)] and e.data()["want"] == s + 1)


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
    k = X.big
    e = still(mk(state=k))
    e.call("og_get")
    e.clock_ms += ttl - 1
    v1, r1 = e.call("og_get"), e.whole_reads()
    e.clock_ms += 1
    v2, r2 = e.call("og_get"), e.whole_reads()
    v3, r3 = e.call("og_get"), e.whole_reads()
    case("keep: one ms before its age the kept answer is given; at its age the camera is read again, and that answer kept anew",
         (v1, r1, v2, r2, v3, r3) == (k, 1, k, 2, k, 2))
    for want in (0, k + 1):                                      # nothing chosen since the battery went in (a USB kit's gate), or the gate itself
        then = k if want else 0
        e = still(mk(state=k, want=want))
        e.call("og_get")
        to_state(e, 0)
        v1 = e.call("og_get")
        e.clock_ms += ttl
        v2, reads = e.call("og_get"), e.whole_reads()
        v3 = e.call("og_get")
        case("keep: the camera changed behind the block (%s to Off), %s: the old answer for at most %d ms, then %s"
             % (names[k], "%s chosen" % names[k] if want else "nothing chosen", ttl, "it is put in place again, a get that keeps nothing" if want else "Off"),
             (v1, v2, v3) == (k, then, then) and reads == 2 + bool(want) and e.whole_reads() == reads + bool(want) and kept(e) == then and e.levels() == ALL(then))
        e = still(mk(state=k, want=want))
        e.mu.mem_write(DATA + 0x10, struct.pack("<I", 1))        # the item installed already: the page's function installs nothing
        e.call("og_get")
        to_state(e, 0)
        vis = e.call("og_page_vis")
        dropped = e.data()["seen"] == 0
        v = e.call("og_get")
        case("keep: Sony builds the main menu (the page's visibility function), %s: the kept answer is dropped, the next get reads the camera"
             % ("%s chosen" % names[k] if want else "nothing chosen"),
             vis == 1 and dropped and v == then and e.whole_reads() == 2 + bool(want) and e.data()["vis"] == 1 and e.levels() == ALL(then))
    for t in range(n):
        s = (t + 1) % n
        e = still(mk(state=s, fmt=fmt_ok(t)))
        e.call("og_get")
        r, reads = e.call("og_commit", X.opts[t]), e.whole_reads()
        v = [e.call("og_get") for _ in range(5)]
        case("keep: commit %s -> %s: the commit's own state is the kept answer (5 gets, no whole read), every level %s" % (names[s], names[t], names[t]),
             r == 1 and v == [t] * 5 and e.whole_reads() == reads and kept(e) == t and e.levels() == {l: t for l in L})
    e = still(mk(state=0, sysmode=1, fmt=fmt_ok(k)))
    e.call("og_get")
    r, d = e.call("og_commit", X.opts[k]), e.data()
    reads = e.whole_reads()
    v = e.call("og_get")
    case("keep: a commit that is refused (the mode) drops the kept answer: the next get reads the camera",
         r == 0 and d["err"] != 0 and d["seen"] == 0 and v == 0 and e.whole_reads() == reads + 1)
    e = still(mk(state=0, fmt=fmt_ok(k), fail={"cp_write_at": min(level_lines(X, L5, k)), "cp_persist": 1}))
    e.call("og_get")
    r, d = e.call("og_commit", X.opts[k]), e.data()
    reads = e.whole_reads()
    v = e.call("og_get")
    case("keep: a commit whose write fails (everything put back) drops the kept answer: the next get reads the camera (Off)",
         r == 0 and d["err"] != 0 and d["seen"] == 0 and v == 0 and e.whole_reads() == reads + 1 and e.levels() == {l: 0 for l in L})
    e = still(mk(state=0, sysmode=MOVIE, fmt=fmt_ok(k)))
    e.call("og_get")
    r, reads = e.call("og_commit", X.opts[k]), e.whole_reads()
    v = [e.call("og_get") for _ in range(3)]
    e.go(STILLS)
    w = [e.call("og_get") for _ in range(3)]
    case("keep: a choice in movie: the remembered choice is shown without a read; once it is in place on stills the camera is read once and that is kept",
         r == 1 and v == [k] * 3 and w == [k] * 3 and e.whole_reads() == reads + 2 and kept(e) == k and e.levels() == ALL(k))
    e = still(mk(state=k, sysmode=MOVIE))
    e.call("og_get")
    e.set(fmt=8)
    e.step("format")
    d, v = e.data(), e.call("og_get")
    case("keep: a step of Sony's that puts the gate Off drops the kept answer: the next get reads Off", d["seen"] == 0 and v == 0 and kept(e) == 0)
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
    seen, reads = e.data()["seen"], e.whole_reads()
    e.mu.mem_write(BUSY, struct.pack("<I", 1))
    v = e.call("og_get")
    case("keep: while another thread works on the camera (the lock) the last state known is shown: nothing read, the kept answer as it was",
         v == k and e.whole_reads() == reads and not e.naps and e.data()["seen"] == seen)
    for lv, what in ((half(k), "the half state after the power switch, where no choice may be made"),
                     ({L19: k, L16: k, L5: 0}, "a mixed state")):
        e = still(mk(levels=lv, sysmode=1, fmt=fmt_ok(k)))
        v = [e.call("og_get") for _ in range(3)]
        case("keep: %s is never kept: three gets, three whole reads" % what, e.whole_reads() == 3 and e.data()["seen"] == 0 and len(set(v)) == 1)
    e = still(mk(levels=half(k), dmm=False, fmt=fmt_ok(k)))
    v1, d1 = e.call("og_get"), e.data()
    reads = e.whole_reads()
    v2, d2 = e.call("og_get"), e.data()
    v3 = e.call("og_get")
    case("keep: the get that puts the half state right keeps nothing; the next get reads the camera (%s) and keeps that" % names[k],
         v1 == k and d1["seen"] == 0 and (d1["fixed"], d1["by"], d1["why"]) == (1, BY_GET, 0) and v2 == k and e.whole_reads() == reads + 1 and kept(e) == k and v3 == k)
    for path in ((STILLS, MOVIE), (MOVIE, STILLS), (STILLS, PLAY), (PLAY, STILLS), (MOVIE, PLAY), (PLAY, MOVIE)):      # the clock stands still in all of these
        e = still(mk(state=k, sysmode=path[0]))
        e.call("og_get")
        before = kept(e)
        e.go(path[1])
        dropped, reads = e.data()["seen"] == 0, e.whole_reads()
        v = e.call("og_get")
        case("keep: a mode step of Sony's (%d to %d) drops the kept answer: the next get reads the camera (%s) and keeps that" % (*path, names[k]),
             before == k and dropped and v == k and e.whole_reads() == reads + 1 and kept(e) == k and e.levels() == ALL(k))
    e = still(mk(state=k, fmt=fmt_ok(k)))
    e.call("og_get")
    e.sleep().wake(STILLS)
    half_now, reads = e.levels() != ALL(k), e.whole_reads()
    v1, r1, whole = e.call("og_get"), e.whole_reads(), e.levels() == ALL(k)
    v2, r2 = e.call("og_get"), e.whole_reads()
    v3, r3 = e.call("og_get"), e.whole_reads()
    case("keep: the power switch with the answer just kept: the first get on stills reads the camera and puts %s whole again (which looks once more), the second "
         "reads it and keeps that, the third reads nothing" % names[k],
         half_now and whole and (r1, r2, r3) == (reads + 2, reads + 3, reads + 3) and (v1, v2, v3) == (k, k, k) and kept(e) == k and e.levels() == ALL(k))
    e = still(mk(state=k, fmt=fmt_ok(k)))
    e.call("og_get")
    good, ways = dict(e.settings), 0
    for _w, st, _bits, _k in pick(X, k):
        e.set(**st)
        v1, off, r1 = e.call("og_get"), e.levels() == ALL(0) and kept(e) <= 0, e.whole_reads()
        v2, v3, r2 = e.call("og_get"), e.call("og_get"), e.whole_reads()
        e.set(**good)
        v4, on = e.call("og_get"), e.levels() == ALL(k)
        v5, v6, r3 = e.call("og_get"), e.call("og_get"), e.whole_reads()
        ways += (v1, v2, v3, v4, v5, v6) == (0, 0, 0, k, k, k) and off and on and r2 - r1 <= 1 and kept(e) == k
    case("keep: a setting changed on stills that %s is not made for (%d of them), then changed back, with the answer just kept: the next get puts Off, the one after "
         "the change back %s again" % (names[k], ways, names[k]), ways == len(pick(X, k)))
    e = still(mk(levels=half(k), want=k + 1, dmm=False, fmt=fmt_ok(k), fail={"cp_write_at": min(level_lines(X, L5, k)), "cp_persist": 1}))
    v = [e.call("og_get") for _ in range(6)]
    reads = e.whole_reads()
    v += [e.call("og_get") for _ in range(20)]
    case("keep: a size that can not be put in place on stills (a write that always fails): it is given up after three tries, and 20 more gets read the camera %d times"
         % (e.whole_reads() - reads), e.whole_reads() - reads <= 1 and set(v[3:]) == {0} and e.released())
    e = still(mk(state=k))
    e.call("og_get")
    e.mu.mem_write(DATA + 0x3EC, struct.pack("<I", (e.data()["seen"] & ~15) | 15))
    v = e.call("og_get")
    case("keep: a kept word that names no state is not believed: the camera is read", v == k and e.whole_reads() == 2 and kept(e) == k)


def level_lines(X, lv, state=None):
    """The 64-byte coprocessor lines a level's bytes lie in (a stored record's at its place in the model): all of them, or those with a
    byte that one state changes."""
    F = X.F
    return {((X.recs[k[0]] + k[1]) if REC_AREAS(k[0]) else k[1]) & ~63 for k in F.order
            if F.level[k] == lv and O.cp_area(k[0]) and (state is None or F.val[state][k] != F.val[0][k])}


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
            r = e.call("og_commit", X.opts[t])
            d = e.data()
            case("commit %s -> %s on stills: returns 1, every level %s, the choice kept, only the sites written, released" % (names[s], names[t], names[t]),
                 r == 1 and d["err"] == 0 and e.levels() == {l: t for l in L} and e.only_sites_changed() and e.released() and (d["wrote"] > 0) == (s != t)
                 and d["want"] == t + 1 and e.call("og_get") == t)
            e = mk(state=s, sysmode=MOVIE, fmt=fmt_ok(t))
            r = e.call("og_commit", X.opts[t])
            d, v = e.data(), e.call("og_get")
            took = r == 1 and d["err"] == 0 and d["want"] == PEND | t + 1 and v == t and not e.devmem() and not wrote(e.calls) and e.levels() == ALL(s)
            e.step("rec")                                  # Sony opens the recorder anew: the session's own state is still what it finds
            has = s if e.takes(s) else 0
            took = took and e.opened == [("rec step", has, True)] and e.levels() == ALL(has)
            k = len(e.calls)
            e.go(STILLS)
            after = [c[0] for c in e.calls[k:] if c[0] == "step" or c in wrote([c])]
            case("commit %s -> %s in movie: returns 1 and is remembered (nothing opened or written, the item shows %s); when movie is left, after "
                 "Sony's step, every level %s" % (names[s], names[t], names[t], names[t]),
                 took and e.levels() == ALL(t) and after[:1] == ["step"] and e.data()["want"] & 0xFF == t + 1 and e.only_sites_changed() and e.released()
                 and e.call("og_get") == t)
    big = X.big
    e = mk(state=0, fmt=fmt_ok(big))
    e.call("og_commit", X.opts[big])
    seq = [c for c in e.calls if c[0] in ("pwrite", "xfer") and (c[0] == "pwrite" or c[1] == 1)]
    first_cp = next(i for i, c in enumerate(seq) if c[0] == "xfer")
    only16, only5 = only_lines(X)
    cpw = [c[2] for c in seq[first_cp:]]
    last16 = max(i for i, a in enumerate(cpw) if a in only16)
    first5 = min(i for i, a in enumerate(cpw) if a in only5)
    case("Off -> %s: the libmpr.so writes (level 19) before the first coprocessor write; the level 16 words before the level 5 tables" % names[big],
         all(c[0] == "pwrite" for c in seq[:first_cp]) and all(c[0] == "xfer" for c in seq[first_cp:]) and last16 < first5)
    bad1 = X.fmt_bad(1)
    for mode in (1, 2, 3, 4):
        case("item availability in system mode %d: 0 (never greyed: Sony's dialog for a greyed item does not know this menu id)" % mode,
             mk(sysmode=mode).call("og_avail") == 0)
    case("cond (the item's predicate): 1", mk().call("og_cond") == 1)
    for mode in (4, 1):
        e = mk(state=0, sysmode=mode)
        case("commit %s in system mode %d (not stills or movie): refused (E_MODE), nothing opened or written" % (names[1], mode),
             e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == 1 and not e.devmem() and e.levels() == {l: 0 for l in L})
    nth = dict(zip("ABCDEFGH", ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")))
    rest = [c for c in X.rfr_n if c not in "AB"]             # the items past the first two (File Format XAVC S 4K's)
    for sony, mode, want, what in (({"B_COND": 1, "B_AVAIL": 1}, 3, 0, "movie, Sony's second Rec Frame Rate item listed and greyed (e.g. recording)"),
                                   ({"B_COND": 0, "A_COND": 1, "A_AVAIL": 1}, 3, 0, "movie, Sony's first Rec Frame Rate item listed and greyed"),
                                   ({"B_COND": 1, "B_AVAIL": 0}, 3, 1, "movie, Sony's second Rec Frame Rate item listed and available"),
                                   *[({"B_COND": 0, c + "_COND": 1, c + "_AVAIL": 1}, 3, 0, "movie, Sony's %s Rec Frame Rate item listed and greyed" % nth[c]) for c in rest],
                                   *[({"B_COND": 0, c + "_COND": 1}, 3, 1, "movie, Sony's %s Rec Frame Rate item listed and available" % nth[c]) for c in rest],
                                   *[({c + "_AVAIL": 1}, 3, 1, "movie, Sony's %s Rec Frame Rate item greyed but not the one listed" % nth[c]) for c in rest],
                                   ({"B_COND": 1, "B_AVAIL": 1}, 2, 1, "stills, Sony's Rec Frame Rate item greyed (not consulted in stills)")):
        e = mk(state=0, sysmode=mode, fmt=fmt_ok(1), sony=sony)
        r, d = e.call("og_commit", X.opts[1]), e.data()
        case("commit %s, %s: %s" % (names[1], what, ("written" if mode == STILLS else "taken, remembered") if want else "refused (E_MODE), nothing written or remembered"),
             (r == 1 and e.levels() == ALL(1 if mode == STILLS else 0) and d["want"] == (2 if mode == STILLS else PEND | 2)) if want else
             (r == 0 and d["err"] == E_MODE and not e.devmem() and e.levels() == ALL(0) and d["want"] == 0))
    if not X.fmtw:
        # Sony's own predicates and availabilities run here: the item of the File Format in use is the one that counts, whichever it is
        own = X.body["appfw"]["rec_frame_rate"]["formats"]
        for f in own:
            for grey, want, what in (((f,), 0, "its own item greyed (recording)"), ((), 1, "no item greyed"), ([x for x in own if x != f], 1, "every other format's item greyed")):
                e = mk(state=0, sysmode=MOVIE, fmt=f, sony="own").grey(*grey)
                r, d = e.call("og_commit", A0), e.data()
                case("Sony's own functions, movie, File Format %d, %s: the row Off is %s" % (f, what, "taken" if want else "refused (E_MODE), nothing remembered"),
                     (r, d["err"], d["want"]) == ((1, 0, PEND | 1) if want else (0, E_MODE, 0)) and not e.devmem() and e.levels() == ALL(0))
        for t in range(1, n):
            for f, rates in X.takes[t].items():
                for grey in (True, False):
                    e = mk(state=0, sysmode=MOVIE, fmt=(f, rates[0]), sony="own").grey(*([f] if grey else ()))
                    r, d = e.call("og_commit", X.opts[t]), e.data()
                    case("Sony's own functions, movie, %s at %s, its item %s: %s is %s" % (X.fmt_name[f], rates[0], "greyed (recording)" if grey else "not greyed", names[t],
                                                                                         "refused (E_MODE), nothing remembered" if grey else "taken, remembered"),
                         (r, d["err"], d["want"]) == ((0, E_MODE, 0) if grey else (1, 0, PEND | t + 1)) and not e.devmem() and e.levels() == ALL(0))
    for t in range(1, n):
        e = mk(state=0, fmt=X.fmt_bad(t))
        case("commit %s with File Format %d (not one it records in): refused (E_FORMAT), nothing written" % (names[t], X.fmt_bad(t)),
             e.call("og_commit", X.opts[t]) == 0 and e.data()["err"] == 3 and e.levels() == {l: 0 for l in L})
    if X.has_dmm:
        e = mk(state=0, dmm=False, units="live", fmt=fmt_ok(1))
        case("commit %s without the raw write buffer's words, a unit of it in force: refused (E_DMM), nothing written" % names[1],
             e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == 4 and e.levels() == {l: 0 for l in L})
        e = mk(state=1, dmm=False, units="live", fmt=fmt_ok(1))
        case("commit Off without the raw write buffer's words: allowed (it only puts back)", e.call("og_commit", A0) == 1 and e.levels() == {l: 0 for l in L})
    for lv in L:
        key = next(k for k in F.order if F.level[k] == lv)
        e = mk(state=1, fmt=fmt_ok(big))
        e.put(key, (F.val[1][key] ^ 0x5A) & 0xFF)
        e.start = e.snapshot()
        case("one byte of %s in no state's bytes: refused (E_UNKNOWN), nothing written" % LEVEL_NAME[lv],
             e.call("og_commit", X.opts[big]) == 0 and e.data()["err"] == 5 and not e.lm_writes() and e.only_sites_changed())
    for area in (A_CP, A_AV, A_LM):
        g = next((k for k in sorted(F.guards) if k[0] == area), None)
        if g is None:
            continue
        e = mk(state=0, fmt=fmt_ok(1))
        e.put(g, F.guards[g] ^ 1)
        e.start = e.snapshot()
        case("a guard (%s) not as in the file: refused (E_GUARD), nothing written" % AREA[area],
             e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == 6 and e.levels() == {l: 0 for l in L})
    for a in (A0 - 1, A0 + n, 200):
        case("an option number that is not a row (%d): refused (E_ALIAS), nothing written" % a, mk().call("og_commit", a) == 0)
    for t in range(1, n):
        e = mk(levels={L19: t, L16: 0, L5: 0}, fmt=fmt_ok(t))
        case("level 19 %s, the coprocessor Off, commit Off: level 19 put back, every level Off" % names[t],
             e.call("og_commit", A0) == 1 and e.levels() == {l: 0 for l in L})
        e = mk(levels={L19: t, L16: 0, L5: 0}, fmt=fmt_ok(t))
        r = e.call("og_commit", X.opts[t])
        case("level 19 %s, the coprocessor Off, commit %s: levels 16 and 5 written, every level %s" % (names[t], names[t], names[t]),
             r == 1 and e.levels() == {l: t for l in L})
    for lv in L:
        key = next(k for k in F.order if F.level[k] == lv and F.val[0][k] != F.val[big][k])
        area, a = key
        fail = ({"lm_write": a} if area == A_LM else {"cp_write_at": (a if area == A_CP else X.recs[area] + a)} if area != A_AV else {"kview": a})
        e = mk(state=0, fmt=fmt_ok(big), fail=fail)
        r = e.call("og_commit", X.opts[big])
        d = e.data()
        case("a write of %s fails (%s): returns 0 (E_WRITE), everything written put back, released" % (LEVEL_NAME[lv], AREA[area]),
             r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: 0 for l in L} and e.only_sites_changed() and e.released())
    key = next(k for k in F.order if F.level[k] == L5 and k[0] == A_CP and F.val[0][k] != F.val[big][k])
    e = mk(state=0, fmt=fmt_ok(big), fail={"cp_write_at": key[1], "cp_persist": 1})
    r = e.call("og_commit", X.opts[big])
    case("a level 5 write keeps failing: returns 0; levels 19 and 16 put back",
         r == 0 and e.data()["err"] in (10, 11) and e.levels()[L19] == 0 and e.levels()[L16] == 0)
    e = mk(state=0, fmt=fmt_ok(1), fail={"open": "/proc/self/mem"})
    case("/proc/self/mem cannot be opened: refused (E_MEM), nothing written", e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == 9
         and e.levels() == {l: 0 for l in L})
    for what, lib, code in (("libmpr.so's symbol not found", {"lm": False}, 12), ("dmm_alloc not found", {"alloc": False}, 7)):
        e = mk(state=0, fmt=fmt_ok(1), lib=lib)
        case("%s: refused (code %d), nothing written, released" % (what, code), e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == code
             and e.released() and e.levels() == {l: 0 for l in L})
    e = mk(state=0, fmt=fmt_ok(1))
    e.cp.write(X.ids, struct.pack("<%dI" % len(MODES), *range(0x900, 0x900 + len(MODES))))
    case("the stored record of mode %#x not found: refused (E_RECORD), nothing written" % F.mode, e.call("og_commit", X.opts[1]) == 0
         and e.data()["err"] == 8 and e.levels() == {l: 0 for l in L})
    writer = lambda area: next(t for t in range(1, n) if any(k[0] == area and F.val[0][k] != F.val[t][k] for k in F.order))    # the first state that writes there
    if F.mode2:
        e = mk(state=0, fmt=fmt_ok(1))
        e.cp.write(X.ids + 4 * MODES.index(F.mode2), struct.pack("<I", 0x9FF))
        case("the stored record of the second mode %#x not found: refused (E_RECORD), nothing written" % F.mode2, e.call("og_commit", X.opts[1]) == 0
             and e.data()["err"] == 8 and e.levels() == {l: 0 for l in L})
        for area in (A_REC, A_REC2):
            t = writer(area)
            key = next(k for k in F.order if k[0] == area and F.val[0][k] != F.val[t][k])
            e = mk(state=0, fmt=fmt_ok(t), fail={"cp_write_at": X.recs[area] + key[1]})
            r = e.call("og_commit", X.opts[t])
            d = e.data()
            case("a write of the %s fails: returns 0 (E_WRITE), everything written put back, released" % AREA[area],
                 r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: 0 for l in L} and e.only_sites_changed() and e.released())
        for t in range(1, n):
            e = mk(state=0, fmt=fmt_ok(t))
            r = e.call("og_commit", X.opts[t])
            case("commit %s: both modes' stored records hold its bytes (%#x and %#x)" % (names[t], F.mode, F.mode2),
                 r == 1 and all(e.at(k) == F.val[t][k] for k in F.order if k[0] in (A_REC, A_REC2))
                 and any(k[0] == A_REC2 for k in F.order) and any(k[0] == A_REC for k in F.order))
    if len(F.more) > 1:                                  # several other modes (the ZV-E10 II's kit writes five records)
        for j, m in enumerate(F.more):
            e = mk(state=0, fmt=fmt_ok(1))
            e.cp.write(X.ids + 4 * MODES.index(m), struct.pack("<I", 0x9FF))
            case("the stored record of mode %#x not found: refused (E_RECORD), nothing written" % m, e.call("og_commit", X.opts[1]) == 0
                 and e.data()["err"] == 8 and e.levels() == {l: 0 for l in L})
        for area in [A_REC] + [A_REC2 + j for j in range(len(F.more))]:
            t = writer(area)
            key = next(k for k in F.order if k[0] == area and F.val[0][k] != F.val[t][k])
            e = mk(state=0, fmt=fmt_ok(t), fail={"cp_write_at": X.recs[area] + key[1]})
            r = e.call("og_commit", X.opts[t])
            d = e.data()
            case("a write of the %s fails: returns 0 (E_WRITE), everything written put back, released" % AREA[area],
                 r == 0 and d["err"] == 10 and d["undo_failed"] == 0 and e.levels() == {l: 0 for l in L} and e.only_sites_changed() and e.released())
        for t in range(1, n):
            e = mk(state=0, fmt=fmt_ok(t))
            r = e.call("og_commit", X.opts[t])
            case("commit %s: every mode's stored record holds its bytes (%s)" % (names[t], ", ".join("%#x" % m for m in (F.mode, *F.more))),
                 r == 1 and all(e.at(k) == F.val[t][k] for k in F.order if REC_AREAS(k[0]))
                 and all(any(k[0] == ar for k in F.order) for ar in [A_REC] + [A_REC2 + j for j in range(len(F.more))]))
    e = mk(state=0, sysmode=2)
    e.call("og_set", min(2, n - 1))
    case("set(%d): staged; get returns it without reading the camera" % min(2, n - 1), e.call("og_get") == min(2, n - 1) and not e.n("alloc"))
    pack = lambda err, lv, fmt, t, mode, why=0: err | why << 4 | lv[2] << 8 | lv[1] << 12 | lv[0] << 16 | fmt << 20 | t << 26 | ((mode - 1) & 3) << 30
    e = mk(state=0, fmt=fmt_ok(1))
    e.call("og_commit", X.opts[1])
    d = e.data()
    case("report after Off -> %s on stills: commits = 1 | option %d << 16, dbg = no error, every level %s, File Format %d, target 1, stills"
         % (names[1], X.opts[1], names[1], fmt_ok(1)[0]), d["commits"] == (1 | X.opts[1] << 16) and d["dbg"] == pack(0, (1, 1, 1), fmt_ok(1)[0], 1, STILLS))
    e = mk(levels={L19: 0, L16: 1, L5: 0}, fmt=fmt_ok(1), units="live", dmm=False) if X.has_dmm else None
    if e:
        e.call("og_commit", X.opts[1])
        case("report after a refusal (E_DMM) with the levels in different states: each level's own in dbg", e.data()["dbg"] == pack(E_DMM, (0, 1, 0), fmt_ok(1)[0], 1, STILLS))
    if bad1 is not None:
        e = mk(state=0, fmt=bad1)
        e.call("og_commit", X.opts[1])
        d = e.data()
        case("report after a refusal for the File Format: error E_FORMAT (3) and the reason in dbg, target 1",
             (d["dbg"] & 0xf) == E_FORMAT and d["dbg"] >> 4 & 1 and (d["dbg"] >> 26 & 0xf) == 1)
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
    case("the getter's error is E_SETUP (7) when dmm_alloc is not found, and it then shows Off", e.data()["gerr"] == 7 and v == 0)
    saved_case(X, case, n)
    leftover_cases(X, mk, case, names, n, A0, fmt_ok)


def saved_case(X, case, n):
    """A byte in a saved area outlives a battery pull, so no state may set one."""
    F, areas = X.F, saved_areas(X.cpapp)
    wrote = {k[1] for k in F.order if k[0] == A_CP and any(F.val[s][k] != F.val[0][k] for s in range(n))} | {k[1] for k in X.left}
    wrote |= {a + i for a, _s, _f in F.screen for i in range(4)} | {a + i for a, _v in F.dmm for i in range(4)}
    hit = {a for a in wrote if any(lo <= a < hi for lo, hi in areas)}
    case("the coprocessor's %d saved areas: of %d bytes the block writes there, only the %d left-over ones are in one (and go back to the "
         "camera's own value)" % (len(areas), len(wrote), len(X.left)), hit == {k[1] for k in X.left})


def leftover_cases(X, mk, case, names, n, A0, fmt_ok):
    """The bytes an earlier form of a step left behind (the body file's [[leftover]]): read as any state's, put back to the camera's own value
    by the next choice that is written, and left as they were when that choice fails or is refused."""
    F = X.F
    for key, left in X.left.items():
        own = F.val[0][key]
        tag = "the left-over byte at %s %#x is %d" % (AREA[key[0]], key[1], left)
        all_at = lambda k: {l: k for l in L}
        case("the byte at %#x holds the camera's own value (%d) in every state" % (key[1], own), all(F.val[k][key] == own for k in range(n)))
        for k in range(n):
            e = with_byte(mk(state=k, fmt=fmt_ok(k)), key, left)
            v = e.call("og_get")
            case("%s, everything else %s: get shows %s and writes nothing" % (tag, names[k], names[k]),
                 v == k and e.levels() == all_at(k) and e.data()["gerr"] == 0 and e.at(key) == left)
            for t in range(n):
                if t == k:
                    continue
                e = with_byte(mk(state=k, fmt=fmt_ok(t)), key, left)
                r = e.call("og_commit", X.opts[t])
                case("%s: commit %s -> %s: done, the byte is %d" % (tag, names[k], names[t], own),
                     r == 1 and e.levels() == all_at(t) and e.at(key) == own and e.data()["err"] == 0 and e.released())
        for k in range(1, n):                                       # each start and each switch-on loads the saved byte with the stock tables
            e = with_byte(mk(levels={L19: k, L16: 0, L5: 0}, sysmode=2, fmt=fmt_ok(k)), key, left)
            v = e.call("og_get")
            case("%s in the half state after the power switch: the getter chooses %s again, the byte is %d" % (tag, names[k], own),
                 v == k and e.levels() == all_at(k) and e.at(key) == own)
            e = with_byte(mk(state=k, sysmode=MOVIE), key, left).step("rec")
            case("%s, %s in place in movie: Sony's step finds it as it was, nothing is written" % (tag, names[k]),
                 not wrote(e.calls) and e.at(key) == left and e.opened == [("rec step", k, True)])
        last = [k for k in F.order if k[0] == A_CP and k != key and F.val[0][k] != F.val[1][k]][-1]
        e = with_byte(mk(state=0, fmt=fmt_ok(1), fail={"cp_write_at": last[1], "cp_persist": 0}), key, left)
        r = e.call("og_commit", X.opts[1])
        case("%s and a later write of the choice fails: everything put back, the byte too" % tag,
             r == 0 and e.data()["undo_failed"] == 0 and e.levels() == all_at(0) and e.at(key) == left and e.released())
        other = next(k for k in F.order if F.level[k] == F.level[key] and k != key and k[0] == A_CP and all(F.val[s][k] != 0x55 for s in range(n)))
        e = with_byte(mk(state=0, fmt=fmt_ok(1)), key, left)
        with_byte(e, other, 0x55)
        case("%s but another byte of its level is in no state's bytes: refused (E_UNKNOWN), nothing written" % tag,
             e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == 5 and e.only_sites_changed())
        wrong = next(x for x in range(256) if x not in (left, own))
        e = with_byte(mk(state=0, fmt=fmt_ok(1)), key, wrong)
        case("the byte at %#x is %d (neither %d nor %d): refused (E_UNKNOWN), nothing written" % (key[1], wrong, own, left),
             e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == 5 and e.only_sites_changed())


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
    big = X.big
    rows = [(0, 1, "stock", 11, fill), (0, big, "stock", 11, fill), (1, 0, "fill", 11, stock), (big, 0, "fill", 11, stock),
            (0, 0, "stock", 12, stock), (1, 1, "stock", 11, fill), (0, 1, other, 10, other), (1, 0, other, 10, other)]
    if big > 1:
        rows.append((1, big, "fill", 12, fill))
    for w in (k for k in range(1, n) if not X.tall[k]):            # a row with a 16:9 picture: the screen as at Off
        rows += [(0, w, "stock", 12, stock), (big, w, "fill", 11, stock), (w, big, "stock", 11, fill), (w, 0, "stock", 12, stock), (0, w, other, 10, other)]
    for s, t, scr, want_code, want in rows:
        e = mk(state=s, fmt=fmt_ok(t), screen=scr)
        r = e.call("og_commit", X.opts[t])
        what = scr if isinstance(scr, str) else "in another feature's state"
        case("screen: commit %s -> %s with the screen %s: the state switched, screen code %d, the words %s" % (
             names[s], names[t], what, want_code - 10, "3:2 fill" if want == fill else "16:9 letterbox" if want == stock else "left alone"),
             r == 1 and e.levels() == {l: t for l in L} and e.data()["screen"] == want_code and e.screen_words() == want and e.only_sites_changed()
             and e.released())
    e = mk(state=0, fmt=fmt_ok(1), screen="stock")
    g = F.screen_guards[0]
    e.cp.write(g[0], bytes([g[1][0] ^ 1]) + g[1][1:])
    r = e.call("og_commit", X.opts[1])
    case("screen: a screen guard not as in the file: the state switched, the screen left (code 3)", r == 1 and e.levels() == {l: 1 for l in L}
         and e.data()["screen"] == 13 and e.screen_words() == stock)
    e = mk(state=0, fmt=fmt_ok(1), screen="stock", fail={"cp_write_at": F.screen[min(4, len(F.screen) - 1)][0], "cp_persist": 0})
    r = e.call("og_commit", X.opts[1])
    case("screen: a screen write fails: the state switched, the screen words put back (code 4)", r == 1 and e.levels() == {l: 1 for l in L}
         and e.data()["screen"] == 14 and e.screen_words() == stock)
    e = mk(state=1, screen="fill")
    base = dict(e.settings)
    e.set(**next(st for _w, st, bits, _k in pick(X, 1) if bits == 2))
    e.go(MOVIE)
    off = e.screen_words()
    e.set(**dict(base, exposure="MOVIE_P"))
    e.go(STILLS).go(MOVIE)
    case("screen: %s goes Off on the way into movie (a frame rate it is not made for): the letterbox; it comes back: 3:2 fill" % names[1],
         off == stock and e.screen_words() == fill and [o[1:] for o in e.opened] == [(0, True), (1, True)])
    for mode in (3, 4):
        e = mk(state=1, sysmode=mode, screen="fill")
        e.call("og_get")
        case("screen: get in system mode %d writes nothing (the screen words untouched)" % mode,
             e.screen_words() == fill and not [c for c in e.calls if c[0] == "xfer" and c[1] == 1])
    e = mk(state=0, sysmode=4, screen="stock")
    case("screen: commit refused in playback: the screen untouched", e.call("og_commit", X.opts[1]) == 0 and e.screen_words() == stock)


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
    """The half state after the power switch: level 19 holds a state, the coprocessor's levels 16 and 5 are stock. On stills the getter, or
    the next way into movie, puts the chosen state whole again; with the dial on MOVIE the main processor's side goes Off by itself."""
    F = X.F
    half = HALF
    cpw = lambda e: [c for c in e.calls if c[0] == "xfer" and c[1] == 1]
    pw = lambda e: [c for c in e.calls if c[0] == "pwrite"]
    quiet = lambda e: not wrote(e.calls) and e.released() and e.only_sites_changed()
    said = lambda e: tuple(e.data()[k] for k in ("fixed", "by", "why", "tries"))
    only16, only5 = only_lines(X)
    stock_w = {a: s for a, s, _f in F.screen}
    fill_w = {a: f for a, _s, f in F.screen}
    big = X.big
    # does state k change libmpr.so (its writes go through /proc/self/mem; av-cam.bin's tables are stores through a mapping)?
    lib = [any(x[0] == A_LM and F.val[s][x] != F.val[0][x] for x in F.order) for s in range(n)]

    def whole_way(k):
        """The whole way: state k chosen on stills, asleep, awake with the dial on stills or on MOVIE."""
        for dial, dname in ((STILLS, "stills"), (MOVIE, "MOVIE")):
            for before in (STILLS, MOVIE):
                e = mk(state=0, fmt=fmt_ok(k), dmm=False, screen="stock")
                ok = e.call("og_commit", X.opts[k]) == 1
                if before == MOVIE:
                    e.go(MOVIE)
                e.sleep()
                e.go(1)
                x = len(e.calls)
                e.go(dial)
                on_way = e.calls[x:]
                if dial == STILLS:
                    y = len(e.calls)
                    e.go(MOVIE)
                    case("wake: %s chosen on stills, asleep in %s, awake with the dial on stills, then into movie without a look at the menu: %s is "
                         "%s before Sony's step, the recorder opens on it" % (names[k], {2: "stills", 3: "movie"}[before], names[k],
                                                                              "still whole" if X.enc[k] else "put whole again"),
                         ok and not wrote(on_way) and bool(wrote(e.calls[y:])) != X.enc[k] and e.levels() == ALL(k) and e.opened[-1] == ("mode step", k, True) and e.released() and e.only_sites_changed()
                         and e.data()["want"] == k + 1)
                    continue
                first, shown = e.opened[-1], e.call("og_get")
                near = not [c for c in on_way if c[0] in ("xfer", "alloc", "free")]
                now = e.levels()
                e.go(STILLS)
                back = e.levels()
                e.go(MOVIE)
                case("wake: %s chosen on stills, asleep in %s, awake with the dial on MOVIE: before Sony's step the main processor's side goes Off, "
                     "the coprocessor is not asked for anything; the item shows Off; the dial to stills puts %s in place again, and movie has it"
                     % (names[k], {2: "stills", 3: "movie"}[before], names[k]),
                     ok and near and [c[0] for c in on_way if c[0] == "step" or c in wrote([c])][-1:] == ["step"] and bool(pw(e)) == lib[k] and now == ALL(0)
                     and first == ("mode step", 0, True) and shown == 0 and back == ALL(k) and e.opened[-1] == ("mode step", k, True)
                     and e.released() and e.only_sites_changed())
    for k in range(1, n):
        tall, right_w = X.tall[k], fill_w if X.tall[k] else stock_w          # a row with a 16:9 picture leaves the screen as it is at Off
        if X.enc[k]:                                                        # nothing of it is lost while the camera sleeps
            for mode, mname in ((STILLS, "stills"), (MOVIE, "movie")):
                for want in (0, k + 1):
                    e = mk(levels=half(k), sysmode=mode, screen="stock", want=want)
                    v = e.call("og_get")
                    case("wake: %s changes the encoder's tables alone, so with the coprocessor's own memory it is whole (on %s, %s): the getter returns %d and writes nothing"
                         % (names[k], mname, "chosen" if want else "not chosen in the item", k),
                         v == k and e.levels() == ALL(k) and quiet(e) and said(e) == (0, 0, 0, 0) and e.screen_words() == stock_w and e.data()["want"] == want)
            whole_way(k)
            continue
        e = mk(levels=half(k), screen="stock")
        v = e.call("og_get")
        d = e.data()
        case("wake: level 19 still %s, the coprocessor stock, the raw write buffer's words in place, on stills: the getter puts %s again "
             "(returns %d, every level %s, levels 16 and 5 written and nothing of level 19, the screen words %s, released)"
             % (names[k], names[k], k, names[k], "fill" if tall else "as they were"),
             v == k and e.levels() == ALL(k) and (d["lv19"], d["lv16"], d["lv5"]) == (k, k, k) and not pw(e) and cpw(e)
             and e.released() and e.only_sites_changed() and said(e) == (1, BY_GET, 0, 0) and d["busy"] == 0 and d["screen"] == (11 if tall else 12)
             and e.screen_words() == right_w and d["gerr"] == 0 and d["want"] == k + 1)
        calls = len(e.calls)
        v2 = e.call("og_get")
        case("wake: the next call of the getter (%s): %d, nothing written, the count stays 1" % (names[k], k),
             v2 == k and not wrote(e.calls[calls:]) and e.data()["fixed"] == 1)
        e = mk(levels=half(k), screen="stock")
        e.call("og_get")
        seq = [c[2] for c in cpw(e)]
        scr = {a & ~63 for a in stock_w}
        tab = [a for a in seq if a not in scr]
        case("wake: %s again: %s" % (names[k], "the level 16 words before the level 5 tables, the screen words last" if tall else "the level 5 tables, no screen word"),
             tab and (max(i for i, a in enumerate(tab) if a in only16) < min(i for i, a in enumerate(tab) if a in only5) if tall else set(tab) <= only5)
             and all(a in scr for a in seq[len(tab):]) and seq[:len(tab)] == tab and (tall or seq == tab))
        e = mk(levels=half(k), screen="fill")
        v = e.call("og_get")
        case("wake: %s again with the screen words fill already: %s" % (names[k], "left as they are (code 2)" if tall else "the letterbox (code 1)"),
             v == k and e.data()["screen"] == (12 if tall else 11) and e.screen_words() == right_w)
        for what, st, _bits in [x for x in X.against(k) if x[2]][::7]:
            e = mk(levels=half(k), screen="stock" if X.cop[k] else "fill")
            e.set(**st)
            v = e.call("og_get")
            d = e.data()
            if X.cop[k]:                                                    # nothing of it is left, so nothing has to be taken out
                case("wake: %s changes the coprocessor's memory alone, so nothing of it is left; the settings against it (%s), on stills: Off, the getter writes nothing, the choice kept"
                     % (names[k], what), v == 0 and e.levels() == ALL(0) and quiet(e) and said(e) == (0, 0, 0, 0) and d["want"] == k + 1 and e.screen_words() == stock_w)
                continue
            case("wake: level 19 still %s, the settings against it (%s), on stills: Off (level 19 put back, the coprocessor's levels not "
                 "written, the screen words stock), the choice kept" % (names[k], what),
                 v == 0 and e.levels() == ALL(0) and bool(pw(e)) == lib[k] and e.released() and e.only_sites_changed() and said(e) == (1, BY_GET, 0, 0) and d["want"] == k + 1
                 and d["screen"] == 11 and e.screen_words() == stock_w and not [a for a in (c[2] for c in cpw(e)) if a not in {x & ~63 for x in stock_w}])
        e = mk(levels=half(k), sysmode=MOVIE, screen="stock")
        v = e.call("og_get")
        if X.cop[k]:
            case("wake: %s chosen, nothing of it left, in movie: nothing is switched on in movie: Off, the getter writes nothing, the choice kept" % names[k],
                 v == 0 and e.levels() == ALL(0) and quiet(e) and said(e) == (0, 0, 0, 0) and e.data()["want"] == k + 1)
        else:
            case("wake: %s only partly there in movie: nothing is switched on in movie: Off (level 19 put back, the coprocessor not written)" % names[k],
                 v == 0 and e.levels() == ALL(0) and bool(pw(e)) == lib[k] and not cpw(e) and e.released() and e.only_sites_changed() and said(e) == (1, BY_GET, 0, 0))
        for mode, mname in ((STILLS, "stills"), (MOVIE, "movie")):
            e = mk(levels=half(k), sysmode=mode, screen="stock", want=0)
            v = e.call("og_get")
            case("wake: level 19 holds %s but nothing was chosen in the item since the battery was put in, on %s: the getter writes nothing"
                 % (names[k], mname), v == 0 and e.levels() == half(k) and quiet(e) and said(e) == (0, 0, 0, 0))
        whole_way(k)
    k = 1
    for what, kw in (("movie while Sony's Rec Frame Rate item is greyed (recording)", dict(sysmode=3, sony={"B_COND": 1, "B_AVAIL": 1})),
                     ("playback (system mode 4)", dict(sysmode=4)), ("system mode 1", dict(sysmode=1)),
                     ("a camera on its way into movie (stills left behind only at the step's end)", dict(sysmode=3, mode_in=2)),
                     ("a camera on its way out of movie", dict(sysmode=2, mode_in=3))):
        e = mk(levels=half(k), fmt=fmt_ok(k), screen="stock", **kw)
        v = e.call("og_get")
        case("wake: the half state in %s: where no choice may be made the getter writes nothing (reads Off)" % what,
             v == 0 and e.levels() == half(k) and quiet(e) and e.data()["wake"] == 0)
    e = mk(levels=half(k), screen="stock")
    e.mu.mem_write(BUSY, struct.pack("<I", 1))
    v = e.call("og_get")
    case("wake: the half state while another thread works on the camera (the lock): the getter does not wait, reads and writes nothing",
         v == k and e.levels() == half(k) and quiet(e) and not e.devmem() and not e.naps)
    e = mk(levels=half(k), staged=2, screen="stock")
    v = e.call("og_get")
    case("wake: the half state while a value is staged (browsing the rows): the staged value, nothing read or written",
         v == 1 and e.levels() == half(k) and quiet(e) and not e.devmem())
    for lv, what in (({L19: k, L16: k, L5: 0}, "levels 19 and 16 %s, level 5 Off" % names[k]),
                     ({L19: 0, L16: 0, L5: k}, "level 5 %s, levels 19 and 16 Off" % names[k]),
                     ({L19: 0, L16: k, L5: k}, "levels 16 and 5 %s, level 19 Off" % names[k])):
        e = mk(levels=lv, screen="stock", want=0)
        v = e.call("og_get")
        a = v == lv[L5] and e.levels() == lv and quiet(e) and e.data()["wake"] == 0
        e = mk(levels=lv, screen="stock", want=k + 1)
        v = e.call("og_get")
        case("wake: another mixture (%s): nothing written when nothing was chosen in the item; with %s chosen it is put whole" % (what, names[k]),
             a and v == k and e.levels() == ALL(k) and e.released() and e.only_sites_changed() and said(e) == (1, BY_GET, 0, 0))
        e = mk(levels=lv, screen="stock", want=1)
        v = e.call("og_get")
        case("wake: that mixture with Off chosen: Off on every level", v == 0 and e.levels() == ALL(0) and e.released() and said(e) == (1, BY_GET, 0, 0))
    g = next(x for x in sorted(F.guards) if x[0] == A_CP)
    e = mk(levels=half(k), screen="stock")
    e.put(g, F.guards[g] ^ 1)
    e.start = e.snapshot()
    res = []
    for i in range(4):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, *said(e), bool(cpw(e)), sum(1 for c in e.calls[calls:] if c[0] == "openat" and c[1] == "/proc/self/mem")))
    case("wake: a guard of the coprocessor's side not as in the file: nothing is written there; the main processor's side goes Off (its own guards "
         "hold); three tries, then the getter only looks", res == [(0, 1, BY_GET, E_GUARD, 1, False, 3), (0, 1, BY_GET, E_GUARD, 2, False, 2),
                                                                  (0, 1, BY_GET, E_GUARD, 3, False, 2), (0, 1, BY_GET, E_GUARD, 3, False, 0)]
         and e.levels() == ALL(0) and e.released() and e.only_sites_changed())
    g = next((x for x in sorted(F.guards) if x[0] in (A_LM, A_AV)), None)
    if g:
        e = mk(levels=half(k), screen="stock")
        e.put(g, F.guards[g] ^ 1)
        e.start = e.snapshot()
        res = [(e.call("og_get"), *said(e)) for _ in range(4)]
        case("wake: a guard of the main processor's side not as in the file: nothing is written at all, three tries",
             [r[-2:] for r in res] == [(E_GUARD, 1), (E_GUARD, 2), (E_GUARD, 3), (E_GUARD, 3)] and e.levels() == half(k) and quiet(e))
    for lvl in (L16, L5):
        key = next(x for x in F.order if F.level[x] == lvl and x[0] == A_CP and F.val[0][x] != F.val[big][x])
        e = mk(levels=half(big), screen="stock", fail={"cp_write_at": key[1], "cp_persist": 0})
        v = e.call("og_get")
        d = e.data()
        case("wake: a write of %s fails once while the state is put again: everything written put back, then Off on every level (one try), "
             "released" % LEVEL_NAME[lvl],
             v == 0 and e.levels() == ALL(0) and said(e) == (1, BY_GET, E_WRITE, 1) and d["undo_failed"] == 0 and d["want"] == big + 1
             and e.released() and e.only_sites_changed())
        v = e.call("og_get")
        case("wake: the next call of the getter after that failure: %s whole (the tries 0)" % names[big],
             v == big and e.levels() == ALL(big) and said(e) == (2, BY_GET, 0, 0))
    key = next(x for x in F.order if F.level[x] == L16 and x[0] == A_CP and F.val[0][x] != F.val[big][x])
    e = mk(levels=half(big), screen="stock", fail={"cp_write_at": key[1], "cp_persist": 1})
    res = []
    for i in range(5):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, e.data()["tries"], bool([c for c in e.calls[calls:] if c[0] == "xfer" and c[1] == 1])))
    case("wake: a write that fails every time: three tries (each put back, Off), then no more writes; the item reads Off",
         res == [(0, 1, True), (0, 2, True), (0, 3, True), (0, 3, False), (0, 3, False)] and e.levels() == ALL(0) and e.released())
    e.go(MOVIE)
    case("wake: that camera into movie: tried once more, Off when it fails, the recorder opens on Off", e.levels() == ALL(0) and [o[:3] for o in e.opened] == [("mode step", 0, True)])
    e.go(STILLS)
    e.fail.clear()
    r = e.call("og_commit", X.opts[big])
    case("wake: after that a commit of %s that is taken: every level %s, the tries start again at 0" % (names[big], names[big]),
         r == 1 and e.levels() == ALL(big) and e.data()["tries"] == 0 and e.data()["busy"] == 0)
    key = next(x for x in F.order if F.level[x] == L19 and x[0] == A_LM and F.val[0][x] != F.val[1][x])
    e = mk(levels=half(1), sysmode=MOVIE, screen="stock", fail={"lm_write": key[1]})
    v = e.call("og_get")
    d = e.data()
    case("wake: a write of libmpr.so fails once while level 19 is put back to Off: what was written put back, then once more, on the main "
         "processor's side alone: Off, released",
         v == 0 and e.levels() == ALL(0) and said(e) == (1, BY_GET, E_WRITE, 0) and d["undo_failed"] == 0 and e.released() and e.only_sites_changed())
    e = mk(levels=half(1), screen="stock", fail={"lm_write": key[1], "lm_persist": 1})
    e.set(**X.against(1)[-1][1])
    res = []
    for i in range(5):
        calls = len(e.calls)
        v = e.call("og_get")
        res.append((v, e.data()["tries"], bool([c for c in e.calls[calls:] if c[0] == "pwrite"])))
    case("wake: the settings against %s and a write of libmpr.so that fails every time: Off cannot be put; three tries, then the getter only looks" % names[1],
         res == [(0, 1, True), (0, 2, True), (0, 3, True), (0, 3, False), (0, 3, False)] and e.released())
    if big > 1:
        e = mk(levels=half(1), fmt=fmt_ok(big), screen="stock")
        r = e.call("og_commit", X.opts[big])
        case("wake: the half state (%s), a commit of %s that is taken: every level %s" % (names[1], names[big], names[big]),
             r == 1 and e.levels() == ALL(big) and e.released() and e.only_sites_changed() and e.data()["wake"] == 0)
        bad = fmt_bad(big)
        if bad is not None and bad in X.takes[1]:
            e = mk(levels=half(1), fmt=(bad, X.takes[1][bad][0]), screen="stock")          # at a rate the first gate takes there
            r = e.call("og_commit", X.opts[big])
            v = e.call("og_get")
            case("wake: the half state (%s), a commit of %s refused for the File Format (%d): nothing written by the commit; the getter then "
                 "puts %s again, which was the choice" % (names[1], names[big], bad, names[1]),
                 r == 0 and v == 1 and e.levels() == ALL(1) and said(e) == (1, BY_GET, 0, 0))


def no_dmm_cases(X, mk, case, names, n, A0, fmt_ok):
    """A body whose states need no raw write buffer words: the block never reads the memory manager, and a commit is never refused for it."""
    for k in range(1, n):
        e = mk(state=0, fmt=fmt_ok(k), screen="stock")
        r = e.call("og_commit", X.opts[k])
        d = e.data()
        case("no raw write buffer step: commit %s on stills: done, the memory manager not read (answer 0)" % names[k],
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
    said = lambda e: tuple(e.data()[k] for k in ("fixed", "by", "why", "tries"))
    for k in (k for k in range(1, n) if not X.tall[k]):               # a row with a 16:9 picture needs no larger buffer: the words are not asked for
        for units, what in ((None, "no unit in force"), ("live", "a unit of it in force")):
            e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", **({"units": units} if units else {}))
            r, d = e.call("og_commit", X.opts[k]), e.data()
            case("dmm: commit Off -> %s on stills, the raw write buffer's words not in place, %s: taken, the words left as they are, the memory manager "
                 "not looked at" % (names[k], what), r == 1 and d["err"] == 0 and e.levels() == ALL(k) and words(e) == STOCK and d["dmmput"] == 0 and e.released()
                 and e.only_sites_changed() and not [c for c in e.calls if c[0] == "xfer" and c[1] == 0 and c[2] == (K["GLOBALS"] + K["G_UNITS"]) & ~63])
            e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", **({"units": units} if units else {}))
            v = e.call("og_get")
            case("dmm: the half state (level 19 still %s) on stills, the words not in place, %s: the getter %s and leaves the words"
                 % (names[k], what, "has nothing to do" if X.enc[k] else "chooses %s again" % names[k]),
                 v == k and e.levels() == ALL(k) and words(e) == STOCK and said(e) == ((0, 0, 0, 0) if X.enc[k] else (1, BY_GET, 0, 0)) and e.data()["dmmput"] == 0)
    for k in (k for k in range(1, n) if X.tall[k]):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        r = e.call("og_commit", X.opts[k])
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
             v == k and e.levels() == {l: k for l in L} and words(e) == NEW and said(e) == (1, BY_GET, 0, 0) and d["dmmput"] == 0x100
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
             v == k and e.levels() == {l: k for l in L} and words(e) == NEW and said(e) == (2, BY_GET, 0, 0) and e.data()["dmmput"] == 0x200)
        e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        r = e.call("og_commit", X.opts[k])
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
        r = e.call("og_commit", X.opts[k])
        d = e.data()
        case("dmm: %s: the words are not put (answer %d); the commit is refused (E_DMM), nothing written" % (why, code),
             r == 0 and d["err"] == 4 and d["dmmput"] == code and words(e) == STOCK and e.levels() == {l: 0 for l in L} and untouched(e))
    e = mk(levels=half(k), sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", units="live")
    res = []
    for i in range(4):
        calls = len(e.calls)
        v = e.call("og_get")
        d = e.data()
        res.append((v, *said(e), d["dmmput"], sum(1 for c in e.calls[calls:] if c[0] == "openat" and c[1] == "/proc/self/mem")))
    case("dmm: the half state on stills with a unit in force: %s cannot come back: Off (level 19 put back, no coprocessor write); three tries, "
         "then the getter leaves it alone" % names[k], res == [(0, 1, BY_GET, E_DMM, 1, 2, 2), (0, 1, BY_GET, E_DMM, 2, 2, 2), (0, 1, BY_GET, E_DMM, 3, 2, 2),
                                                               (0, 1, BY_GET, E_DMM, 3, 2, 0)]
         and e.levels() == ALL(0) and words(e) == STOCK and not cpw(e) and e.released() and e.only_sites_changed())
    for units, code, what in (("none", 0, "no unit in force: the words first, then the state, then Sony's step"),
                              ("merged", 0, "units left over from a division that was merged back: the same"),
                              ("live", 2, "a unit still in force: Off, and Sony's step")):
        e = mk(state=0, want=k + 1, dmm=False, screen="stock", units=units).go(MOVIE)
        seq = [c[2] for c in cpw(e)]
        case("dmm: %s chosen but not in place, the words not in place, from stills into movie, %s" % (names[k], what),
             e.opened == [("mode step", 0 if code else k, True)] and said(e)[1:3] == (BY_ENTER, E_DMM if code else 0) and e.data()["dmmput"] & 0xFF == code
             and (words(e) == STOCK and not seq if code else words(e) == NEW and all(a in lines_dmm for a in seq[:N])) and e.released() and e.only_sites_changed())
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
        r = e.call("og_commit", X.opts[k])
        case("dmm: %s: the words are not put (answer %d), the commit refused, nothing written" % (what, code),
             r == 0 and e.data()["err"] == 4 and e.data()["dmmput"] == code and words(e) == STOCK and untouched(e))
    e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
    e.cp.write(H["sites"][min(1, N - 1)][0], b"\x11\x22\x33\x44")
    e.start = e.snapshot()
    r = e.call("og_commit", X.opts[k])
    case("dmm: %s holds neither its file value nor the new one: nothing is written (answer 5), the commit refused"
         % ("one of " + W if N > 1 else W), r == 0 and e.data()["dmmput"] == 5 and untouched(e))
    if N > 1:
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock")
        for a, _s, c in H["sites"][:N // 2]:
            e.cp.write(a, c)
        e.start = e.snapshot()
        r = e.call("og_commit", X.opts[k])
        case("dmm: %s of %s already the new ones: the other %s written; the state is taken" % ("two" if N == 4 else N // 2, W,
                                                                                               "two are" if N == 4 else "%d are" % (N - N // 2)),
             r == 1 and words(e) == NEW and e.data()["dmmput"] == 0x100 and sum(1 for c in cpw(e) if c[2] in lines_dmm) == N - N // 2
             and e.levels() == {l: k for l in L})
    last = min(2, N - 1)                                        # the third word of four; the only one of one
    for persist, code, what in ((0, 6, "fails once: every word written is put back (answer 6)"), (1, 7, "fails every time: the putting back fails too (answer 7)")):
        e = mk(state=0, sysmode=2, fmt=fmt_ok(k), dmm=False, screen="stock", fail={"cp_write_at": H["sites"][last][0], "cp_persist": persist})
        r = e.call("og_commit", X.opts[k])
        d = e.data()
        case("dmm: the write of %s %s; the commit refused (E_DMM), no level written" % ("the third word" if N == 4 else "word %d" % (last + 1), what),
             r == 0 and d["err"] == 4 and d["dmmput"] == code and e.levels() == {l: 0 for l in L} and not pw(e) and e.released()
             and (words(e) == STOCK if not persist else words(e)[:last] == STOCK[:last]))
    e = mk(state=0, sysmode=3, fmt=fmt_ok(k), dmm=False, screen="stock")
    r, d = e.call("og_commit", X.opts[k]), e.data()
    kept = r == 1 and d["dmmput"] == 0 and words(e) == STOCK and untouched(e) and not e.devmem()
    e.go(STILLS)
    case("dmm: chosen in movie mode (a unit of the raw write buffer is in force there): the words are not looked at; when movie is left the "
         "camera has merged the division back: the words are put, then the state", kept and words(e) == NEW and e.levels() == ALL(k)
         and e.data()["dmmput"] == 0x100 and said(e) == (1, BY_LEAVE, 0, 0) and e.released() and e.only_sites_changed())
    e = mk(state=0, sysmode=2, fmt=fmt_ok(k), screen="stock")
    r = e.call("og_commit", X.opts[k])
    case("dmm: the words in place already: the block does not look at the memory manager at all (dmmput stays 0)",
         r == 1 and e.data()["dmmput"] == 0 and not [c for c in e.calls if c[0] == "xfer" and c[1] == 0 and c[2] == (K["GLOBALS"] + K["G_UNITS"]) & ~63])
    bad = fmt_bad(k)
    if bad is not None:
        e = mk(levels=half(k), sysmode=2, fmt=bad, dmm=False, screen="fill")
        v = e.call("og_get")
        case("dmm: the half state on stills, the words not in place, File Format %d (not one %s records in): Off, and the words are left alone" % (bad, names[k]),
             v == 0 and e.levels() == {l: 0 for l in L} and words(e) == STOCK and said(e) == (1, BY_GET, 0, 0) and e.data()["dmmput"] == 0)


# ---------------------------------------------------------------- the settings, Sony's steps, a person at random

def pick(X, k):
    """One setting of each kind that is against state k, and all at once, with the step of Sony's that follows its change."""
    rows, out = X.against(k), []
    for bits, kind in ([(1 << i, ("format", "rec")[i % 2]) for i in range(len(X.fmtw) + X.raw)] if X.fmtw else
                       ((1, "format"), (2, "format"), (4, "format"), (8, "crop"), (16, "format"))):
        hit = [r for r in rows if r[2] == bits]
        if hit:
            out.append((*hit[len(hit) // 2], kind))
    return out + [(*rows[-1], "rec")]


def fit_cases(X, mk, case, names, n, A0):
    """The settings a gate depends on, each by Sony's name of its value (Body.against): the row is refused; a gate that is in place goes Off
    wherever it is met, and is back, by itself, when the settings take it again."""
    for t in range(1, n):
        e = mk(state=0, fmt=X.fmt_ok(t))
        base, rows = dict(e.settings), {}
        for what, st, bits in X.against(t):
            e.set(**dict(base, **st))
            k, want = len(e.calls), e.data()["want"]
            r, d = e.call("og_commit", X.opts[t]), e.data()
            if bits:
                ok = not e.takes(t) and r == 0 and (d["err"], d["dbg"] & 15, d["dbg"] >> 4 & 15, d["want"]) == (E_FORMAT, E_FORMAT, bits & 15, want) and len(e.calls) == k
            else:
                ok = e.takes(t) and r == 1 and e.levels() == ALL(t)
                e.set(**base)
                e.call("og_commit", A0)
            rows.setdefault(bits, []).append((what, ok))
        for bits, rs in sorted(rows.items()):
            shown = "; ".join(w for w, _ok in rs[:4]) + ("; ..." if len(rs) > 4 else "")
            case("fit: %s, %d settings %s (%s): %s%s" % (names[t], len(rs), "against it" if bits else "beside those", shown,
                 "refused, nothing opened or written, the choice as it was, the reason (%s) in the report" % (bits & 15 or "none of the four: RAW output")
                 if bits else "taken, every level %s" % names[t],
                 "".join(" [NOT: %s]" % w for w, ok in rs if not ok)), all(ok for _w, ok in rs))
        for what, st, _bits, kind in pick(X, t):
            e = mk(state=t)
            base = dict(e.settings)
            e.set(**st)
            v, lv, d = e.call("og_get"), e.levels(), e.data()
            e.set(**base)
            v2 = e.call("og_get")
            case("fit: %s in place on stills, then %s: a look at the item finds Off and puts it, the choice is kept; the settings back: %s again"
                 % (names[t], what, names[t]), v == 0 and lv == ALL(0) and d["want"] == t + 1 and v2 == t and e.levels() == ALL(t) and e.released() and e.only_sites_changed())
            e = mk(state=t)
            e.set(**st)
            e.go(MOVIE)
            seq = [c[0] for c in e.calls if c[0] == "step" or c in wrote([c])]
            a = len(seq) > 1 and seq.index("step") == len(seq) - 1 and e.levels() == ALL(0) and e.data()["want"] == t + 1 and e.call("og_get") == 0
            e.set(**dict(base, exposure="MOVIE_P"))
            e.go(STILLS)
            back = e.levels()
            e.go(MOVIE)
            case("fit: %s in place on stills, then %s and into movie: Off before Sony's step; the settings back, to stills: %s again, and movie has it"
                 % (names[t], what, names[t]), a and back == ALL(t) and [o[1:] for o in e.opened] == [(0, True), (t, True)] and e.released() and e.only_sites_changed())
            e = mk(state=t, sysmode=MOVIE)
            base = dict(e.settings)
            e.set(**st)
            e.step(kind)
            a = len(e.opened) == 1 and e.levels() == ALL(0) and e.data()["want"] == t + 1
            e.set(**base)
            e.step(kind)
            b = e.levels() == ALL(0)
            e.go(STILLS).go(MOVIE)
            case("fit: in movie with %s, then %s: Off before Sony opens the recorder anew; the settings back: still Off, nothing is switched on in "
                 "movie; through stills: %s again" % (names[t], what, names[t]),
                 a and b and all(o[2] for o in e.opened) and [o[1] for o in e.opened][-1] == t and {o[1] for o in e.opened[:-1]} == {0} and e.released() and e.only_sites_changed())


def table_cases(X, mk, case, names, n):
    """The block's tables in the data slot (menu.c KONST). That nothing writes them, the model asserts in every run (their pages are read
    only there). With one wrong byte in them the block neither reads nor writes anything of the camera's by them."""
    big, size = X.big, len(X.konst)
    places = sorted({0, 7, size // 3, size // 2, size - 1, *random.Random(len(X.konst)).sample(range(size), 12)})

    def spoilt(e, at, bit=1):
        e.mu.mem_write(KONST + at, bytes([X.konst[at] ^ bit]))
        return e
    quiet = lambda e: not e.devmem() and not wrote(e.calls) and not e.n("alloc") and e.released()
    bad = []
    for i, at in enumerate(places):
        for bit in (1, 0x80):
            e = spoilt(mk(state=0, fmt=X.fmt_ok(big), want=0), at, bit)
            if X.no_mode:
                r, ok = e.call("og_commit", X.opts[big]), True                      # remembered; put before Sony's step, which then finds Off
                e.go(X.idle).go(MOVIE)
                ok = r == 1 and e.data()["why"] == E_TABLES and e.levels() == ALL(0)
            else:
                ok = e.call("og_commit", X.opts[big]) == 0 and e.data()["err"] == E_TABLES and e.levels() == ALL(0)
            e2 = spoilt(mk(state=big), at, bit)
            v = e2.call("og_get")
            if not (ok and quiet(e) and quiet(e2) and v in (0, big) and e2.data()["gerr"] == E_TABLES and e2.levels() == ALL(big)):
                bad.append("%#x bit %#x" % (at, bit))
    case("tables: one wrong byte (%d places, two bits each): a choice %s, a look at the item reads nothing (E_TABLES), nothing opened or written%s"
         % (len(places), "is not put in place" if X.no_mode else "is refused", " [NOT: %s]" % ", ".join(bad) if bad else ""), not bad)
    for i, at in enumerate(places[::4]):
        e = spoilt(mk(state=big, sysmode=X.idle), at)
        e.set(**next(st for _w, st, bits, _k in pick(X, big) if bits == 2))
        e.go(MOVIE)
        case("tables: a wrong byte at +%#x, %s in place and a setting it is not made for, into movie: Sony's step runs, nothing opened or written, "
             "the reason (E_TABLES) in the report" % (at, names[big]), len(e.opened) == 1 and quiet(e) and e.data()["why"] == E_TABLES and e.levels() == ALL(big))
        e = spoilt(mk(state=0), at)
        e.call("og_page_vis")
        case("tables: a wrong byte at +%#x: the item is not made (13), the page is shown as it was" % at, e.x0 == 1 and e.data()["label"] == 13 and e.data()["inst"] == 0 and quiet(e))


def text_cases(X, mk, case, n):
    """The item's texts, as the block hands them to Sony's text maker (menu.c label5) when it puts the item into the menu: each one whole and in
    its order, each with a record of its own in the data page, its number in the descriptor or in its row."""
    a = X.body["appfw"]
    it, lay, want = a["item"], O.LAYOUTS[a["layout"]], O.labels(a, [s[1] for s in X.F.states[1:]])
    word = lambda e, at: struct.unpack("<I", e.mu.mem_read(DATA + at, 4))[0]
    row = lambda e, k: tuple(word(e, it["rows_off"] + k * lay["row_bytes"] + lay[w]) for w in ("text_at", "help_at"))
    make = lambda e: e.call("label5", DATA + it["desc_off"], DATA + it["rows_off"])
    e = mk(state=0)
    first = e.next_id
    r, made = make(e), [c[1:] for c in e.calls if c[0] == "mktext"]
    at = [x - DATA for _t, x in made]
    case("texts: %s: each whole, in this order" % ", ".join("'%s'" % x for x in want), r == 1 and [t for t, _x in made] == want)
    case("texts: each has a record of 16 bytes of its own, behind the page's words and before the item's descriptor",
         at == [88 + 16 * k for k in range(len(want))] and at[-1] + 16 <= it["desc_off"])
    d = e.data()
    case("texts: the name's number in the descriptor's title and help, each size's in its row's text and help, none in Off's row (Sony's own); the last, "
         "the title while a choice waits, is kept",
         d["tid"] == first and d["wid"] == first + n and all(word(e, o) == first for o in X.title_at) and
         [row(e, k) for k in range(n)] == [(0, 0)] + [(first + k, first + k) for k in range(1, n)])
    for what, lib, code in (("the text maker's library is not found", {"dlsym": False}, 2), ("its code is not the file's", {"guard": False}, 2),
                            ("it has no resource manager yet", {"impl": False}, 3), ("it has no table yet", {"table": False}, 3)):
        e = mk(state=0, lib=lib)
        r = make(e)
        case("texts: %s: no text is made, nothing written (%d)" % (what, code),
             r == code and not e.n("mktext") and not any(word(e, o) for o in X.title_at) and not any(any(row(e, k)) for k in range(n)))


def title_cases(X, mk, case, names, n):
    """The item's title: its name, or, in Movie while the camera does not hold what was chosen (as far as the settings take it), where to go. It is
    looked at right after each thing done, before the item is asked for its value: Sony's menu may draw it then. Sony's words for the value
    are looked at with it, for the row shows a choice that waits like one that is in place."""
    choose, look = lambda k: lambda e: e.call("og_commit", X.opts[k]), lambda e: e.call("og_get")
    go, night = lambda m: lambda e: e.go(m), lambda dial: lambda e: e.sleep().wake(dial)
    hint = int(not (X.from_playback and X.sony.detour))                                  # the camera goes by itself: the item keeps its name
    put = 6 if X.no_mode else PLAY if X.from_playback else STILLS                        # where a choice that waits goes in, or on the way from there

    def told(e, *acts):
        out = []
        for act in acts:
            act(e)
            out.append(e.title())
        return out

    def settings(st):
        def act(e):
            e.set(**st)
            e.step("format")
        return act
    into = lambda e: [o[1] for o in e.opened if o[0] == "mode step"]
    for k in range(1, n):
        fmt, other = X.fmt_ok(k), next((j for j in range(1, n) if j != k and mk(fmt=X.fmt_ok(k)).takes(j)), None)
        e = mk(state=0, sysmode=MOVIE, fmt=fmt).listed()
        t = told(e, choose(k), look, go(put), go(MOVIE), look)
        case("title: %s chosen in movie: where to go, until it is in place, then the item's name" % names[k],
             t == [hint, hint, int(X.no_mode), 0, 0] and into(e) == [k] and e.x0 == k and e.whole() == k)
        e = mk(state=k, sysmode=MOVIE).listed()
        t = told(e, look, choose(0), look) + [e.x0] + told(e, go(put), go(MOVIE), look)
        case("title: Off chosen in movie while %s records: the row reads Off, the title where to go, until it is Off" % names[k],
             t == [0, hint, hint, 0, int(X.no_mode), 0, 0] and into(e) == [0] and e.whole() == 0)
        e = mk(state=k, sysmode=MOVIE).listed()
        t = told(e, choose(0), choose(k), look, *([choose(other), look, choose(k)] if other else []))
        case("title: in movie another row and then the one in place again (%s): its name again at once" % names[k], t == [hint, 0, 0, *([hint, hint, 0] if other else [])] and e.whole() == k)
        e = mk(state=k, sysmode=MOVIE).listed()
        before, against = dict(e.settings), next(st for _w, st, bits in X.against(k) if bits)
        t = told(e, settings(against), look) + [e.x0] + told(e, settings(before), look) + [e.x0] + told(e, go(put), go(MOVIE), look)
        case("title: a setting %s is not made for: Off, and the item's name; the setting back: Off still, and where to go; then it is back" % names[k],
             t == [0, 0, 0, 1, 1, 0, int(X.no_mode), 0, 0] and e.whole() == k == e.x0)
        e = mk(state=k, sysmode=MOVIE).listed()
        t = told(e, night(MOVIE), look) + [e.x0] + told(e, go(put), go(MOVIE), look)
        case("title: the power switch with %s in place, awake in movie: Off, and where to go; then it is back" % names[k],
             t == [1, 1, 0, int(X.no_mode), 0, 0] and into(e) == [0, k] and e.whole() == k == e.x0)
        if not X.no_mode:
            e = mk(state=0, fmt=fmt).listed()
            t = told(e, choose(k), look, go(MOVIE), look, go(PLAY), look, go(MOVIE), go(STILLS), look, go(MOVIE))
            back = X.from_playback                                                       # stills hold no gate there, and playback puts it in
            case("title: %s chosen on stills: the item's name%s" % (names[k], "; in movie after stills where to go, after playback its name" if back else " wherever the camera goes"),
                 t == ([0, 0, 1, 1, 0, 0, 0, 0, 0, 1] if back else [0] * 10) and into(e) == ([0, k, 0] if back else [k] * 3))
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_bad(k)).listed() if X.fmt_bad(k) is not None else None
        if e:
            case("title: %s with a file format it is not made for: refused, and the item keeps its name" % names[k],
                 told(e, choose(k), look) == [0, 0] and e.data()["err"] == E_FORMAT and e.x0 == 0)
        e = mk(state=0, sysmode=MOVIE, fmt=fmt).listed()
        t = told(e, choose(k), go(PLAY), look, go(MOVIE), look)
        case("title: %s chosen in movie, then playback and movie again: %s" % (names[k], "it is in place, the item's name" if X.from_playback or X.no_mode else
             "in playback the item's name, in movie where to go, for it still waits"),
             t == [hint, *([1, 1, 0, 0] if X.no_mode else [0, 0, 0, 0] if X.from_playback else [0, 0, 1, 1])] and e.whole() == (k if X.from_playback or X.no_mode else 0))
        e = mk(levels=HALF(k), sysmode=MOVIE, want=k + 1).listed()
        whole = e.whole() == k                                                           # a row that changes the encoder alone has no other half
        case("title: %s only half there in movie (%s): the getter's look%s" % (names[k], "level 19 holds it", " finds it whole" if whole else " puts it Off, and the title says where to go"),
             told(e, look) == [0 if whole else 1] and e.x0 == (k if whole else 0) and e.whole() == (k if whole else 0))
        e = mk(state=0, sysmode=MOVIE, fmt=fmt)
        for at in X.title_at:
            e.mu.mem_write(DATA + at, b"\xA5" * 4)
        told(e, choose(k), look, go(put), go(MOVIE))
        case("title: before the item is in Sony's menu nothing is written to its record (%s)" % names[k],
             all(bytes(e.mu.mem_read(DATA + at, 4)) == b"\xA5" * 4 for at in X.title_at))


def step_cases(X, mk, case, names, n, A0):
    """Sony's steps, from every mode: when the block looks at the camera, what it leaves in place, and that Sony's own step runs whatever
    happens (Emu.step asserts that it is called once, with its object, and that its answer is given back)."""
    F, big = X.F, X.big
    looks = lambda calls: [c for c in calls if c[0] in ("openat", "alloc", "xfer", "pwrite", "code", "dlsym")]
    said = lambda e: tuple(e.data()[k] for k in ("by", "why"))
    into = {k: v for k, v in {2: "stills", 3: "movie", 4: "playback of stills", 5: "playback of clips", 6: "the thumbnails"}.items() if k in X.modes}
    ways = [("mode", w, t) for w in X.modes for t in X.modes if t != MOVIE]
    others = [(k, w, None) for k in X.steps if k != "mode" for w in X.modes if w != MOVIE]

    def all_quiet(e, steps):
        bad = []
        for kind, was, to in steps:
            e.be(was)
            if to is not None:
                e.ask(to)
            x = len(e.calls)
            e.step(kind, to)
            if looks(e.calls[x:]):
                bad.append((kind, was, to))
        return not bad and e.data()["wake"] == 0
    for want, state, what in ((0, big, "nothing chosen in the item since the battery was put in, another tool's %s in place" % names[big]),
                              (1, 0, "Off chosen and in place"), (0, 0, "nothing chosen, Off in place")):
        steps = ways + others + [("mode", w, MOVIE) for w in X.modes] + [(k, MOVIE, None) for k in X.steps if k != "mode"]
        case("steps: %s: none of Sony's %d steps between the modes and in them makes the block look at the camera" % (what, len(steps)),
             all_quiet(mk(state=state, want=want), steps))
    for k in range(1, n):
        case("steps: %s in place and chosen: none of the %d steps that neither lead into movie nor run in it makes the block look at the camera"
             % (names[k], len(ways + others)), all_quiet(mk(state=k), ways + others))
        for was in into:
            e = mk(state=k, sysmode=was).go(MOVIE)
            case("steps: from %s into movie, %s in place: it stays, nothing is written, the recorder opens on it" % (into[was], names[k]),
                 e.opened == [("mode step", k, True)] and not wrote(e.calls) and e.released() and e.only_sites_changed() and said(e) == (BY_ENTER, 0) and e.data()["fixed"] == 0)
            e = mk(state=0, want=k + 1, sysmode=was).go(MOVIE)
            has = k if was in X.puts else 0
            case("steps: from %s into movie, %s chosen but not in place: %s" % (into[was], names[k], "put before Sony's step" if has else "it stays Off there"),
                 e.opened == [("mode step", has, True)] and bool(wrote(e.calls)) == bool(has) and e.released() and e.only_sites_changed() and e.data()["want"] == k + 1)
            res = []
            for m in range(1, 7):
                lv = {l: k * (m >> i & 1) for i, l in enumerate(L)}
                e = mk(levels=lv, want=k + 1, sysmode=was)
                there = k if e.whole() == k else has                         # a row that has Off's own bytes on a level may be whole already
                O.need(there == has or not X.tall[k], "a gate without a level of its own")
                e.go(MOVIE)
                res.append(e.opened == [("mode step", there, True)] and e.levels() == ALL(there) and e.released() and e.only_sites_changed())
            case("steps: from %s into movie, %s on some levels and Off on others (all 6 mixtures): %s" % (into[was], names[k], "whole" if has else "Off"), all(res))
        for was, what in ((0, "asleep"), (1, "starting up")):
            e = mk(levels=HALF(k), dmm=False, sysmode=was).go(MOVIE)
            case("steps: from the mode %d (%s) into movie, level 19 still %s: Off on the main processor's side, the coprocessor not asked for anything"
                 % (was, what, names[k]), e.opened == [("mode step", 0, True)] and not e.n("alloc") and not e.n("xfer") and e.released() and e.data()["want"] == k + 1)
        for kind in X.steps[1:]:
            e = mk(state=k, sysmode=MOVIE).step(kind)
            case("steps: Sony's %s step in movie, %s in place and the settings for it: it stays, nothing is written, nothing else of Sony's called" % (kind, names[k]),
                 e.levels() == ALL(k) and not wrote(e.calls) and not e.n("rec_new") and all(o == (kind + " step", k, True) for o in e.opened) and e.released())
    # whatever fails: Sony's step runs; the main processor's side, whose tables the recorder reads, is Off whenever it can be written
    against = next(st for _w, st, bits, _k in pick(X, big) if bits == 2)
    cp_guard = next(x for x in sorted(F.guards) if x[0] == A_CP)
    side_guard = next((x for x in sorted(F.guards) if x[0] in (A_LM, A_AV)), None)
    at = lambda lv, area=None: next(k for k in F.order if F.level[k] == lv and (area is None or k[0] == area) and F.val[0][k] != F.val[big][k])
    wrong = lambda key, v: lambda e: with_byte(e, key, v)
    odd = lambda key: next(v for v in range(256) if all(F.val[s][key] != v for s in range(n)) and X.left.get(key) != v)
    five, sixteen, lib = at(L5), at(L16, A_CP), at(L19, A_LM)
    addr = lambda key: X.recs[key[0]] + key[1] if REC_AREAS(key[0]) else key[1]
    gone = lambda e: e.cp.write(X.ids, struct.pack("<%dI" % len(MODES), *range(0x900, 0x900 + len(MODES)))) or setattr(e, "start", e.snapshot())
    for what, kw, change, side, whole, why in (
            ("a byte of level 5 in no state's bytes", {}, wrong(five, odd(five)), 0, None, E_UNKNOWN),
            ("a byte of level 19 in no state's bytes", {}, wrong(lib, odd(lib)), None, None, E_UNKNOWN),
            ("a guard of the coprocessor's side not as in the file", {}, wrong(cp_guard, F.guards[cp_guard] ^ 1), 0, None, E_GUARD),
            *([("a guard of the main processor's side not as in the file", {}, wrong(side_guard, F.guards[side_guard] ^ 1), big, big, E_GUARD)] if side_guard else []),
            ("the stored record not found", {}, gone, 0, None, E_RECORD),
            ("no transfer buffer to be had", dict(fail={"alloc": 1}), None, 0, None, E_SETUP),
            ("a write of level 5 that fails once", dict(fail={"cp_write_at": addr(five)}), None, 0, 0, E_WRITE),
            ("a write of level 5 that fails every time", dict(fail={"cp_write_at": addr(five), "cp_persist": 1}), None, 0, None, E_UNDO),
            ("a write of level 16 that fails once", dict(fail={"cp_write_at": addr(sixteen)}), None, 0, 0, E_WRITE),
            ("a write of libmpr.so that fails once", dict(fail={"lm_write": lib[1]}), None, 0, 0, E_WRITE),
            ("a write of libmpr.so that fails every time", dict(fail={"lm_write": lib[1], "lm_persist": 1}), None, big, None, E_UNDO),
            ("/proc/self/mem cannot be opened", dict(fail={"open": "/proc/self/mem"}), None, big, big, E_MEM)):
        for way, mode in (("into movie", X.idle), ("in movie", MOVIE)):
            e = mk(state=big, sysmode=mode, **kw)
            if change:
                change(e)
            e.set(**against)
            e.go(MOVIE) if mode != MOVIE else e.step("format")
            lv = e.levels()
            case("steps: %s in place, a setting it is not made for, %s, %s: Sony's step runs, level 19 is %s, the error in the report"
                 % (names[big], way, what, "Off" if side == 0 else "left as it was"),
                 lv[L19] == side and (whole is None or lv == ALL(whole)) and e.released() and e.only_sites_changed() and said(e)[1] == why
                 and e.data()["want"] == big + 1 and len(e.opened) == 1)


def crop_cases(X, mk, case, names, n):
    """Super 35 on a body that can crop its sensor in the modes the states are made for. Sony's own step for it leaves the recorder open as
    it is, so the block opens it anew when it had to put Off: Sony's rec step made in place, run and ended."""
    for k in range(1, n):
        rows = [(w, st, b) for w, st, b in X.against(k) if set(st) == {"super35", "override", "lens"}]
        res = []
        for what, st, bits in rows:
            e = mk(state=k, sysmode=MOVIE)
            e.set(**st)
            e.step("crop")
            seq = [(c[1] if c[0] == "step" else c[0]) for c in e.calls if c[0] in ("step", "rec_new", "rec_end") or c in wrote([c])]
            obj = {c[2] if c[0] == "step" else c[1] for c in e.calls if c[0] in ("rec_new", "rec_end") or c[:2] == ("step", "rec")}
            if bits:
                ok = seq[-4:] == ["crop", "rec_new", "rec", "rec_end"] and len(seq) > 4 and set(seq[:-4]) <= {"pwrite", "code", "av", "xfer"} and len(obj) == 1 \
                    and STACK <= min(obj) < STACK + 0x80000 and not min(obj) % 16 and e.opened == [("rec step", 0, True)] and e.levels() == ALL(0)
                e.step("crop")
                ok = ok and len(e.opened) == 1                                   # nothing more to do the second time
            else:
                ok = seq == ["crop"] and not e.opened and e.levels() == ALL(k)
            res.append((what, ok and e.released() and e.only_sites_changed()))
        cut = sum(1 for r in rows if r[2])
        case("crop: Sony's Super 35 step in movie with %s, all %d settings of Super 35, its button and the lens: with the %d that crop Off, then Sony's "
             "step, then the recorder opened anew; with the other %d nothing%s" % (names[k], len(rows), cut, len(rows) - cut, "".join(" [NOT: %s]" % w for w, ok in res if not ok)),
             len(rows) == 18 and all(ok for _w, ok in res))


def no_crop_cases(X, case):
    case("crop: a body whose gates' modes are never cropped: the block has no function for Sony's Super 35 step and reads none of its settings",
         X.steps == ["mode", "format", "rec"] and "og_run_crop" not in X.sym and "super35" not in X.set_at)


def lock_cases(X, mk, case, names, n, A0):
    """One thread at a time (menu.c take, leave): the menu's calls and Sony's steps come from different threads. That the lock is held
    whenever the camera's memory is worked on, and free again after each call, the model asserts in every run."""
    big = X.big
    held = struct.pack("<I", 1)

    def other(e):
        e.mu.mem_write(BUSY, held)
        return e
    e = other(mk(state=0, fmt=X.fmt_ok(big), fail={"free_after": 3}))
    r = e.call("og_commit", X.opts[big])
    case("lock: a choice while another thread works on the camera: it waits (3 times 5 ms here) and is then %s" % ("remembered" if X.no_mode else "written"),
         r == 1 and e.naps == 3 and e.levels() == ALL(0 if X.no_mode else big) and e.data()["want"] == (big + 1 | PEND if X.no_mode else big + 1))
    e = other(mk(state=0, fmt=X.fmt_ok(big)))
    r, d = e.call("og_commit", X.opts[big]), e.data()
    case("lock: the other thread never ends: after %d times 5 ms the choice is refused (E_BUSY), nothing opened, the lock left as it was" % PATIENCE,
         r == 0 and d["err"] == E_BUSY and e.naps == PATIENCE and not e.devmem() and d["busy"] == 1 and d["want"] == 0)
    e = other(mk(state=big))
    v = e.call("og_get")
    case("lock: a look at the item meanwhile does not wait: the last state known, nothing read", v == big and not e.naps and not e.devmem() and e.data()["busy"] == 1)
    st = next(st for _w, st, bits, _k in pick(X, big) if bits == 2)
    for kind in X.steps:
        mode = X.idle if kind == "mode" else MOVIE
        run_ = lambda e: e.go(MOVIE) if kind == "mode" else e.step(kind)
        e = other(mk(state=big, sysmode=mode, fail={"free_after": 5}))
        e.set(**st)
        run_(e)
        case("lock: Sony's %s step waits for the other thread (5 times here), then Off is put before it" % kind, e.naps == 5 and e.levels() == ALL(0) and e.data()["busy"] == 0
             and all(o[2] for o in e.opened))
        e = other(mk(state=big, sysmode=mode))
        run_(e)
        d = e.data()
        case("lock: the other thread never ends: Sony's %s step runs after %d times 5 ms, nothing opened, E_BUSY in the report" % (kind, PATIENCE),
             e.naps == PATIENCE and not e.devmem() and d["why"] == E_BUSY and d["busy"] == 1 and e.levels() == ALL(big))


class Person:
    """A person and a camera. What must be in place after each thing done is worked out here in plain terms, apart from the block:
      choice   what the person chose in the item, None before the first choice since the battery was put in
      place    the state in place; `half`: only on the main processor's side (the coprocessor has started again)
      waiting  the choice was made in movie and is not in place yet."""

    def __init__(self, X, seed):
        self.X, self.r, self.n = X, random.Random(seed), len(X.names)
        self.gates, self.back, self.opened, self.log, self.bad, self.trouble = 0, 0, 0, [], [], None
        self.battery()

    def battery(self):
        self.e = Emu(self.X, state=0, dmm=False, fmt=self.X.fmt_ok(1)).listed()
        self.base = dict(self.e.settings)
        self.choice, self.place, self.half, self.waiting, self.mode, self.away = None, 0, False, False, STILLS, False
        return "the battery out and in"

    def fits(self, s):
        return s if s and self.e.takes(s) else 0

    def chosen(self):
        return self.choice is not None and (self.choice > 0 or self.waiting)

    def by_itself(self):
        return self.X.from_playback and self.X.sony.detour and struct.unpack("<I", self.e.mu.mem_read(STAGE, 4))[0] != 0

    def told(self):
        """What the title must say: in Movie, while what was chosen (as far as the settings take it) is not in place, where to go; its name while the camera goes by
        itself (THE DETOUR)."""
        return int(not self.by_itself() and (self.X.no_mode or self.mode == MOVIE) and self.choice is not None and self.fits(self.choice) != self.place)

    def settle(self, place):
        self.place, self.half = place, False
        if place == self.choice:
            self.waiting = False

    # ---- what a person does
    def look(self):
        v = self.e.call("og_get")
        if self.mode == MOVIE:
            want = self.fits(self.choice) if self.waiting else self.place
        else:
            if self.mode == STILLS and self.choice is not None and (self.half or self.place != self.fits(self.choice)):
                self.settle(self.fits(self.choice))
            want = 0 if self.half else self.place
        if v != want and not (self.trouble and v == (self.e.levels()[L5] or 0)):
            self.bad.append("the item shows %d, not %d" % (v, want))
        return "a look at the item"

    def choose(self):
        t = self.r.randrange(self.n)
        if self.r.random() < 0.7:                                           # mostly a row the settings take, rather a gate than Off
            t = self.r.choice([k for k in range(1, self.n) if self.e.takes(k)] or [t, 0])
        for k in (self.r.randrange(self.n), t):
            self.e.call("og_set", k)
            if self.e.call("og_get") != k:
                self.bad.append("the row browsed to is not shown")
        taken = self.mode in (STILLS, MOVIE) and (not t or self.e.takes(t))
        if self.e.call("og_commit", self.X.opts[t]) != taken:
            if self.trouble and taken and self.e.data()["err"] in (E_WRITE, E_UNDO):
                return "chooses %s (a write failed)" % self.X.names[t]
            self.bad.append("the choice was %staken" % ("not " if taken else ""))
        if taken:
            self.choice, self.waiting = t, self.mode != STILLS or self.X.from_playback
            if not self.waiting:
                self.settle(t)
        return "chooses %s%s" % (self.X.names[t], "" if taken else " (refused)")

    def change(self):
        g = self.choice if self.choice and self.r.random() < 0.7 else self.r.randrange(1, self.n)
        what, st, _bits = self.r.choice(self.X.against(g)) if self.r.random() < 0.45 else ("everything for %s" % self.X.names[g], {}, 0)
        st = dict(self.base, fmt=self.X.fmt_ok(g)) | st
        if self.mode != MOVIE:
            st["exposure"] = "STILL_P"
        elif not st["exposure"].startswith(("SQ_", "TIMELAPSE_")):
            st["exposure"] = "MOVIE_P"
        self.e.set(**st)
        kind = self.r.choice(self.X.steps[1:])
        self.e.step(kind)
        if self.mode == MOVIE and self.chosen():
            self.settle(self.fits(self.place))
        return "%s, Sony's %s step" % (what, kind)

    def dial(self):
        e, was = self.e, self.mode
        n = len(self.X.modes) - 2                                           # stills, movie, playback, on most bodies the thumbnails
        to = self.r.choices(self.X.modes[2:], {STILLS: (1, 12, 1, 1, 1), MOVIE: (12, 1, 1, 1, 1)}.get(was, (5, 5, 1, 1, 1))[:n])[0]
        if to == MOVIE and self.r.random() < 0.15:
            e.set(exposure="SQ_P")                                          # the dial's third place
        if self.r.random() < 0.3:                                           # the menu is drawn while the step is on its way
            e.ask(to)
            self.look() if to == was else e.call("og_get")
        e.go(to)
        self.mode = to
        if to == MOVIE and self.chosen():
            had = self.place
            if was == STILLS:
                self.settle(self.fits(self.choice))
                self.back += bool(self.place and not had)
            else:
                self.settle(0 if self.half else self.fits(self.place))
        elif to == STILLS and was == MOVIE and self.chosen() and self.place != self.fits(self.choice):
            self.back += bool(self.fits(self.choice))
            self.settle(self.fits(self.choice))
        return "from mode %d to %d%s" % (was, to, " (S&Q)" if e.settings["exposure"].startswith("SQ_") else "")

    def night(self):
        dial = self.r.choice((STILLS, MOVIE))
        self.e.sleep()
        self.half = bool(self.place) and not self.X.enc[self.place]         # a row that changes the encoder alone is still whole
        self.e.wake(dial)
        self.mode = dial
        if dial == MOVIE and self.chosen():
            self.settle(0)
        return "asleep, and awake with the dial on %s" % ("MOVIE" if dial == MOVIE else "stills")

    def record(self):
        if self.mode != MOVIE:
            return self.look()
        self.e.open_("after a recording")                                   # Sony's own, not through the step's table
        return "records a clip"

    def live(self, events, trouble=None):
        self.trouble = trouble
        do = [(self.look, 10), (self.choose, 14), (self.change, 14), (self.dial, 36), (self.night, 4), (self.record, 8), (self.battery, 1)]
        for _ in range(events):
            e0, m = self.e, len(self.e.opened)
            if trouble:
                self.e.tell = True
                trouble(self)
            self.log.append(self.r.choices([f for f, _w in do], [w for _f, w in do])[0]())
            news = self.e.opened[m if self.e is e0 else 0:]
            self.opened, self.gates = self.opened + len(news), self.gates + sum(1 for o in news if o[1])
            (self.check if not trouble else self.check_trouble)(news)
            if self.bad:
                break
        return self

    def check(self, news):
        e, d = self.e, self.e.data()
        for ok, what in ((all(o[2] for o in news), "the recorder was opened on what the settings do not take: %s" % (news,)),
                         (e.levels() == (HALF if self.half else ALL)(self.place), "in place: %s, not %d%s" % (e.levels(), self.place, " (half)" if self.half else "")),
                         (self.mode != MOVIE or e.session == self.place, "the session has %s, in place is %d" % (e.session, self.place)),
                         (d["want"] & 0xFF == (0 if self.choice is None else self.choice + 1), "the choice kept is %#x" % d["want"]),
                         (self.half or e.title() == self.told(), "the title says %s, not %d" % (e.title(), self.told())),
                         (not d["busy"] and not d["undo_failed"] and e.released() and e.only_sites_changed(), "something was left behind")):
            if not ok:
                self.bad.append(what)

    def check_trouble(self, news):
        """With writes that fail: the recorder's own side is Off or a whole gate the settings take; nothing else changes; the choice is kept."""
        e, d = self.e, self.e.data()
        side, c = e.levels()[L19], (d["want"] & 0xFF) - 1
        due = int(not self.by_itself() and (self.X.no_mode or self.mode == MOVIE) and c >= 0 and self.fits(c) != d["last"])
        for ok, what in ((e.title() == due, "the title says %s, not %d" % (e.title(), due)),
                         (all(o[2] or o[3] == 0 for o in news), "the recorder was opened on what the settings do not take: %s" % (news,)),
                         (not d["busy"] and e.released() and e.only_sites_changed() and side is not None, "something was left behind")):
            if not ok:
                self.bad.append(what)


class LivePerson(Person):
    """The same on a body without stills: a choice always waits, and is put in place on the way from playback into Movie."""

    def battery(self):
        self.e = Emu(self.X, state=0, fmt=self.X.fmt_ok(1), sysmode=0).listed().wake(MOVIE)
        self.base = dict(self.e.settings)
        self.choice, self.place, self.half, self.waiting, self.mode = None, 0, False, False, MOVIE
        return "the battery out and in"

    def look(self):
        v, want = self.e.call("og_get"), self.fits(self.choice) if self.waiting else 0 if self.half else self.place
        if v != want and not (self.trouble and v == (self.e.levels()[L5] or 0)):
            self.bad.append("the item shows %d, not %d" % (v, want))
        return "a look at the item"

    def choose(self):
        t = self.r.randrange(self.n)
        if self.r.random() < 0.7:
            t = self.r.choice([k for k in range(1, self.n) if self.e.takes(k)] or [t, 0])
        taken = not t or self.e.takes(t)
        if self.r.random() < 0.5:                                           # the two ways Sony's menu has to set a leaf
            self.e.call("og_set", t)
        else:
            self.e.call("og_commit", self.X.opts[t])
        if (self.e.data()["err"] == 0) != taken:
            self.bad.append("the choice was %staken" % ("not " if taken else ""))
        if taken:
            self.choice, self.waiting = t, True
        if self.e.call("og_val") != (self.fits(self.choice) if self.waiting else 0 if self.half else self.place) and not self.trouble:
            self.bad.append("the value beside the item is %d" % self.e.x0)
        return "chooses %s%s" % (self.X.names[t], "" if taken else " (refused)")

    def change(self):
        g = self.r.randrange(1, self.n)
        what, st, _bits = self.r.choice(self.X.against(g)) if self.r.random() < 0.45 else ("everything for %s" % self.X.names[g], {}, 0)
        self.e.set(**(dict(self.base, fmt=self.X.fmt_ok(g)) | st))
        kind = self.r.choice(self.X.steps[1:])
        self.e.step(kind)
        if self.mode == MOVIE and self.chosen():
            self.settle(self.fits(self.place))
        return "%s, Sony's %s step" % (what, kind)

    def dial(self):
        was, to = self.mode, self.r.choices((3, 4, 5, 6), (1, 2, 4, 8) if self.mode == MOVIE else (14, 1, 1, 1))[0]
        self.e.go(to)                                                       # Movie to Movie: a card is formatted
        self.mode = to
        if to == MOVIE and self.chosen():
            had = self.place and not self.half
            self.settle(self.fits(self.choice if was != MOVIE else self.place))
            self.back += bool(was != MOVIE and self.place and not had)
        return "from mode %d to %d" % (was, to)

    def night(self):
        to = self.r.choice((MOVIE, MOVIE, 6))
        self.e.sleep()
        self.half = bool(self.place)
        self.e.wake(to)
        self.mode = to
        if to == MOVIE and self.chosen():
            self.settle(0)
        return "asleep, and awake in %s" % ("Movie" if to == MOVIE else "the thumbnails")


class BackPerson(Person):
    """The same on a body whose gates go in from playback. A choice always waits. It goes in when Movie is left for playback, and is taken into
    Movie from there only; a still mode has none. `came`: playback was entered from Movie, with no still mode and no sleep since."""

    def battery(self):
        self.came = False
        return super().battery()

    def look(self):
        v = self.e.call("og_get")
        if self.mode == STILLS and not self.waiting and self.choice is not None and self.place:
            self.settle(0)                                                  # what is left of a gate goes Off
        want = self.fits(self.choice) if self.waiting else 0 if self.half else self.place
        if v != want and not (self.trouble and v == (self.e.levels()[L5] or 0)):
            self.bad.append("the item shows %d, not %d" % (v, want))
        return "a look at the item"

    def dial(self):
        e, was = self.e, self.mode
        n = len(self.X.modes) - 2
        to = self.r.choices(self.X.modes[2:], {STILLS: (1, 9, 1, 2, 1), MOVIE: (4, 1, 3, 9, 3)}.get(was, (2, 12, 1, 1, 1))[:n])[0]
        if to == MOVIE and self.r.random() < 0.15:
            e.set(exposure="SQ_P")
        if self.r.random() < 0.3:                                           # the menu is drawn while the step is on its way
            e.ask(to)
            self.look() if to == was else e.call("og_get")
        e.go(to)
        self.mode = to
        if self.chosen():
            had = self.place and not self.half
            if to == MOVIE:
                self.settle(self.fits(self.place if was == MOVIE else self.choice if was > MOVIE and self.came else 0))
            elif was == MOVIE and to > MOVIE:
                self.settle(self.fits(self.choice))
                self.back += bool(self.place and not had)
            elif was > STILLS and to == STILLS:
                self.settle(0)
        self.came = to >= MOVIE and (was == MOVIE or self.came)
        return "from mode %d to %d%s" % (was, to, " (S&Q)" if e.settings["exposure"].startswith("SQ_") else "")

    def night(self):
        self.came = False
        return super().night()

    def check(self, news):
        super().check(news)
        if self.mode == STILLS and self.e.levels()[L5] != 0:
            self.bad.append("a gate in a still mode")


def person_of(X):
    return BackPerson if X.from_playback else LivePerson if X.no_mode else Person


def walk_cases(X, case, names, group, runs=3, most=9, events=70):
    gates = back = 0
    for j in range(most):
        if j >= runs and gates >= 15 and back >= 4:
            break
        p = person_of(X)(X, 1000 * group + j).live(events)
        gates, back = gates + p.gates, back + p.back
        case("walk %d.%d: a person and a camera at random, %d things done: the recorder was opened %d times, %d of them on a gate, every time on what the "
             "settings take; a gate came back by itself %d times; everything as it must be after each%s"
             % (group, j, len(p.log), p.opened, p.gates, p.back, " [NOT: %s; before it: %s]" % ("; ".join(p.bad), " | ".join(p.log[-6:])) if p.bad else ""),
             not p.bad and len(p.log) == events)
    case("walk %d: together %d openings on a gate and %d times a gate that came back: enough to say something" % (group, gates, back), gates >= 15 and back >= 4)


def fault_cases(X, case, names, runs=4, most=12, events=60):
    """The same with a camera whose memory now and then refuses a write: once, or every time while one thing is done. libmpr.so's refuses
    once at most (were it never to take a write, nothing could be put Off)."""
    F, big = X.F, X.big
    sites = [k for k in F.order if any(F.val[s][k] != F.val[0][k] for s in range(len(names)))]
    cps = sorted({(X.recs[k[0]] + k[1] if REC_AREAS(k[0]) else k[1]) & ~63 for k in sites if O.cp_area(k[0])})
    lms = [k[1] for k in sites if k[0] == A_LM]

    def trouble(p):
        r = p.r.random()
        p.e.fail = {"cp_write_at": p.r.choice(cps), "cp_persist": int(r < 0.15)} if r < 0.35 else {"lm_write": p.r.choice(lms)} if r < 0.45 else {}
    gates = 0
    for j in range(most):
        if j >= runs and gates >= 12:
            break
        p = person_of(X)(X, 7000 + j).live(events, trouble)
        p.e.fail = {}
        gates += p.gates
        done = not p.bad and len(p.log) == events
        if done:                                                            # the trouble over: one round (through stills) puts everything right
            p.e.set(**dict(p.base, fmt=X.fmt_ok(big)))
            p.e.go(MOVIE if X.from_playback else X.idle)
            ok = p.e.call("og_commit", X.opts[big]) == 1
            if X.from_playback:
                p.e.go(PLAY)
            p.e.go(MOVIE)
            done = ok and p.e.opened[-1][:3] == ("mode step", big, True) and p.e.levels() == ALL(big)
        case("faults %d: the same with writes that fail, %d things done, the recorder opened %d times (%d on a gate): never with a gate the settings do not "
             "take on its own side; the trouble over, a choice and the way into movie are as they must be%s"
             % (j, len(p.log), p.opened, p.gates, " [NOT: %s; before it: %s]" % ("; ".join(p.bad), " | ".join(p.log[-6:])) if p.bad else ""), done)
    case("faults: together %d openings on a gate: enough to say something" % gates, gates >= 12)


def live_cases(X, mk, case, names, n, A0):
    """A body without stills whose states need several setting words (the FX6's branch: appfw.format_words). The leaf's set gives the
    confirmed row's value (no browsing stage). A choice is remembered and shown at once; it is written on the next way from playback into
    Movie, before Sony's step, in the kit's own order toward a gate and in the reverse order toward Off (pool.h RANKED). The value is kept
    in Sony's leaf cache as well, once the item is installed."""
    saved_case(X, case, n)
    F, big, ok = X.F, n - 1, X.fmt_ok
    quiet = lambda e: not wrote(e.calls) and e.released() and e.only_sites_changed()
    untouched = lambda e: not e.devmem() and not e.n("alloc") and not e.n("openat") and not wrote(e.calls)
    inst_at, cache_at = DATA + 4 * DATA_NAMES.index("inst"), LCACHE + 0x18 * X.menu_id + 8
    cache = lambda e: struct.unpack("<I", e.mu.mem_read(cache_at, 4))[0]
    # the kit's steps by their place in its order: each coprocessor line and libmpr.so of exactly one step
    rank_of = {}
    for key in F.order:
        area, a = key
        where = ("lm",) if area == A_LM else ("av",) if area == A_AV else ("cp", ((X.recs[area] + a) if REC_AREAS(area) else a) & ~63)
        rank_of.setdefault(where, set()).add(F.rank[key])
    O.need(all(len(v) == 1 for v in rank_of.values()), "a coprocessor line or a library of two steps")
    rank_of = {k: min(v) for k, v in rank_of.items()}
    seqr = lambda e: [rank_of.get(("lm",) if c[0] == "pwrite" else ("av",) if c[0] == "av" else ("cp", c[2])) for c in wrote(e.calls)]
    steps = F.step_order

    for s in range(n):
        e = mk(state=s)
        v, d = e.call("og_get"), e.data()
        case("get with the camera in %s: %d, every level %s, nothing written, everything released" % (names[s], s, names[s]),
             v == s and (d["lv19"], d["lv16"], d["lv5"]) == (s, s, s) and quiet(e) and e.call("og_val") == s)
    for s in range(n):
        for t in range(n):
            for how, arg in (("og_set", t), ("og_commit", X.opts[t])):
                e = mk(state=s, fmt=ok(t))
                e.mu.mem_write(inst_at, struct.pack("<I", 1))
                r, d = e.call(how, arg), e.data()
                a = d["err"] == 0 and (how == "og_set" or r == 1) and d["commits"] == (1 | X.opts[t] << 16) and d["want"] == t + 1 | PEND and d["staged"] == 0 \
                    and untouched(e) and e.levels() == ALL(s) and cache(e) == t and e.call("og_get") == t and e.call("og_val") == t and untouched(e)
                e.go(X.idle)
                b = untouched(e) and e.levels() == ALL(s)
                e.go(MOVIE)
                at = [c[3] for c in e.calls if c[:2] == ("step", "mode")][-1]
                case("%s: %s in place, %s chosen: remembered and shown, nothing opened or written; into playback: still nothing; into movie: every level %s "
                     "before Sony's step, only the sites written, released" % ("set by the row's value" if how == "og_set" else "set by the option's number", names[s], names[t], names[t]),
                     a and b and at == ALL(t) and e.opened == [("mode step", t, True)] and e.only_sites_changed() and e.released() and e.data()["want"] == t + 1
                     and bool(wrote(e.calls)) == (s != t) and e.call("og_get") == t and e.call("og_val") == t and cache(e) == t)
    e = mk(state=0, fmt=ok(big))
    e.call("og_commit", X.opts[big])
    e.call("og_commit", A0)
    e.go(X.idle).go(MOVIE)
    case("a gate chosen and then Off, before the way through playback: Off stays, nothing is written", e.levels() == ALL(0) and not wrote(e.calls) and e.data()["want"] == 1
         and e.call("og_get") == 0)
    e = mk(state=0, fmt=ok(big))
    e.call("og_commit", X.opts[big])
    e.go(MOVIE).step("format").step("rec")
    case("a gate chosen in movie: Sony's steps in movie and the one from movie into movie (a card is formatted) do not switch it on", e.levels() == ALL(0)
         and not wrote(e.calls) and [o[1:] for o in e.opened] == [(0, True)] * 3 and e.data()["want"] == big + 1 | PEND and e.call("og_get") == big)
    # the kit's order
    for a, b, what in ((0, big, "in the kit's order (%s), each step whole before the next" % ", ".join(steps)),
                       (big, 0, "in the reverse order (the kit's put back: %s)" % ", ".join(reversed(steps)))):
        e = mk(state=a, fmt=ok(big))
        e.call("og_commit", X.opts[b])
        e.go(X.idle).go(MOVIE)
        sq = seqr(e)
        case("%s -> %s: the writes %s" % (names[a], names[b], what), None not in sq and sq == sorted(sq, reverse=not b) and set(sq) == set(range(len(steps))))
    # refusals
    e = mk(state=0, fmt=ok(1))
    e.call("og_set", n + 5)
    case("set(%d), a value that is no row's: refused (E_ALIAS), nothing opened or written" % (n + 5), e.data()["err"] == E_ALIAS and e.data()["want"] == 0 and untouched(e))
    for a in (A0 - 1, A0 + n, 200):
        e = mk(fmt=ok(1))
        case("an option number that is not a row (%d): refused (E_ALIAS), nothing remembered" % a, e.call("og_commit", a) == 0 and e.data()["err"] == E_ALIAS and e.data()["want"] == 0)
    shared = X.rfr["A_COND"] == X.rfr["B_COND"]
    first = {"A_COND": 1, "A_AVAIL": 1} if shared else {"B_COND": 0, "A_COND": 1, "A_AVAIL": 1}
    for sony, want, what in (({"B_COND": 1, "B_AVAIL": 1}, 0, "Sony's second greying item listed and greyed (e.g. recording)"),
                             (first, 0, "Sony's first greying item listed and greyed"),
                             ({"B_COND": 1, "B_AVAIL": 0}, 1, "Sony's items listed and available")):
        e = mk(state=0, fmt=ok(1), sony=sony)
        r, d = e.call("og_commit", X.opts[1]), e.data()
        case("%s chosen, %s: %s" % (names[1], what, "taken" if want else "refused (E_MODE), nothing remembered"),
             (r, d["err"], d["want"]) == ((1, E_OK, 2 | PEND) if want else (0, E_MODE, 0)) and untouched(e))
    case("item availability: 0 (never greyed)", mk(fmt=ok(1)).call("og_avail") == 0)
    case("cond (the item's predicate): 1", mk(fmt=ok(1)).call("og_cond") == 1)
    # the report
    pack = lambda err, why, lv, fmt, t: err | why << 4 | lv[2] << 8 | lv[1] << 12 | lv[0] << 16 | fmt << 20 | t << 26 | 2 << 30
    e = mk(state=0, fmt=ok(1))
    e.call("og_get")
    e.call("og_commit", X.opts[1])
    d = e.data()
    case("report after %s was chosen: commits = 1 | option %d << 16, dbg = no error, every level still Off, no setting word against it, target 1, movie"
         % (names[1], X.opts[1]), d["commits"] == (1 | X.opts[1] << 16) and d["dbg"] == pack(0, 0, (0, 0, 0), 0, 1))
    # what the item shows when the camera cannot be looked at, and Sony's leaf cache
    e = mk(state=big, lib={"alloc": False})
    v = e.call("og_get")
    case("the getter's error is E_SETUP (7) when dmm_alloc is not found, it shows Off, and the choice is kept", e.data()["gerr"] == E_SETUP and v == 0 and e.data()["want"] == big + 1)
    e = mk(state=0, fmt=ok(1))
    e.mu.mem_write(cache_at, struct.pack("<I", 0x55))
    e.call("og_get")
    e.call("og_commit", X.opts[1])
    e.go(X.idle).go(MOVIE)
    case("not installed (inst 0): Sony's cache is left alone", cache(e) == 0x55)
    e = mk(state=0, fmt=ok(big))
    e.mu.mem_write(inst_at, struct.pack("<I", 1))
    e.mu.mem_write(cache_at, struct.pack("<I", 0x55))
    got = [cache(e)]
    for how, *arg in (("og_get",), ("og_commit", X.opts[big]), ("og_set", 0)):
        e.call(how, *arg)
        got.append(cache(e))
    e.mu.mem_write(cache_at, struct.pack("<I", 0x55))
    e.call("og_commit", A0 + n)
    got.append(cache(e))
    e.call("og_commit", X.opts[big])
    e.go(X.idle).go(MOVIE)
    got.append(cache(e))
    e.set(fmt=X.against(big)[-1][1]["fmt"])
    e.step("format")
    got.append(cache(e))
    case("installed: Sony's cached value follows the item (get Off: 0, %s chosen: %d, Off chosen: 0, a refused row: 0, %s chosen and through playback: %d, a "
         "setting against it and Sony's step: 0)" % (names[big], big, names[big], big), got == [0x55, 0, big, 0, 0, big, 0])


def live_fit_cases(X, mk, case, names, n, A0):
    """The setting words a gate of such a body needs, one by one: against it the row is refused; a gate in place goes Off before Sony's step
    opens the recorder anew, and is back, by itself, through playback once the settings take it again."""
    for t in range(1, n):
        e = mk(state=0, fmt=X.fmt_ok(t))
        base, rows = dict(e.settings), {}
        for what, st, bits in X.against(t):
            e.set(**dict(base, **st))
            k = len(e.calls)
            r, d = e.call("og_commit", X.opts[t]), e.data()
            quiet = not [c for c in e.calls[k:] if c[0] != "sony"]
            if bits:
                good = not e.takes(t) and r == 0 and (d["err"], d["dbg"] & 15, d["dbg"] >> 4 & 15, d["fmt"], d["want"]) == (E_FORMAT, E_FORMAT, bits & 15, bits, 0)
            else:
                good = e.takes(t) and r == 1 and d["err"] == 0 and d["want"] == t + 1 | PEND
                e.call("og_commit", A0)
                e.go(X.idle).go(MOVIE)                                          # Off again: nothing waits
                e.mu.mem_write(DATA + 4 * DATA_NAMES.index("want"), struct.pack("<I", 0))
            rows.setdefault(bits, []).append((what, good and quiet and e.levels() == ALL(0)))
        for bits, rs in sorted(rows.items()):
            shown = "; ".join(w for w, _ok in rs[:4]) + ("; ..." if len(rs) > 4 else "")
            case("fit: %s, %d settings %s (%s): %s%s" % (names[t], len(rs), "against it" if bits else "it takes", shown,
                 "refused, nothing opened or written, nothing remembered, the words that are against it (%#x) in the report" % bits if bits else "taken",
                 "".join(" [NOT: %s]" % w for w, good in rs if not good)), all(good for _w, good in rs))
        for what, st, _bits, kind in pick(X, t):
            e = mk(state=t)
            base = dict(e.settings)
            e.set(**st)
            r = e.call("og_commit", A0)
            case("fit: Off chosen with %s: taken (Off takes every setting)" % what, r == 1 and e.data()["want"] == 1 | PEND and e.go(X.idle).go(MOVIE).levels() == ALL(0))
            e = mk(state=t)
            e.set(**st)
            e.step(kind)
            a = [o[1:] for o in e.opened] == [(0, True)] and e.levels() == ALL(0) and e.data()["want"] == t + 1 and e.call("og_get") == 0
            e.set(**base)
            e.step(kind)
            b = e.levels() == ALL(0) and e.call("og_get") == 0
            e.go(X.idle).go(MOVIE)
            case("fit: %s in place in movie, then %s and Sony's %s step: Off before the recorder is opened anew; the settings back: still Off, nothing is "
                 "switched on in movie; through playback: %s again" % (names[t], what, kind, names[t]),
                 a and b and [o[1:] for o in e.opened] == [(0, True), (0, True), (t, True)] and e.call("og_get") == t and e.released() and e.only_sites_changed())
            e = mk(state=t, sysmode=X.idle)
            e.set(**st)
            e.go(MOVIE)
            a = e.levels() == ALL(0) and e.data()["want"] == t + 1
            e.set(**base)
            e.go(X.idle).go(MOVIE)
            case("fit: %s in place in playback, then %s and into movie: Off before Sony's step; the settings back, through playback: %s again" % (names[t], what, names[t]),
                 a and [o[1:] for o in e.opened] == [(0, True), (t, True)] and e.released() and e.only_sites_changed())


def live_wake_cases(X, mk, case, names, n, A0):
    """After the power switch on such a body: level 19 still holds the gate, the coprocessor has its own memory. In playback the item only
    looks; the way from playback into movie puts the gate whole again, in the kit's order; in movie, where nothing is switched on, what is
    left goes Off."""
    F, big = X.F, n - 1
    quiet = lambda e: not wrote(e.calls) and e.released() and e.only_sites_changed()
    seen = lambda e: tuple(e.data()[k] for k in ("fixed", "by", "why", "tries"))
    cps = lambda e: [c for c in wrote(e.calls) if c[0] == "xfer"]
    first = lambda k: next(s for s in range(n) if all(F.val[s][x] == F.val[k][x] for x in F.order if F.level[x] == L5))    # two rows with one sensor step: the first
    for k in range(1, n):
        e = mk(levels=HALF(k), sysmode=X.idle)
        v = [e.call("og_get") for _ in range(2)]
        a = v == [0, 0] and quiet(e) and e.data()["wake"] == 0
        e.go(MOVIE)
        case("wake: half of %s left, in playback: the item shows Off and writes nothing; into movie: %s again on every level, nothing of level 19 written"
             % (names[k], names[k]), a and e.opened == [("mode step", k, True)] and cps(e) and not [c for c in e.calls if c[0] == "pwrite"]
             and seen(e) == (1, BY_ENTER, E_OK, 0) and e.call("og_get") == k and e.released() and e.only_sites_changed())
        for what, lv in (("half", HALF(k)), ("levels 19 and 16", {L19: k, L16: k, L5: 0}), ("level 5", {L19: 0, L16: 0, L5: k}), ("levels 16 and 5", {L19: 0, L16: k, L5: k})):
            e = mk(levels=lv, want=k + 1)
            v, v2 = e.call("og_get"), e.call("og_get")
            case("wake: only %s of %s in place in movie: a look at the item puts everything Off; the choice is kept, and is back through playback" % (what, names[k]),
                 (v, v2) == (0, 0) and e.levels() == ALL(0) and seen(e) == (1, BY_GET, E_OK, 0) and e.data()["want"] == k + 1
                 and e.go(X.idle).go(MOVIE).levels() == ALL(k) and e.released() and e.only_sites_changed())
            e = mk(levels=lv, want=0)
            case("wake: the same with nothing chosen in the item (another tool's): a look shows %s and writes nothing" % names[first(lv[L5])],
                 e.call("og_get") == first(lv[L5]) and quiet(e) and e.levels() == lv)
        e = mk(levels=HALF(k), sony={"B_COND": 1, "B_AVAIL": 1})
        case("wake: half of %s in movie while Sony's greying item is greyed (recording): the getter writes nothing" % names[k],
             e.call("og_get") == 0 and e.levels() == HALF(k) and quiet(e) and e.data()["wake"] == 0)
    # a camera that does not take the writes: three tries, then the getter leaves it alone
    e = mk(levels=HALF(big))
    lib = next(x for x in F.order if x[0] == A_LM and F.val[0][x] != F.val[big][x])
    e.fail = {"lm_write": lib[1], "lm_persist": 1}
    res = []
    for _ in range(5):
        at = len(e.calls)
        e.call("og_get")
        res.append((e.data()["tries"], bool([c for c in e.calls[at:] if c[0] == "pwrite"])))
    case("wake: a write of libmpr.so that fails every time: three tries of the getter, then it only looks", res == [(1, True), (2, True), (3, True), (3, False), (3, False)] and e.released())
    e.fail = {}
    r = e.call("og_commit", X.opts[big])
    e.go(X.idle).go(MOVIE)
    case("wake: after that %s chosen again and the way through playback: every level %s, the tries at 0" % (names[big], names[big]),
         r == 1 and e.levels() == ALL(big) and e.data()["tries"] == 0 and e.data()["busy"] == 0)
    # the kit's last step does not take its bytes on the way into movie: everything back, in the reverse order, and Sony's step finds Off
    last = max(F.rank.values())
    side = {"pwrite": A_LM, "av": A_AV}
    rank = lambda c: next(F.rank[k] for k in F.order if (k[0] == side[c[0]] if c[0] in side else
                          k[0] not in side.values() and ((X.recs[k[0]] + k[1]) if REC_AREAS(k[0]) else k[1]) & ~63 == c[2]))
    key = next(k for k in F.order if F.rank[k] == last and k[0] == A_CP and F.val[0][k] != F.val[big][k])
    e = mk(state=0, want=big + 1 | PEND, sysmode=X.idle, fail={"cp_write_at": key[1], "cp_persist": 0})
    e.go(MOVIE)
    q = [rank(c) for c in wrote(e.calls)]
    cut = q.index(last)
    case("a write of the kit's last step (%s) fails once on the way into movie: every step before it put back, in the reverse order; Sony's step finds Off, the "
         "choice still waits" % F.step_order[last], e.opened == [("mode step", 0, True, 0)] and q[:cut] == sorted(q[:cut]) and set(q[:cut]) == set(range(last))
         and q[cut + 1:] == sorted(q[cut + 1:], reverse=True) and set(range(last)) <= set(q[cut + 1:]) and e.data()["why"] == E_WRITE
         and e.data()["want"] == big + 1 | PEND and e.released() and e.only_sites_changed())
    e.fail = {}
    e.go(X.idle).go(MOVIE)
    case("the next way through playback: %s" % names[big], e.opened[-1][:3] == ("mode step", big, True) and e.data()["want"] == big + 1 and e.call("og_get") == big)
    for what, lib, code in (("libmpr.so's symbol not found", {"lm": False}, E_LIBMPR), ("dmm_alloc not found", {"alloc": False}, E_SETUP)):
        e = mk(state=0, want=big + 1 | PEND, sysmode=X.idle, lib=lib).go(MOVIE)
        case("%s: into movie with Off, nothing written, the error (%d) in the report, released" % (what, code),
             e.opened == [("mode step", 0, True)] and not wrote(e.calls) and e.data()["why"] == code and e.released() and e.data()["want"] == big + 1 | PEND)


def live_left_cases(X, mk, case, names, n, A0):
    """The byte an earlier form of a step left behind (the body file's [[leftover]]) on such a body, where a choice is written on the way from
    playback into Movie: read as any state's, put back to the camera's own value on the first such way with a size chosen (new or in place), and left
    alone by a look and by Off that is in place already."""
    F, big = X.F, n - 1
    for key, left in X.left.items():
        own = F.val[0][key]
        tag = "the left-over byte at %#x is %#x" % (key[1], left)
        still = lambda e: not wrote(e.calls) and e.at(key) == left and e.released() and e.only_sites_changed()
        case("the byte at %#x holds the camera's own value (%d) in every state" % (key[1], own), all(F.val[k][key] == own for k in range(n)))
        for k in range(n):
            e = with_byte(mk(state=k, fmt=X.fmt_ok(k)), key, left)
            v = e.call("og_get")
            a = v == k and e.data()["gerr"] == 0 and e.levels() == ALL(k) and still(e)
            e.go(X.idle).go(MOVIE)
            case("%s, everything else %s: the item shows %s and writes nothing; through playback with nothing new chosen: %s stays, %s" % (
                 tag, names[k], names[k], names[k], "the byte is %d, by one write" % own if k else "nothing is written"),
                 a and e.opened == [("mode step", k, True)] and e.levels() == ALL(k) and e.released() and e.only_sites_changed()
                 and (len(wrote(e.calls)) == 1 and e.at(key) == own if k else still(e)))
            for t in range(n):
                if t == k:
                    continue
                e = with_byte(mk(state=k, fmt=X.fmt_ok(t)), key, left)
                r = e.call("og_commit", X.opts[t])
                a = r == 1 and e.data()["err"] == 0 and still(e)
                e.go(X.idle).go(MOVIE)
                case("%s: %s in place, %s chosen: the choice alone writes nothing; through playback: %s, and the byte is %d" % (tag, names[k], names[t], names[t], own),
                     a and e.opened == [("mode step", t, True)] and e.levels() == ALL(t) and e.at(key) == own and e.released() and e.only_sites_changed())
        for k in range(1, n):                                       # each start and each switch-on loads the saved byte with the stock tables
            e = with_byte(mk(levels=HALF(k), sysmode=X.idle), key, left)
            a = [e.call("og_get") for _ in range(2)] == [0, 0] and still(e)
            e.go(MOVIE)
            case("%s in the half state after the power switch, in playback: nothing is written; into movie: %s again, the byte is %d" % (tag, names[k], own),
                 a and e.opened == [("mode step", k, True)] and e.levels() == ALL(k) and e.at(key) == own and e.released() and e.only_sites_changed())
            e = with_byte(mk(levels=HALF(k), want=k + 1), key, left)
            v = e.call("og_get")
            case("%s in that state in movie: a look puts everything Off, the byte is %d" % (tag, own),
                 v == 0 and e.levels() == ALL(0) and e.at(key) == own and e.released() and e.only_sites_changed())
        last = [k for k in F.order if k[0] == A_CP and k != key and F.val[0][k] != F.val[big][k]][-1]
        e = with_byte(mk(state=0, want=big + 1 | PEND, sysmode=X.idle, fail={"cp_write_at": last[1], "cp_persist": 0}), key, left).go(MOVIE)
        case("%s and a later write of the choice fails: everything put back, the byte at the camera's own %d, and the choice still waits" % (tag, own),
             e.opened == [("mode step", 0, True, 0)] and e.data()["why"] == E_WRITE and e.data()["undo_failed"] == 0 and e.levels() == ALL(0) and e.at(key) == own
             and e.data()["want"] == big + 1 | PEND and e.released() and e.only_sites_changed())
        other = next(k for k in F.order if F.level[k] == F.level[key] and k != key and k[0] == A_CP and all(F.val[s][k] != 0x55 for s in range(n)))
        wrong = next(x for x in range(256) if x not in (left, own))
        for what, change in (("%s but another byte of its level is in no state's bytes" % tag, {key: left, other: 0x55}),
                             ("the byte at %#x is %d, neither %d nor %d" % (key[1], wrong, own, left), {key: wrong})):
            e = mk(state=0, want=big + 1 | PEND, sysmode=X.idle)
            for k, v in change.items():
                with_byte(e, k, v)
            e.go(MOVIE)
            case("%s: into movie as it is, nothing written, E_UNKNOWN in the report, the choice still waits" % what,
                 [o[0] for o in e.opened] == ["mode step"] and not wrote(e.calls) and all(e.at(k) == v for k, v in change.items()) and e.data()["why"] == E_UNKNOWN
                 and e.data()["want"] == big + 1 | PEND and e.released() and e.only_sites_changed())


def back_cases(X, mk, case, names, n, A0):
    """A body whose gates go in from the playback screen (menu.c FROM_PLAYBACK), the block as it goes on the card. A choice, made on stills or in
    movie, is remembered and shown and writes nothing. From stills movie is entered at Off. The gate goes in right after Sony's step from movie into
    playback, and movie is entered on it on the way back, where nothing is left to write. Going to a still mode takes it out."""
    F, big, plays = X.F, X.big, [m for m in X.modes if m > MOVIE]
    fill, stock = ({a: x[i] for a, *x in F.screen} for i in (1, 0))
    at_step = lambda e: [c[3] for c in e.calls if c[:2] == ("step", "mode")][-1]
    untouched = lambda e: not e.devmem() and not e.n("alloc") and not wrote(e.calls) and e.released()

    def after_only(e, k):                                                       # since call k: Sony's step first, then what the block writes
        new = e.calls[k:]
        i = next(j for j, c in enumerate(new) if c[0] == "step")
        return not wrote(new[:i]) and not [c for c in new[:i] if c[0] in ("openat", "alloc", "xfer")], bool(wrote(new[i:]))
    for was, s, t in ((w, s, t) for w in (STILLS, MOVIE) for s in range(n) for t in range(n)):
        play = plays[(s + t) % len(plays)]
        e = mk(state=s, sysmode=was, fmt=X.fmt_ok(t), screen="fill" if X.tall[s] else "stock")
        r, d = e.call("og_commit", X.opts[t]), e.data()
        a = r == 1 and d["err"] == 0 and d["commits"] == (1 | X.opts[t] << 16) and d["want"] == t + 1 | PEND and untouched(e) and e.levels() == ALL(s) \
            and e.call("og_get") == t and untouched(e)
        had = s
        if was == STILLS:
            e.go(MOVIE)
            a = a and at_step(e) == ALL(0) and e.levels() == ALL(0) and e.opened == [("mode step", 0, True)] and e.call("og_get") == t \
                and e.data()["want"] == (t + 1 | PEND if t else 1) and e.screen_words() == stock
            had = 0
        k = len(e.calls)
        e.go(play)
        quiet, put = after_only(e, k)
        b = quiet and put == (had != t) and at_step(e) == ALL(had) and e.levels() == ALL(t) and e.data()["want"] == t + 1 and e.call("og_get") == t and e.fresh() \
            and e.screen_words() == (fill if X.tall[t] else stock)
        k = len(e.calls)
        e.go(MOVIE)
        c = not wrote(e.calls[k:]) and e.opened[-1] == ("mode step", t, True) and len(e.opened) == 1 + (was == STILLS) and e.call("og_get") == t
        k = len(e.calls)
        e.go(STILLS)
        quiet, put = after_only(e, k)
        g = quiet and put == bool(t) and at_step(e) == ALL(t) and e.levels() == ALL(0) and e.fresh() and e.screen_words() == stock and e.data()["want"] == t + 1 and e.call("og_get") == 0
        case("back: %s in place %s, %s chosen: remembered and shown, nothing opened or written%s; into playback (mode %d): %s right after Sony's step, every level and the "
             "rear screen; back into movie: nothing to write, the recorder opens on it; to stills: Off after Sony's step, the choice kept"
             % (names[s], "on stills" if was == STILLS else "in movie", names[t], "; into movie: at Off, the choice still shown" if was == STILLS else "", play, names[t]),
             a and b and c and g and e.only_sites_changed() and e.released())
    # a choice changed before it went in; everything Sony does inside movie leaves a choice that waits alone
    e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big))
    e.call("og_commit", X.opts[big])
    e.call("og_commit", A0)
    e.go(PLAY).go(MOVIE)
    case("back: %s chosen in movie and then Off, before playback: nothing is written, Off stays" % names[big], not wrote(e.calls) and e.levels() == ALL(0) and e.data()["want"] == 1)
    e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big))
    e.call("og_commit", X.opts[big])
    e.go(MOVIE)
    for kind in X.steps[1:]:
        e.step(kind)
    case("back: %s chosen in movie: Sony's steps in movie and the one from movie into movie (a card is formatted) do not switch it on" % names[big], not wrote(e.calls)
         and e.levels() == ALL(0) and {o[1:] for o in e.opened} == {(0, True)} and e.data()["want"] == big + 1 | PEND and e.call("og_get") == big)
    # the rear screen after a choice that waited is as after one on stills on the other bodies, also when every byte of the size is there already
    a0 = next(a for a in stock if stock[a] != fill[a])
    other = {**stock, a0: bytes(x ^ 0x5A for x in stock[a0])}
    O.need(other[a0] != fill[a0], "the other screen state")
    name = lambda w: "3:2 fill" if w == fill else "the letterbox" if w == stock else "another feature's"      # noqa: E731
    for s, was, scr, t, to, want in ((0, STILLS, fill, 0, MOVIE, stock), (0, MOVIE, fill, 0, PLAY, stock), (0, STILLS, fill, big, MOVIE, stock), (big, MOVIE, stock, big, PLAY, fill),
                                     (0, STILLS, other, 0, MOVIE, other), (0, STILLS, other, big, MOVIE, other), (big, MOVIE, other, big, PLAY, other), (0, MOVIE, other, big, PLAY, other)):
        e = mk(state=s, sysmode=was, fmt=X.fmt_ok(big), screen=scr)
        e.call("og_commit", X.opts[t])
        a = e.screen_words() == scr and not wrote(e.calls)
        e.go(to)
        case("back: %s in place, the rear screen's words are %s, %s chosen %s: from there to the mode %d they are %s"
             % (names[s], name(scr), names[t], "on stills" if was == STILLS else "in movie", to, name(want) + (" still" if want == other else "")),
             a and e.screen_words() == want and e.levels() == ALL(0 if to == MOVIE else t) and e.data()["screen"] == (10 if want == other else 11) and e.only_sites_changed() and e.released())
    e = mk(state=big, sysmode=MOVIE, screen="stock").go(PLAY).go(MOVIE)
    case("back: %s in place and no choice waits: the rear screen's words are not touched, whatever they are" % names[big], e.screen_words() == stock and not wrote(e.calls)
         and e.data()["screen"] == 0)
    # refusals, and the report of a choice that is remembered
    for a in (A0 - 1, A0 + n, 200):
        e = mk(fmt=X.fmt_ok(1))
        case("back: an option number that is not a row (%d): refused (E_ALIAS), nothing remembered" % a, e.call("og_commit", a) == 0 and e.data()["err"] == E_ALIAS
             and e.data()["want"] == 0 and untouched(e))
    for mode in (m for m in (*X.modes, 9) if m not in (STILLS, MOVIE)):
        e = mk(state=0, sysmode=mode, fmt=X.fmt_ok(1))
        case("back: %s chosen in the mode %d: refused (E_MODE), nothing remembered" % (names[1], mode), e.call("og_commit", X.opts[1]) == 0 and e.data()["err"] == E_MODE
             and e.data()["want"] == 0 and untouched(e))
    for c in X.rfr_n:
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(1), sony={"B_COND": 0, c + "_COND": 1, c + "_AVAIL": 1})
        r1 = e.call("og_commit", X.opts[1]), e.data()["err"], e.data()["want"]
        e2 = mk(state=0, fmt=X.fmt_ok(1), sony={"B_COND": 0, c + "_COND": 1, c + "_AVAIL": 1})
        case("back: Sony's greying item %s listed and greyed (recording): in movie a choice is refused (E_MODE), on stills it is taken" % c, r1 == (0, E_MODE, 0) and untouched(e)
             and e2.call("og_commit", X.opts[1]) == 1 and e2.data()["want"] == 2 | PEND)
    for mode in (STILLS, MOVIE):
        e = mk(state=0, sysmode=mode, fmt=X.fmt_ok(1))
        e.call("og_get")
        e.call("og_commit", X.opts[1])
        case("back: the report after %s was chosen %s: no error, every level still Off, target 1" % (names[1], "on stills" if mode == STILLS else "in movie"),
             e.data()["dbg"] == (e.data()["fmt"] & 0x3F) << 20 | 1 << 26 | (mode - 1) << 30)


def back_ways_cases(X, mk, case, names, n):
    """Every step of Sony's between the modes from every situation there is: the mode, what is in place, whether the choice still waits, how playback was
    entered. The situations are found by walking on from the first two (a gate chosen on stills, in movie), each by its shortest way; the camera
    starts up (1) only out of its sleep (0). `after` says in plain terms what a step must leave."""
    into = {k: v for k, v in {0: "asleep", 1: "starting up", 2: "stills", 3: "movie", 4: "playback of stills", 5: "playback of clips", 6: "the thumbnails"}.items() if k in X.modes}
    none, whole, half = "Off", "whole", "half"

    def after(s, to):                                                          # (mode, in place, the choice waits, playback came from movie)
        mode, place, waits, came = s
        if to == MOVIE:
            place = place if mode == MOVIE else whole if mode > MOVIE and came else none
        elif mode == MOVIE and to > MOVIE:
            place = whole
        elif mode > STILLS and to == STILLS:
            place = none
        elif to == 0 and place == whole:
            place = half
        return to, place, waits and place != whole, to >= MOVIE and (mode == MOVIE or came)

    def walk(k, way):
        e = mk(state=0, sysmode=way[0], fmt=X.fmt_ok(k))
        e.call("og_commit", X.opts[k])
        for to in way[1:]:
            e.sleep() if to == 0 else e.go(to)
        return e
    for k in range(1, n):
        ways = {(m, none, True, False): (m,) for m in (STILLS, MOVIE)}
        todo, bad, steps, opened = list(ways), {}, 0, 0
        while todo:
            s = todo.pop(0)
            for to in into:
                if to == s[0] != MOVIE or to == 1 and s[0] != 0:
                    continue
                e = walk(k, ways[s])
                calls, m = len(e.calls), len(e.opened)
                e.sleep() if to == 0 else e.go(to)
                new = after(s, to)
                lv, d, moved = e.levels(), e.data(), bool(wrote(e.calls[calls:]))
                place = {none: ALL(0), whole: ALL(k), half: HALF(k)}
                looks = (MOVIE in (s[0], to) and 0 not in (to,) and to != 1) or (s[0] > STILLS and to == STILLS)
                ok = lv == place[new[1]] and d["want"] == (k + 1 | PEND if new[2] else k + 1) and d["came"] == new[3] and e.released() and e.only_sites_changed() \
                    and e.opened[m:] == ([("mode step", k if new[1] == whole else 0, True)] if to == MOVIE else []) and d["why"] == 0 \
                    and moved == (to != 0 and new[1] != s[1]) and bool([c for c in e.calls[calls:] if c[0] == "openat"]) == looks \
                    and (to != STILLS or e.levels()[L5] == 0)
                steps, opened = steps + 1, opened + (to == MOVIE and new[1] == whole)
                if not ok:
                    bad.setdefault("%s, %s in place%s%s, to %s" % (into[s[0]], s[1], ", the choice waits" if s[2] else "", ", playback from movie" if s[3] and s[0] > MOVIE else "", into[to]), ways[s])
                if new not in ways:
                    ways[new] = ways[s] + (to,)
                    todo.append(new)
        case("back: %s chosen: every step of Sony's between the modes from each of the %d situations there are (%d steps): movie is entered with it in place only from a playback "
             "that was entered from movie (%d of them) or from movie itself, at Off on every other way; no still mode ever has it; nothing is written that is right already%s"
             % (names[k], len(ways), steps, opened, "".join(" [NOT: %s (%s)]" % x for x in bad.items())), not bad and len(ways) >= 12 and opened >= 3)
        # both ways of the way in, with a look at the item in every mode on the way
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(k))
        e.call("og_commit", X.opts[k])
        seen = [e.call("og_get")]
        for to in (PLAY, MOVIE, STILLS, MOVIE, PLAY, MOVIE, PLAY, STILLS, PLAY, MOVIE, PLAY, MOVIE):
            seen.append(e.go(to).call("og_get"))
        case("back: %s chosen in movie, the item looked at in every mode: it says what is in place, but for a choice that still waits" % names[k],
             seen == [k, k, k, 0, 0, k, k, k, 0, 0, 0, k, k] and [o[1] for o in e.opened] == [k, 0, k, 0, k] and all(o[2] for o in e.opened) and e.data()["want"] == k + 1)
    # nothing chosen in the item, or Off: Sony's steps are Sony's alone
    steps = [("mode", w, x) for w in X.modes for x in X.modes] + [(q, w, None) for q in X.steps if q != "mode" for w in X.modes]
    for want, state, what in ((0, X.big, "nothing chosen in the item since the battery was put in, another tool's %s in place" % names[X.big]), (1, 0, "Off chosen and in place"),
                              (0, 0, "nothing chosen, Off in place")):
        e, bad = mk(state=state, want=want), []
        for kind, was, to in steps:
            e.be(was)
            if to is not None:
                e.ask(to)
            x = len(e.calls)
            e.step(kind, to)
            if [c for c in e.calls[x:] if c[0] in ("openat", "alloc", "xfer", "pwrite", "code", "dlsym")]:
                bad.append((kind, was, to))
        case("back: %s: none of Sony's %d steps between the modes and in them makes the block look at the camera" % (what, len(steps)), not bad and e.data()["wake"] == 0)
    e = mk(state=X.big, want=0)
    v = [e.call("og_get"), e.go(MOVIE).call("og_get"), e.go(PLAY).call("og_get"), e.go(STILLS).call("og_get")]
    case("back: another tool's %s, nothing chosen in the item: the item shows it in every mode and leaves it alone" % names[X.big], v == [X.big] * 4 and not wrote(e.calls)
         and e.levels() == ALL(X.big) and e.released())


def back_fit_cases(X, mk, case, names, n, A0):
    """The settings a gate depends on, with this way in: a row they do not take is refused in both modes; a gate goes in, stays and comes back only while they
    take it, wherever they change."""
    for t in range(1, n):
        for mode in (STILLS, MOVIE):
            e = mk(state=0, sysmode=mode, fmt=X.fmt_ok(t))
            base, rows = dict(e.settings), {}
            for what, st, bits in X.against(t):
                st = {q: v for q, v in st.items() if q != "exposure" or mode == MOVIE or not bits}
                if not st:
                    continue
                e.set(**dict(base, **st))
                k = len(e.calls)
                r, d = e.call("og_commit", X.opts[t]), e.data()
                new = [c for c in e.calls[k:] if c[0] != "sony"]
                quiet = not new or X.sony.detour and mode == MOVIE and r == 1 and [c[:2] for c in new] == [("ask", X.sony.neutral)]   # (THE DETOUR)
                if not e.takes(t):
                    good = r == 0 and (d["err"], d["want"]) == (E_FORMAT, 0)
                else:
                    good = r == 1 and d["err"] == 0 and d["want"] == t + 1 | PEND
                    e.mu.mem_write(DATA + 4 * DATA_NAMES.index("want"), struct.pack("<I", 0))
                rows.setdefault(bool(bits), []).append((what, good and quiet and e.levels() == ALL(0)))
            case("back: %s chosen %s with each of %d settings against it and %d beside them: refused, or remembered; nothing opened or written%s"
                 % (names[t], "on stills" if mode == STILLS else "in movie", len(rows[True]), len(rows[False]), "".join(" [NOT: %s]" % w for rs in rows.values() for w, ok in rs if not ok)),
                 all(ok for rs in rows.values() for _w, ok in rs))
        for what, st, _bits, kind in pick(X, t):
            on = lambda e: e.go(PLAY).go(MOVIE)
            e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(t))
            base = dict(e.settings)
            e.call("og_commit", X.opts[t])
            on(e)
            e.set(**st)
            e.step(kind)
            a = [o[1:] for o in e.opened] == [(t, True), (0, True)] and e.levels() == ALL(0) and e.data()["want"] == t + 1 and e.call("og_get") == 0
            on(e)
            b = e.opened[-1][1:] == (0, True) and e.levels() == ALL(0)
            e.set(**base)
            e.step(kind)
            c = e.levels() == ALL(0) and e.opened[-1][1:] == (0, True)
            on(e)
            case("back: %s in place in movie, then %s: Off before Sony opens the recorder anew, and it stays Off through playback; the settings back: nothing is switched on in "
                 "movie; through playback: %s again" % (names[t], what, names[t]), a and b and c and e.opened[-1][1:] == (t, True) and e.released() and e.only_sites_changed())
            e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(t))
            e.call("og_commit", X.opts[t])
            e.go(PLAY)
            a = e.levels() == ALL(t)
            e.set(**st)
            e.go(MOVIE)
            b = [o[1:] for o in e.opened] == [(0, True)] and e.levels() == ALL(0) and e.data()["want"] & 0xFF == t + 1
            e.go(PLAY)
            c = e.levels() == ALL(0)
            e.set(**base)
            e.go(MOVIE)
            case("back: %s in place in playback, then %s there: Off before Sony's step into movie; back in playback the settings right again: %s before that step"
                 % (names[t], what, names[t]), a and b and c and e.opened[-1][1:] == (t, True) and e.released() and e.only_sites_changed())


def back_wake_cases(X, mk, case, names, n):
    """After the power switch on such a body: level 19 still holds the gate, the coprocessor has its own memory. A still mode takes the rest out, by a look at the item
    or before movie; movie at the start takes it out on the main processor's side; from movie through playback it is whole again."""
    F = X.F
    seen = lambda e: tuple(e.data()[k] for k in ("fixed", "by", "why", "tries"))
    cps = lambda calls: [c for c in wrote(calls) if c[0] == "xfer"]
    for k in range(1, n):
        def round_(e):                                                          # movie, playback, movie: the gate is back
            m = len(e.opened)
            e.go(PLAY)
            a = e.levels() == ALL(k) and e.fresh()
            e.go(MOVIE)
            return a and [o[1:] for o in e.opened[m:]] == [(k, True)] and e.call("og_get") == k and e.data()["want"] == k + 1 and e.released() and e.only_sites_changed()
        e = mk(levels=HALF(k), dmm=False)
        v = [e.call("og_get") for _ in range(2)]
        a = v == [0, 0] and e.levels() == ALL(0) and not cps(e.calls) and seen(e) == (1, BY_GET, E_OK, 0) and e.data()["want"] == k + 1
        x = len(e.calls)
        e.go(MOVIE)
        case("back: half of %s left on stills: a look at the item takes it out, on the main processor's side alone, and shows Off; into movie: Off, nothing to write; through "
             "playback: %s again" % (names[k], names[k]), a and not wrote(e.calls[x:]) and e.opened == [("mode step", 0, True)] and round_(e))
        for want, what in ((k + 1, "chosen"), (k + 1 | PEND, "chosen, and the choice still waits")):
            e = mk(levels=HALF(k), dmm=False, want=want)
            v = e.call("og_get") if want & PEND else None                       # a choice that waits is shown without a look at the camera
            a = want == k + 1 or v == k and e.levels() == HALF(k) and not e.devmem()
            e.go(MOVIE)
            case("back: half of %s left on stills (%s), straight into movie: Off before Sony's step; through playback: %s again" % (names[k], what, names[k]),
                 a and e.opened == [("mode step", 0, True)] and e.data()["want"] == want and round_(e))
        for mode, what in ((0, "asleep"), (1, "starting up")):
            e = mk(levels=HALF(k), dmm=False, sysmode=mode).go(MOVIE)
            a = e.opened == [("mode step", 0, True)] and not e.n("alloc") and not e.n("xfer") and e.data()["want"] == k + 1 and e.call("og_get") == 0
            case("back: from the mode %d (%s) into movie, level 19 still %s: Off on the main processor's side, the coprocessor not asked for anything; through playback: %s again"
                 % (mode, what, names[k], names[k]), a and round_(e))
        res = []
        for m in range(1, 7):                                                   # some levels Off, some not, met on each way
            lv = {l: k * (m >> i & 1) for i, l in enumerate(L)}
            e = mk(levels=lv, want=k + 1)
            res.append(e.call("og_get") == 0 and e.levels() == ALL(0) and round_(e.go(MOVIE)))
            e = mk(levels=lv, want=k + 1).go(MOVIE)
            res.append(e.opened == [("mode step", 0, True)] and round_(e))
            e = mk(levels=lv, want=k + 1, sysmode=MOVIE)
            res.append(e.call("og_get") == 0 and e.levels() == ALL(0) and round_(e))
            e = mk(levels=lv, want=k + 1, sysmode=MOVIE)
            res.append(round_(e))
            e = mk(levels=lv, want=k + 1, sysmode=PLAY).go(MOVIE)
            res.append(e.opened == [("mode step", 0, True)] and round_(e))
            e = mk(levels=lv, want=k + 1, sysmode=PLAY).go(STILLS)
            res.append(e.levels() == ALL(0) and round_(e.go(MOVIE)))
        case("back: %s on some levels and Off on others (all 6 mixtures), met by a look on stills, a look in movie, from stills into movie, from movie into playback, from a playback "
             "that did not come from movie into movie, and from there to stills: Off, or whole where it goes in" % names[k], all(res))
        e = mk(state=k, sysmode=MOVIE)
        e.sleep().wake(STILLS)
        a = e.call("og_get") == 0
        e.go(MOVIE)
        b = [o[1:] for o in e.opened] == [(0, True)] and round_(e)
        e.sleep().wake(MOVIE)
        case("back: %s in movie, the power switch off and on, the dial on stills, then on MOVIE: Off each time, and %s again through playback each time" % (names[k], names[k]),
             a and b and e.opened[-1][1:] == (0, True) and round_(e))
        for key, left in X.left.items():                                       # the byte an earlier form of a step left behind (menu.c left_ok)
            own = F.val[0][key]
            e = with_byte(mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(k)), key, left)
            a = e.call("og_get") == 0 and not wrote(e.calls)
            e.call("og_commit", X.opts[k])
            a = a and not wrote(e.calls) and e.at(key) == left
            case("back: the left-over byte at %#x is %#x, %s chosen: the choice alone writes nothing; through playback: %s, and the byte is %d" % (key[1], left, names[k], names[k], own),
                 a and round_(e) and e.at(key) == own)
            e.call("og_commit", X.opts[0])
            e.go(PLAY).go(MOVIE)
            a = e.levels() == ALL(0) and e.at(key) == own and e.opened[-1][1:] == (0, True) and e.data()["want"] == 1 and e.only_sites_changed() and e.released()
            f = with_byte(mk(state=0, sysmode=MOVIE), key, left)
            f.call("og_commit", X.opts[0])
            b = not wrote(f.calls) and f.at(key) == left
            f.go(PLAY)
            case("back: then Off chosen and through playback once more: Off, the byte is still %d; and with the byte at %#x Off alone chosen, through playback: Off, and the byte is %d"
                 % (own, left, own), a and b and f.levels() == ALL(0) and f.at(key) == own and f.only_sites_changed() and f.released())


def back_fail_cases(X, mk, case, names, n):
    """Whatever fails on such a body: Sony's step runs; on the way in the gate is then not there, and movie has Off, or the gate when the second look put it; on the way out the
    main processor's side, whose tables the recorder reads, is Off whenever it can be written. The choice is kept."""
    F, big = X.F, X.big
    at = lambda lv, area=None: next(k for k in F.order if F.level[k] == lv and (area is None or k[0] == area) and F.val[0][k] != F.val[big][k])
    odd = lambda key: next(v for v in range(256) if all(F.val[s][key] != v for s in range(n)) and X.left.get(key) != v)
    five, sixteen, lib = at(L5), at(L16, A_CP), at(L19, A_LM)
    addr = lambda key: X.recs[key[0]] + key[1] if REC_AREAS(key[0]) else key[1]
    cp_guard = next(x for x in sorted(F.guards) if x[0] == A_CP)
    side_guard = next((x for x in sorted(F.guards) if x[0] in (A_LM, A_AV)), None)
    wrong = lambda key, v: lambda e: with_byte(e, key, v)
    gone = lambda e: e.cp.write(X.ids, struct.pack("<%dI" % len(MODES), *range(0x900, 0x900 + len(MODES)))) or setattr(e, "start", e.snapshot())
    spoil = lambda e: e.mu.mem_write(KONST, bytes([X.konst[0] ^ 1]))
    ways = (("a byte of level 5 in no state's bytes", {}, wrong(five, odd(five)), None, E_UNKNOWN),
            ("a byte of level 19 in no state's bytes", {}, wrong(lib, odd(lib)), None, E_UNKNOWN),
            ("a guard of the coprocessor's side not as in the file", {}, wrong(cp_guard, F.guards[cp_guard] ^ 1), None, E_GUARD),
            *([("a guard of the main processor's side not as in the file", {}, wrong(side_guard, F.guards[side_guard] ^ 1), None, E_GUARD)] if side_guard else []),
            ("the stored record not found", {}, gone, None, E_RECORD),
            ("one wrong byte in the block's own tables", {}, spoil, None, E_TABLES),
            ("no transfer buffer to be had", dict(fail={"alloc": 1}), None, None, E_SETUP),
            ("libmpr.so's symbol not found", dict(lib={"lm": False}), None, None, E_LIBMPR),
            ("a write of level 5 that fails once", dict(fail={"cp_write_at": addr(five)}), None, 1, E_WRITE),
            ("a write of level 5 that fails every time", dict(fail={"cp_write_at": addr(five), "cp_persist": 1}), None, None, E_UNDO),
            ("a write of level 16 that fails once", dict(fail={"cp_write_at": addr(sixteen)}), None, 1, E_WRITE),
            ("a write of level 16 that fails every time", dict(fail={"cp_write_at": addr(sixteen), "cp_persist": 1}), None, None, E_UNDO),
            ("a write of libmpr.so that fails once", dict(fail={"lm_write": lib[1]}), None, 1, E_WRITE),
            ("a write of libmpr.so that fails every time", dict(fail={"lm_write": lib[1], "lm_persist": 1}), None, None, E_UNDO),
            ("/proc/self/mem cannot be opened", dict(fail={"open": "/proc/self/mem"}), None, None, E_MEM))
    for what, kw, change, once, why in ways:
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big), **kw)
        e.call("og_commit", X.opts[big])
        if change:
            change(e)
        held = lambda: ([e.at(x) for x in F.order], e.screen_words(), e.only_sites_changed(), e.fresh())      # noqa: E731  (the buffer's words may be in already)
        was = held()
        e.go(PLAY)
        d = e.data()
        a = d["why"] == why and d["want"] == big + 1 | PEND and held() == was and was[2:] == (True, True) and e.levels()[L19] in (0, None)
        e.go(MOVIE)
        case("back: %s chosen, from movie into playback, %s: everything as it was, the error (%d) in the report, the choice still waits; back into movie: %s"
             % (names[big], what, why, "the gate, put in before Sony's step" if once else "nothing of it"),
             a and len(e.opened) == 1 and (e.opened[0][:3] == ("mode step", big, True) and e.levels() == ALL(big) and e.data()["want"] == big + 1 if once else
                                           e.levels()[L19] in (0, None) and e.data()["want"] == big + 1 | PEND) and e.released() and e.only_sites_changed())
        if why in (E_TABLES, E_LIBMPR) or change and what.startswith("a byte of level 19"):
            continue
        for start, to in ((MOVIE, STILLS), (STILLS, MOVIE), (PLAY, MOVIE), (PLAY, STILLS)):       # out again: the gate in place, one thing fails
            e = mk(state=big, sysmode=start, **kw)
            if change:
                change(e)
            e.go(to)
            lv = e.levels()
            side = lv[L19] == 0 if "main processor" not in what and "libmpr.so that fails every" not in what and "/proc" not in what else lv[L19] == big
            case("back: %s in place, from the mode %d to %d, %s: Sony's step runs, level 19 is %s, the error in the report, the choice kept"
                 % (names[big], start, to, what, "Off" if lv[L19] == 0 else "left as it was"),
                 side and (not once or lv == ALL(0)) and e.data()["why"] == why and e.released() and e.only_sites_changed()
                 and e.data()["want"] == big + 1 and len(e.opened) == (to == MOVIE))
    if X.has_dmm:                                                               # the raw write buffer's words can not be put while the buffer is divided
        words = lambda e: [e.cp.read(a, 4) for a, _s, _c in X.dmm_h["sites"]]
        old, new = [s for _a, s, _c in X.dmm_h["sites"]], [c for _a, _s, c in X.dmm_h["sites"]]
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big), dmm=False, fail={"held": 1})
        e.call("og_commit", X.opts[big])
        e.go(PLAY)
        a = not wrote(e.calls) and words(e) == old and e.data()["why"] == E_DMM and e.data()["want"] == big + 1 | PEND and e.levels() == ALL(0)
        e.go(MOVIE)
        b = e.opened == [("mode step", 0, True, 0)] and not wrote(e.calls) and words(e) == old
        case("back: the raw write buffer still divided in playback and on the way back: nothing is written, movie has Off, E_DMM in the report, the choice still waits", a and b)
        e.fail = {}
        e.go(PLAY).go(MOVIE)
        case("back: the next time it is given back: the words first, then %s" % names[big], words(e) == new and e.opened[-1][1:3] == (big, True) and e.data()["want"] == big + 1
             and e.released() and e.only_sites_changed())
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big), dmm=False, fail={"held": 1})
        e.call("og_commit", X.opts[big])
        e.go(PLAY)
        a = not wrote(e.calls)
        e.not_ours(lambda: e.dmm_model("merged"))                                # given back while playback is open
        e.go(MOVIE)
        case("back: the buffer is given back a moment later, while playback is open: %s goes in before Sony's step into movie, the words first" % names[big],
             a and words(e) == new and e.opened[-1][1:3] == (big, True) and e.levels() == ALL(big) and e.released() and e.only_sites_changed())
    # one thread at a time
    held = struct.pack("<I", 1)

    def other(e):
        e.mu.mem_write(BUSY, held)
        return e
    e = other(mk(state=0, fmt=X.fmt_ok(big), fail={"free_after": 3}))
    r = e.call("og_commit", X.opts[big])
    case("back: a choice on stills while another thread works on the camera: it waits (3 times 5 ms here) and is then remembered", r == 1 and e.naps == 3 and not wrote(e.calls)
         and e.data()["want"] == big + 1 | PEND)
    for start, to, stays in ((MOVIE, PLAY, 0), (STILLS, MOVIE, big), (MOVIE, STILLS, big)):
        e = other(mk(state=0 if to == PLAY else big, want=big + 1 | (PEND if to == PLAY else 0), sysmode=start, fmt=X.fmt_ok(big), fail={"free_after": 5}))
        e.go(to)
        a = e.naps == 5 and e.levels() == ALL(big if to == PLAY else 0) and e.data()["busy"] == 0
        e = other(mk(state=0 if to == PLAY else big, want=big + 1 | (PEND if to == PLAY else 0), sysmode=start, fmt=X.fmt_ok(big)))
        e.go(to)
        d = e.data()
        case("back: from the mode %d to %d while another thread works on the camera: the block waits for it (5 times here); one that never ends: after %d times 5 ms the camera is "
             "left as it is, E_BUSY in the report" % (start, to, PATIENCE), a and e.naps == PATIENCE and not e.devmem() and d["why"] == E_BUSY and d["busy"] == 1 and e.levels() == ALL(stays))


def player_cases(X, case):
    """The step that changes the player's instructions on a body whose gates go in while the player may run (the body file's [player]), in the camera's own av-cam.bin: from where
    one more picture turn counts as missed to where the player goes on or gives up on the clip."""
    p, F = X.body["player"], X.F
    rank = F.step_order.index(p["step"])
    k = next(s for s in range(len(F.states)) if any(F.rank[q] == rank and F.val[s][q] != F.stock[q] for q in F.order))
    keys = [q for q in F.order if q[0] == A_CODE and F.rank[q] == rank and F.val[k][q] != F.stock[q]]
    words = sorted({a & ~3 for _area, a in keys})
    new = {w: bytes(F.val[k].get((A_CODE, w + i), X.avcam[w + i]) for i in range(4)) for w in words}
    lo, hi = p["enter"] & ~0xFFF, (max(p["go_on"], p["too_many"], *words) + 0x1000) & ~0xFFF
    O.need(p["enter"] <= min(words) and max(words) < min(p["go_on"], p["too_many"]) and hi - lo == 0x1000, "[player]: the step's instructions lie between enter and both ways on")
    OBJ, FRAME, size = 0x50000000, 0x51000000, p["limit"] + 4
    mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
    mu.mem_map(0x40000000 + lo, 0x1000)
    mu.mem_map(OBJ, (size + 0xFFF) & ~0xFFF)
    mu.mem_map(FRAME, 0x2000)
    seen = []
    mu.hook_add(U.UC_HOOK_MEM_READ | U.UC_HOOK_MEM_WRITE, lambda u, access, at, n, value, _: seen.append((access == U.UC_MEM_WRITE, at, n)))
    sp, x29 = FRAME + 0x800, FRAME + 0x1000
    reg = lambda n, v: mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % n), v)
    runs, bad, says = 0, [], {False: set(), True: set()}
    for mix in range(1 << len(words)):
        page = bytearray(X.avcam[lo:hi])
        for i, w in enumerate(words):
            if mix >> i & 1:
                page[w - lo:w - lo + 4] = new[w]
        mu.mem_write(0x40000000 + lo, bytes(page))
        mu.ctl_remove_cache(0x40000000 + lo, 0x40000000 + hi)
        for limit in (0, 3):
            for height in (1080, 2160, 2560, 3072, 4320):
                for count in (0, 1, 2, 3, 4, 5, 0xFFFFFFFE):
                    for rest, w10 in ((b"\0", 0), (b"\x30\x4A\xBF\x00\x80\xFF\xFF\xFF", 0xFFFFFFFF), (b"\xFF", 0x12345678)):
                        mu.mem_write(OBJ, (rest * (size // len(rest) + 1))[:size])
                        mu.mem_write(OBJ + p["count"], struct.pack("<I", count))
                        mu.mem_write(OBJ + p["limit"], struct.pack("<I", limit))
                        mu.mem_write(FRAME, bytes(0x2000))                       # (the turn's own answer, on the stack: nothing done)
                        mu.mem_write(x29 - p["height_below"], struct.pack("<H", height))
                        for r in range(29):
                            reg(r, 0xDEAD0000 + r)
                        reg(8, 1)                                               # a clip plays
                        reg(10, w10)                                            # what the call before left there
                        reg(20, OBJ)
                        reg(29, x29)
                        mu.reg_write(A.UC_ARM64_REG_SP, sp)
                        seen.clear()
                        end = {0x40000000 + p["go_on"]: False, 0x40000000 + p["too_many"]: True}
                        mu.ctl_exits_enabled(True)
                        mu.ctl_set_exits(list(end))
                        mu.emu_start(0x40000000 + p["enter"], 0, count=64)
                        said = end.get(mu.reg_read(A.UC_ARM64_REG_PC))
                        now = (count + 1) & 0xFFFFFFFF
                        fine = said is not None and all((OBJ <= at and at + n <= OBJ + size) or (sp <= at and at + n <= x29) for _w, at, n in seen) \
                            and [(at, n) for w, at, n in seen if w] == [(OBJ + p["count"], 4)] and struct.unpack("<I", mu.mem_read(OBJ + p["count"], 4))[0] == now
                        if mix in (0, (1 << len(words)) - 1):                    # whole: Sony's limit, and one turn more for a clip of 4,096 rows or more
                            fine = fine and said == (now > limit + (height >> 12 if mix else 0))
                            says[bool(mix)].add(said)
                        runs += 1
                        if not fine:
                            bad.append("mixture %d, limit %d, height %d, count %#x" % (mix, limit, height, count))
    case("back: the player's %d instructions that %s changes (%s): each of the %d mixtures of old and new ones, %d runs in the camera's own player: it reads only its own "
         "object, its stack and the clip's height, writes only the count, and takes one of its two ways on; whole, the limit is Sony's, or with %s one turn more for a clip labelled 4,096 rows or higher%s"
         % (len(words), p["step"], ", ".join("%#x" % w for w in words), 1 << len(words), runs, names_of(X, k), "".join(" [NOT: %s]" % b for b in bad[:5])),
         not bad and says == {False: {False, True}, True: {False, True}})


def detour_cases(X, mk, case, names, n, A0):
    """Local addition (FX3 Patch Kit): menu.c THE DETOUR. A choice in Movie takes the camera out of it and back through Sony's option NEUTRAL."""
    NEU, big = X.sony.neutral, X.big
    asks = lambda e: [c[1] for c in e.calls if c[0] == "ask"]
    stage = lambda e: struct.unpack("<I", e.mu.mem_read(STAGE, 4))[0]
    stock, fill = ({a: x[i] for a, *x in X.F.screen} for i in (0, 1))

    def chosen(s, t, **kw):
        e = mk(state=s, sysmode=MOVIE, fmt=X.fmt_ok(t or s), screen="fill" if X.tall[s] else "stock", **kw)
        r = e.call("og_commit", X.opts[t])
        return e, r
    for s, t in ((s, t) for s in range(n) for t in range(n) if s or t):
        e, r = chosen(s, t)
        a = r == 1 and asks(e) == [NEU] and not wrote(e.calls) and e.levels() == ALL(s) and stage(e) == 1 and e.call("og_get") == t
        k = len(e.calls)
        e.run_one()
        new = e.calls[k:]
        i = next(j for j, c in enumerate(new) if c[0] == "step")
        j = next(j for j, c in enumerate(new) if c[0] == "ask")
        b = not [c for c in new[:i] if c[0] in ("openat", "xfer", "pwrite")] and bool(wrote(new[i:j])) == (s != t) and not wrote(new[j:]) and e.levels() == ALL(t) \
            and not e.opened and asks(e) == [NEU, 0] and stage(e) == 2 and e.screen_words() == (fill if X.tall[t] else stock)
        k = len(e.calls)
        e.run_one()
        c = not wrote(e.calls[k:]) and e.opened == [("mode step", t, True)] and not e.queue and stage(e) == 0 and e.options() == (0, 0) and e.call("og_get") == t \
            and e.data()["want"] == t + 1 and e.data()["why"] == 0
        case("detour: %s in place in movie, %s chosen: NEUTRAL asked for, nothing written; the state goes in right after Sony's step, then NONE is asked for; the recorder "
             "opens on it, once; no mode is left" % (names[s], names[t]), a and b and c and e.fresh() and e.only_sites_changed() and e.released())
    # the title and the log of the choices
    log = lambda e, k: struct.unpack("<I", e.mu.mem_read(STAGE - 0x20 + 4 * k, 4))[0]
    for s, t in ((s, t) for s in range(n) for t in range(n) if s or t):
        e = mk(state=s, sysmode=MOVIE, fmt=X.fmt_ok(t or s), screen="fill" if X.tall[s] else "stock").listed()
        e.call("og_commit", X.opts[t])
        told = [e.title()]
        e.call("og_get")
        told.append(e.title())
        for _ in range(2):
            e.run_one()
            told.append(e.title())
            e.call("og_get")
            told.append(e.title())
        case("detour: %s in place in movie, %s chosen: the title is the item's name all the way; the choice is in the log" % (names[s], names[t]),
             told == [0] * 6 and log(e, 1) == 1 << 31 | 1 << 30 | 1 << 27 | MOVIE << 15 | MOVIE << 12 | s << 8 | t and not log(e, 0) and not log(e, 2))
    e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big)).listed()
    e.option(NEU, 0)
    e.call("og_commit", X.opts[big])
    case("detour: a choice the camera can not go out for by itself: the title says where to go, and the log why",
         e.title() == 1 and log(e, 1) == 1 << 31 | 1 << 30 | min(NEU, 7) << 18 | MOVIE << 15 | MOVIE << 12 | big)
    for t, mode, mode_in, asked, now, what in ((0, MOVIE, MOVIE, 0, 0, "Off chosen with Off in place"), (big, STILLS, STILLS, 0, 0, "on stills"),
                                               (big, MOVIE, STILLS, 0, 0, "on the way from stills into movie"), (big, STILLS, MOVIE, 0, 0, "on the way from movie to stills"),
                                               (big, MOVIE, MOVIE, NEU, 0, "while a screen of Sony's asks for NEUTRAL"), (big, MOVIE, MOVIE, 0, NEU, "while NEUTRAL ends"),
                                               (big, MOVIE, MOVIE, 1, 1, "while a card is formatted")):
        e = mk(state=0, sysmode=mode, mode_in=mode_in, fmt=X.fmt_ok(big))
        e.option(asked, now)
        r = e.call("og_commit", X.opts[t])
        case("detour: %s: remembered, no detour" % what, r == 1 and not asks(e) and stage(e) == 0 and not wrote(e.calls) and e.data()["want"] == t + 1 | PEND)
    for c in X.rfr_n:
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(big), sony={"B_COND": 0, c + "_COND": 1, c + "_AVAIL": 1})
        case("detour: Sony's greying item %s greyed (recording): refused, nothing asked for" % c, e.call("og_commit", X.opts[big]) == 0 and not asks(e) and stage(e) == 0)
    e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_bad(big))
    case("detour: a File Format against it: refused, nothing asked for", e.call("og_commit", X.opts[big]) == 0 and not asks(e) and stage(e) == 0)
    # another mode asked for in between
    for to in [m for m in X.modes if m != MOVIE and m != 1]:
        e, _ = chosen(0, big)
        e.request(to, 0).drain()                                                # before the step out: it is dropped
        a = asks(e) == [NEU] and stage(e) == 0 and e.levels() == ALL(big if to > MOVIE else 0)
        e, _ = chosen(0, big)
        e.on_ask = lambda e=e, to=to: e.request(to, 0)                          # while the step out runs
        e.run_one()
        b = asks(e) == [NEU] and stage(e) == 0 and e.queue == [(to, 0)]
        e.on_ask = None
        e.drain()
        b = b and e.levels()[L5] == (0 if to == STILLS else big) and asks(e) == [NEU]
        e, _ = chosen(0, big)
        e.run_one()
        e.request(to, 0).drain()                                                # after it, before the step back: that one is dropped
        c = stage(e) == 0 and asks(e) == [NEU, 0] and (to != STILLS or e.levels() == ALL(0))
        case("detour: the mode %d asked for before the step out, while it runs, and before the step back: the detour ends, nothing more is asked for, the usual ways hold%s"
             % (to, "" if a and b and c else " [%s %s %s]" % (a, b, c)), a and b and c and not e.opened and e.only_sites_changed())
    e, _ = chosen(0, big)
    e.on_ask = lambda: e.request(MOVIE, 0)
    e.run_one()
    e.on_ask = None
    a = asks(e) == [NEU] and e.levels() == ALL(big) and stage(e) == 2
    e.drain()
    case("detour: Sony itself asks for NONE while the step out runs: not asked for twice, the recorder opens on %s" % names[big], a and asks(e) == [NEU]
         and e.opened == [("mode step", big, True)] and stage(e) == 0)
    # Sony's own NEUTRAL
    for s in (0, big):
        e = mk(state=s, sysmode=MOVIE, fmt=X.fmt_ok(big))
        e.request(MOVIE, NEU).run_one()
        a = e.levels() == ALL(s) and not asks(e)
        e.request(MOVIE, 0).run_one()
        case("detour: a screen of Sony's goes through NEUTRAL with %s in place: it stays, nothing is written or asked for" % names[s], a and not wrote(e.calls) and not asks(e)
             and e.opened == [("mode step", s, True)])
    # another choice in between
    for t2 in range(n):
        if t2 == big:
            continue
        for when in (1, 2):
            e, _ = chosen(0, big)
            for _ in range(when - 1):
                e.run_one()
            e.set(fmt=X.fmt_ok(t2 or big))
            r = e.call("og_commit", X.opts[t2])
            e.drain()
            case("detour: %s chosen, then %s %s: the last choice is in place, the recorder opened only on what fits" % (names[big], names[t2], "before the step out" if when == 1 else "before the step back"),
                 r == 1 and e.levels() == ALL(t2) and e.data()["want"] == t2 + 1 and all(o[2] for o in e.opened) and e.opened[-1][1] == t2 and stage(e) == 0
                 and e.options() == (0, 0) and e.only_sites_changed())
    # a setting changed while the camera is out of movie; the lock never free; every write failing
    e, _ = chosen(0, big)
    e.run_one()
    e.set(fmt=X.fmt_bad(big))
    e.drain()
    case("detour: the File Format changed against %s before the step back: the recorder opens at Off" % names[big], e.opened == [("mode step", 0, True)] and e.levels() == ALL(0))
    e, _ = chosen(0, big, fail={"other": 1})
    e.mu.mem_write(BUSY, struct.pack("<I", 1))
    e.drain()
    case("detour: another thread never ends its work: both steps of Sony's run, NONE is asked for all the same, the recorder opens at Off, the choice waits",
         asks(e) == [NEU, 0] and [o[:3] for o in e.opened] == [("mode step", 0, True)] and e.options() == (0, 0) and e.data()["want"] == big + 1 | PEND)
    F = X.F
    keys = [k for k in F.order if F.val[0][k] != F.val[big][k]]
    for level, area, what in ((L5, None, "level 5"), (L16, A_CP, "level 16"), (L19, A_LM, "libmpr.so")):
        key = next(k for k in keys if F.level[k] == level and (area is None or k[0] == area))
        at = X.recs[key[0]] + key[1] if REC_AREAS(key[0]) else key[1]
        for always in (0, 1):
            e, _ = chosen(0, big, fail={"lm_write": at, "lm_persist": always} if key[0] == A_LM else {"cp_write_at": at, "cp_persist": always})
            e.run_one()
            a = e.data()["why"] == (E_UNDO if always else E_WRITE) and e.levels()[L19] in (0, None) and asks(e) == [NEU, 0]
            e.run_one()
            b = e.options() == (0, 0) and stage(e) == 0 and not e.queue and len(e.opened) == 1 and e.released()
            c = e.levels()[L19] in (0, None) and e.data()["want"] == big + 1 | PEND if always else e.opened == [("mode step", big, True)] or e.opened[0][:3] == ("mode step", big, True)
            case("detour: a write of %s that fails %s: NONE is asked for all the same and the camera comes back into movie, %s"
                 % (what, "every time" if always else "once", "the recorder's tables at Off, the choice waits" if always else "the size put in before Sony's step back"), a and b and c)


def detour_walk(X, mk, case, names, n, part, runs=16, events=36):
    """Local addition: a person and a camera at random, with Sony's queue: whatever comes in whatever order, the recorder never opens on something that is
    not whole or does not fit, no still mode has a size, and the camera never stays in NEUTRAL. When all is quiet in Movie after a choice there, it is in place."""
    import random
    bad, opened, sizes = [], 0, 0
    for seed in range(part * runs, (part + 1) * runs):
        rnd = random.Random(seed)
        e = mk(state=0, sysmode=MOVIE, fmt=X.fmt_ok(X.big))
        done, quiet = [], None
        for _ in range(events):
            do = rnd.choice(("choose", "choose", "one", "one", "drain", "mode", "look", "format"))
            done.append(do)
            asked, now = struct.unpack("<I", e.mu.mem_read(SYSVAR, 4))[0], e.mode_in
            if do == "choose":
                t = rnd.randrange(n)
                still = not e.queue and e.options() == (0, 0) and asked == now == MOVIE
                if e.call("og_commit", X.opts[t]) and still:
                    e.drain()
                    if e.levels() != ALL(t):
                        bad.append((seed, "a choice in quiet movie is not in place", done[-6:]))
            elif do == "one" and e.queue:
                e.run_one()
            elif do == "drain":
                e.drain()
            elif do == "mode":
                to = rnd.choice([m for m in X.modes if m > 1])
                if to == STILLS or to == MOVIE and e.settings["exposure"].startswith("STILL_"):
                    e.set(exposure="STILL_P" if to == STILLS else "MOVIE_P")
                e.request(to, 0)
            elif do == "look":
                e.call("og_get")
            elif do == "format" and e.mode_in == MOVIE and not e.queue:
                e.set(fmt=X.fmt_ok(rnd.randrange(n)))
                e.step("format")
            if not e.queue and (e.options() != (0, 0) or e.mode_in == STILLS and e.levels() != ALL(0)):
                bad.append((seed, "NEUTRAL stays, or a size on stills", done[-6:]))
        e.drain()
        opened += len(e.opened)
        sizes += sum(1 for o in e.opened if o[1])
        if not all(o[2] for o in e.opened) or e.options() != (0, 0) or not e.only_sites_changed() or not e.released():
            bad.append((seed, "the recorder, or the end", done[-6:]))
    case("detour: %d people at random, %d things each: the recorder opened %d times, %d of them on a size, always whole and fitting; never left in NEUTRAL%s"
         % (runs, events, opened, sizes, "".join(" [NOT: %s]" % (b,) for b in bad[:4])), not bad and sizes > runs // 2)


def names_of(X, k):
    return X.names[k]


def run_group(args):
    """One group of one family in a process of its own: its cases, and what it saw of the hooks."""
    body_path, firmware, table_dirs, fam, group = args
    X = Body(body_path, firmware, table_dirs, fam)
    res, fails = cases(X, [group])
    return res, fails, X.hook_writes, X.hook_bad


def run(body_path, firmware, table_dirs, families=None, verbose=True, jobs=1):
    body = O.load_body(body_path)
    report = {"body": "%s %s" % (body["model"], body["firmware"]), "families": {}}
    failed = 0
    for fam in families or list(body["families"]):
        X = Body(body_path, firmware, table_dirs, fam)
        if jobs > 1 and len(groups_of(X)) > 1:           # the same cases, the longest groups beside each other
            res, fails = [], []
            with concurrent.futures.ProcessPoolExecutor(jobs) as ex:
                for r, f, writes, bad in ex.map(run_group, [(body_path, firmware, table_dirs, fam, g) for g in groups_of(X)]):
                    res, fails = res + r, fails + f
                    X.hook_writes, X.hook_bad = X.hook_writes + writes, X.hook_bad + bad
            hooks_case(X, lambda label, ok: (res.append({"case": label, "ok": bool(ok)}), ok or fails.append(label)))
        else:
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
    ap.add_argument("--jobs", type=int, default=1, help="run the groups of cases in this many processes")
    a = ap.parse_args(argv)
    try:
        report, failed = run(a.body, a.firmware, [Path(x) for x in a.tables.split(";") if x], a.family, not a.quiet, a.jobs)
    except O.Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    if a.out:
        Path(a.out).write_bytes((json.dumps(report, indent=1) + "\n").encode("utf-8"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
