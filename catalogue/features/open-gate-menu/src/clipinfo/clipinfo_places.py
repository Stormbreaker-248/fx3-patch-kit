# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Finds the places of the two "open gate clips that say what they are" steps in each body's own libmpr.so, by content and by reference.

    python -B clipinfo_places.py [BODY ...] [--firmware DIR] [--tables DIR[;DIR]] [--json places.json]

The model of every function is the A7 IV 6.02's own file: its instructions are compared with another body's, with the parts that depend on where a
function or a table lies left out (branch and call targets, page addresses, offsets into such a page). No address is carried over from one body to
another, and none is computed from a distance: a place counts when
  - the instructions are there exactly once (a function by all its instructions, the hook places by the block around them), and
  - the references agree: the call at the same place in a function that matches completely, an exported name, or the only caller.
Where a body's compiler made another form of a function (the FX3 line, the A6700), the references decide and the form is checked as far as the steps
and their emulation need it. Anything that does not fit stops the search for that body.

What the scripts here need (an option, or the environment variable in its place):
  --firmware DIR, AL_FIRMWARE      The body's extracted update, the folder that holds 0700_part_image (docs/FIRMWARE.md says how to get it); or a folder with
                                   several of them, each named as its firmware.toml says (extracted_as). Read from it: libmpr.so, and av-cam.bin for
                                   check_menu.py. firmware.toml has their places in the update and their checksums. When the A7 IV 6.02's update is
                                   there too, the places are searched for in the body's own file; when it is not, they come from places.json, and
                                   only for the very same file.
  --tables DIR[;DIR], AL_TABLES    May be left out. The kits' step tables (expected_*.h): each folder is a kit (github.com/ArcaneLantern/
                                   <body>-open-gate-test), a folder with several kits, or one with such tables in it or below it. With them the kits' real
                                   encoder steps are tried too, and it is checked that no other step uses the same bytes. Without them the little that is
                                   needed of the kit's 3840x2560 step comes from places.json. Only check_menu.py can not do without: it needs the
                                   tables of every step that the menu item uses.
  AL_CAMERAS, AL_MENU              The catalogue's cameras folder, and the Open Gate menu's src folder (check_menu.py). Left out: this repository's own.
  AL_ZIG_PYTHON                    A Python that has the ziglang package (0.13.0), for the builder. Left out: this one.
Python packages: numpy, capstone and pyelftools; the emulation also needs unicorn, the builder ziglang.
"""
import argparse
import functools
import hashlib
import io
import json
import os
import re
import struct
import sys
import tomllib
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # before numpy, whose maths library else sets memory aside for every processor core (0.7 GB with 24)
import numpy as np  # noqa: E402
from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs
from elftools.elf.elffile import ELFFile

BODIES = {                                              # folder of the tables: (model, firmware, the kit's suffix, the kit's 3840x2560 step)
    "a7iv": ("ILCE-7M4", "6.02", "a7iv", "ogfile2560_hs_s_v2"),
    "a7c2": ("ILCE-7CM2", "2.01", "c2", "ogfile2560_hs_s_c2_v2"),
    "a7cr": ("ILCE-7CR", "2.01", "a7cr", "ogfile2560_hs_s_a7cr_v2"),
    "fx2": ("ILME-FX2", "1.01", "fx2", "ogfile2560_hs_s_fx2_v2"),
    "a7s3": ("ILCE-7SM3", "5.01", "s3", "ogfile2560_hs_s_s3_v2"),
    "fx3": ("ILME-FX3", "7.02", "fx3", "ogfile2560_hs_s_fx3_v3"),
    "fx3a": ("ILME-FX3A", "2.02", "fx3a", "ogfile2560_hs_s_fx3_v3"),
    "zve1": ("ZV-E1", "2.02", "zv", "ogfile2560_hs_s_zv_v2"),
    "a7r5": ("ILCE-7RM5", "4.00", "a7r5", "ogfile2560_hs_s_a7r5_v2"),
    "fx30": ("ILME-FX30", "6.01", "fx30", "ogfile2560_hs_s_fx30_v2"),
    "zve10m2": ("ZV-E10M2", "1.02", "zve10m2", "ogfile2560_hs_s_zve10m2_v2"),
    "a6700": ("ILCE-6700", "2.00", "a6700", "ogfile2560_hs_s_a6700_v2"),
}

# every function by its place in the A7 IV 6.02 (libmpr.so: file offset = address in the first segment)
FN = {
    # the steps themselves
    "init": (0x252e30, "the clip XML's set-up: codec name, size, aspect, sound, camera"),
    "add_sps": (0x1d7268, "puts an H.264 SPS into the track's avcC record"),
    "add_nal": (0x1d77ec, "puts an HEVC VPS, SPS or PPS into the track's hvcC record"),
    "copy_sps": (0x20e624, "copies an H.264 parameter set (the function add_sps calls at the hook)"),
    "copy_nal": (0x20eac8, "copies an HEVC parameter set (the function add_nal calls at the hook)"),
    "layout_set": (0x233e84, "writes pixel, numOfVerticalLine and, when it is set, aspectRatio"),
    "level": (0x222714, "the codec level from codec, rows, rate and bit rate (what the header says today)"),
    "add_ps": (0x222e58, "takes a parameter set from the recorder and hands it to add_sps or add_nal"),
    # the emulation: the recorder's settings, the XML writer and reader
    "converter": (0x117da8, "the recording settings as the XML set-up wants them"),
    "xml_new": (0x252de0, "a new XML object"),
    "xml_codec": (0x2504fc, "which codec name a recording gets in the XML"),
    "xml_text": (0x25353c, "the XML text"),
    "xml_parse": (0x253e8c, "reads an XML text"),
    "xml_tables": (0x24ffd4, "fills the tables of codec names (called once, by mpr::Init)"),
    "xml_basic": (0x2543fc, "the basic information of a read XML"),
    "xml_marks": (0x254f88, "how many marks a read XML has"),
    "xml_status": (0x254304, "the clip status of a read XML"),
    # the emulation: the MP4 writer
    "file_new": (0x22a730, "a new file object"),
    "file_buffer": (0x22a774, "its buffer"),
    "file_open": (0x22af44, "opens a file on the card"),
    "file_close": (0x22a8b0, "closes it"),
    "mp4_new": (0x222994, "a new MP4 object"),
    "mp4_config": (0x222b18, "the track from the parameter row (codec, width, height, bit rate, rate)"),
    "mp4_open": (0x22a380, "opens the MP4 object on a file"),
    "mp4_head": (0x2234f4, "writes the first boxes"),
    "mp4_video": (0x2266cc, "one video sample"),
    "mp4_audio": (0x2230e0, "one sound chunk"),
    "mp4_xml": (0x223154, "the XML for the file's end"),
    "mp4_profile": (0x226c44, "the profile box"),
    "mp4_finish": (0x223600, "writes the last boxes"),
    # who calls the level function, and what the readers call: only for the references
    "level_a": (0x2241d8, "a caller of the level function"),
    "level_b": (0x224308, "a caller of the level function"),
    "moov": (0x224440, "builds the moov box"),
}
LENGTH = {"init": 126}                                  # up to the check of what the layout call returns; what follows is about the sound
PARAM = "_ZN3mpr16g_videoParamCombE"                    # the parameter table: 0x18 bytes a row, width at +4, height at +6
PARAM_USER = "_ZN3mpr15SetEncOpenParamERNS_13execEncOpen_tEP16AvbbcApi_EncOpenParam"
READ_MP4 = "_ZN3mpr20GetRecordInfoFromMp4EPKcRN10libXavcMp417MoviePropertyInfoE"
READ_XML = "_ZN3mpr24GetRecordInfoFromNrtMetaEPKcRN6NRTDEF16BasicInformationERSt6vectorINS2_8MarkTypeESaIS6_EE"      # + the clip status, on most bodies
WIDE = {0x2240CC: (0x224174,), 0x2256FC: (0x225728, 0x225B64, 0x225BA8), 0x225D30: (0x225D88,)}       # A7 IV 6.02: function of the MP4 writer -> its words
SIZES = {0: (3840, 2160), 1: (1920, 1080), 2: (3840, 2160), 4: (7680, 4320), 5: (3840, 2160), 7: (3840, 2160), 9: (3840, 2160), 11: (1280, 720)}


class Bad(Exception):
    """A place does not fit: the body gets no steps."""


def need(ok, text):
    if not ok:
        raise Bad(text)


HERE = Path(__file__).resolve().parent
KIT = "windows/tools/camera_tests/CT6_memory_read_check/helper"                      # where a kit has its tables


def folder(name, *up):
    """The folder a variable names, or the one that lies there in the repository: so many folders up, then down."""
    v = os.environ.get(name)
    if not v and up and len(HERE.parents) > up[0]:
        v = HERE.parents[up[0]].joinpath(*up[1:])
    need(v and Path(v).is_dir(), "%s (see the top of clipinfo_places.py)" % ("give the folder of the extracted update with --firmware" if name == "AL_FIRMWARE" else "set %s to the folder" % name))
    return Path(v)


def options(ap):
    """The two folders, as options."""
    ap.add_argument("--firmware", metavar="DIR", help="the body's extracted update, or a folder with several (or set AL_FIRMWARE)")
    ap.add_argument("--tables", metavar="DIR[;DIR]", help="the kits' step tables, if you have them (or set AL_TABLES)")


def parsed(ap):
    """The arguments; the two folders become their variables, for this process and the ones it starts."""
    a = ap.parse_args()
    os.environ.update((k, v) for k, v in (("AL_FIRMWARE", a.firmware), ("AL_TABLES", a.tables)) if v)
    return a


def camera_file(build, path):
    """A file of the unpacked update, by its place in it, or None."""
    d = folder("AL_FIRMWARE")
    return next((x for x in (d / build / path, d / path) if x.is_file()), None)


@functools.lru_cache(None)
def table_folders():
    """The folders with the kits' tables, in the order AL_TABLES has them."""
    out, held = [], lambda d: d.is_dir() and any(d.glob("expected_*.h"))
    if not os.environ.get("AL_TABLES"):
        return out
    for v in re.split("[;%s]" % os.pathsep, os.environ["AL_TABLES"]):
        d = Path(v)
        need(v and d.is_dir(), "no such folder of tables: %s (see the top of clipinfo_places.py)" % (v or "an empty name"))
        kits = [d / KIT] if held(d / KIT) else [x for x in sorted(d.glob("*-open-gate-test/" + KIT)) if held(x)]
        out += kits or [x for x in [d] + sorted(d.glob("*")) + sorted(d.glob("*/*")) if held(x)]
    need(out, "no expected_*.h in the folders given for the tables")
    return list(dict.fromkeys(out))


def source(name):
    """A source file of these scripts: beside them, or in src."""
    return next((x for x in (HERE / name, HERE / "src" / name) if x.is_file()), HERE / name)


def record(body):
    """The catalogue's record of a body's firmware."""
    model, firmware = BODIES[body][:2]
    return tomllib.loads((folder("AL_CAMERAS", 3, "cameras") / model / firmware / "firmware.toml").read_text(encoding="utf-8"))


ROW = re.compile(r"\{ (0x[0-9a-f]+), (\d+), (\d), \{ ([^}]*) \}, \{ ([^}]*) \} \}")


def rows_of(path, part="mp_lm"):
    """The rows of a table for libmpr.so (mp_av: av-cam.bin): [(offset, 1 a site or 0 a guard, the file's bytes, the new bytes)]."""
    t = path.read_text(encoding="ascii", errors="replace").split(part + "[]")
    if len(t) != 2:
        return []
    out = []
    for m in ROW.finditer(t[1].split("\n};")[0]):
        n = int(m.group(2))
        a, b = (bytes(int(x, 16) for x in m.group(k).split(","))[:n] for k in (4, 5))
        out.append((int(m.group(1), 16), int(m.group(3)), a, b))
    return out


class Library:
    """One body's libmpr.so."""

    def __init__(self, body):
        self.body = body
        self.model, self.firmware, self.suffix, self.step = BODIES[body]
        rec = record(body)
        f = rec["files"]["libmpr.so"]
        self.build = rec["extracted_as"]
        self.version = rec["version_txt"]
        at = camera_file(self.build, f["update_path"])
        need(at, "no %s of the %s %s in the folder of the extracted update" % (f["update_path"], self.model, self.firmware))
        self.d = at.read_bytes()
        self.sha256 = hashlib.sha256(self.d).hexdigest()
        need(len(self.d) == f["size"] and self.sha256 == f["sha256"], "libmpr.so is not the file of the catalogue's record")
        e = self.e = ELFFile(io.BytesIO(self.d))
        self.seg = [s for s in e.iter_segments() if s["p_type"] == "PT_LOAD"]
        a, b = self.seg
        need(a["p_vaddr"] == a["p_offset"] == 0 and a["p_flags"] == 5 and a["p_filesz"] == a["p_memsz"], "the first segment is not the readable and executable one")
        need(b["p_flags"] == 6 and b["p_offset"] > a["p_filesz"], "the second segment is not the writable one")
        t = e.get_section_by_name(".text")
        self.lo, self.size = t["sh_addr"], t["sh_size"]
        self.w = np.frombuffer(self.d, dtype="<u4", count=self.size // 4, offset=t["sh_offset"])
        self.words, self.counts = np.unique(self.w, return_counts=True)
        dyn = e.get_section_by_name(".dynsym")
        self.sym = {s.name: (s["st_value"], s["st_size"]) for s in dyn.iter_symbols() if s["st_shndx"] != "SHN_UNDEF" and s.name}

    def u32(self, a):
        return struct.unpack_from("<I", self.d, a)[0]

    def in_text(self, a):
        return self.lo <= a < self.lo + self.size

    def target(self, a):
        """Where the b or bl at the address goes (0: another instruction)."""
        w = self.u32(a)
        if w >> 26 not in (5, 0x25):
            return 0
        im = w & 0x3FFFFFF
        return a + 4 * (im - ((im >> 25) << 26))

    def is_bl(self, a):
        return self.u32(a) >> 26 == 0x25

    def end(self, lo):
        """The end of the function that starts there: the first return or jump away that no branch of the function goes past."""
        far = o = lo
        while o < lo + 0x8000:
            w = self.u32(o)
            if (w & 0xFF000010) == 0x54000000 or (w & 0x7E000000) == 0x34000000:
                im = (w >> 5) & 0x7FFFF
                far = max(far, o + 4 * (im - ((im >> 18) << 19)))
            elif (w & 0x7E000000) == 0x36000000:
                im = (w >> 5) & 0x3FFF
                far = max(far, o + 4 * (im - ((im >> 13) << 14)))
            elif w >> 26 == 5 and lo <= self.target(o) < lo + 0x4000:
                far = max(far, self.target(o))
            if (w == 0xD65F03C0 or w >> 26 == 5) and o >= far:
                return o + 4
            o += 4
        raise Bad("no end of the function at %#x" % lo)

    def calls(self, lo, hi):
        """The calls of a function to other functions of the library, in order: [(place, target)]."""
        return [(a, self.target(a)) for a in range(lo, hi, 4) if self.is_bl(a) and self.in_text(self.target(a))]

    def callers(self, target):
        """Every b and bl of the library that goes there."""
        op = self.w >> 26
        im = (self.w & 0x3FFFFFF).astype(np.int64)
        im -= (im >> 25) << 26
        t = self.lo + 4 * (np.arange(len(self.w)) + im)
        return [(int(self.lo + 4 * i), "bl" if op[i] == 0x25 else "b") for i in np.nonzero(((op == 5) | (op == 0x25)) & (t == target))[0]]

    def page_uses(self, at, r, page):
        """What a function makes of a page's address that an adrp puts into a register: [(place, address)] of every add, load and store with it, along every
        way from there, until the register gets another value (or, for x0 to x18, until a call)."""
        out, seen, todo = [], set(), [at + 4]
        names = {"x%d" % r, "w%d" % r}
        while todo:
            a = todo.pop()
            while a not in seen and a + 4 <= self.seg[0]["p_filesz"]:
                seen.add(a)
                v = self.u32(a)
                if v >> 5 & 31 == r:
                    im = v >> 10 & 0xFFF
                    if (v & 0xFFC00000) == 0x91000000:                              # add
                        out.append((a, page + im))
                    elif (v & 0x3B000000) == 0x39000000:                            # a load or store: the step is its size
                        out.append((a, page + (im << (4 if v >> 26 & 1 and v >> 23 & 1 else v >> 30))))
                if v >> 26 == 5:                                                    # b
                    a = self.target(a)
                    continue
                if (v & 0xFFFFFC1F) == 0xD65F0000 or (v & 0xFFFFFC1F) == 0xD61F0000:                    # ret, br
                    if v & 0x00400000 or r < 19:
                        break
                    todo += range(a + 4, self.end(a + 4), 4)                        # a switch: its cases are taken to follow, each of them a way
                    break
                if (v & 0xFF000010) == 0x54000000 or (v & 0x7E000000) == 0x34000000:
                    im = v >> 5 & 0x7FFFF
                    todo.append(a + 4 * (im - ((im >> 18) << 19)))
                elif (v & 0x7E000000) == 0x36000000:
                    im = v >> 5 & 0x3FFF
                    todo.append(a + 4 * (im - ((im >> 13) << 14)))
                elif v >> 26 == 0x25 or (v & 0xFFFFFC1F) == 0xD63F0000:             # bl, blr
                    if r < 19 or r == 30:
                        break
                else:
                    i = next(MD.disasm(self.d[a:a + 4], a), None)
                    if i is None or access(i)[1] & names:
                        break
                a += 4
        return out

    def refs(self, lo, hi):
        """Everything of the library that leads to an address from lo up to hi: jumps, calls, loads from beside the code, addresses made in one or two
        instructions, relocations, symbols, and what the file's headers name."""
        out = []
        for s in self.e.iter_sections():
            if not s["sh_flags"] & 4 or s["sh_type"] == "SHT_NOBITS":               # the sections with instructions
                continue
            w = np.frombuffer(self.d, dtype="<u4", count=s["sh_size"] // 4, offset=s["sh_offset"]).astype(np.int64)
            at = s["sh_addr"] + 4 * np.arange(len(w))
            signed = lambda x, bits: x - ((x >> (bits - 1)) << bits)
            i26, i19, i14 = 4 * signed(w & 0x3FFFFFF, 26), 4 * signed(w >> 5 & 0x7FFFF, 19), 4 * signed(w >> 5 & 0x3FFF, 14)
            i21 = signed((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21)
            for name, is_one, to in (("a jump or call", (w & 0x7C000000) == 0x14000000, at + i26),
                                     ("a jump", ((w & 0xFF000000) == 0x54000000) | ((w & 0x7E000000) == 0x34000000), at + i19),
                                     ("a jump", (w & 0x7E000000) == 0x36000000, at + i14),
                                     ("a load", (w & 0x3B000000) == 0x18000000, at + i19),
                                     ("an address", (w & 0x9F000000) == 0x10000000, at + i21)):
                out += [(name, int(at[k])) for k in np.nonzero(is_one & (to >= lo) & (to < hi))[0]]
            pages = (at & ~0xFFF) + (i21 << 12)
            for k in np.nonzero(((w & 0x9F000000) == 0x90000000) & (pages <= hi - 1) & (pages + 0xFFF >= lo))[0]:
                out += [("an address in two parts", a) for a, to in self.page_uses(int(at[k]), int(w[k]) & 31, int(pages[k])) if lo <= to < hi]
        dyn = self.e.get_section_by_name(".dynsym")
        for s in self.e.iter_sections():
            if s["sh_type"] == "SHT_RELA":
                for r in s.iter_relocations():
                    a = r["r_addend"] + (dyn.get_symbol(r["r_info_sym"])["st_value"] if r["r_info_sym"] else 0)
                    if lo <= a < hi or lo <= r["r_offset"] < hi:
                        out.append(("a relocation", r["r_offset"]))
        out += [("the symbol %s" % n, v) for n, (v, size) in self.sym.items() if lo <= v < hi or v < hi and lo < v + size]
        out += [("the header %s" % s["p_type"], s["p_offset"]) for s in self.e.iter_segments() if s["p_offset"] < hi and lo < s["p_offset"] + s["p_filesz"]]
        out += [("the dynamic entry %s" % x.entry.d_tag, x.entry.d_val) for x in self.e.get_section_by_name(".dynamic").iter_tags()
                if lo <= x.entry.d_val < hi and "SZ" not in x.entry.d_tag and x.entry.d_tag not in ("DT_NEEDED", "DT_SONAME", "DT_FLAGS", "DT_FLAGS_1")]
        return out + ([("the entry point", 0)] if lo <= self.e["e_entry"] < hi else [])

    # ---- content
    def pattern(self, lo, n):
        """n instructions as (value, mask) pairs, without what depends on the place."""
        out, pages = [], set()
        for o in range(lo, lo + 4 * n, 4):
            w, m = self.u32(o), 0xFFFFFFFF
            if w >> 26 in (5, 0x25):                                    # b, bl
                m = 0xFC000000
            elif (w & 0x9F000000) == 0x90000000:                        # adrp
                m = 0x9F00001F
                pages.add(w & 31)
            elif (w & 0xFFC00000) == 0x91000000 and ((w >> 5) & 31) in pages:       # add to such a page
                m = 0xFFC003FF
            elif (w & 0x3B000000) == 0x39000000 and ((w >> 5) & 31) in pages:       # load or store in such a page
                m = 0xFFC003FF
            elif (w & 0x3B000000) == 0x18000000:                        # load from beside the code
                m = 0xFF00001F
            elif (w & 0xFF000010) == 0x54000000 or (w & 0x7E000000) == 0x34000000:      # a branch that leaves the compared part: without its distance
                im = (w >> 5) & 0x7FFFF
                if not lo <= o + 4 * (im - ((im >> 18) << 19)) < lo + 4 * n:
                    m = 0xFF00001F
            out.append((w & m, m))
        return out

    def find(self, pat):
        """[(share of the instructions that match, address)], best first. The candidates are the places that hold one of the pattern's eight rarest
        whole instructions, so a second place with all of them can not be missed."""
        v = np.array([p[0] for p in pat], dtype=np.uint32)
        m = np.array([p[1] for p in pat], dtype=np.uint32)
        k = np.nonzero(m == 0xFFFFFFFF)[0]
        i = np.searchsorted(self.words, v[k])
        i[i == len(self.words)] = 0
        c = np.where(self.words[i] == v[k], self.counts[i], 1 << 30)
        cand = set()
        for j in np.argsort(c, kind="stable")[:8]:
            if c[j] < 20000:
                cand.update((np.nonzero(self.w == v[k[j]])[0] - k[j]).tolist())
        out = []
        for s in cand:
            if 0 <= s <= len(self.w) - len(pat):
                out.append((float(np.count_nonzero((self.w[s:s + len(pat)] & m) == v)) / len(pat), int(self.lo + 4 * s)))
        out.sort(key=lambda x: (-x[0], x[1]))
        return out[:12] or [(0.0, 0)]


MD = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
MD.detail = True


def access(i):
    """(registers read, registers written) of an instruction, by name, without the flags. The disassembler calls the first operand of a comparison
    written (capstone 5); a comparison writes the flags only."""
    rd, wr = ({MD.reg_name(r) for r in x} - {"nzcv"} for x in i.regs_access())
    return (rd | wr, set()) if i.mnemonic in ("cmp", "cmn", "tst", "ccmp", "ccmn") else (rd, wr)


def live(lib, fn, end, at, regs):
    """Which of the registers a function still reads after the instruction at the address, before writing them (its own instructions only; a call keeps
    everything, so a value held across two calls shows too)."""
    names = {}
    for r in regs:
        for n in ("x%d" % r, "w%d" % r):
            names[n] = r
    seen, todo, bad = {}, [(at + 4, frozenset(regs))], set()
    while todo:
        a, s = todo.pop()
        while fn <= a < end:
            s = s - seen.get(a, frozenset())
            if not s:
                break
            seen[a] = seen.get(a, frozenset()) | s
            i = next(MD.disasm(lib.d[a:a + 4], a), None)
            need(i is not None, "an instruction at %#x does not read" % a)
            rd, wr = ({names[r] for r in x if r in names} for x in access(i))
            for r in rd & s:
                bad.add((a, r))
            s = s - wr
            w = lib.u32(a)
            if i.mnemonic in ("ret", "br"):
                break
            if w >> 26 == 5:
                a = lib.target(a)
                continue
            if (w & 0xFF000010) == 0x54000000 or (w & 0x7E000000) in (0x34000000, 0x36000000):
                todo.append((int(i.op_str.split("#")[-1], 16), s))
            a += 4
    return sorted(bad)


def left_in(lib, starts, reg, stop):
    """What w<reg> holds when an instruction is reached that `stop` knows, along every way from each of `starts`: the number of the last `mov w<reg>, #...`,
    or None where it is anything else. A way that ends in a return before that does not count."""
    out, seen, todo = set(), set(), [(a, None) for a in starts]
    while todo:
        a, v = todo.pop()
        while (a, v) not in seen:
            seen.add((a, v))
            i = next(MD.disasm(lib.d[a:a + 4], a))
            if stop(i):
                out.add(v)
                break
            if i.mnemonic == "ret":
                break
            need(i.mnemonic != "br", "a jump at %#x that is not followed" % a)
            if i.mnemonic == "mov" and i.op_str.startswith("w%d, #" % reg):
                v = int(i.op_str.split("#")[1], 0) & 0xFFFFFFFF
            elif i.mnemonic in ("bl", "blr") and reg < 19 or access(i)[1] & {"w%d" % reg, "x%d" % reg}:
                v = None
            if i.mnemonic == "b":
                a = int(i.op_str[1:], 16)
                continue
            if i.mnemonic.startswith("b.") or i.mnemonic in ("cbz", "cbnz", "tbz", "tbnz"):
                todo.append((int(i.op_str.split("#")[-1], 16), v))
            a += 4
    return out


def cases(lib, lo):
    """Where a function's one switch leads: every case of its jump table, and where it goes for a number beyond the table."""
    ins = list(MD.disasm(lib.d[lo:lib.end(lo)], lo))
    at = [k for k, i in enumerate(ins) if i.mnemonic == "br"]
    need(len(at) == 1 and at[0] >= 7, "%d switches in the function at %#x" % (len(at), lo))
    limit, past, page, low, load, base, target = part = ins[at[0] - 7:at[0]]
    need([i.mnemonic for i in part] == ["cmp", "b.hi", "adrp", "add", "ldrh", "adr", "add"] and load.op_str.endswith("uxtw #1]") and target.op_str.endswith("sxth #2"),
         "the switch at %#x has another form" % ins[at[0]].address)
    num = lambda i: int(i.op_str.split("#")[-1], 0)
    table, n = num(page) + num(low), num(limit) + 1
    return [num(base) + 4 * x for x in struct.unpack_from("<%dh" % n, lib.d, table)] + [num(past)]


def by_lines(lib, lo):
    """Where Sony's level function picks the answer for an HEVC picture by its lines (its argument's +0x28): 2160, 4320, 1080, or none of them. Found by what
    the instructions do; the branches say where each answer is, and what it is is read there. {"mov": [place, register], "eq": [place of the branch for 4320
    lines, its target], "ne": [place of the branch for none of them, its target], "to_2160": the answer for 2160 lines}"""
    ins = list(MD.disasm(lib.d[lo:lib.end(lo)], lo))
    num = lambda i: int(i.op_str.split("#")[-1], 0) if "#" in i.op_str and "]" not in i.op_str else None
    regs = lambda i: re.findall(r"\b[wx]\d+", i.op_str)
    hit = []
    for k in range(len(ins) - 7):
        load, c1, b1, mov, c2, b2, c3, b3 = part = ins[k:k + 8]
        if [i.mnemonic for i in part] == ["ldrh", "cmp", "b.eq", "mov", "cmp", "b.eq", "cmp", "b.ne"] and load.op_str.endswith("[x1, #0x28]"):
            r, n = regs(load)[0], regs(mov)[0]
            if [num(i) for i in (c1, mov, c3)] == [2160, 4320, 1080] and regs(c1) == regs(c3) == [r] and regs(c2) == [r, n]:
                hit.append({"mov": [mov.address, int(n[1:])], "eq": [b2.address, num(b2)], "ne": [b3.address, num(b3)], "to_2160": num(b1)})
    need(len(hit) == 1, "the level function chooses by lines at %d places" % len(hit))
    p = hit[0]
    said = [left_in(lib, [a], 0, lambda i: i.mnemonic == "ret") for a in (p["to_2160"], p["eq"][1], p["ne"][1])]
    need(said == [{150, 153, 156}, {180, 183}, {123}], "the level function's answers for 2160, 4320 and other lines: %s" % said)       # 5.0 to 5.2, 6.0 and 6.1, 4.1
    return p


def sonys_lines(lib, fn):
    """The numbers of lines that the level function is asked about in Sony's own modes. Its two callers fill avcC and hvcC of a new file from the file's track,
    and the function that sets the track up has a number of its own for each of its formats (one switch)."""
    def calls(f):
        out = [x for x in lib.refs(f, f + 4) if x[0] != "the header PT_LOAD"]       # that header holds all of the code
        need(all(k == "a jump or call" for k, _ in out), "not only calls lead to %#x: %s" % (f, out))
        return [a for _, a in out]
    inside = lambda a, f: f < a < lib.end(f)
    asks = [fn["level_a"], fn["level_b"]]
    c = calls(fn["level"])
    need(len(c) == 2 and all(any(inside(a, f) for f in asks) for a in c), "the level function has other callers")
    c = [calls(f) for f in asks]
    need(all(len(x) == 1 and inside(x[0], fn["moov"]) for x in c), "avcC and hvcC are filled elsewhere too")
    lo = fn["mp4_config"]
    put = [i for i in MD.disasm(lib.d[lo:lib.end(lo)], lo) if i.mnemonic == "strh" and i.op_str.endswith("[x0, #0x40]")]
    need(len(put) == 1, "the track's lines are set at %d places" % len(put))
    return left_in(lib, cases(lib, lo), int(put[0].op_str[1:].split(",")[0]), lambda i: i.address == put[0].address)


def places(lib, model):
    """Every place of one body: {"steps": ..., "emulation": ..., "why": ...}."""
    why = {}
    got, ref = {}, {}
    twins = {}
    for name, (a7, _) in FN.items():
        n = LENGTH.get(name) or min((model.end(a7) - a7) // 4, 400)
        best = lib.find(model.pattern(a7, n))
        got[name] = (best[0][0], best[0][1], best[1][0] if len(best) > 1 else 0.0, n)
        twins[name] = [x for s, x in best if s == best[0][0]]
    # the calls at the same places in the functions that match (all but one or two instructions, there once)
    for name, (share, a, nxt, n) in got.items():
        if share >= 0.98 and nxt < 0.9:
            for o in range(0, 4 * n, 4):
                t = model.target(FN[name][0] + o)
                if model.is_bl(FN[name][0] + o) and model.in_text(t):
                    need(lib.is_bl(a + o), "%s: no call at %#x" % (name, a + o))
                    ref.setdefault(t, set()).add(lib.target(a + o))
    fn = {}
    for name, (a7, _) in FN.items():
        share, a, nxt, n = got[name]
        r = ref.get(a7, set())
        need(len(r) <= 1, "%s: the references do not agree (%s)" % (name, [hex(x) for x in r]))
        if r:
            t = next(iter(r))
            need(share < 0.9 or t in twins[name], "%s: content says %#x, the calls say %#x" % (name, a, t))
            fn[name] = t
            why[name] = "called at the same place in a function that matches; %d%% of its %d instructions" % (100 * share, n)
        elif share == 1.0 and nxt < 1.0:
            fn[name] = a
            why[name] = "all %d instructions, there once (the next best place has %d%%)" % (n, 100 * nxt)
        else:
            fn[name] = None
    # ---- the exported readers: their calls, in order
    rm = next(s for s in lib.sym if s.startswith(READ_XML))
    seq = lambda L, s: [t for _, t in L.calls(L.sym[s][0], L.sym[s][0] + L.sym[s][1])]
    a, b = seq(model, READ_MP4), seq(lib, READ_MP4)
    need(len(a) == len(b), "GetRecordInfoFromMp4 has other calls")
    a7name = {v[0]: k for k, v in FN.items()}
    for x, y in zip(a, b):
        k = a7name.get(x)
        if k:
            need(fn[k] in (None, y), "%s: GetRecordInfoFromMp4 calls %#x" % (k, y))
            fn[k] = y
            why[k] = why.get(k, "%d%% of the A7 IV's instructions" % (100 * got[k][0])) + "; the call at the same place in the exported mpr::GetRecordInfoFromMp4"
    # a short function with twins: the one that the exported mpr::CreateNrtMetaTakeData calls
    take = "_ZN3mpr21CreateNrtMetaTakeDataERNS_12MovieRecInfoERNS_10RecMngInfoEPhPj"
    c = [t for t in twins["xml_text"] if t in seq(lib, take)]
    need(got["xml_text"][0] == 1.0 and len(c) == 1 and fn["xml_text"] in (None, c[0]), "the function that gives the XML text: %s" % [hex(x) for x in c])
    fn["xml_text"] = c[0]
    why["xml_text"] = "all %d instructions; the one of %d such functions that the exported mpr::CreateNrtMetaTakeData calls" % (got["xml_text"][3], len(twins["xml_text"]))
    b = seq(lib, rm)
    for k in ("xml_new", "xml_parse", "xml_basic"):
        need(fn[k] in b, "%s is not called by the exported mpr::GetRecordInfoFromNrtMeta" % k)
        why[k] += "; called by the exported mpr::GetRecordInfoFromNrtMeta"
    tables = [t for _, t in lib.calls(*(lambda s: (s[0], s[0] + s[1]))(lib.sym["_ZN3mpr4InitERKNS_11initInParamE"]))]
    need(fn["xml_tables"] in tables, "mpr::Init does not call xml_tables")
    why["xml_tables"] += "; called by the exported mpr::Init"
    # ---- functions that lie next to each other in every build (one source file)
    for k, before in (("mp4_config", "mp4_new"), ("mp4_finish", "mp4_head")):
        a = lib.end(fn[before])
        need(model.end(FN[before][0]) == FN[k][0], "the A7 IV's own order")
        need(fn[k] in (None, a), "%s is not the function after %s" % (k, before))
        fn[k] = a
        why[k] = why.get(k, "%d%% of the A7 IV's instructions" % (100 * got[k][0])) + "; the function right after %s, as on the A7 IV" % before
    # ---- the XML set-up: the block that fills the layout, by its 19 instructions, inside a function with one caller
    lay = lib.find(model.pattern(0x252FBC, 19))
    need(lay[0][0] == 1.0 and (len(lay) < 2 or lay[1][0] < 1.0), "the layout block is not there exactly once")
    init = got["init"][1]
    need(got["init"][0] == 1.0 and got["init"][2] < 0.5 and init < lay[0][1] < lib.end(init), "the layout block is not in the XML set-up")
    c = lib.callers(init)
    need(len(c) == 1 and c[0][1] == "bl", "the XML set-up has not one caller: %s" % c)
    fn["init"] = init
    why["init"] = "all %d instructions up to the end of the layout block, there once; its only caller is the recorder at %#x" % (got["init"][3], c[0][0])
    hook_a = lay[0][1] + 0x48
    need(lib.is_bl(hook_a), "no call at the end of the layout block")
    stock_a = lib.target(hook_a)
    # what is called there: a jump on to the common function with the layout's number, as on the A7 IV
    m = model.target(0x253004)
    p = model.pattern(m, 2)
    need(all((lib.u32(stock_a + 4 * k) & p[k][1]) == p[k][0] for k in range(2)), "the layout function is another one")
    need(len(lib.callers(stock_a)) == 1, "the layout function has other callers")
    # ---- the recorder's settings converter: the last call before that whose function begins like the A7 IV's
    site = c[0][0]
    head = model.pattern(FN["converter"][0], 2)
    cand = [lib.target(a) for a in range(site - 0x100, site, 4) if lib.is_bl(a) and lib.in_text(lib.target(a))
            and all((lib.u32(lib.target(a) + 4 * k) & head[k][1]) == head[k][0] for k in range(2))
            and any(lib.u32(lib.target(a) + 4 * k) == 0x3900005F for k in range(16))]                      # strb wzr, [x2]
    need(len(set(cand)) == 1, "the settings converter: %s" % [hex(x) for x in cand])
    need(fn["converter"] in (None, cand[0]), "the settings converter is another function")
    fn["converter"] = cand[0]
    why["converter"] = "called by the recorder before the XML set-up with the settings; %d%% of the A7 IV's instructions" % (100 * got["converter"][0])
    # sizes of the set-up's parts, from the recorder's own copies after that call: whole, video part, sound part
    at = next(a for a in range(site - 0x100, site, 4) if lib.target(a) == cand[0])
    mov = [(lib.u32(a) >> 5) & 0xFFFF for a in range(at, site, 4) if (lib.u32(a) & 0xFFE0001F) == 0xD2800002]
    need(len(mov) >= 3 and mov[2] == 0x64 and mov[1] in (0x48, 0x50), "the parts of the set-up: %s" % [hex(x) for x in mov])
    strings = [(lib.u32(a) >> 10) & 0xFFF for a in range(at, site, 4) if (lib.u32(a) & 0xFFC0001F) == 0x91000000 and 0xC0 <= ((lib.u32(a) >> 10) & 0xFFF) < 0x140]
    need(len(strings) == 3 and strings[0] == (0x20 + mov[1] + 0x64 + 7) & ~7, "the texts of the set-up: %s" % [hex(x) for x in strings])
    # ---- the parameter sets: one caller each, both in add_ps
    for k in ("add_sps", "add_nal"):
        c = lib.callers(fn[k])
        need(len(c) == 1 and c[0][1] == "bl", "%s has not one caller" % k)
        if fn["add_ps"] is None:
            fn["add_ps"] = got["add_ps"][1]
            need(got["add_ps"][0] > 0.9, "add_ps")
            why["add_ps"] = "%d%% of its %d instructions, the only caller of add_sps and add_nal" % (100 * got["add_ps"][0], got["add_ps"][3])
        need(fn["add_ps"] < c[0][0] < lib.end(fn["add_ps"]), "%s is not called by add_ps" % k)
        why[k] += "; its only caller is add_ps"
    hook_s, hook_n = fn["add_sps"] + 0xF8, fn["add_nal"] + 0xE8
    need(lib.is_bl(hook_s) and lib.target(hook_s) == fn["copy_sps"], "the call in add_sps")
    need(lib.is_bl(hook_n) and lib.target(hook_n) == fn["copy_nal"], "the call in add_nal")
    missing = [k for k, v in fn.items() if v is None]
    need(not missing, "not found: %s" % missing)
    # ---- the parameter table: by its exported name, with the rows Sony ships, and used by the encoder's open request
    table, size = lib.sym[PARAM]
    rows = size // 0x18
    need(size % 0x18 == 0 and rows in (12, 13, 14) and table + size < lib.seg[0]["p_filesz"], "the parameter table")
    wh = [struct.unpack_from("<HH", lib.d, table + 0x18 * k + 4) for k in range(rows)]
    need(all(wh[k] == v for k, v in SIZES.items()), "the parameter table's rows are not Sony's: %s" % wh)
    need([k for k in range(rows) if wh[k][0] == 3840] == [0, 2, 5, 7, 9], "other rows are 3840 wide: %s" % wh)
    slot = [r["r_offset"] for r in lib.e.get_section_by_name(".rela.dyn").iter_relocations()
            if r["r_info_sym"] and lib.e.get_section_by_name(".dynsym").get_symbol(r["r_info_sym"]).name == PARAM]
    need(len(slot) == 1, "pointers to the parameter table: %s" % slot)
    s = lib.sym[next(n for n in lib.sym if n.startswith("_ZN3mpr15SetEncOpenParamE"))]
    uses = [a for a in range(s[0], s[0] + s[1], 4) if (lib.u32(a) & 0x9F000000) == 0x90000000 and page(lib, a) == slot[0] & ~0xFFF
            and any((lib.u32(a + 4 * k) & 0xFFC00000) == 0xF9400000 and ((lib.u32(a + 4 * k) >> 10) & 0xFFF) * 8 == slot[0] & 0xFFF for k in range(1, 12))]
    need(uses, "the encoder's open request does not use the parameter table")
    # ---- registers: nothing of the three functions waits in x9-x15 while the call at a hook runs
    for k, h in (("init", hook_a), ("add_sps", hook_s), ("add_nal", hook_n)):
        bad = live(lib, fn[k], lib.end(fn[k]), h, range(9, 18))
        need(not bad, "%s still needs %s after the call" % (k, bad))
    # ---- the free place: from the end of the first segment to the end of its page (or to the second segment's bytes in the file)
    a = lib.seg[0]["p_filesz"]
    end = min((a + 0xFFF) & ~0xFFF, lib.seg[1]["p_offset"])
    need(a % 4 == 0 and not any(lib.d[a:end]), "the end of the first segment is not empty")
    need(all(s["p_vaddr"] & ~0xFFF > a for s in lib.seg[1:]), "the second segment is mapped over the free place's page")
    need(not any(s["sh_offset"] < end and a < s["sh_offset"] + s["sh_size"] for s in lib.e.iter_sections() if s["sh_type"] not in ("SHT_NOBITS", "SHT_NULL")),
         "a section lies in the free place")
    to_it = lib.refs(a, end)
    need(not to_it, "something leads to the free place: %s" % to_it[:5])
    # ---- the level function's three words for HEVC heights that are none of Sony's (needed where the free place is too small for all three routines)
    lv = {}
    if got["level"][0] == 1.0:
        lv = by_lines(lib, fn["level"])
        m, o = by_lines(model, FN["level"][0]), fn["level"] - FN["level"][0]
        same = all(lv[k][0] == m[k][0] + o for k in ("mov", "eq", "ne")) and lv["to_2160"] == m["to_2160"] + o
        need(same, "the level function's words are not where the A7 IV has them")
        own = sonys_lines(lib, fn)
        need(own == {720, 1080, 2160, 4320} and own >= {h for _, h in wh}, "Sony's own modes have other numbers of lines: %s" % own)
        why["level_words"] = ("the one choice between 2160, 4320 and 1080 lines in the level function; each answer read from where the branch goes. Its only "
                              "callers fill avcC and hvcC of a new file, and Sony's own set-up of a file's track has 720, 1080, 2160 and 4320 lines")
    # ---- the words of the MP4 writer that the kits' steps change for a picture wider than 3840 (the emulation of a body without such a step needs them)
    wide = []
    for a7, words in WIDE.items():
        best = lib.find(model.pattern(a7, (model.end(a7) - a7) // 4))
        if best[0][0] == 1.0 and (len(best) == 1 or best[1][0] < 0.5):
            wide += [best[0][1] + a - a7 for a in words]
    need(all(lib.u32(a) == model.u32(b) for a, b in zip(wide, sum(WIDE.values(), ()))) or len(wide) < 5, "the MP4 writer's words for a wide picture")
    return {
        "model": lib.model, "firmware": lib.firmware, "suffix": lib.suffix, "step": lib.step, "build": lib.build, "version": lib.version, "sha256": lib.sha256,
        "free": [a, end], "table": table, "rows": rows, "table_pointer": slot[0], "table_used_at": uses[0],
        "hooks": {"layout": [hook_a, stock_a], "sps": [hook_s, fn["copy_sps"]], "nal": [hook_n, fn["copy_nal"]]},
        "level_words": lv, "wide": wide if len(wide) == 5 else [], "parts": {"size": mov[0], "video": mov[1], "sound": mov[2], "texts": strings},
        "fn": fn, "why": why, "share": {k: round(v[0], 3) for k, v in got.items()}, "xml_reader": rm, "init_caller": c and lib.callers(init)[0][0],
    }


MOVZ = lambda reg, imm: struct.pack("<I", 0x52800000 | imm << 5 | reg)


def wide_word(d, at):
    """One of the MP4 writer's words that a step for a picture wider than 3840 changes: (offset, the file's word, the new one, or none: the width goes in)."""
    w = d[at:at + 4]
    v = struct.unpack("<I", w)[0]
    return at, w, None if v & ~0x1F == 0x52800000 | 0x1E00 << 5 else MOVZ(v & 0x1F, 3840)


def wide_of(d, table, track, rows):
    """The five such words of one kit step, or none if it has no such words."""
    size = {o + i for o in track for i in (0, 4)}
    sites = {o: b for o, k, a, b in rows if k and len(a) == 4 and o < table and o not in size}
    w = next((struct.unpack("<HH", b)[0] for o, k, a, b in rows if k and o == table + 4 and len(b) == 4), 0)
    out = [x for x in (wide_word(d, o) for o in sorted(sites)) if sites[x[0]] == (x[2] or MOVZ(x[1][0] & 0x1F, w))]
    return out if len(out) == 5 else None


def kit(lib, p):
    """What only the kit's own steps can tell, from its tables (none if they do not have the body's 3840x2560 step): the window of av-cam.bin and one guard
    row of it, which every table has to have; the two places where the step sets the lines of the MP4's track (the width is in the next instruction);
    and, where the A7 IV's functions do not show them, the MP4 writer's words of a step for a wider picture."""
    f = next((d / ("expected_mp_%s.h" % lib.step) for d in table_folders() if (d / ("expected_mp_%s.h" % lib.step)).is_file()), None)
    if not f:
        return None
    first, size = (re.search(r"#define %s (0x[0-9a-f]+)UL" % n, f.read_text(encoding="ascii")).group(1) for n in ("MP_AV_FIRST", "MP_AV_BYTES"))
    off, _, old, _ = next(r for r in rows_of(f, "mp_av") if not r[1] and len(r[2]) == 16)
    t, end = p["table"], p["table"] + 0x18 * p["rows"]
    track = [o for o, k, a, b in rows_of(f) if k and not t <= o < end]
    need(len(track) == 2, "the kit's step has other places for the track's size: %s" % track)
    wide = p["wide"]
    for x in table_folders() if not wide else ():
        for g in sorted(x.glob("expected_mp_ogfile*.h")):
            rows = rows_of(g)
            if not wide and rows and all(lib.d[o:o + len(a)] == a for o, k, a, b in rows):
                wide = [o for o, _, _ in wide_of(lib.d, t, track, rows) or ()]
    return {"window": [first, size], "guard": [off, old.hex()], "track": track, "wide": wide}


def page(lib, a):
    w = lib.u32(a)
    im = ((w >> 5) & 0x7FFFF) << 2 | (w >> 29) & 3
    return (a & ~0xFFF) + ((im - ((im >> 20) << 21)) << 12)


@functools.lru_cache(None)
def the_model():
    """The A7 IV's library, which the others are compared with, or None when only another body's update is there."""
    rec = record("a7iv")
    f = rec["files"]["libmpr.so"]
    at = camera_file(rec["extracted_as"], f["update_path"])
    return Library("a7iv") if at and hashlib.sha256(at.read_bytes()).hexdigest() == f["sha256"] else None


def of(body):
    """(library, places) of a body. The places are searched for in its own file; without the A7 IV's file they come from places.json, and so does what the
    kit's tables would tell (kit) when they are not there. places.json counts for the very same file only."""
    model = the_model()
    lib = model if model and body == "a7iv" else Library(body)
    j = HERE / "places.json"
    saved = json.loads(j.read_text(encoding="utf-8")).get(body) if j.is_file() else None
    saved = saved if saved and saved["sha256"] == lib.sha256 else {}
    need(model or saved, "places.json has no places for this file, and the A7 IV's libmpr.so, the model, is not there")
    p = places(lib, model) if model else dict(saved)
    p["kit"] = kit(lib, p) or saved.get("kit")
    need(p["kit"], "the kit's step %s is neither in the tables given nor in places.json" % lib.step)
    return lib, p


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("body", nargs="*")
    ap.add_argument("--json", help="write the places here")
    options(ap)
    a = parsed(ap)
    model = the_model()
    if not model:
        print("The places are searched for by the A7 IV 6.02's libmpr.so, and that file is not there. The other scripts take them from places.json.")
        return 1
    out, bad = {}, 0
    for b in a.body or BODIES:
        try:
            p = out[b] = of(b)[1]
        except Bad as ex:
            print("%-8s LEFT OUT: %s" % (b, ex))
            bad += 1
            continue
        h = p["hooks"]
        print("%-8s free %#x..%#x (%d bytes)  table %#x (%d rows)  layout %#x -> %#x  sps %#x -> %#x  nal %#x -> %#x" % (
            (b, *p["free"], p["free"][1] - p["free"][0], p["table"], p["rows"]) + tuple(h["layout"]) + tuple(h["sps"]) + tuple(h["nal"])))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Bad as ex:
        sys.exit(str(ex))
