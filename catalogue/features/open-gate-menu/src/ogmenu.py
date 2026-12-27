# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The Open Gate menu's block for any body: its data table (pool.h) from the body's places (bodies/<MODEL>-<FIRMWARE>.toml) and the
kit's state tables, the block compiled from menu.c, and the card module (the records the loader's converter makes of it).

A state is every byte the kit's proven steps of that state write, read from the tables those steps are built from:
  level 19  av-cam.bin and libmpr.so          expected_mp_<step>.h
            and, for a step that changes instructions of av-cam.bin (the kits' in-camera playback), expected_ad_<step>.h
  level 16  coprocessor RAM words             expected_words_<step>.h
  level 5   the sensor tables and the stored drive-parameter record of the family's mode   expected_sites_<step>.h
plus the raw write buffer's words (expected_dmm_<step>.h, included in the block as it is; its memory manager's places from the kit's
readcheck.c) and the rear-screen words (expected_words_<screen step>.h). Per level one byte map {(area, address): stock, state -> value};
the stock bytes of every step of a level must agree. Guards are the steps' own, less any byte that is another state's site. The block's
tables hold the union as spans, the stock image once, and each state as runs that differ from its cheapest base (stock or an earlier
state). They go into the data slot, in pages of their own behind the item's page (class Konst; menu.c KONST).

    python catalogue/features/open-gate-menu/src/ogmenu.py pool BODY --family ntsc|pal --firmware DIR --tables DIR[;DIR] --out pool.h
    python catalogue/features/open-gate-menu/src/ogmenu.py build BODY --firmware DIR --tables DIR[;DIR] --out inputs.json

BODY is a file of bodies/ (e.g. bodies/ILCE-7M4-6.02.toml). Building needs zig cc (the ziglang package; AL_ZIG_PYTHON names another
Python that has it) and the loader's converters (loader/tools).
"""

import argparse
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "catalogue" / "tools"))
sys.path.insert(0, str(REPO / "loader" / "tools"))
sys.path.insert(0, str(HERE))
import catalib  # noqa: E402
import steps  # noqa: E402

A_CP, A_REC, A_AV, A_LM = 0, 1, 2, 3                 # coprocessor address, stored-record offset, av-cam.bin offset, libmpr.so offset
A_CODE = 16                                           # av-cam.bin's instructions (file offsets): written word by word (menu.c code_write)
A_REC2 = 4                                            # the second mode's stored record (a family with mode2: both records, as its kit writes them)
#                                                       # (a family with more modes: A_REC2, A_REC2 + 1, ... the stored records of `more`)
AREAS = {"coprocessor": A_CP, "record": A_REC, "av-cam": A_AV, "libmpr": A_LM, "record2": A_REC2}


def cp_area(area):
    """Coprocessor memory: its own addresses or a stored record."""
    return area in (A_CP, A_REC) or A_REC2 <= area < A_CODE
L19, L16, L5 = 0, 1, 2                               # write order; undo in reverse
LEVEL = {5: L5, 16: L16, 19: L19}
CONTAINERS = ("leaf", "opt", "om", "oa", "al", "dm", "md", "dg")
ENTRIES = ("og_avail", "og_get", "og_set", "og_commit", "og_cond", "og_page_vis")
CFLAGS = ["-target", "aarch64-linux-gnu", "-Oz", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fPIE", "-fno-plt", "-ffixed-x18",
          "-mgeneral-regs-only", "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-Wall", "-Wextra", "-Werror"]
LINK = ("ENTRY(og_get)\nSECTIONS {\n  . = 0;\n  .text : { *(.text.0hdr) *(.text*) *(.rodata*) }\n"
        "  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.data*) *(.bss*) *(.got*) }\n}\n")
_h = lambda s: [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", s)]
CODE_SUM0 = 0x57F14A2CC573327E                        # the start of the sum over an instruction page (menu.c code_page_ok): any value does
KONST_SUM0 = 0x472BCBD5D9FC4B00                       # the start of the sum over the tables in the data slot (menu.c konst_ok): any value does
LABEL_BYTES = 28                                      # a label's place in the tables (menu.c takes it from pool.h)


def code_sum(page):
    """The sum menu.c makes over an instruction page (its states' bytes given as 0)."""
    h = CODE_SUM0
    for x in page:
        h = ((h ^ x) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


class Refused(Exception):
    pass


def need(ok, msg):
    if not ok:
        raise Refused(msg)


def load_body(path):
    b = catalib.load_toml(Path(path))
    need(b.get("model") and b.get("firmware"), "%s: no model or firmware" % path)
    return b


# ---------------------------------------------------------------- the kit's tables

class Tables:
    """The folders that hold the kit's generated tables, searched in order."""

    def __init__(self, dirs):
        self.dirs = [Path(d) for d in dirs]

    def path(self, name):
        for d in self.dirs:
            if (d / name).exists():
                return d / name
        raise Refused("no %s in %s" % (name, "; ".join(str(d) for d in self.dirs)))

    def text(self, name):
        return self.path(name).read_text(encoding="utf8")

    def has(self, name):
        return any((d / name).exists() for d in self.dirs)

    def sites5(self, step, fam):
        """Level 5: [(coprocessor address, stock, new)] for the table sites, and {mode id (None: the header names none): the stored record's
        {offset: (stock, new)}}. A header with rec_modes (the A7R V's, the FX30's) holds the records of several modes, each in one or two
        timing variants (NTSC 60 Hz, PAL 50 Hz): the family's variant is taken."""
        t = self.text("expected_sites_%s.h" % step)
        first = t.splitlines()[0]                                       # "... designs/<step>.json ..." or "Generated from <step>.json ..."
        need("designs/%s.json" % step in first or "from %s.json " % step in first, "%s: the table names another step" % step)
        arrays = {m.group(1): bytes(_h(m.group(3))) for m in re.finditer(r"static const u8 (\w+)\[(\d+)\] = \{([^}]*)\};", t)}
        offs = _h(re.search(r"static const unsigned short rec_offs\[\w+\] = \{([^}]*)\};", t).group(1))
        out = []
        for m in re.finditer(r"\{ (0x[0-9a-f]+), (\d+), (\w+), (\w+), 0, 0 \},", t):
            a, n, so, sn = int(m.group(1), 16), int(m.group(2)), arrays[m.group(3)], arrays[m.group(4)]
            need(len(so) == len(sn) == n, "%s: a site's lengths differ" % step)
            out.append((a, so, sn))
        listed = t.split("cp_sites[] = {")[1].split("};")[0].count("{ 0x")             # every site of the list, each with all its bytes
        said = re.search(r'#define SITES_TEXT "(\d+)"', t)
        need(out and len(out) == listed and (not said or int(said.group(1)) == listed), "%s: %d of %d table sites read" % (step, len(out), listed))
        nb = int(re.search(r"#define REC_BYTES (\d+)", t).group(1))
        need(nb == len(offs), "%s: the record's size" % step)
        if "rec_modes[N_RECS] = {" in t:
            modes = _h(re.search(r"rec_modes\[N_RECS\] = \{([^}]*)\};", t).group(1))
            names = re.findall(r'"([^"]*)"', re.search(r"rec_variant_name\[REC_VARIANTS\] = \{([^}]*)\};", t).group(1))
            var = [i for i, x in enumerate(names) if fam.upper() in re.findall("[A-Z]+", x.upper())]       # "NTSC (60 Hz)", "50 Hz (PAL)"
            need(len(var) == 1, "%s: no timing variant for %s (%s)" % (step, fam, names))
            nv = len(names)
            tab = {}
            for nm in ("rec_stock", "rec_new"):
                one = re.search(nm + r"\[N_RECS\]\[REC_VARIANTS\]\[REC_BYTES\] = \{(.*?)\};", t, re.S)
                if one:                                                 # all records in one array
                    v = _h(one.group(1))
                    need(len(v) == len(modes) * nv * nb, "%s: %s's size" % (step, nm))
                    tab[nm] = [v[(i * nv + var[0]) * nb:(i * nv + var[0] + 1) * nb] for i in range(len(modes))]
                    continue
                rows = re.search(nm + r"\[N_RECS\]\[REC_VARIANTS\] = \{(.*?)\};", t, re.S).group(1)       # or one array each, named here
                used = re.findall(nm + r"_\d+_\d+", rows)
                need(used == ["%s_%d_%d" % (nm, i, j) for i in range(len(modes)) for j in range(nv)] and all(len(arrays[x]) == nb for x in used),
                     "%s: %s's arrays" % (step, nm))
                tab[nm] = [arrays["%s_%d_%d" % (nm, i, var[0])] for i in range(len(modes))]
            return out, {m: dict(zip(offs, zip(tab["rec_stock"][i], tab["rec_new"][i]))) for i, m in enumerate(modes)}
        rec = dict(zip(offs, zip(arrays["rec_stock"], arrays["rec_new"])))
        need(len(rec) == nb, "%s: the record's size" % step)
        mode = re.search(r"#define MODE_ID (0x[0-9a-f]+)U", t)
        return out, {int(mode.group(1), 16) if mode else None: rec}

    def words16(self, step):
        """Level 16: [(address, stock 4 bytes, new 4 bytes)], [(address, guard bytes)]."""
        t = self.text("expected_words_%s.h" % step)
        need('#define WORDS_DESIGN "%s"' % step in t, "%s: the table names another step" % step)
        w = [(int(m.group(1), 16), bytes(_h(m.group(2))), bytes(_h(m.group(3))))
             for m in re.finditer(r"\{ (0x[0-9a-f]+), \{ ([^}]*) \}, \{ ([^}]*) \} \},", t.split("ram_guards")[0])]
        g = [(int(m.group(1), 16), bytes(_h(m.group(3))[:int(m.group(2))]))
             for m in re.finditer(r"\{ (0x[0-9a-f]+), (\d+), \{ ([^}]*) \} \},", t.split("ram_guards")[1])]
        need(w and all(len(s) == len(n) == 4 for _, s, n in w), "%s: no words" % step)
        return w, g

    def mp19(self, step):
        """Level 19: {area: [(offset, kind, stock, new)]} for av-cam.bin and libmpr.so; the av-cam window (first, bytes)."""
        t = self.text("expected_mp_%s.h" % step)
        need('#define MP_DESIGN "%s"' % step in t, "%s: the table names another step" % step)
        first = int(re.search(r"#define MP_AV_FIRST (0x[0-9a-f]+)UL", t).group(1), 16)
        nbytes = int(re.search(r"#define MP_AV_BYTES (0x[0-9a-f]+)UL", t).group(1), 16)
        av_t, lm_t = t.split("mp_lm[]")
        out = {}
        for area, part in ((A_AV, av_t.split("mp_av[]")[1]), (A_LM, lm_t)):
            rows = []
            for m in re.finditer(r"\{ (0x[0-9a-f]+), (\d+), (\d), \{ ([^}]*) \}, \{ ([^}]*) \} \}", part):
                n = int(m.group(2))
                rows.append((int(m.group(1), 16), int(m.group(3)), bytes(_h(m.group(4))[:n]), bytes(_h(m.group(5))[:n])))
            out[area] = rows
        return out, (first, nbytes)

    def ad19(self, step):
        """Level 19, a step that changes instructions of av-cam.bin (the kits' levels 29 and 30): {code: [(offset, stock 4 bytes, new)],
        file: {page: its bytes in the file}, data: [(offset, kind, stock, new)], window: the data page (first, bytes), kva, align}."""
        t = self.text("expected_ad_%s.h" % step)
        need('#define AD_DESIGN "%s"' % step in t, "%s: the table names another step" % step)
        d = {k: int(re.search(r"#define AD_%s (0x[0-9a-f]+)UL" % k, t).group(1), 16) for k in ("KVA", "DATA_PAGE", "ALIGN")}
        rows = {}
        for name in ("ad_code", "ad_data"):
            part = t.split("struct ad_site %s[] = {" % name)[1].split("};")[0]
            rows[name] = []
            for m in re.finditer(r"\{ (0x[0-9a-f]+), (\d+), (\d), \{ ([^}]*) \}, \{ ([^}]*) \} \}", part):
                n = int(m.group(2))
                rows[name].append((int(m.group(1), 16), int(m.group(3)), bytes(_h(m.group(4))[:n]), bytes(_h(m.group(5))[:n])))
            need(rows[name] and len(rows[name]) == len(re.findall(r"^\s*\{ 0x", part, re.M)), "%s: not every row of %s read" % (step, name))
        many = re.search(r"#define AD_NPAGES (\d+)U", t)       # a step over several pages (the 3:2 playback of 4K clips) lists them, each file image
        if many:
            los = [int(x, 16) for x in re.findall(r"^\s*\{ (0x[0-9a-f]+), \d+, \d+ \},", t.split("ad_cpages[AD_NPAGES] = {")[1].split("};")[0], re.M)]
            imgs = [bytes(_h(x)) for x in re.findall(r"\{([^{}]*)\}", t.split("ad_code_files[AD_NPAGES][4096] = {")[1].split("};")[0])]
            need(len(los) == len(imgs) == int(many.group(1)), "%s: its instruction pages" % step)
        else:
            los = [int(re.search(r"#define AD_CODE_PAGE (0x[0-9a-f]+)UL", t).group(1), 16)]
            imgs = [bytes(_h(t.split("ad_code_file[4096] = {")[1].split("};")[0].split("*/")[-1]))]
        file = dict(zip(los, imgs))
        need(len(file) == len(los) and all(len(x) == 4096 and lo % 4096 == 0 for lo, x in file.items()), "%s: its instruction page" % step)
        for off, kind, so, sn in rows["ad_code"]:
            lo = off & ~0xFFF
            need(kind == 1 and len(so) == len(sn) == 4 and off % 4 == 0 and lo in file and file[lo][off - lo:off - lo + 4] == so,
                 "%s: %#x is not one aligned instruction of its page" % (step, off))
        need({off & ~0xFFF for off, *_ in rows["ad_code"]} == set(file), "%s: a page without an instruction of the step" % step)
        need(d["ALIGN"] & (d["ALIGN"] - 1) == 0 and d["ALIGN"] >= 4096 and d["KVA"] % d["ALIGN"] == 0, "%s: the rule for the mapping's address" % step)
        return {"code": [(o, so, sn) for o, _k, so, sn in rows["ad_code"]], "file": file, "data": rows["ad_data"],
                "window": (d["DATA_PAGE"], 4096), "kva": d["KVA"], "align": d["ALIGN"]}

    def dmm(self, step):
        t = self.text("expected_dmm_%s.h" % step)
        part = t.split("dmm_sites[] = {")[1].split("};")[0]
        return [(int(m.group(1), 16), bytes(_h(m.group(3)))) for m in re.finditer(r"\{ (0x[0-9a-f]+), \{ ([^}]*) \}, \{ ([^}]*) \} \}", part)]

    def dmm_places(self, body):
        """The memory manager's places, as the kit's step that puts the raw write buffer's words has them (the body file)."""
        d = body["coprocessor"]["dmm"]
        return {"GLOBALS": d["globals"], "G_WORKSPACE": d["workspace"], "G_UNITS": d["units"], "WS_UNITS_AT": d["ws_units_at"],
                "N_OBJ": d["n_obj"], "OBJ": d["obj"]}


# ---------------------------------------------------------------- one family's states

class Family:
    """The byte maps, guards, spans and encoded states of one family (NTSC or PAL) of a body."""

    def __init__(self, body, fam, tables):
        f = body["families"][fam]
        self.fam, self.mode, self.mode2 = fam, f["mode"], f.get("mode2")
        # the other modes whose stored records the kit's level 5 writes too: one (mode2: the A7R V's, the A7CR's) or several (more: the
        # ZV-E10 II's five 4K modes, of which its kit never traced the one Sony's 24p menu setting picks); areas A_REC2, A_REC2 + 1, ...
        need(not (self.mode2 and "more" in f) and len(f.get("more", (0, 0))) >= 2, "%s: mode2 names one other mode, more several" % fam)
        self.more = [self.mode2] if self.mode2 else list(f.get("more", ()))
        need(len(self.more) <= 6 and len({self.mode, *self.more}) == 1 + len(self.more), "%s: the family's modes" % fam)
        steps = lambda v: [v] if isinstance(v, str) else list(v)       # a level's steps: one, or a list (each later one on top of the earlier)
        self.states = [(s["name"], s.get("label"), {5: steps(s["l5"]), 16: steps(s["l16"]), 19: steps(s["l19"])} if "l5" in s else {})
                       for s in f["states"]]
        # the settings a state takes: `takes`, the frame rates of each File Format by Sony's names (steps.py FORMATS, RATE), or on a body
        # with several setting words (appfw.format_words, the FX6's) `formats`, the values of each word by name
        fw = bool(body["appfw"].get("format_words"))
        key, other = ("formats", "takes") if fw else ("takes", "formats")
        need(all((key in s) == bool(k) and other not in s for k, s in enumerate(f["states"])), "%s: every state but Off names its %s" % (fam, key))
        self.formats = [dict(s["formats"]) if fw and k else None for k, s in enumerate(f["states"])]
        self.takes = [{n: tuple(r) for n, r in s["takes"].items()} if k and not fw else None for k, s in enumerate(f["states"])]
        need(not self.states[0][2] and all(s[2] for s in self.states[1:]), "%s: state 0 is Off, every other names its three steps" % fam)
        # shape = "16:9": a state with a picture of Sony's own shape (the Full HD row): no output size step, no larger raw write buffer, and
        # the rear screen stays as it is at Off (menu.c TALL)
        self.wide = [s.get("shape") == "16:9" for s in f["states"]]
        need(all(w or "shape" not in s for w, s in zip(self.wide, f["states"])) and not self.wide[0] and False in self.wide[1:]
             and not any(w and s[2][16] for w, s in zip(self.wide, self.states)), "%s: shape is 16:9, of a state without an output size step" % fam)
        # order: the kit's own order of its steps (the FX6's: memory, sensor, encoder, output size), which the block keeps (menu.c RANKED);
        # without it the block writes level 19, 16, 5
        self.step_order = list(f.get("order", ()))
        named = {x for _n, _l, ds in self.states for v in ds.values() for x in v}
        need(not self.step_order or (set(self.step_order) == named and len(self.step_order) == len(named)),
             "%s: order names every step of the states once" % fam)
        # hooks: pairs [code step, hook step] of `order`. The hook step's words send the camera's own code into the bytes the code step
        # writes (the kits' ddxbase: a routine in a free place of the coprocessor's program, then the branches into it). So the code
        # must be whole before any of the hook is written, and stay whole until all of the hook is put back. The order gives that
        # (menu.c RANKED: toward a gate the table's order; toward Off, and when a write fails, the reverse); emu_block.py holds every
        # run of every case to it.
        self.hooks = [tuple(h) for h in f.get("hooks", ())]
        for h in self.hooks:
            need(len(h) == 2 and all(x in self.step_order for x in h) and self.step_order.index(h[0]) < self.step_order.index(h[1]),
                 "%s: hooks names pairs [code step, hook step] of `order`, the code first" % fam)
        self.stock, self.val, self.level, self.rank = {}, [{} for _ in self.states], {}, {}
        # the instruction pages of av-cam.bin the states' steps change (Tables.ad19): each page's bytes in the file, the kernel address the
        # file runs at, and the boundary a mapping keeps its offset from. `late`: the tables of such a step, which its kit writes after its
        # instructions and puts back before them (a decoder row that needs the instructions' larger memory)
        self.code_file, self.code_kva, self.code_align, self.late = {}, 0, 0, set()
        guards = {}
        self.av_window = None

        def window(win):
            lo, hi = win[0], win[0] + win[1]
            self.av_window = (min(lo, self.av_window[0]), max(hi, self.av_window[1])) if self.av_window else (lo, hi)

        def put(key, lv, k, old, new, step=None):
            if key in self.val[k]:                          # an earlier step of this state wrote it: this one goes on top of it ("From-state" in
                #                                           # its header), or beside it (a step for another frame rate that makes the same change)
                beside = self.stock[key] == old and self.val[k][key] == new and self.level[key] == lv
                need(self.val[k][key] == old or beside, "a step on top of another at %r: its old byte is not the earlier step's new one" % (key,))
                self.val[k][key] = new                      # the earlier step's stock and level stay
                return
            if key in self.stock:
                need(self.stock[key] == old, "stock bytes differ between steps at %r" % (key,))
                need(self.level[key] == lv, "a byte of two levels at %r" % (key,))
            self.stock[key], self.level[key] = old, lv
            if self.step_order:
                self.rank.setdefault(key, self.step_order.index(step))
            self.val[k][key] = new
        written = set()
        for k, (_, _, ds) in enumerate(self.states):
            if not ds:
                continue
            for step in ds[5]:
                sites, recs = tables.sites5(step, fam)
                recs = {0x8C0 if m is None else m: rec for m, rec in recs.items()}      # a header that names no mode is of the 24p one
                need(set(recs) <= {self.mode, *self.more}, "%s: the step writes the records of %s, the family names %s"
                     % (step, [hex(m) for m in recs], [hex(m) for m in (self.mode, *self.more)]))
                written |= set(recs)
                areas = [(A_REC if m == self.mode else A_REC2 + self.more.index(m), rec) for m, rec in recs.items()]
                for a, so, sn in sites:
                    for i in range(len(so)):
                        put((A_CP, a + i), L5, k, so[i], sn[i], step)
                for area, rec in areas:
                    for o, (so, sn) in rec.items():
                        put((area, o), L5, k, so, sn, step)
            for step in ds[16]:
                w, g = tables.words16(step)
                for a, so, sn in w:
                    for i in range(4):
                        put((A_CP, a + i), L16, k, so[i], sn[i], step)
                for a, b in g:
                    for i, x in enumerate(b):
                        guards.setdefault((A_CP, a + i), set()).add(x)
            for step in ds[19]:
                if tables.has("expected_ad_%s.h" % step):
                    need(self.step_order, "%s: a step that changes instructions needs the family's order" % step)
                    ad = tables.ad19(step)
                    window(ad["window"])
                    need(not self.code_file or (self.code_kva, self.code_align) == (ad["kva"], ad["align"]), "%s: another place of av-cam.bin" % step)
                    self.code_kva, self.code_align = ad["kva"], ad["align"]
                    for page, file in ad["file"].items():
                        need(self.code_file.setdefault(page, file) == file, "%s: the page %#x differs between steps" % (step, page))
                    words = {o: (so, sn) for o, so, sn in ad["code"]}
                    for o in sorted(words):             # up to three words between two of the step's: in one span with them, unchanged
                        nxt = min((x for x in words if x > o), default=None)
                        for x in range(o + 4, nxt, 4) if nxt and nxt - o <= 16 else ():
                            w = next(f[x - p:x - p + 4] for p, f in ad["file"].items() if p <= x < p + 4096)
                            words[x] = (w, w)
                    for o in sorted(words):
                        for i in range(4):
                            put((A_CODE, o + i), L19, k, words[o][0][i], words[o][1][i], step)
                    for off, kind, so, sn in ad["data"]:
                        for i in range(len(so)):
                            if kind == 1:
                                put((A_AV, off + i), L19, k, so[i], sn[i], step)
                                self.late.add((A_AV, off + i))
                            else:
                                guards.setdefault((A_AV, off + i), set()).add(so[i])
                    continue
                mp, win = tables.mp19(step)
                window(win)
                for area, rows in mp.items():
                    for off, kind, so, sn in rows:
                        for i in range(len(so)):
                            if kind == 1:
                                put((area, off + i), L19, k, so[i], sn[i], step)
                            else:
                                guards.setdefault((area, off + i), set()).add(so[i])
        need(written == {self.mode, *self.more}, "%s: the family names a mode no state writes" % fam)
        # a byte an earlier form of a step set and the camera saved (menu.c left_ok): in every state with the camera's own value; the value
        # left behind is accepted in its place, and the next choice that is written puts the camera's own back
        self.leftover = {}
        for x in body.get("leftover", []):
            key = (AREAS[x["area"]], x["address"])
            need(key not in self.stock and key[0] == A_CP and x["value"] != x["stock"], "a left-over byte is a coprocessor byte no state writes")
            self.stock[key], self.level[key], self.leftover[key] = x["stock"], L16, x["value"]
            if self.step_order:
                self.rank[key] = min(self.step_order.index(s) for _n, _l, ds in self.states[1:] for s in ds[16])
        for k in range(len(self.states)):                   # a byte a state does not write holds its stock value in that state
            for key, s in self.stock.items():
                self.val[k].setdefault(key, s)
        self.val[0] = dict(self.stock)
        self.guards = {}
        for key, vs in guards.items():
            if key in self.stock:
                continue                                    # a site of another state: never a guard
            need(len(vs) == 1, "a guard byte differs between steps at %r" % (key,))
            self.guards[key] = vs.pop()
        self.dmm = tables.dmm(body["tables"]["dmm"]) if body["tables"].get("dmm") else []   # a body whose states need no raw write buffer has none
        need(len(self.dmm) <= 8, "the raw write buffer's step has %d words" % len(self.dmm))   # the A7 IV's 4, the A7C II's 4, the ZV-E1's 1
        scr = body["tables"].get("screen")             # a body whose rear-screen step is left out (the FX6's broke its preview): none
        self.screen, beside = tables.words16(scr) if scr else ([], [])
        words = {(A_CP, a + i) for a, _s, _n in self.screen for i in range(4)}
        need(not words & set(self.stock), "a screen word is a state's site")
        need(not words & set(self.guards), "a screen word is a guard of a state's step")
        # the block reads the bytes beside the screen words once a state's own bytes are in (menu.c screen_to): without those a state writes itself (the
        # FX30's HDMI step changes a word there)
        self.screen_guards = []
        for a, b in beside:
            run = None
            for i, x in enumerate(b):
                if (A_CP, a + i) in self.stock:
                    run = None
                elif run is None:
                    run = [a + i, bytes([x])]
                    self.screen_guards.append(run)
                else:
                    run[1] += bytes([x])
        self.screen_guards = [tuple(g) for g in self.screen_guards]
        self._spans()
        self._encode()
        self.left = [(self.index[k], v) for k, v in self.leftover.items()]

    def _spans(self):
        """Runs of consecutive keys of one area and level, in write order (level 19, 16, 5; within a level by area, address). A
        coprocessor span stays within 4,000 bytes of its first 64-byte line (one transfer of the block's 4 KB buffer)."""
        # with the kit's step order (step_order): the spans in that order instead (menu.c RANKED), a span never across two steps
        # (within a step that changes instructions: these first, then its tables)
        first = (lambda k: (self.rank[k], k in self.late)) if self.step_order else (lambda k: self.level[k])
        keys = sorted(self.stock, key=lambda k: (first(k), k[0], k[1]))
        spans = []
        for key in keys:
            area, a = key
            lv = self.level[key]
            if spans and spans[-1][0] == area and spans[-1][3] == lv and spans[-1][1] + spans[-1][2] == a and \
                    (not self.step_order or first((area, spans[-1][1])) == first(key)) and (area != A_CODE or a % 4096) and \
                    (not cp_area(area) or (a + 1) - (spans[-1][1] & ~63) <= 4000) and spans[-1][2] < 0xFFFF:
                spans[-1][2] += 1
            else:
                spans.append([area, a, 1, lv])
        self.spans = [tuple(s) for s in spans]
        need(all(s[1] % 4 == 0 and s[2] % 4 == 0 for s in self.spans if s[0] == A_CODE), "a span of instructions is not whole words")
        self.order = [(s[0], s[1] + i) for s in self.spans for i in range(s[2])]
        self.index = {k: i for i, k in enumerate(self.order)}
        self.img = [bytes(self.val[k][key] for key in self.order) for k in range(len(self.states))]
        gspans = []
        for area, a in sorted(self.guards):
            if gspans and gspans[-1][0] == area and gspans[-1][1] + gspans[-1][2] == a and gspans[-1][2] < 255:
                gspans[-1][2] += 1
            else:
                gspans.append([area, a, 1])
        self.gspans = [tuple(s) for s in gspans]
        self.gbytes = bytes(self.guards[(area, a + i)] for area, a, n in self.gspans for i in range(n))
        # each page is mapped at the kernel address's offset from a boundary, all in one reservation (menu.c code_open): no two at one place
        need(len({(self.code_kva + p) % (self.code_align or 1) for p in self.code_file}) == len(self.code_file), "two instruction pages at one offset")
        self.code_sums = {}                                 # each instruction page: the sum of its bytes in the file, the states' own as 0
        for page, file in sorted(self.code_file.items()):
            self.code_sums[page] = code_sum(bytes(0 if (A_CODE, page + i) in self.stock else x for i, x in enumerate(file)))

    def _encode(self):
        """Each state as runs differing from a base (stock or an earlier state; the cheapest): how far past the last run, how many bytes (two
        numbers of seven bits a byte, menu.c num), the bytes."""
        def number(v):
            out = bytearray()
            while v > 127:
                out.append(v & 127 | 128)
                v >>= 7
            return bytes(out + bytes([v]))

        def stream(x, y):
            out, i, last = b"", 0, 0
            while i < len(x):
                if x[i] == y[i]:
                    i += 1
                    continue
                j = end = i + 1                               # one run also takes in one or two equal bytes: another run's numbers cost two
                while j < len(x) and j - end < 3:
                    j += 1
                    if x[j - 1] != y[j - 1]:
                        end = j
                out += number(i - last) + number(end - i) + x[i:end]
                i = last = end
            return out
        self.base, self.delta = [0], [b""]
        for k in range(1, len(self.states)):
            b = min(range(k), key=lambda b: len(stream(self.img[k], self.img[b])))
            self.base.append(b)
            self.delta.append(stream(self.img[k], self.img[b]))
        for k in range(len(self.states)):                   # the stream decodes back to the state's image
            img, s, p, at = bytearray(self.img[self.base[k]] if k else self.img[0]), self.delta[k], 0, 0

            def num():
                nonlocal p
                v = sh = 0
                while True:
                    p += 1
                    v |= (s[p - 1] & 127) << sh
                    sh += 7
                    if s[p - 1] < 128:
                        return v
            while p < len(s):
                at += num()
                n = num()
                img[at:at + n] = s[p:p + n]
                at, p = at + n, p + n
            need(bytes(img) == self.img[k], "state %d does not decode back" % k)


# ---------------------------------------------------------------- the body's files

def text_libs(body):
    """The libraries of the body's text maker: libObj.so (resource manager and maker) on most branches; on the FX6's the resource manager's
    library ([libobj] lib) and the maker's (mktext_lib)."""
    lo = body["libobj"]
    return tuple(dict.fromkeys((lo.get("lib", "libObj.so"), lo.get("mktext_lib", lo.get("lib", "libObj.so")))))


class Files:
    """The body's files the block reads at known places: appFw.so, libObj.so, libmpr.so (by firmware.toml's paths); on a body whose text
    maker is elsewhere (the FX6's: libuxengine.so and liblibra.so, its [libobj] lib and mktext_lib) those in place of libObj.so."""

    def __init__(self, body, firmware):
        fwt = catalib.load_toml(REPO / "catalogue" / "cameras" / body["model"] / body["firmware"] / "firmware.toml")
        self.data = {}
        for name in ("appFw.so", "libmpr.so", *text_libs(body)):
            f = fwt["files"].get(name)
            need(f, "firmware.toml names no %s" % name)
            self.data[name] = (Path(firmware) / f["update_path"]).read_bytes()
        self.app = self.data["appFw.so"]
        self.delta = body["appfw"]["data_delta"]
        e = catalib.Elf(self.app)
        need(e.first_is_flat and len(e.loads) == 2 and e.loads[1][3] - e.loads[1][2] == self.delta, "appFw.so: not two segments at the delta")
        self.seg0_end, self.seg1_va = e.loads[0][5], e.loads[1][3]

    def off(self, va):
        return va - (self.delta if va >= self.seg1_va else 0)

    def u16(self, va):
        return struct.unpack_from("<H", self.app, self.off(va))[0]

    def u32(self, va):
        return struct.unpack_from("<I", self.app, self.off(va))[0]

    def u64(self, va):
        return struct.unpack_from("<Q", self.app, self.off(va))[0]

    def at(self, va, n):
        return self.app[self.off(va):self.off(va) + n]

    def symbol(self, name, sym):
        """A dynamic symbol's value and whether it is defined, read from the file's own .dynsym."""
        b = self.data[name]
        shoff, = struct.unpack_from("<Q", b, 0x28)
        shentsize, shnum, _shstrndx = struct.unpack_from("<HHH", b, 0x3A)
        secs = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + k * shentsize) for k in range(shnum)]
        dynsym = next(s for s in secs if s[1] == 11)
        strtab = secs[dynsym[6]]
        for k in range(dynsym[5] // 24):
            st_name, st_info, _o, st_shndx, st_value, _sz = struct.unpack_from("<IBBHQQ", b, dynsym[4] + 24 * k)
            end = b.index(b"\0", strtab[4] + st_name)
            if b[strtab[4] + st_name:end].decode() == sym:
                return st_value, st_shndx != 0, st_info & 0xF
        return None, False, None


def lm_symbol(body, files):
    """The libmpr.so symbol the block finds its load base by: a function defined there and nowhere else the block could find it."""
    v, defined, typ = files.symbol("libmpr.so", body["libmpr"]["symbol"])
    need(defined and typ == 2 and v, "libmpr.so does not define %s as a function" % body["libmpr"]["symbol"])
    for other in ("appFw.so", *text_libs(body)):
        _v, d, _t = files.symbol(other, body["libmpr"]["symbol"])
        need(not d, "%s is defined in %s too" % (body["libmpr"]["symbol"], other))
    return v


# ---------------------------------------------------------------- pool.h

# The menu records' layouts. Descriptors are alike (0xc0 bytes, product columns of u16 at +0x2c). Rows:
#   "a7iv": 0x80 bytes; condition, inhibit and value-table functions by index (u16 +0x30, +0x74, +0x6c; the A7 IV's index 0x1086 and 0x36
#           are "none"); value +0x34, setting +0x38, guide +0x3c; 20 product columns of u16 at +0x44. No pointers.
#   "a7c2": 0xb8 bytes (the A7C II's branch); the functions are pointers: condition +0x58, inhibit +0x98 (and +0xa0, +0x70: none);
#           value +0x60, setting +0x64, guide +0x68; 19 product columns of u16 at +0x20. The block points each new row's +0x58 at its
#           og_cond (1: listed) and +0x98 at its og_avail (0: never greyed) when it installs the item, as the A7C II's De-Squeeze menu does.
# row_ptrs: the 8-byte words of Sony's template row that a relocation writes (checked against the file).
# A row: the option id, (the alias,) its text and help, ..., the product columns; on the a7c2 / zve1 / e10 layouts its condition and
# inhibit are pointers. The ZV-E1's rows have no alias word (everything before +0x58 one word earlier), and its start-up fills no option /
# alias maps (alias: False: the block inserts into neither).
#   "e10": the ZV-E10 II's branch (0xb0 rows): the ZV-E1's rows with 18 product columns, so from +0x40 on everything 8 bytes earlier
#           (condition +0x50, value +0x58, setting +0x5c, guide +0x60, inhibit +0x90); its leaves hold 18 columns and the row count at
#           +0x50; and a menu id is its data index (no {D, M} / {M, D} maps: dmmap False, the block inserts into neither).
#   "a67": the A6700's branch (0xa0 rows): the ZV-E10 II's records with 10 product columns, so everything after the columns another 0x10
#           earlier: rows (condition +0x40, value +0x48, inhibit +0x80); leaves (row count +0x40, rows +0x48, functions from +0x60,
#           guide words +0xa8, 0xb0 bytes); and the page record (count +0x50, children from +0x60).
#   "fx3": the FX3's branch (FX3, FX30, FX3A; 0x98 rows): one byte per product column (rows +0x1b, leaves +0x2b, 9 columns), so
#           everything after them 0x20 earlier than the A7C II's: rows (condition +0x38, value +0x40, inhibit +0x78), leaves (row count
#           +0x34, rows +0x38, functions from +0x50, 0xa0 bytes), the page record (count +0x44, children from +0x50). Sony finds a leaf
#           and an option by its number in two plain arrays (no trees to insert into), both full up to their last number, so the item
#           TAKES OVER a leaf the body never shows (takeover: the A7 IV branch's "Viewfinder Magnifi.", hidden in every column of the
#           FX3 family, with its two rows): the block points the two arrays' entries at its own copies and appends the leaf to Movie
#           Settings, as the ZV-E10 II kit's De-Squeeze menu takes over a hidden leaf. Its descriptor and rows are the hidden leaf's own
#           records (from the file) with the item's texts, columns, values and functions.
# fn_zero: the function words of a new row the block leaves empty (the condition and inhibit it points at its own when it installs);
# value_at: the row's value, setting and guide; leaf_columns / leaf_count_at: the descriptor's product columns and its row count;
# col_bytes / leaf_cols_at: a product column's size (2, or 1 on the FX3's) and where the descriptor's columns start (+0x2c, +0x2b);
# shift: how far the leaf's and the page record's fields after the product columns sit from the A7 IV's (rows pointer +0x58, functions
# from +0x70, children from +0x70); page_guards: the page record's bytes the module guards (title and help, the product flags), when
# they are not the A7 IV's places.
LAYOUTS = {"a7iv": {"row_bytes": 0x80, "columns": 20, "row_ptrs": (), "text_at": 0x08, "help_at": 0x10, "cols_at": 0x44, "alias": True,
                    "leaf_columns": 20, "leaf_count_at": 0x54, "dmmap": True, "shift": 0},
           "a7c2": {"row_bytes": 0xB8, "columns": 19, "row_ptrs": (0x58, 0x98), "cond_at": 0x58, "inhibit_at": 0x98,
                    "text_at": 0x08, "help_at": 0x10, "cols_at": 0x20, "alias": True,
                    "fn_zero": (0x58, 0x70, 0x98, 0xA0), "value_at": 0x60, "leaf_columns": 20, "leaf_count_at": 0x54, "dmmap": True, "shift": 0},
           "zve1": {"row_bytes": 0xB8, "columns": 19, "row_ptrs": (0x58, 0x98), "cond_at": 0x58, "inhibit_at": 0x98,
                    "text_at": 0x04, "help_at": 0x0C, "cols_at": 0x1C, "alias": False,
                    "fn_zero": (0x58, 0x70, 0x98, 0xA0), "value_at": 0x60, "leaf_columns": 20, "leaf_count_at": 0x54, "dmmap": True, "shift": 0},
           "e10": {"row_bytes": 0xB0, "columns": 18, "row_ptrs": (0x50, 0x90), "cond_at": 0x50, "inhibit_at": 0x90,
                   "text_at": 0x04, "help_at": 0x0C, "cols_at": 0x1C, "alias": False,
                   "fn_zero": (0x50, 0x68, 0x90, 0x98), "value_at": 0x58, "leaf_columns": 18, "leaf_count_at": 0x50, "dmmap": False, "shift": 0},
           "a67": {"row_bytes": 0xA0, "columns": 10, "row_ptrs": (0x40, 0x80), "cond_at": 0x40, "inhibit_at": 0x80,
                   "text_at": 0x04, "help_at": 0x0C, "cols_at": 0x1C, "alias": False,
                   "fn_zero": (0x40, 0x58, 0x80, 0x88), "value_at": 0x48, "leaf_columns": 10, "leaf_count_at": 0x40, "dmmap": False,
                   "shift": -0x10},
           "fx3": {"row_bytes": 0x98, "columns": 9, "col_bytes": 1, "row_ptrs": (0x38, 0x78), "cond_at": 0x38, "inhibit_at": 0x78,
                   "text_at": 0x04, "help_at": 0x0C, "cols_at": 0x1B, "alias": False,
                   "fn_zero": (0x38, 0x70, 0x78), "value_at": 0x40, "leaf_columns": 9, "leaf_cols_at": 0x2B, "leaf_count_at": 0x34,
                   "dmmap": False, "shift": -0x20, "takeover": True,
                   "leaf_relocated": (0x38, 0x50, 0x58, 0x60, 0x68, 0x88), "page_guards": ((0x00, 16), (0x10, 16), (0x38, 12), (0x48, 8))},
           # "fx6": the FX6's branch (a menu framework of its own): rows of 0x88 (option +0, text +4, help +0xc, one byte per product
           # column from +0x24, predicate +0x30, value +0x38, property +0x3c, guide +0x40, availability +0x70), leaves of 0xe0 (title +0,
           # help +4, columns +0x34, row count +0x3c, rows +0x40, functions from +0x68: predicate, value, set, two value reads, an action
           # +0x90, availability +0xc8). The item's page is a sub-page record with its own child list (subpage: see menu.c HAVE_SUBPAGE);
           # its descriptor is a template leaf's record (item.template) with the item's texts, columns, count and no pointers.
           "fx6": {"row_bytes": 0x88, "columns": 7, "col_bytes": 1, "row_ptrs": (0x30, 0x70), "cond_at": 0x30, "inhibit_at": 0x70,
                   "text_at": 0x04, "help_at": 0x0C, "cols_at": 0x24, "alias": False, "fn_zero": (0x30, 0x70), "value_at": 0x38,
                   "leaf_columns": 7, "leaf_cols_at": 0x34, "leaf_count_at": 0x3C, "dmmap": False, "shift": None, "subpage": True,
                   "rows_at": 0x40, "desc_len": 0xE0, "leaf_relocated": (0x40, 0x68, 0x70, 0x78, 0x80, 0x88, 0x90, 0xC8)}}


def item_images(body, files, n):
    """The new item's descriptor and its n rows (a stock row as the template, then the fields of a new option)."""
    lay = LAYOUTS[body["appfw"]["layout"]]
    tpl = body["appfw"]["row_template"]
    rel = relocated(files.app)
    need(tuple(k for k in range(0, lay["row_bytes"], 8) if tpl + k in rel) == lay["row_ptrs"],
         "the template row's pointers are not those of the %s layout" % body["appfw"]["layout"])
    if lay.get("takeover"):
        return takeover_images(body, files, n, rel)
    it = body["appfw"]["item"]
    ck = body["appfw"]["custom_key"]
    col = body["appfw"]["column"]
    d = bytearray(it["desc_len"])
    pk = lambda fmt, off, *v: struct.pack_into(fmt, d, off, *v)
    pk("<IIII", 0x00, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)       # title, +4, +8, help: the block's label ids
    pk("<I", 0x10, 0xFFFFFFFF)
    pk("<I", 0x14, body["appfw"]["page_menu_id"])                          # the parent page's menu id
    pk("<II", 0x18, ck["ev_on"], ck["ev_off"])                             # the key events: the custom key's press / release
    pk("<II", 0x20, it["screen"], it["key_screen"])
    pk("<H", 0x28, it["modal"])
    for c in range(lay["leaf_columns"]):
        pk("<H", 0x2C + 2 * c, 1 if c == col else 0)                       # listed for this body's product column only
    pk("<I", lay["leaf_count_at"], n)
    pk("<IIII", 0x60 + lay["shift"], 0xFFFFFFFF, it["no_setting"], it["guide"], 0)
    pk("<II", 0xB8 + lay["shift"], *it["desc_b8"])
    rows = bytearray()
    for k in range(n):
        if body["appfw"]["layout"] != "a7iv":
            rows += a7c2_row(body, files, k)
            continue
        r = bytearray(files.at(body["appfw"]["row_template"], 0x80))
        o = it["option0"] + k
        txt = body["appfw"]["off_text"] if k == 0 else 0xFFFFFFFF           # row 0: Sony's own "Off"; the others' texts are the block's labels
        struct.pack_into("<IIIIII", r, 0, o, o, txt, 0xFFFFFFFF, txt, 0xFFFFFFFF)
        struct.pack_into("<IIII", r, 0x30, 0, k, it["no_setting"], it["guide"])
        for c in range(20):
            struct.pack_into("<H", r, 0x44 + 2 * c, 1 if c == col else 0)
        struct.pack_into("<HHHHHHHH", r, 0x6C, *it["row_tables"])
        struct.pack_into("<I", r, 0x7C, 0)
        r[0x1E] = 0
        rows += r
    return bytes(d), bytes(rows)


def rela(app):
    """{place: value} of appFw.so's relative relocations (the pointers its records hold once the file is loaded at 0)."""
    e = catalib.Elf(app)
    dyn = next(p for p in e.ph if p[0] == 2)
    dt = {}
    for k in range(dyn[5] // 16):
        tag, val = struct.unpack_from("<qQ", app, dyn[2] + 16 * k)
        if tag == 0:
            break
        dt.setdefault(tag, val)
    out = {}
    base = e.off(dt[7])
    for k in range(dt[8] // 24):
        r_off, info, add = struct.unpack_from("<QQq", app, base + 24 * k)
        if info & 0xFFFFFFFF == 1027:                                        # R_AARCH64_RELATIVE
            out[r_off] = add
    return out


def takeover_images(body, files, n, rel):
    """The "fx3" layout's descriptor and rows: the hidden leaf's own records from the file (takeover.leaf and its rows), with the item's
    texts (the block's labels; row 0 Sony's "Off"), Movie Settings as the parent page, this body's column only, n rows, the common
    no-setting and guide words, and no pointers (the block puts its rows pointer and functions when it installs the item). Every pointer
    the hidden leaf and its rows hold is checked to be one the layout names, so nothing else of Sony's is left behind."""
    a = body["appfw"]
    lay, it, tk, col = LAYOUTS[a["layout"]], a["item"], a["takeover"], a["column"]
    leaf = tk["leaf"]
    need(it["desc_len"] == 0xC0 + lay["shift"], "the descriptor's length is not that of the %s layout" % a["layout"])
    need(tuple(k for k in range(0, it["desc_len"], 8) if leaf + k in rel) == lay["leaf_relocated"], "the hidden leaf's pointers are not the layout's")
    own, opts = n - moved_rows(body, n), option_numbers(body, n)
    need(files.u32(leaf + lay["leaf_count_at"]) >= own, "the hidden leaf has fewer rows than the item's states")
    rv = rela(files.app)
    need(rv.get(leaf + 0x58 + lay["shift"]) == tk["rows"][0], "the hidden leaf's rows are not the body file's")
    need(files.u32(leaf + 0x20) == it["screen"] and files.u32(leaf + 0x24) == it["key_screen"], "the hidden leaf's screens are not the item's")
    need(rv.get(tk["leaf_array"] + 8 * it["data_index"]) == leaf, "the leaf array's entry %d is not the hidden leaf" % it["data_index"])
    d = bytearray(files.at(leaf, it["desc_len"]))
    pk = lambda fmt, off, *v: struct.pack_into(fmt, d, off, *v)
    for k in lay["leaf_relocated"]:
        pk("<Q", k, 0)
    pk("<I", 0x00, 0xFFFFFFFF)                                               # title and help: the block's label ids
    pk("<I", 0x0C, 0xFFFFFFFF)
    pk("<I", 0x14, a["page_menu_id"])                                        # the parent page (Movie Settings' children all say so)
    for c in range(lay["leaf_columns"]):
        d[lay["leaf_cols_at"] + c] = 1 if c == col else 0
    pk("<I", lay["leaf_count_at"], n)
    pk("<III", 0x60 + lay["shift"], 0xFFFFFFFF, it["no_setting"], it["guide"])
    rows = bytearray()
    for k in range(n):
        r = tk["rows"][k]
        need(files.u32(r) == opts[k] and rv.get(tk["option_array"] + 8 * opts[k]) == r, "the option array's entry %d is not the body file's row %d" % (opts[k], k))
        need(tuple(x for x in range(0, lay["row_bytes"], 8) if r + x in rel) == lay["row_ptrs"], "the hidden leaf's row %d has other pointers" % k)
        rows += a7c2_row(body, files, k, tpl=tk["rows"][min(k, own - 1)])     # a moved row looks like the leaf's own last one
    if own < n:                                                              # the rows of another hidden leaf: Sony's option -> leaf table
        mv = tk["moved"]
        need(mv["table"] < files.seg0_end and all(files.u32(mv["table"] + 4 * o) == it["data_index"] for o in opts[:own]),
             "takeover.moved.table is not Sony's option -> leaf table")
        other = rv.get(tk["leaf_array"] + 8 * mv["leaf"])
        need(other and other != leaf and all(files.u32(mv["table"] + 4 * o) == mv["leaf"] for o in opts[own:]), "the moved rows are not of leaf %d" % mv["leaf"])
        need(files.at(other + lay["leaf_cols_at"] + col, 1) == b"\0", "leaf %d is shown on this body" % mv["leaf"])
        first, count = rv.get(other + 0x58 + lay["shift"]), files.u32(other + lay["leaf_count_at"])
        need(all((r - first) % lay["row_bytes"] == 0 and 0 <= (r - first) // lay["row_bytes"] < count for r in tk["rows"][own:n]),
             "a moved row is not one of leaf %d's" % mv["leaf"])
    return bytes(d), bytes(rows)


def option_numbers(body, n):
    """The option numbers of the item's n rows: one after the other from item.option0; on the "fx3" layout, whose hidden leaf has fewer rows
    than the item, the last ones are takeover.moved.options (rows of another leaf the body never shows, menu.c tk_moved)."""
    more = body["appfw"].get("takeover", {}).get("moved", {}).get("options", ())
    own = n - moved_rows(body, n)
    out = [body["appfw"]["item"]["option0"] + k for k in range(own)] + list(more)[:n - own]
    need(len(set(out)) == n, "the item has %d rows and %d option numbers" % (n, len(set(out))))
    return out


def moved_rows(body, n):
    """How many of the item's n rows take the number of another hidden leaf's row."""
    tk = body["appfw"].get("takeover", {})
    return max(0, n - (len(tk["rows"]) - len(tk["moved"]["options"]))) if "moved" in tk else 0


def a7c2_row(body, files, k, tpl=None):
    """Row k in the "a7c2" layout: Sony's template row with the new option's number, label, value, no setting, this body's column only,
    and no functions (the block puts its own at +0x58 / +0x98 when it installs the item)."""
    it, col, lay = body["appfw"]["item"], body["appfw"]["column"], LAYOUTS[body["appfw"]["layout"]]
    r = bytearray(files.at(tpl or body["appfw"]["row_template"], lay["row_bytes"]))
    o = option_numbers(body, k + 1)[k]
    txt = body["appfw"]["off_text"] if k == 0 else 0xFFFFFFFF
    if lay["alias"]:
        struct.pack_into("<IIIIII", r, 0, o, o, txt, 0xFFFFFFFF, txt, 0xFFFFFFFF)
    else:                                                                    # no alias word: option, text, -1, help, -1
        struct.pack_into("<IIIII", r, 0, o, txt, 0xFFFFFFFF, txt, 0xFFFFFFFF)
    for c in range(lay["columns"]):
        if lay.get("col_bytes", 2) == 1:
            r[lay["cols_at"] + c] = 1 if c == col else 0
        else:
            struct.pack_into("<H", r, lay["cols_at"] + 2 * c, 1 if c == col else 0)
    for at in lay["fn_zero"]:
        struct.pack_into("<Q", r, at, 0)
    struct.pack_into("<III", r, lay["value_at"], k, it["no_setting"], it["guide"])
    return bytes(r)


def fx6_images(body, files, n):
    """The "fx6" layout's descriptor and n rows: the template leaf's record (appfw.item.template, a Rec Format leaf) and row (row_template)
    with the item's texts (the block's labels; row 0 Sony's "Off"), this body's column only, n rows, the "no property" word, the values
    0..n-1, and no pointers (the block puts its rows pointer and functions when it installs the item). Every pointer the template records
    hold is checked to be one the layout names, so nothing else of Sony's is left behind."""
    a = body["appfw"]
    lay, it, col = LAYOUTS[a["layout"]], a["item"], a["column"]
    rel = relocated(files.app)
    tl, tr = it["template"], a["row_template"]
    need(tuple(k for k in range(0, lay["desc_len"], 8) if tl + k in rel) == lay["leaf_relocated"], "the template leaf's pointers are not the layout's")
    need(tuple(k for k in range(0, lay["row_bytes"], 8) if tr + k in rel) == lay["row_ptrs"], "the template row's pointers are not the layout's")
    d = bytearray(files.at(tl, lay["desc_len"]))
    for k in lay["leaf_relocated"]:
        struct.pack_into("<Q", d, k, 0)
    struct.pack_into("<II", d, 0x00, 0xFFFFFFFF, 0xFFFFFFFF)                 # title and help: the block's label ids
    for c in range(8):
        d[lay["leaf_cols_at"] + c] = 1 if c == col else 0
    struct.pack_into("<I", d, lay["leaf_count_at"], n)
    struct.pack_into("<II", d, 0x60, it["property"], it["guide"])            # no property of Sony's model: never in its refresh by property
    rows = bytearray()
    for k in range(n):
        r = bytearray(files.at(tr, lay["row_bytes"]))
        txt = a["off_text"] if k == 0 else 0xFFFFFFFF
        struct.pack_into("<II", r, 0x00, it["option0"] + k, txt)
        struct.pack_into("<I", r, lay["help_at"], txt)
        for c in range(8):
            r[lay["cols_at"] + c] = 1 if c == col else 0
        for at in lay["fn_zero"]:
            struct.pack_into("<Q", r, at, 0)
        struct.pack_into("<II", r, lay["value_at"], k, it["property"])
        rows += r
    return bytes(d), bytes(rows)


def fmt_mask(fs, name):
    """One state's values of one setting word as a mask, for menu.c FMTW (Off takes every value)."""
    if fs is None:
        return "0xffffffffU"
    need(isinstance(fs, dict) and name in fs, "a state names no values for the setting word %s" % name)
    need(all(0 <= v < 32 for v in fs[name]), "a value of %s is out of 0..31" % name)
    return "0x%xU" % sum(1 << v for v in fs[name])


def sony(body, files):
    """Sony's settings and steps in this body's appFw.so (steps.py), worked out once per file."""
    if not hasattr(files, "sony"):
        files.sony = steps.Steps(body, files, rela(files.app))
    return files.sony


class Konst:
    """The block's big tables, for the pages of the data slot behind the item's own page (menu.c KONST). add() gives the line of pool.h that
    names the table there; each begins at a multiple of eight."""

    def __init__(self):
        self.b = bytearray()

    def add(self, name, kind, data):
        at = len(self.b)
        self.b += data + bytes(-len(data) % 8)
        return "#define %s ((const %s *)(KONST + 0x%xUL))" % (name, kind, at)

    def sum(self):
        """menu.c konst_ok: eight bytes at a time."""
        h = KONST_SUM0
        for w, in struct.iter_unpack("<Q", self.b):
            h = ((h ^ w) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
        return h


def from_playback(body, F):
    """Whether this body's gates go in only on the way from Movie into playback (menu.c FROM_PLAYBACK): appfw.way_in = "playback". The player may
    be running then, so no state may change its instructions, but by the one step the body file's [player] names: emu_block.py runs every
    mixture of its old and new instructions in the camera's own player (player_cases)."""
    a = body["appfw"]
    if "way_in" not in a:
        need("player" not in body, "[player] is for a body whose gates go in from playback (appfw.way_in)")
        return False
    need(a["way_in"] == "playback" and "system_mode" in a, 'appfw.way_in is "playback", on a body that has a stills mode')
    changed = {F.step_order[F.rank[k]] for k in F.order if k[0] == A_CODE and any(v[k] != F.stock[k] for v in F.val)}
    need(changed == ({body["player"]["step"]} if "player" in body else set()),
         "gates that go in from playback change the player's instructions by the step [player] names, and by no other: %s" % (", ".join(sorted(changed)) or "none does"))
    return True


def labels(appfw, rows, title="Open Gate"):
    """The block's labels in the order of its tables: the item's title, the text of each row but Off's (Sony's own), and the title while a choice
    waits (menu.c title()): it names the way that puts the choice in place."""
    way = "playback" if "way_in" in appfw else "stills" if "system_mode" in appfw else "thumbnails"
    return [appfw["item"].get("title", title), *rows, "%s: go to %s" % (title, way)]   # item.title: local addition (FX3 Patch Kit, v8n)


def pool(body, F, files, tables, title="Open Gate"):
    """pool.h of one family and the tables it names: (text, the tables' bytes, the labels, av-cam window low, length)."""
    a = body["appfw"]
    K = Konst()
    n = len(F.states)
    need(a.get("layout") in LAYOUTS, "the body file names no known menu record layout")
    lay = LAYOUTS[a["layout"]]
    page, it, ck = a["page"], a["item"], a.get("custom_key")
    sub = bool(lay.get("subpage"))
    need(bool(ck) != bool(lay.get("takeover") or sub),
         "a body names custom-key tables unless its item takes over a hidden leaf or is on the FX6's branch (none found there)")
    lab = labels(a, [s[1] for s in F.states[1:]], title)
    need(all(len(s) < LABEL_BYTES and s.isascii() for s in lab), "a label is %d characters or more" % LABEL_BYTES)
    for (_n, row, _d), takes in zip(F.states[1:], F.takes[1:]):          # a row says which frame rates its gate is made for
        rates = [r for r in steps.RATE[F.fam] if any(r in x for x in takes.values())] if takes else steps.RATE[F.fam][:1]
        need(row.endswith(" (%sp)" % "/".join(r[:-1] for r in rates)), "the row %s does not name its frame rates, %s" % (row, "/".join(rates)))
    av_lo = F.av_window[0] & ~0xFFF
    av_len = (F.av_window[1] - av_lo + 0xFFF) & ~0xFFF
    hx8 = lambda b: ",".join("0x%02x" % x for x in b)
    delta = b"".join(F.delta)
    doff = [0]
    for dd in F.delta:
        doff.append(doff[-1] + len(dd))
    gcur, gs = 0, []
    for area, ad, ln in F.gspans:
        gs.append((ad, ln, area, gcur))
        gcur += ln
    lo = body["libobj"]
    so = files.data[lo.get("lib", "libObj.so")]                          # the resource manager's library (libObj.so on most branches)
    mo = files.data[lo.get("mktext_lib", lo.get("lib", "libObj.so"))]  # the text maker's
    if "lib" in lo:                                                     # a resource manager outside libObj.so (the FX6's): its exports checked
        v, d_, _t = files.symbol(lo["lib"], "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv")
        need(d_ and v == lo["inst"], "%s does not define the resource manager's getInstance at %#x" % (lo["lib"], lo["inst"]))
    if "mktext_symbol" in lo:
        v, d_, _t = files.symbol(lo["mktext_lib"], lo["mktext_symbol"])
        need(d_ and v == lo["mktext"], "%s does not define the text maker at %#x" % (lo["mktext_lib"], lo["mktext"]))
    cp = body["coprocessor"]
    fw = a.get("format_words")                                          # several setting words (the FX6's) in place of the File Format
    need(bool(fw) != ("file_format" in a), "a body names the File Format word or its setting words, one of them")
    keep = a.get("get_cache_ms", 0)                                     # the getter's short memory (menu.c GET_CACHE_MS): 0 or absent = none
    need(isinstance(keep, int) and not isinstance(keep, bool) and 0 <= keep <= 60000, "appfw.get_cache_ms: a whole number of ms, at most 60000")
    out = ["/* Generated by catalogue/features/open-gate-menu/src/ogmenu.py for the %s %s, %s. Do not edit. Every state byte from the kit's "
           "step tables. */" % (body["model"], body["firmware"], F.fam),
           "#define MAGIC 0x%08xu" % body["magic"],
           "#define APPFW_DLSYM 0x%xUL" % a["dlsym"],
           *(["#define APPFW_SYSTEM_MODE 0x%xUL" % a["system_mode"]] if "system_mode" in a else
             ["#define NO_SYSMODE 1                  /* no stills mode: always movie */"]),
           *(["#define FROM_PLAYBACK 1               /* a gate goes in only on the way from Movie into playback */"] if from_playback(body, F) else []),
           *(["#define APPFW_FILE_FORMAT 0x%xUL      /* the movie File Format variable (6 XAVC HS 4K, 7 XAVC S 4K) */" % a["file_format"]]
             if not fw else ["#define FMT_WORDS %d                   /* the setting words a state needs: %s */" % (len(fw), ", ".join(x["name"] for x in fw)),
                             "static const u32 FMTW_AT[FMT_WORDS] = { %s };" % ", ".join("0x%xU" % x["at"] for x in fw)]),
           *sony(body, files).defines(F.fam, [x and sony(body, files).takes_checked(F.fam, x) for x in F.takes]),
           *(["#define GET_CACHE_MS %dU              /* the getter keeps its answer this long (ms) */" % keep] if keep else []),
           "#define LIBOBJ_INST 0x%xUL" % lo["inst"], "#define LIBOBJ_MKTEXT 0x%xUL" % lo["mktext"], "#define LIBOBJ_IMPL 0x%xUL" % lo["impl"],
           "#define IMAGER 0x%xUL" % cp["imager"], "#define CTRL_DRVPARAM 0x%xU" % cp["ctrl_drvparam"], "#define REC 0x%xU" % cp["rec"],
           "#define MODE_ID 0x%xU" % F.mode, *(["#define MODE_ID2 0x%xU" % F.mode2] if F.mode2 else []),
           *(["#define NMORE %dU" % len(F.more), "static const u32 MORE_ID[NMORE] = { %s };" % ", ".join("0x%xU" % m for m in F.more)]
             if F.more and not F.mode2 else []),
           "#define CP_LO 0x%xUL" % cp["lo"], "#define CP_HI 0x%xUL" % cp["hi"],
           *(["#define WIDE_STATES 0x%xU                 /* the states with a 16:9 picture (bit k: state k) */" % sum(w << k for k, w in enumerate(F.wide))] if any(F.wide) else []),
           "#define HAVE_DMM %d" % bool(F.dmm),
           *["#define DMM_%s 0x%xU%s" % (k, v, "L" if k == "GLOBALS" else "") for k, v in (tables.dmm_places(body).items() if F.dmm else ())],
           "#define AVCAM_PHYS 0x%xUL" % body["avcam"]["phys"], "#define AV_LO 0x%xUL" % av_lo, "#define AV_LEN 0x%xUL" % av_len,
           '#define LM_SYM "%s"' % body["libmpr"]["symbol"], "#define LM_SYMVAL 0x%xUL" % lm_symbol(body, files),
           "#define NST %du" % n, "#define NSPAN %du" % len(F.spans), "#define IMGLEN %du" % len(F.order), "#define NGSPAN %du" % len(F.gspans),
           "#define NLABELS %du" % len(lab), "#define LABEL_BYTES %dU" % LABEL_BYTES,
           "#define HAVE_CODE %d" % bool(F.code_file),
           *(["#define NCODE %du                  /* the pages of av-cam.bin whose instructions a state changes, and the sum of each */" % len(F.code_file),
              "#define CODE_KVA 0x%xUL" % F.code_kva, "#define CODE_ALIGN 0x%xUL" % F.code_align, "#define CODE_SUM0 0x%xUL" % CODE_SUM0,
              "static const u32 CODE_AT[NCODE] = { %s };" % ", ".join("0x%xU" % p for p in F.code_sums),
              "static const u64 CODE_SUM[NCODE] = { %s };" % ", ".join("0x%xUL" % s for s in F.code_sums.values())] if F.code_file else []),
           "/* states: %s */" % "; ".join("%d %s" % (k, s[0]) for k, s in enumerate(F.states)),
           K.add("SPANS", "struct span", b"".join(struct.pack("<IHBB", ad, ln, ar, lv) for ar, ad, ln, lv in F.spans)),
           K.add("IMG0", "u8", F.img[0]), K.add("DELTA", "u8", delta),
           "static const u32 DOFF[NST + 1] = { %s };" % ", ".join(str(x) for x in doff),
           "static const u8 DBASE[NST] = { %s };" % ", ".join(str(x) for x in F.base),
           K.add("GSPANS", "struct gspan", b"".join(struct.pack("<IBBH", *g) for g in gs)), K.add("GBYTES", "u8", F.gbytes),
           *(["#define NDMMW %dU" % len(F.dmm), "static const struct dmmw DMM[NDMMW] = { %s };" % ", ".join("{ 0x%x, { %s } }" % (ad, hx8(v)) for ad, v in F.dmm)]
             if F.dmm else []),
           *(["static const u32 FMTW[NST][FMT_WORDS] = { %s };" % ", ".join("{ %s }" % ", ".join(fmt_mask(fs, x["name"]) for x in fw) for fs in F.formats)]
             if fw else []),
           "static const u32 ALIAS[NST] = { %s };" % ", ".join(str(x) for x in option_numbers(body, n)),
           "static const u32 VALUE[NST] = { %s };" % ", ".join(str(k) for k in range(n)),
           "/* the labels: %s */" % ", ".join(lab),
           K.add("LABELS", "struct label", b"".join(s.encode("ascii").ljust(LABEL_BYTES, b"\0") for s in lab)),
           "static const u32 G_INST[7] = { %s };" % ", ".join("0x%08x" % w for w in struct.unpack_from("<7I", so, lo["inst"])),
           "static const u32 G_MKTEXT[8] = { %s };" % ", ".join("0x%08x" % w for w in struct.unpack_from("<8I", mo, lo["mktext"]))]
    if "mktext_symbol" in lo:                                           # the maker found by its own export (menu.c MKTEXT_SYM)
        out += ['#define MKTEXT_SYM "%s"' % lo["mktext_symbol"], "#define MKTEXT_VAL 0x%xUL" % lo["mktext"]]
    rfr = a["rec_frame_rate"]["items"]
    need(2 <= len(rfr) <= 8 and all(len(x) == 2 for x in rfr), "appfw.rec_frame_rate.items: Sony's Rec Frame Rate items, a predicate and an availability each")
    need(bool(fw) != ("formats" in a["rec_frame_rate"]), "appfw.rec_frame_rate names the File Format of each item, on a body that has one File Format setting")
    if not fw:
        sony(body, files).rate_items(rfr, a["rec_frame_rate"]["formats"], F.takes)
    out += ["/* Sony's own Rec Frame Rate items: predicate (+0x70) and availability (+0xa8), on the A6700's branch 0x10 earlier */",
            "#define RFR_ITEMS(X) %s" % " ".join("X(0x%xUL, 0x%xUL)" % tuple(x) for x in rfr)]
    out += ["#define BUF_PHYS_LO 0x%xUL" % cp["buffer_phys"][0], "#define BUF_PHYS_HI 0x%xUL" % cp["buffer_phys"][1]]
    out += ["/* the rear-screen step's words (stock 16:9 letterbox, 3:2 fill) and their guards */",
            "#define NSCR %du" % len(F.screen), "#define NSGUARD %du" % len(F.screen_guards),
            K.add("SCR", "struct scrw", b"".join(struct.pack("<I4s4s", ad, s, f) for ad, s, f in F.screen)),
            K.add("SGUARD", "struct sguard", b"".join(struct.pack("<IB16s3x", ad, len(b), b) for ad, b in F.screen_guards))]
    desc, rows = item_images(body, files, n) if not sub else fx6_images(body, files, n)
    out += ["/* the new item: descriptor and rows baked (everything but the pointers and the label ids the block fills in) */",
            "#define D_A %d" % it["data_index"], "#define M_A %d" % it["menu_id"], "#define OPT0 %du" % it["option0"],
            *(["#define SEP_ALIAS %d" % it["sep_alias"], "#define SEP_OPTION %d" % it["sep_option"]] if lay["alias"] else []),
            "#define HAVE_ALIAS %d" % int(lay["alias"]), "#define HAVE_DMMAP %d" % int(lay["dmmap"]), "#define GROUP_A %d" % it["group"],
            "#define PAGE_VA 0x%xUL" % page, "#define PAGE_COUNT0 %dU" % a["page_count0"], "#define PAGE_COUNT_OFF 0x%xUL" % a["page_count_off"], "#define DESC_OFF 0x%xUL" % it["desc_off"],
            "#define ROWS_OFF 0x%xUL" % it["rows_off"], "#define DESCLEN %dU" % it["desc_len"]]
    if not sub:
        out += ["#define LEAF_ROWS_AT 0x%xUL" % (0x58 + lay["shift"]), "#define LEAF_FN_AT 0x%xUL" % (0x70 + lay["shift"]),
                "#define PAGE_KIDS_AT 0x%xUL" % (0x70 + lay["shift"])]
        need(it["desc_len"] == 0xC0 + lay["shift"], "the descriptor's length is not that of the %s layout" % a["layout"])
    else:
        # the FX6's branch: the sub-page record {id, title, count, 0, children}, its full child list copied into the data page with the
        # item last; Sony's leaf and option caches (each a pointer in the GOT to an array of 0x18-byte entries); the hook (module_header)
        need(it["desc_len"] == lay["desc_len"], "the descriptor's length is not that of the %s layout" % a["layout"])
        need(a["page_count_off"] == 8 and files.u32(page) == a["page_menu_id"], "the sub-page record is not the body file's")
        rv = rela(files.app)
        need(rv.get(page + 0x10) == a["kids0"], "the sub-page's child list is not the body file's")
        need(files.u32(page + 8) == a["page_count0"] and not files.u32(page + 0xC), "the sub-page's child count is not the body file's")
        last = a["kids0"] + 24 * (a["page_count0"] - 1)
        need(files.u64(last) == a["last_kid"] and rv.get(last + 8) and not files.u64(last + 16), "the sub-page's last child is not the body file's")
        c = a["cache"]
        need(rv.get(c["leaf_got"]) == c["leaf"] and rv.get(c["row_got"]) == c["row"], "the caches' pointers are not the body file's")
        need(c["leaf"] >= files.seg1_va and c["row"] >= files.seg1_va, "the caches are not in the data segment")
        need(it["data_index"] < c["leaves"] and it["option0"] + n <= c["rows"], "the item's numbers are past the caches' ends")
        kids_end = it["kids_off"] + 24 * (a["page_count0"] + 1)
        need(it["kids_off"] >= it["rows_off"] + n * lay["row_bytes"] and kids_end <= 0x1000 - 0x40, "the child list does not fit the data page")
        out += ["#define LEAF_ROWS_AT 0x%xUL" % lay["rows_at"], "#define PAGE_KIDS_AT 0x10UL", "#define HAVE_SUBPAGE 1",
                "#define KIDS_OFF 0x%xUL" % it["kids_off"], "#define KIDS0_VA 0x%xUL" % a["kids0"], "#define LAST_KID 0x%xUL" % a["last_kid"],
                "#define LC_GOT 0x%xUL" % c["leaf_got"], "#define LC_VA 0x%xUL" % c["leaf"],
                "#define RC_GOT 0x%xUL" % c["row_got"], "#define RC_VA 0x%xUL" % c["row"],
                "#define DESC_HELP_AT 0x04"]
    if F.step_order:
        out += ["#define RANKED 1                      /* the spans in the kit's step order: %s */" % ", ".join(F.step_order)]
    need(lay["dmmap"] or it["data_index"] == it["menu_id"], "a branch without {D, M} maps: the item's data index is its menu id")
    out += ["#define HAVE_TAKEOVER %d" % int(bool(lay.get("takeover"))), "#define HAVE_CKEY %d" % int(bool(ck))]
    if lay.get("takeover"):
        # the item takes over the hidden leaf: the two arrays' entries (the data segment, written in place), the leaf's page in the
        # read-only number -> page table (through /proc/self/mem: Movie Settings' children's page, as theirs)
        tk = a["takeover"]
        need(not a.get("containers") and not a.get("inserters"), "a takeover body names no containers")
        need(files.u32(tk["group_table"] + 4 * it["data_index"]) == tk["group_old"], "the hidden leaf's page in the table is not the body file's")
        need(tk["group_table"] < files.seg0_end, "the page table is in the first segment")
        out += ["#define LEAF_ARR 0x%xUL" % tk["leaf_array"], "#define OPT_ARR 0x%xUL" % tk["option_array"],
                "#define HOST_LEAF_VA 0x%xUL" % tk["leaf"], "static const u32 HOST_ROW_VA[NST] = { %s };" % ", ".join("0x%xU" % r for r in tk["rows"][:n]),
                "#define GROUP_AT 0x%xUL" % (tk["group_table"] + 4 * it["data_index"]), "#define GROUP_OLD %dU" % tk["group_old"],
                "#define NMOVED %d" % moved_rows(body, n)]
        if moved_rows(body, n):
            out += ["#define OPT_LEAF 0x%xUL" % tk["moved"]["table"], "#define MOVED_LEAF %dU" % tk["moved"]["leaf"]]
    else:
        conts = [k for k in CONTAINERS if (lay["alias"] or k not in ("oa", "al")) and (lay["dmmap"] or k not in ("dm", "md"))]
        need(sorted(a["containers"]) == sorted(conts) == sorted(a["inserters"]), "the body's containers are not those of its layout")
        out += ["#define C_%s 0x%xUL" % (k.upper(), a["containers"][k]) for k in conts]
        out += ["#define I_%s 0x%xUL" % (k.upper(), a["inserters"][k]) for k in conts]
    if ck:
        out += ["#define CK_BASE 0x%xUL" % ck["base"], "#define CK_HDR 0x%xUL" % ck["hdr"], "#define CK_COUNT 0x%xUL" % ck["count"],
                "#define CK_COL19 0x%xUL" % (4 + a["column"] * 14), "#define EV_ON %d" % ck["ev_on"], "#define EV_OFF %d" % ck["ev_off"],
                "#define EV_OLD %d" % ck["ev_old"], "#define C_EV 0x%xUL" % ck["event_map"], "#define CK_G0 0x%xUL" % ck["g0"],
                "#define CK_G0_NAME 0x%xU" % ck["g0_name"], "#define CK_TABS %d" % ck["tabs"], "#define CK_REF_SLOT %d" % ck["ref_slot"],
                "#define CK_REF_INDEX 0x%X" % ck["ref_index"], "#define CK_REF_COLUMNS { %s }" % ", ".join(str(x) for x in ck["ref_columns"]),
                "#define CK_G0_SLOTS %d" % ck["g0_slots"], "#define CK_HDR_ID 0x%X" % ck["hdr_id"], "#define CK_COUNT_MIN %d" % ck["count_min"],
                "#define CK_COUNT_MAX %d" % ck["count_max"], "#define CK_ITEM %dU" % ck["item_bytes"]]
        need(len(ck["ref_columns"]) == 14, "a custom-key column has 14 key-type bytes")
    fns = ["#define ROW_FNS 1", "#define ROW_COND_AT 0x%xU" % lay["cond_at"], "#define ROW_INHIBIT_AT 0x%xU" % lay["inhibit_at"]] \
        if lay["row_ptrs"] else ["#define ROW_FNS 0"]
    out += fns + ["#define ROW_BYTES %dU" % lay["row_bytes"], "#define ROW_TEXT_AT 0x%xU" % lay["text_at"], "#define ROW_HELP_AT 0x%xU" % lay["help_at"],
            K.add("TPL_DESC", "u8", desc), K.add("TPL_ROWS", "u8", rows)]
    need(len(desc) == it["desc_len"] and len(rows) == n * lay["row_bytes"], "the item's records have another length")
    need(it["rows_off"] + n * lay["row_bytes"] <= 0x1000 - 0x40 and it["desc_off"] + it["desc_len"] <= it["rows_off"], "the item does not fit its data page")
    out += ["/* bytes an earlier form of a step left behind: their places in the states' bytes, and the value accepted there */",
            "#define NLEFT %du" % len(F.left),
            "static const u32 LEFTOFF[NLEFT] = { %s };" % ", ".join(str(o) for o, _v in F.left),
            "static const u8 LEFTVAL[NLEFT] = { %s };" % ", ".join(str(v) for _o, v in F.left)]
    out += ["/* the tables in the data slot: their length and sum (menu.c konst_ok) */",
            "#define KONST_BYTES 0x%xUL" % len(K.b), "#define KONST_SUM0 0x%xUL" % KONST_SUM0, "#define KONST_SUM 0x%xUL" % K.sum()]
    return "\n".join(out) + "\n", bytes(K.b), lab, av_lo, av_len


# ---------------------------------------------------------------- the block

def zig():
    return [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc"]


def dmm_header_path(body, tables):
    """The kit's table of the raw write buffer's words for this body, or None when its states need none."""
    return tables.path("expected_dmm_%s.h" % body["tables"]["dmm"]) if body["tables"].get("dmm") else None


def compile_block(pool_text, dmm_header):
    """menu.c with this pool.h and the kit's dmm.h (None: a body without the raw write buffer's step): (text bytes, {symbol: address})."""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "menu.c").write_bytes((HERE / "menu.c").read_bytes())
        (td / "pool.h").write_bytes(pool_text.encode("ascii"))
        (td / "dmm.h").write_bytes(Path(dmm_header).read_bytes() if dmm_header else b"/* this body's states need no raw write buffer */\n")
        (td / "link.ld").write_text(LINK, encoding="ascii")
        obj, elf = td / "menu.o", td / "menu.elf"
        r = subprocess.run(zig() + CFLAGS + ["-c", str(td / "menu.c"), "-o", str(obj)], capture_output=True, text=True)
        need(r.returncode == 0, "the block does not compile:\n" + r.stderr[-2000:])
        r = subprocess.run(zig() + ["-target", "aarch64-linux-gnu", "-nostdlib", "-static", "-Wl,-T," + str(td / "link.ld"), str(obj), "-o", str(elf)],
                           capture_output=True, text=True)
        need(r.returncode == 0, "the block does not link:\n" + r.stderr[-2000:])
        return elf_text(elf.read_bytes())


def elf_text(b):
    """The .text section (at address 0) and the symbols of the linked block; refuses a data section or a relocation."""
    shoff, = struct.unpack_from("<Q", b, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", b, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + k * shentsize) for k in range(shnum)]
    names = secs[shstrndx]
    name = lambda s: b[names[4] + s[0]:b.index(b"\0", names[4] + s[0])].decode()
    by = {name(s): s for s in secs}
    bad = [n for n in by if n.startswith(".rela") or n in (".got", ".data", ".bss", ".dynamic")]
    need(not bad, "the block must have no data section or relocations: %s" % bad)
    t = by[".text"]
    need(t[3] == 0, "the block's text is not at address 0")
    text = b[t[4]:t[4] + t[5]]
    st, strs = by[".symtab"], secs[by[".symtab"][6]]
    sym = {}
    for k in range(st[5] // 24):
        st_name, _i, _o, _sh, value, _sz = struct.unpack_from("<IBBHQQ", b, st[4] + 24 * k)
        if st_name:
            sym[b[strs[4] + st_name:b.index(b"\0", strs[4] + st_name)].decode()] = value
    return text, sym


def block_image(body, code, sym):
    img = bytearray(code)
    img += bytes((-len(img)) % 0x10)
    need(struct.unpack_from("<II", img, 0) == (body["magic"], 1) and struct.unpack_from("<QQ", img, 8) == (0, 0), "the header is not first")
    struct.pack_into("<6I", img, 24, *[sym[k] for k in ENTRIES])
    return bytes(img)


# ---------------------------------------------------------------- the card module

def b_cond(site, target, cond):
    """An AArch64 conditional branch from `site` to `target`."""
    d = target - site
    need(d % 4 == 0 and -(1 << 20) <= d < (1 << 20), "a branch out of reach")
    return struct.pack("<I", 0x54000000 | ((d >> 2) & 0x7FFFF) << 5 | cond)


def relocated(app):
    """Every byte of appFw.so a relocation writes (RELA and PLT relocations): no guard or site may lie on one."""
    e = catalib.Elf(app)
    dyn = next(p for p in e.ph if p[0] == 2)
    dt = {}
    for k in range(dyn[5] // 16):
        tag, val = struct.unpack_from("<qQ", app, dyn[2] + 16 * k)
        if tag == 0:
            break
        dt.setdefault(tag, val)
    out = set()
    for table, size in ((7, 8), (0x17, 2)):
        if table in dt:
            base = e.off(dt[table])
            for k in range(dt[size] // 24):
                r_off, = struct.unpack_from("<Q", app, base + 24 * k)
                out.update(range(r_off, r_off + 8))
    return out


def module_header(body, files, image, sym):
    """What the loader's converter (loader/tools/pb2mod.module) takes: the guards and sites in appFw.so, the page pointer and the block.

    In the first segment: the file's first 16 bytes; when the body needs it, Sony's dialog branch (a site) with the 16 bytes before and
    after it. In the data segment: the page record's title, help and screens (+0x00..+0x1f) and its product flags (+0x3a..+0x59), not its
    child count or list, which the block changes when it installs the item. The pointer: the page's visibility function (+0x20)."""
    a = body["appfw"]
    app, delta = files.app, files.delta
    e = catalib.Elf(app)
    rel = relocated(app)
    s0 = [{"off": 0, "kind": 0, "stock": app[:16], "changed": b""}]
    dlg = a.get("dialog")
    if dlg:
        va = dlg["site"]
        old, new = app[va:va + 4], b_cond(va, dlg["target_new"], 1)
        need(old == b_cond(va, dlg["target_old"], 1), "the dialog site is not the b.ne the body file names")
        s0 += [{"off": va - 16, "kind": 0, "stock": app[va - 16:va], "changed": b""}, {"off": va, "kind": 1, "stock": old, "changed": new},
               {"off": va + 4, "kind": 0, "stock": app[va + 4:va + 20], "changed": b""}]
    page, sh = a["page"], LAYOUTS[a["layout"]]["shift"]
    # the page's title, flags and product columns as guards (up to the count, which the block changes: 0x10 bytes fewer on the A6700's)
    lay = LAYOUTS[a["layout"]]
    if lay.get("subpage"):
        # the FX6's branch: the sub-page record's id and title as guards (its count and list the block changes and checks itself); the
        # hook is the sub-page's Back leaf's predicate (+0x68), its texts, screens, columns and words as guards
        hk = a["hook"]
        pva = hk["leaf"] + hk["at"]
        need(e.relative(pva) == hk["old"], "the Back leaf's predicate is not the one the body file names")
        need(files.u32(page + a["page_count_off"]) == a["page_count0"], "the page's child count is not the body file's")
        ds = [{"off": page, "kind": 0, "stock": files.at(page, 8), "changed": b""}] + \
             [{"off": hk["leaf"] + o, "kind": 0, "stock": files.at(hk["leaf"] + o, 16), "changed": b""} for o in (0x00, 0x10, 0x20, 0x30)] + \
             [{"off": hk["leaf"] + 0x60, "kind": 0, "stock": files.at(hk["leaf"] + 0x60, 8), "changed": b""}]
        for x in s0 + ds:
            need(not rel & set(range(x["off"], x["off"] + len(x["stock"]))), "a guard or site is relocated: %#x" % x["off"])
        return {"lib": "appFw.so", "s0": s0, "ds": ds, "trees": [], "block": image,
                "ptr": [{"va": pva, "old": hk["old"], "new": sym["og_page_vis"]}] + sony(body, files).hooks(sym)}
    ds = [{"off": page + o, "kind": 0, "stock": files.at(page + o, n), "changed": b""}
          for o, n in lay.get("page_guards", ((0x00, 16), (0x10, 16), (0x3A, 16), (0x4A, min(16, 0x60 + sh - 0x4A))))]
    pva = page + 0x20
    need(e.relative(pva) == a["page_vis_old"], "the page's visibility function is not the one the body file names")
    need(files.u32(page + a["page_count_off"]) == a["page_count0"], "the page's child count is not the body file's")
    need(a["page_count_off"] in (0x60 + sh, 0x64 + sh), "the page's child count is at +0x60 or +0x64 (with the layout's shift)")
    need(not any(files.at(page + 0x70 + sh + 16 * a["page_count0"], 16)), "the page's next child slot is not free")
    for x in s0 + ds:
        need(not rel & set(range(x["off"], x["off"] + len(x["stock"]))), "a guard or site is relocated: %#x" % x["off"])
    return {"lib": "appFw.so", "s0": s0, "ds": ds, "trees": [], "block": image,
            "ptr": [{"va": pva, "old": a["page_vis_old"], "new": sym["og_page_vis"]}] + sony(body, files).hooks(sym)}


def when_checked(body, files, F):
    """On a body whose states take several setting words (the FX6's), the module's WHEN reads one of those words: checked in its file.

    Such a body has no NTSC/PAL word of its own: what a state is made for is a value of one of Sony's settings (the FX6's: Rec Format's
    Frequency). The body file names that setting's leaf and the model's property table. Here: the leaf is one of the page's own
    children; its property's read function (the table's entry, +0x28) is `adrp x0; ldr w0, [x0, #n]; ret` of the WHEN's place; the
    block's own setting check reads the same word (appfw.format_words); the WHEN's value is the one value every gate state takes for
    it. The loader's emulation puts a module's WHEN bytes at its place itself, so it can not tell a wrong place from a right one
    (the first FX6 design named another setting's word and passed every emulation): this check can."""
    a = body["appfw"]
    np, fw = a["ntsc_pal"], a.get("format_words")
    if not fw:
        return
    need(a["layout"] == "fx6" and all(k in np for k in ("word", "leaf", "props")),
         "appfw.ntsc_pal of a body with setting words names its word, its leaf and the property table")
    need([x["at"] for x in fw if x["name"] == np["word"]] == [np["place"]], "the WHEN's place is not the setting word %s" % np["word"])
    rv = rela(files.app)
    need(np["leaf"] in [rv.get(a["kids0"] + 24 * k + 8) for k in range(a["page_count0"])], "the WHEN's leaf is not a child of the page")
    getter = rv.get(np["props"] + 0x30 * files.u32(np["leaf"] + 0x60) + 0x28)     # the fx6 layout's leaf: its property at +0x60
    need(getter and getter + 12 <= files.seg0_end, "the property table names no read function for the WHEN's leaf")
    i0, i1, i2 = struct.unpack_from("<3I", files.app, getter)
    need(i0 & 0x9F00001F == 0x90000000 and i1 & 0xFFC003FF == 0xB9400000 and i2 == 0xD65F03C0,
         "the property's read function is not adrp x0, ldr w0, ret")
    imm = (i0 >> 5 & 0x7FFFF) << 2 | i0 >> 29 & 3
    word = (getter & ~0xFFF) + ((imm - (1 << 21) if imm >> 20 else imm) << 12) + (i1 >> 10 & 0xFFF) * 4
    need(word == np["place"], "the leaf's property is read at %#x, not at the WHEN's place" % word)
    need(len(np[F.fam]) == 1 and all(list(f[np["word"]]) == list(np[F.fam]) for f in F.formats[1:]),
         "%s: the WHEN's value is not the one value every state takes for %s" % (F.fam, np["word"]))


def when_op(body, fam):
    np = body["appfw"]["ntsc_pal"]                    # three words on most bodies; the FX6's one (its Frequency word, when_checked)
    return {"op": "when", "space": "app", "file": "appFw.so", "addr": hex(np["place"]), "bytes": struct.pack("<%dI" % len(np[fam]), *np[fam]).hex(),
            "choice": "video"}


def design_name(body, fam):
    return body["design"][fam]


def build(body_path, firmware, table_dirs, families=None):
    """The feature's inputs (catalogue/tools/records.py) for one body: one module per family, each with its WHEN record."""
    import import_design
    import pb2mod
    import records
    body = load_body(body_path)
    files = Files(body, firmware)
    tables = Tables(table_dirs)
    mods, report = [], []
    for fam in families or list(body["families"]):
        F = Family(body, fam, tables)
        when_checked(body, files, F)
        text, konst, *_ = pool(body, F, files, tables)
        code, sym = compile_block(text, dmm_header_path(body, tables))
        image = block_image(body, code, sym)
        H = module_header(body, files, image, sym)
        m = pb2mod.module(H, design_name(body, fam), "code")
        m["ops"].insert(0, when_op(body, fam))
        # the tables' pages, before anything of Sony's points at the block
        k = next(i for i, o in enumerate(m["ops"]) if o["op"] == "ptr" and o["file"] == "appFw.so")
        m["ops"][k:k] = [{"op": "write", "space": "app", "file": ".data", "addr": hex(0x1000 + o), "old": bytes(len(konst[o:o + 4096])).hex(),
                          "new": konst[o:o + 4096].hex()} for o in range(0, len(konst), 4096)]
        mods.append(m)
        report.append("%s %s: block %d B, tables %d B, %d states" % (fam, design_name(body, fam), len(image), len(konst), len(F.states)))
    modules, allocs = import_design.convert({"targets": [{"modules": mods}]}, records.Stock(files.app))
    inputs = {"design": design_name(body, (families or list(body["families"]))[0]), "design_build": body.get("design_build"),
              "from": "catalogue/features/open-gate-menu/src/ogmenu.py: menu.c with %s and the kit's step tables" % Path(body_path).name,
              # core interface 3: the first whose data slot has room for the tables beside the other items' (platform/core_api.json)
              "core_api_min": 3, "allocs": allocs, "modules": modules, "note": body.get("note", "")}
    records.check_inputs(inputs)
    return inputs, report


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ogmenu.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("pool", "build"):
        p = sub.add_parser(name)
        p.add_argument("body")
        p.add_argument("--firmware", required=True, help="the body's extracted update (the folder that holds 0700_part_image)")
        p.add_argument("--tables", required=True, help="the folders of the kit's step tables, separated by ';'")
        p.add_argument("--out", required=True)
        if name == "pool":
            p.add_argument("--family", required=True)
    a = ap.parse_args(argv)
    dirs = [Path(x) for x in a.tables.split(";") if x]
    try:
        if a.cmd == "pool":
            body = load_body(a.body)
            files, tables = Files(body, a.firmware), Tables(dirs)
            text, *_ = pool(body, Family(body, a.family, tables), files, tables)
            catalib.write_text(a.out, text)
            print("%s: pool.h of the %s %s, %s" % (a.out, body["model"], body["firmware"], a.family))
        else:
            inputs, report = build(a.body, a.firmware, dirs)
            catalib.write_text(a.out, catalib.dumps(inputs))
            print("\n".join(report))
            print("%s: %d module(s), %d record(s)" % (a.out, len(inputs["modules"]), sum(len(m["ops"]) for m in inputs["modules"])))
    except (Refused, steps.Wrong) as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
