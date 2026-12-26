# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Tries the two steps "open gate clips that say what they are" on the PC: each body's own libmpr.so writes clips and reads them back (Unicorn).

    python -B emu_clipinfo.py [BODY ...] --firmware DIR [--tables DIR[;DIR]] [--part PART ...] [--jobs 4] [--pair DIR] [--json result.json]

For every body, with the pair's two tables (build_clipinfo.py makes them) laid over the file as the kits' engine and the camera's menu would do it:
  tables   guards and sites as in the file; the calls are refused without the routines, the routines can not go while a call leads there; no other table of
           the kits uses the same bytes
  routine  each routine alone, at the edges of what it checks: it changes x9-x11 and its few bytes, nothing else
  xml      the clip XML by the camera's own writer: every parameter row, frame rate and mode, with and without the change; Sony's own sizes byte for byte the
           same, every open gate size with its own width and lines and no aspect ratio, everything else the same
  level    the codec level the camera works out, for Sony's sizes and the open gate sizes
  mp4      whole MP4 files by the camera's own writer: only the level byte may differ, and it is the stream's own
  reader   the camera's own readers on today's clip and on the new one: the clip's record, the marks, the text written back; and what they do with "3:2"
  half     every half state: the routines without calls, and each selection of the calls

What this can not show: a real card, a real recording, the playback screen, other programs. Nothing here writes to a camera.
All parts of one body take about half a minute, --part level (with the parts before it) a few seconds. A process needs about 220 MB.

--firmware is the body's extracted update and --tables the kits' step tables, if you have them; the top of clipinfo_places.py explains both, and what else may
be given. The pair's two tables are looked for in --pair (DIR/<body> or DIR itself); without it in tab/<body> beside this file, then in --tables.
"""
import argparse
import functools
import itertools
import json
import os
import re
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import clipinfo_places as places
import emu_core as emu

HERE = Path(__file__).resolve().parent
BASE = emu.BASE
rows_of, MOVZ = places.rows_of, places.MOVZ
SIZES = [(3840, 2560), (5760, 3840), (4224, 2816), (4992, 3328), (6912, 2880)]
FOURK = (0, 2, 5, 7, 9)                                 # the rows whose picture is 3840x2160; 9 = XAVC S-I
HEVC = (4, 5, 6, 7, 8, 13)
LEVEL = ("level mov", "level eq", "level ne")           # the three words of Sony's level function, on a body without the third routine (places.json, level_words)
QUALITIES = (2, 6, 7, 8, 0xA, 0xB, 0xC, 0xD, 0xE, 0xF, 0x10, 0x11, 0x13, 0x14, 0x16, 0x19, 0x1A, 0x1B, 0x1C, 0x1D, 0x1E, 0x1F, 0x20, 0x25, 0x27, 0x28, 0x2E, 0x2F,
             0x30, 0x31, 0x32, 0x33)                    # the recorder's bit rates, by code
# frames a second by the recorder's code (for the time stamps; the camera's own numbers for the level are taken from its set-up)
RATES = {0: (24000, 1001), 1: (24, 1), 2: (25, 1), 3: (30000, 1001), 4: (50, 1), 5: (50, 1), 6: (60000, 1001), 7: (60000, 1001), 8: (100, 1),
         9: (120000, 1001), 10: (200, 1), 11: (240000, 1001)}
LAYOUT = b'<VideoLayout pixel="3840" numOfVerticalLine="2160" aspectRatio="16:9"/>'
NAME = b"A:/PRIVATE/M4ROOT/CLIP/C0001.MP4"
AVC1, HVC1 = 0x61766331, 0x68766331
RECORD = "_ZN3mpr13GetRecordInfoEjRN4sidb10recordInfoE"
# parameter sets as the camera's own encoder makes them (the level put in): kind -> (VPS or none, SPS, PPS, where the level is)
SETS = {
    "avc": (None, "677a0033b294d403c0043e40", "68ee3c80", 3),
    "hevc 4:2:2 10": ("40010c01ffff240800000300bd080000030000967024", "420101240800000300bd08000003000096b001e020021c4ddee4210208", "4401c0718112", 16),
    "hevc 4:2:0 10": ("40010c01ffff222000000300b000000300000300967024", "420101222000000300b00000030000030096a001e020021c4ddee4210208", "4401c0718112", 17),
    "hevc 4:2:0 8": ("40010c01ffff216000000300b000000300000300967024", "420101216000000300b00000030000030096a001e020021c5dee42102080", "4401c0718112", 17),
}
# a whole clip text, for the reader: what the recorder adds around the writer's own video part
CLIP = """<?xml version="1.0" encoding="UTF-8"?>
<NonRealTimeMeta xmlns="urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.20" xmlns:lib="urn:schemas-professionalDisc:lib:ver.2.10" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
	<TargetMaterial umidRef="1C02EA070C190C22380000000000000000000000000000000000000000000000"/>
	<Duration value="120"/>
	<LtcChangeTable tcFps="24" halfStep="false">
		<LtcChange frameCount="0" value="00000000" status="increment"/>
		<LtcChange frameCount="119" value="23040000" status="end"/>
	</LtcChangeTable>
	<CreationDate value="2026-12-25T12:34:56+09:00"/>
	<KlvPacketTable>
		<KlvPacket key="060E2B34010101050301020A02000000" frameCount="0" lengthValue="095F5265634D61726B" status="spot"/>
		<KlvPacket key="060E2B34010101050301020A02000000" frameCount="48" lengthValue="0A5F53686F744D61726B31" status="spot"/>
	</KlvPacketTable>
@VIDEO@
	<AudioFormat numOfChannel="1">
		<AudioRecPort port="DIRECT" audioCodec="LPCM16" trackDst="CH1"/>
	</AudioFormat>
	<Device manufacturer="Sony" modelName="@MODEL@" serialNo="12345"/>
	<RecordingMode type="normal" cacheRec="false"/>
	<AcquisitionRecord>
		<Group name="CameraUnitMetadataSet">
			<Item name="CaptureGammaEquation" value="s-log3-cine"/>
			<Item name="CaptureColorPrimaries" value="s-gamut3-cine"/>
			<Item name="CodingEquations" value="rec709"/>
		</Group>
	</AcquisitionRecord>
</NonRealTimeMeta>
"""


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# the kits' tables
def engine(mem, rows, back=False):
    """The kits' engine: a table is written only when every guard is as the table has it and every site is in one of its two forms."""
    for off, kind, old, new in rows:
        cur = mem[off:off + len(old)]
        if cur != old and not (kind and cur == new):
            return False
    for off, kind, old, new in rows:
        if kind:
            mem[off:off + len(old)] = old if back else new
    return True


@functools.lru_cache(None)
def all_tables():
    """Every level 19 table of the kits, if any were given: {step: file}. A step that is in several folders with other bytes is there once for each form."""
    out, seen = {}, set()
    for x in places.table_folders():
        for f in sorted(x.glob("expected_mp_*.h")):
            name = f.stem[len("expected_mp_"):]
            rows = tuple(rows_of(f))
            if name.startswith("clipinfo_") or (name, rows) in seen:                # this pair itself, once it is in such a folder
                continue
            seen.add((name, rows))
            out["%s (%s)" % (name, x.parents[4].name if x.as_posix().endswith(places.KIT) else x.name) if name in out else name] = f
    return out


def pair(body, suffix, at=None):
    """The two tables of a body's pair: [the routines, the calls]."""
    names = ["expected_mp_clipinfo_%s_%s_v1.h" % (suffix, k) for k in ("cave", "commit")]
    d = [Path(at) / body, Path(at)] if at else [HERE / "tab" / body]
    for x in d + ([] if at else places.table_folders()):
        if all((x / n).is_file() for n in names):
            return [x / n for n in names]
    raise places.Bad("no %s: build it with build_clipinfo.py, or name its folder with --pair" % names[0])


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# one body
class Cam:
    def __init__(self, body, say, at=None):
        self.body, self.say = body, say
        self.bad, self.done = [], 0
        self.lib, self.p = places.of(body)
        p = self.p
        self.fn = {k: BASE + v for k, v in p["fn"].items()}
        self.stock = self.lib.d
        self.cave, self.commit = (rows_of(f) for f in pair(body, p["suffix"], at))
        names = {v[0]: k for k, v in p["hooks"].items()}
        names.update({p["level_words"][k[6:]][0]: k for k in LEVEL if p["level_words"]})
        self.hooks = {}
        for off, kind, old, new in self.commit:
            if kind:
                places.need(off in names, "the calls' table changes a place that is not known: %#x" % off)
                self.hooks[names[off]] = (off, old, new)
        size = sum(len(a) for _, k, a, _ in self.cave if k)
        self.form = "short" if "nal" not in self.hooks else "row" if size > 200 else "lines"      # see clipinfo.S
        self.track = p["kit"]["track"]                                              # where the kit's steps set the size in the MP4's track
        self.L = L = emu.Lib(self.stock)
        self.check(not L.init_failed, "the library's own start-up: %s" % L.init_failed)
        L.call(self.fn["xml_tables"])
        self.now = set()                                                            # the bytes that are not the file's
        q = p["parts"]
        self.settings, self.video, self.sound = L.zalloc(0x1000), L.zalloc(0x80), L.zalloc(0x80)
        self.setup = L.zalloc(q["size"] + 0x20)
        self.text, self.length = L.zalloc(0x10000), L.zalloc(8)
        # a fresh XML object, once by the camera's own function; every later one is a copy of it (it depends on nothing)
        rw = L.segs[1]
        before = L.rd(BASE + rw["p_vaddr"], rw["p_memsz"])
        self.xml_at = L.mark()
        w = L.alloc(0x30)
        L.call(self.fn["xml_new"], w)
        self.xml_object = L.rd(self.xml_at, L.heap - self.xml_at)
        self.check(L.rd(BASE + rw["p_vaddr"], rw["p_memsz"]) == before, "a new XML object changes the library's own data")

    def check(self, ok, text):
        self.done += 1
        if not ok:
            self.bad.append(text)
        return ok

    # ---- what is in memory
    def lay(self, *parts):
        """Exactly these changes over the file: [(offset, the file's bytes, the new bytes)] each."""
        want = {}
        for off, old, new in itertools.chain(*parts):
            assert self.stock[off:off + len(old)] == old and len(old) == len(new)
            want.update((off + i, b) for i, b in enumerate(new))
        todo = {o: want.get(o, self.stock[o]) for o in self.now | set(want)}
        at, run = 0, b""
        for o in sorted(todo) + [1 << 40]:                                          # neighbouring bytes in one write, as the menu does it
            if run and o != at + len(run):
                if self.L.rd(BASE + at, len(run)) != run:
                    self.L.code(at, run)
                run = b""
            if o in todo:
                at, run = o if not run else at, run + bytes([todo[o]])
        self.now = set(want)

    def ours(self, *hooks):
        """The routines, and the named calls."""
        return [(o, a, b) for o, k, a, b in self.cave if k] + [self.hooks[h] for h in hooks]

    def rows(self, long=None, intra=None):
        """An open gate size in the parameter rows (row 9 is XAVC S-I)."""
        t = self.p["table"]
        out = []
        for k in FOURK:
            v = intra if k == 9 else long
            if v:
                o = t + 0x18 * k + 4
                out.append((o, self.stock[o:o + 4], struct.pack("<HH", *v)))
        return out

    # ---- the XML
    def new_xml(self):
        L = self.L
        L.release(self.xml_at)
        L.heap = self.xml_at + len(self.xml_object)
        L.wr(self.xml_at, self.xml_object)
        return self.xml_at

    def convert(self, comb, rate, vq, proxy=0, sq=0):
        """The recording's settings as the XML set-up gets them, by the camera's own function."""
        L, st = self.L, self.settings + 0x440
        for x, n in ((st, 0x200), (self.video, 0x80), (self.sound, 0x80)):
            L.wr(x, bytes(n))
        for o, x in ((4, proxy), (0x11C, rate), (0x120, comb), (0x124, vq), (0x134, 1 if sq else 0), (0x138, sq)):
            L.w32(st + o, x)
        L.call(self.fn["converter"], self.settings, st, self.video, self.sound)

    def formats(self):
        """What this body can record, by its own table of codec names: [(row, rate, quality, proxy, name code)]."""
        L, at = self.L, self.L.mark()
        L.wr(self.video, bytes(0x80))
        none = L.call(self.fn["xml_codec"], self.video) & 0xFFFFFFFF                # no codec: "no name"
        out = {}
        for proxy, comb, rate, vq in itertools.product((0, 1), range(self.p["rows"]), RATES, QUALITIES):
            if proxy and comb in FOURK:
                continue
            L.release(at)
            self.convert(comb, rate, vq, proxy)
            name = L.call(self.fn["xml_codec"], self.video) & 0xFFFFFFFF
            if name != none:
                out.setdefault((comb, rate, proxy, name), []).append(vq)
        return [(k, r, q, x, n) for (k, r, x, n), v in out.items() for q in sorted({v[0], v[-1]})]

    def xml(self, comb, rate, vq, proxy=0, sq=0):
        """The clip's XML by the camera's own functions: (code of the set-up, code of the text, text)."""
        L, f, q = self.L, self.fn, self.p["parts"]
        w = self.new_xml()
        v, a, s = self.video, self.sound, self.setup
        self.convert(comb, rate, vq, proxy, sq)
        L.wr(s, bytes(q["size"] + 0x20))
        L.wr(s, struct.pack("<hhbbbbb", 540, 2026, 12, 25, 12, 34, 56))
        L.wr(s + 0x20, L.rd(v, q["video"]))
        L.wr(s + 0x20 + q["video"], L.rd(a, q["sound"]))
        for o, x in zip(q["texts"], (b"Sony", self.p["model"].encode(), b"12345")):
            L.s_new(s + o, x)
        r = L.call(f["init"], w, s) & 0xFFFFFFFF
        L.w64(self.length, 0)
        r2 = L.call(f["xml_text"], w, self.text, 0x10000, self.length) & 0xFFFFFFFF
        return r, r2, L.rd(self.text, L.u32(self.length))

    def expect(self, old, comb, long, intra, on):
        """What a text must become."""
        size = intra if comb == 9 else long if comb in FOURK else None
        if not on or not size:
            return old
        new = b'<VideoLayout pixel="%d" numOfVerticalLine="%d"/>' % size
        if old[0]:
            return old                                                              # no text at all
        text, n = re.subn(rb'<VideoLayout pixel="3840" numOfVerticalLine="2160" aspectRatio="[^"]*"/>', new, old[2])
        return old[0], old[1], text if n == 1 else b"no layout to replace"

    # ---- the reader
    def read(self, text):
        L, f = self.L, self.fn
        w = self.new_xml()
        q = L.alloc(len(text) + 1)
        L.wr(q, text + b"\0")
        out = {"read": L.call(f["xml_parse"], w, q, len(text)) & 0xFFFFFFFF}
        bi, n, cs = L.zalloc(0x100), L.zalloc(8), L.zalloc(8)
        out["basic"] = L.call(f["xml_basic"], w, bi) & 0xFFFFFFFF
        out["marks"] = L.call(f["xml_marks"], w, n) & 0xFFFFFFFF
        out["status"] = L.call(f["xml_status"], w, cs) & 0xFFFFFFFF
        L.w64(self.length, 0)
        out["back"] = L.call(f["xml_text"], w, self.text, 0x10000, self.length) & 0xFFFFFFFF
        return out, (L.rd(bi, 0x100), L.u32(n), L.u32(cs)), L.rd(self.text, L.u32(self.length))

    # ---- the MP4
    def begin(self, comb, rate, vq):
        """A new MP4 file up to its first boxes: (code, the MP4 object, the file object)."""
        L, f = self.L, self.fn
        L.release(self.xml_at)
        o = L.zalloc(0x400)
        k = L.alloc(16)
        L.wr(k, struct.pack("<IIQ", 0x58415643, 0, 0xA00000))
        L.call(f["mp4_new"], o, k)
        c = L.zalloc(0x60)
        L.wr(c, struct.pack("<hhbbbbb", 540, 2026, 12, 25, 12, 34, 56))
        for x, v in ((0xC, comb), (0x14, vq), (0x18, rate), (0x1C, 1), (0x20, 1)):
            L.w32(c + x, v)
        code = L.call(f["mp4_config"], o, c)
        h = L.alloc(0x68)
        L.call(f["file_new"], h)
        L.call(f["file_buffer"], h, 0x20000)
        path = L.alloc(64)
        L.wr(path, NAME + b"\0")
        L.files.pop(NAME, None)
        for r in (L.call(f["file_open"], h, path, 0xE, L.zalloc(16)), L.call(f["mp4_open"], o, h, 0, 0, L.zalloc(16))):
            code = code or r
        return code & 0xFFFFFFFF, o, h

    def takes(self, comb, rate=None):
        """A format of the row that the camera's MP4 writer takes in the present state: (row, rate, quality)."""
        for k in sorted(self.formats_, key=lambda k: (k[1], k[3], k[2])):
            if k[0] == comb and rate in (None, k[1]) and self.begin(*k[:3])[0] == 0:
                return k[:3]
        return None

    def opens(self):
        """The MP4 writer's answer to every format in the present state: {(row, rate, quality): code}."""
        return {k[:3]: self.begin(*k[:3])[0] for k in self.formats_}

    def movie(self, comb, rate, vq, kind, level, xml, frames=2):
        """A small whole MP4 by the camera's own functions, header first to last box. The picture and sound data are left empty."""
        L, f = self.L, self.fn
        ok = lambda what, r: self.check(r & 0xFFFFFFFF == 0, "mp4 %s: %d (row %d, rate %d, quality %d)" % (what, r & 0xFFFFFFFF, comb, rate, vq))
        code, o, h = self.begin(comb, rate, vq)
        ok("config and open", code)
        z = L.zalloc(8)
        ok("head", L.call(f["mp4_head"], o, 0, 0, 0, z, 0))
        head = L.u64(z)
        for t, b in zip((2, 0, 1), self.sets(kind, level)):                         # as the encoder gives them: VPS, SPS, PPS
            if b:
                q = L.alloc(len(b))
                L.wr(q, b)
                ok("parameter set %d" % t, L.call(f["add_ps"], o, t, 1, len(b), q))
        size, num = 1000, RATES[rate]
        info = L.zalloc(0x30)
        for i in range(frames):
            pts = i * 90000 * num[1] // num[0]
            L.wr(info, struct.pack("<IIIIIIQBB", pts, pts, 0, 0, size, 0, head + 16 + i * size, i == 0, i == frames - 1))
            ok("frame", L.call(f["mp4_video"], o, info, 0))
        pcm = 48000 * 4
        ok("sound", L.call(f["mp4_audio"], o, head + 16 + frames * size, pcm, 48000, 0))
        q = L.alloc(len(xml))
        L.wr(q, xml)
        ok("xml", L.call(f["mp4_xml"], o, q, len(xml)))
        ok("profile", L.call(f["mp4_profile"], o, L.zalloc(0x40)))
        end = head + 16 + frames * size + pcm
        ok("finish", L.call(f["mp4_finish"], o, end, *[L.zalloc(8) for _ in range(5)]))
        ok("close", L.call(f["file_close"], h))
        d = L.files[NAME]
        d[head:head + 16] = struct.pack(">I4sQ", 1, b"mdat", 16 + frames * size + pcm)
        return bytes(d)

    @staticmethod
    def sets(kind, level):
        v, s, p, at = SETS[kind]
        s = bytearray.fromhex(s)
        s[at] = level
        if v:                                                                       # the VPS says it too, three bytes further on
            v = bytearray.fromhex(v)
            v[at + 3] = level
            v = bytes(v)
        return v, bytes(s), bytes.fromhex(p)

    def record(self, movie):
        """The clip's record by the camera's own mpr::GetRecordInfo, which the clip list and "Recover Image DB" ask: (code, record)."""
        L = self.L
        L.release(self.xml_at)
        L.files[NAME] = bytearray(movie)
        r = L.zalloc(0x800)
        L.wr(r + 0xC1, NAME + b"\0")
        code = L.call(BASE + L.syms[RECORD], 0, r) & 0xFFFFFFFF
        return code, L.rd(r, 0x800)


# ---------------------------------------------------------------------------------------------------------------------------------------------------
def boxes(d, lo=0, hi=None):
    """The MP4's boxes: (name, offset of its content, end)."""
    hi = len(d) if hi is None else hi
    while lo + 8 <= hi:
        n, t = struct.unpack_from(">I4s", d, lo)
        h = 8
        if n == 1:
            n, h = struct.unpack_from(">Q", d, lo + 8)[0], 16
        if n < h or lo + n > hi:
            return
        yield t, lo + h, lo + n
        skip = {b"moov": 0, b"trak": 0, b"mdia": 0, b"minf": 0, b"stbl": 0, b"stsd": 8, b"avc1": 78, b"hvc1": 78}.get(t)
        if skip is not None:
            yield from boxes(d, lo + h + skip, lo + n)
        lo += n


def level_of(d):
    """Where the level byte is in the file: (codec, offset)."""
    out = [(t, a + (1 + 2 if t == b"avcC" else 12)) for t, a, _ in boxes(d) if t in (b"avcC", b"hvcC")]
    return out[0] if len(out) == 1 else (None, 0)


def part_tables(c):
    """The tables themselves."""
    d = c.stock
    mem = bytearray(d)
    c.check(all(d[o:o + len(a)] == a for o, k, a, b in c.cave), "the routines' table does not fit the file")
    c.check(engine(mem, c.commit) is False and mem == d, "the calls are written although the routines are missing")
    c.check(engine(mem, c.cave), "the routines' table is refused")
    full = bytearray(mem)
    c.check(engine(mem, c.commit), "the calls' table is refused")
    c.check(engine(mem, c.cave, back=True) is False, "the routines can be taken out although calls lead there")
    c.check(engine(mem, c.commit, back=True) and mem == full, "the calls do not go back")
    c.check(engine(mem, c.cave, back=True) and mem == d, "the routines do not go back")
    sites = [(o, b) for o, k, a, b in c.commit if k]
    c.check(all(o % 4 == 0 and len(b) == 4 for o, b in sites), "a call that is not one aligned word")
    c.check(all(abs(x - y) >= 8 for (x, _), (y, _) in itertools.combinations(sites, 2)), "two calls next to each other")
    # every other table of the kits for this file: none of its bytes is one of ours, no guard of ours is changed by it, and no guard of it by us
    mine = {o + i for t in (c.cave, c.commit) for o, k, a, b in t if k for i in range(len(a))}
    guards = {o + i for t in (c.cave, c.commit) for o, k, a, b in t if not k for i in range(len(a))} - mine
    fit = {}
    for name, f in all_tables().items():
        rows = rows_of(f)
        same = sum(d[o:o + len(a)] == a for o, k, a, b in rows)
        if not rows or same < 0.8 * len(rows) or not any(k for _, k, _, _ in rows):
            continue
        fit[name] = rows
        s = {o + i for o, k, a, b in rows if k for i in range(len(a))}
        g = {o + i for o, k, a, b in rows if not k for i in range(len(a))}
        c.check(not s & mine, "%s changes our bytes" % name)
        c.check(not s & guards, "%s changes bytes we guard" % name)
        c.check(not g & mine, "%s guards bytes we change" % name)
    c.tables = fit
    c.say("%d other tables of the kits fit this file, none touches ours" % len(fit) if fit else "no other tables given")
    return {"other tables": len(fit)}


def gate(c, track, row):
    """Whether a level routine copies: the track's size and the size in the parameter row (none: Sony's own)."""
    row = row or (3840, 2160)
    if c.form == "row":
        return row[1] > 2160 and track in (row, (3840, 2160))
    return 2160 < track[1] and (c.form == "short" or track[1] < 4320)


def part_routine(c):
    """Each routine alone, from its first instruction to the first of Sony's function."""
    L, uc = c.L, c.L.uc
    writes = {}

    def wrote(uc_, access, at, n, value, user):
        for i in range(n):
            writes[at + i] = value >> 8 * i & 0xFF
    hook = uc.hook_add(emu.UC_HOOK_MEM_WRITE, wrote)
    entry = {}
    for n, (off, old, new) in c.hooks.items():
        if n not in LEVEL:
            w = struct.unpack("<I", new)[0]
            entry[n] = off + 4 * ((w & 0x3FFFFFF) - ((w >> 25 & 1) << 26))
            c.check(w >> 26 == 0x25 and c.cave[0][0] == 0 and any(o <= entry[n] < o + len(a) for o, k, a, b in c.cave if k), "%s does not lead to the routines" % n)
    sp = emu.STACK + 0x100000

    def alone(name, regs, want, text):
        uc.context_restore(L.start)                                                 # nothing left of the run before, whatever became of it
        junk = {k: 0xC0DE00000000 + 0x10001 * k for k in range(31)}
        junk.update(regs)
        for k, v in junk.items():
            L.setreg(k, v)
        uc.reg_write(emu.SP, sp)
        writes.clear()
        uc.emu_start(BASE + entry[name], BASE + c.p["hooks"][name][1])
        ok = uc.reg_read(emu.PC) == BASE + c.p["hooks"][name][1] and uc.reg_read(emu.SP) == sp
        other = [k for k in range(31) if k not in (9, 10, 11) and L.reg(k) != junk[k]]
        c.check(ok and not other and writes == want, "%s alone, %s: %s, registers %s, wrote %s instead of %s" % (name, text, ok, other, writes, want))
    L.release(c.xml_at)
    lay, frame, entry80, rec, ps, data, hvc = (L.zalloc(0x100) for _ in range(7))
    n0 = c.done
    rows = [None] + SIZES + [(3840, 2159), (3840, 2161), (3840, 0x8001)]
    for long, intra in itertools.product(rows, (None, (3840, 2560), (5760, 3840))):
        c.lay(c.rows(long, intra), c.ours())
        for width, key in itertools.product((0, 1280, 1920, 3839, 3840, 3841, 4096, 7680, 0x10F00), (0, 1)):
            L.wr(lay, struct.pack("<III", width, 2160, 0x5A5A5A01))
            L.w8(c.setup + 0x3C, key)
            w, h = (intra if key else long) or (3840, 2160)
            want = dict(enumerate(struct.pack("<H", w), lay)) if width == 3840 and h > 2160 else {}
            if want:
                want.update(enumerate(struct.pack("<II", h, 0), lay + 4))
            alone("layout", {2: lay, 20: c.setup}, want, "row %s, intra row %s, width %d, key frames %d" % (long, intra, width, key))
    tracks = [(1280, 720), (1920, 1080), (3840, 2160), (4096, 2160), (7680, 4320), (3840, 2161), (3840, 4319)] + SIZES
    L.w64(frame + 0x40, entry80)
    L.w64(entry80 + 0x58, hvc)
    for long in rows:
        c.lay(c.rows(long), c.ours())
        for track in tracks:
            L.wr(entry80 + 0xE, struct.pack("<HH", *track))
            on = gate(c, track, long)
            for have, level in ((0, 0), (1, 51), (1, 60), (1, 62)):
                L.wr(ps, struct.pack("<QQQ", 0, data if have else 0, 12))
                L.wr(data, bytes.fromhex("677a00%02xb294" % level))
                alone("sps", {1: rec, 2: ps, 29: frame}, {rec + 3: level} if on and have else {}, "row %s, track %s, level %d" % (long, track, level))
            if "nal" not in entry:
                continue
            for first, size, x, y in ((0x42, 40, 150, 1), (0x42, 40, 0, 183), (0x42, 18, 180, 0), (0x42, 17, 180, 0), (0x40, 40, 150, 1), (0x44, 40, 150, 1),
                                      (0x42, 40, 0, 0), (0x42, 40, 119, 1), (0x42, 40, 120, 1), (0x42, 40, 186, 1), (0x42, 40, 187, 1), (0x42, 40, 0, 255)):
                L.wr(data, bytes([first, 1]).ljust(16, b"\x01") + bytes([x, y]))
                level = x or y
                good = on and first == 0x42 and size >= 18 and 120 <= level <= 186
                alone("nal", {2: data, 3: size, 29: frame}, {hvc + 0x10: level} if good else {}, "row %s, track %s, first %#x, %d bytes, level %d %d" % (long, track, first, size, x, y))
    # upper halves: Sony's code hands sizes over as 32 bit values, so the rest of the register may hold anything
    if "nal" in entry:
        c.lay(c.rows((3840, 2560)), c.ours())
        L.wr(entry80 + 0xE, struct.pack("<HH", 3840, 2560))
        L.wr(data, bytes([0x42, 1]).ljust(16, b"\x01") + bytes([150, 0]))
        alone("nal", {2: data, 3: 0xFFFFFFFF00000028, 29: frame}, {hvc + 0x10: 150}, "a length with a filled upper half")
        alone("nal", {2: data, 3: 0xFFFFFFFF00000004, 29: frame}, {}, "a short length with a filled upper half")
    uc.hook_del(hook)
    c.say("%d runs of the routines alone (%s)" % (c.done - n0, {"row": "all three, by the parameter row", "lines": "all three, by the track's lines", "short": "two, by the track's lines"}[c.form]))


def part_xml(c):
    """The writer."""
    c.lay()
    c.formats_ = c.formats()
    formats = {k[:2] + k[3:]: k for k in c.formats_}.values()                       # the bit rate is not in the text: one for each codec name
    keys = [k[:4] + (0,) for k in formats]
    keys += [k[:4] + (s,) for k in formats if k[0] in (0, 5, 9) and k[1] == 0 for s in (1, 120)]      # slow and quick motion
    old = {k: c.xml(*k) for k in keys}
    c.check(all(v[:2] == (0, 0) and v[2].count(b"<VideoLayout ") == 1 for v in old.values()), "a format without a text")
    c.check(all(v[2].count(LAYOUT) == (k[0] in FOURK) for k, v in old.items()), "Sony's own texts are not as expected")
    c.check(set(FOURK) <= {k[0] for k in keys}, "a 4K row without a text")
    unnamed = sorted(set(range(c.p["rows"])) - {k[0] for k in keys})                # rows the camera has no codec name for: never a clip's
    c.check(all(any(k[0] == x and k[1] == r for k in keys) for x in FOURK for r in (0, 2, 3)), "a 4K format without 23.98, 25 or 29.97")
    c.first = {}                                                                    # one of each row: the lowest rate, the last quality
    for k in keys:
        if not k[4] and (k[0] not in c.first or k[1] == c.first[k[0]][1]):
            c.first[k[0]] = k
    none = (0, 0, 2, 0, 0)                                                          # a bit rate that does not exist: no text, and none with the change
    old[none] = c.xml(*none)
    c.check(old[none][0] != 0, "a text for a format that does not exist")
    keys.append(none)
    all_ = list(c.hooks)
    c.lay(c.ours(*all_))
    for k in keys:
        c.check(c.xml(*k) == old[k], "stock state, %s: another text" % (k,))
    n = 0
    for size in SIZES:
        # XAVC S and HS (rows 0, 2, 5, 7), XAVC S-I (row 9), and both
        one, two = list(c.first.values()), [c.first[0], c.first[9]]
        for long, intra, some in ((size, size, [k for k in keys if k[0] in FOURK] if size == SIZES[0] else one), (size, None, two), (None, size, two)):
            c.lay(c.rows(long, intra), c.ours(*all_))
            for k in some:
                n += 1
                c.check(c.xml(*k) == c.expect(old[k], k[0], long, intra, True), "%s / %s, %s: not the text it should be" % (long, intra, k))
        c.lay(c.rows(size, size))
        for k in two:
            c.check(c.xml(*k) == old[k], "%s without the change: the text is not today's" % (size,))
    # the kits' own encoder steps for this file
    steps, split = {}, []
    t, size = c.p["table"], 0x18 * c.p["rows"]
    for name, rows in sorted(c.tables.items()):
        sites = [(o, a, b) for o, k, a, b in rows if k]
        if not name.startswith("ogfile") or not any(t <= o < t + size for o, _, _ in sites):
            continue
        c.lay(sites)
        was = {k: c.xml(*c.first[k]) for k in (0, 5, 9)}                            # some old steps change the settings too
        c.lay(sites, c.ours(*all_))
        wh = [struct.unpack("<HH", c.L.rd(BASE + t + 0x18 * k + 4, 4)) for k in range(c.p["rows"])]
        if len({wh[k] for k in (0, 2, 5, 7)}) != 1:
            split.append(name)                                                      # a step for XAVC S or for XAVC HS alone: not for this pair (row 0 stands for all)
            continue
        c.check(all(wh[k] == struct.unpack_from("<HH", c.stock, t + 0x18 * k + 4) for k in range(c.p["rows"]) if k not in FOURK), "%s changes other rows" % name)
        steps[name] = {"long": wh[0], "intra": wh[9]}
        long, intra = (x if x[1] > 2160 else None for x in (wh[0], wh[9]))
        for k in (0, 5, 9):
            c.check(c.xml(*c.first[k]) == c.expect(was[k], k, long, intra, True), "%s, row %d: not the text it should be" % (name, k))
    c.old = old
    sizes = sorted({"%dx%d" % x for s in steps.values() for x in s.values() if x[1] > 2160})
    c.say("%d texts of %d formats the same in Sony's sizes, %d texts right with open gate sizes, and with %d real encoder steps (%s)%s" % (
        len(keys), len(formats), n, len(steps), " ".join(sizes) or "no tables given", "; not for " + " ".join(split) if split else ""))
    return {"formats": len(formats), "texts": len(keys), "open gate texts": n, "steps": steps, "not for": split, "rows without a name": unnamed,
            "example": c.expect(old[c.first[0]], 0, (3840, 2560), None, True)[2].decode()}


def asked(c):
    """What the camera's own MP4 set-up hands to the level function, for every format it takes: {the argument's 0x40 bytes: the formats}."""
    L, out, got = c.L, {}, []
    seen = L.uc.hook_add(emu.UC_HOOK_CODE, lambda *_: got.append(L.rd(L.reg(1), 0x40)), None, c.fn["level"], c.fn["level"])
    for k in c.formats_:
        del got[:]
        code, o, _ = c.begin(*k[:3])
        if code:
            continue
        L.call(c.fn["mp4_head"], o, 0, 0, 0, L.zalloc(8), 0)
        kind = kind_of(k[0])
        for x, b in zip((2, 0, 1), c.sets(kind, 51 if kind == "avc" else 150)):
            if b:
                q = L.alloc(len(b))
                L.wr(q, b)
                L.call(c.fn["add_ps"], o, x, 1, len(b), q)
        c.check(len(got) > 0, "%s: the level function is not asked" % (k,))
        for g in got:
            out.setdefault(g, []).append(k[:3])
    L.uc.hook_del(seen)
    return out


def level(c, arg, size=None):
    """The level function's answer to one such argument, with another size if one is given."""
    L, a = c.L, c.video
    if size:
        arg = arg[:0x28] + struct.pack("<HH", size[1], size[0]) + arg[0x2C:]
    L.wr(a, arg.ljust(0x80, b"\0"))
    return L.call(c.fn["level"], 0, a) & 0xFFFFFFFF


def level_word(arg):
    """(codec, width, height, frames a second as the camera writes them, kb/s, every frame a key frame) of such an argument."""
    codec, kbps, fps, h, w, intra = (struct.unpack_from(f, arg, o)[0] for f, o in (("<I", 0xC), ("<I", 0x10), ("<I", 0x20), ("<H", 0x28), ("<H", 0x2A), ("<I", 0x34)))
    return {AVC1: "H.264", HVC1: "HEVC"}.get(codec, hex(codec)), w, h, "%.5g" % (fps / 65536), kbps, intra


EDGES = (0, 1, 719, 720, 721, 1079, 1080, 1081, 2159, 2160, 2161, 2559, 2560, 2561, 2815, 2816, 2817, 3328, 3840, 4319, 4320, 4321, 65535)


def part_level(c):
    """What the camera works out by itself."""
    t = c.p["table"]
    c.lay()
    c.asked = args = asked(c)
    sony = {struct.unpack_from("<HH", c.stock, t + 0x18 * k + 4) for k in {k[0] for v in args.values() for k in v}}
    c.check({level_word(g)[1:3] for g in args} == sony, "other sizes than the parameter rows have")
    fourk = [g for g in args if level_word(g)[1:3] == (3840, 2160)]
    c.check({level_word(g)[0] for g in fourk} == {"H.264", "HEVC"}, "no 4K in both codecs")
    old = {g: level(c, g) for g in args}
    og = {(g, s): level(c, g, s) for g in fourk for s in SIZES}
    top = {g: level(c, g, (7680, 4320)) for g in fourk}                             # Sony's own answers for 8K
    one = [next(g for g in fourk if level_word(g)[0] == k and level_word(g)[3] == "23.976" and not level_word(g)[5]) for k in ("HEVC", "H.264")]
    edge = {(g, h): level(c, g, (3840, h)) for g in one for h in EDGES}
    for (g, s), v in og.items():
        codec, _, _, _, _, intra = level_word(g)
        c.check(v == (123 if codec == "HEVC" else 40) or intra, "%s, %s: %d" % (level_word(g), s, v))      # Sony's function has no answer for these sizes
    want = {("H.264", 23.976): 51, ("H.264", 25): 51, ("H.264", 29.97): 51, ("H.264", 50): 52, ("H.264", 59.94): 52, ("HEVC", 23.976): 150, ("HEVC", 25): 150,
            ("HEVC", 29.97): 150, ("HEVC", 50): 153, ("HEVC", 59.94): 153, ("H.264", 100): 60, ("H.264", 119.88): 60, ("HEVC", 100): 156, ("HEVC", 119.88): 156}
    have = {}
    for g in fourk:
        w = level_word(g)
        if not w[5]:
            have.setdefault((w[0], float(w[3])), set()).add(old[g])
    c.check(all(have.get(k) in ({v}, None) for k, v in want.items()) and all(k in have for k in want if k[1] in (23.976, 25, 29.97)), "Sony's own 4K levels: %s" % have)
    lo, hi = c.p["fn"]["level"], c.lib.end(c.p["fn"]["level"])
    changed = [n for n, (o, _, _) in c.hooks.items() if lo <= o < hi]
    c.check(tuple(changed) == (LEVEL if c.form == "short" else ()), "the level function is changed by %s" % changed)
    for m in range(1, 7) if changed else ():                                        # only one or two of the three words: Sony's own sizes keep their level ...
        on = [w for i, w in enumerate(LEVEL) if m >> i & 1]
        c.lay(c.ours(*on))
        other = {level_word(g)[:3] for g, v in old.items() if level(c, g) != v}
        # ... but for 8K while the first one is in and the second is not. This body records no 8K, and nothing is written while a movie is being recorded.
        c.check(other == ({("HEVC", 7680, 4320)} if LEVEL[0] in on and LEVEL[1] not in on else set()), "with %s only: %s" % (on, other))
    c.lay(c.ours(*c.hooks))
    for g, v in old.items():
        c.check(level(c, g) == v, "%s: %d, was %d" % (level_word(g), level(c, g), v))
    moved = 0
    for (g, s), v in og.items():
        new = level(c, g, s)
        if changed and level_word(g)[0] == "HEVC":                                  # by the three words: the answer of 3840x2160, for a larger picture that of 8K
            moved += 1
            v = old[g] if s == (3840, 2560) else top[g]
            c.check(s == (3840, 2560) or v == 180, "%s, %s: 8K's answer is %d" % (level_word(g), s, v))
        c.check(new == v, "%s, %s: %d, should be %d" % (level_word(g), s, new, v))
    for (g, h), v in edge.items():                                                  # any other number of lines, at the edges of what the function compares
        if changed and level_word(g)[0] == "HEVC" and h not in (1080, 2160, 4320):
            v = top[g] if h >= 2816 else old[g]
        c.check(level(c, g, (3840, h)) == v, "%s with %d lines: %d, should be %d" % (level_word(g), h, level(c, g, (3840, h)), v))
    out = {"Sony's sizes": {}, "open gate sizes, the function alone": {}}
    for g, v in old.items():
        w = level_word(g)
        out["Sony's sizes"].setdefault("%s%s %dx%d" % (w[0], " intra" if w[5] else "", w[1], w[2]), {}).setdefault(w[3], {})["%d kb/s" % w[4]] = v
    for (g, s), v in og.items():
        w = level_word(g)
        out["open gate sizes, the function alone"].setdefault("%s%s %dx%d" % (w[0], " intra" if w[5] else "", *s), {}).setdefault(w[3], {})["%d kb/s" % w[4]] = v
    c.say("%d settings of the camera's own MP4 set-up, %d of them 4K and tried with %d open gate sizes each; %s" % (
        len(args), len(fourk), len(SIZES), "%d answers changed, all of them HEVC open gate sizes" % moved if changed else "the function is not changed"))
    return out




def wide_places(c):
    """The five words that the kits' steps change in the MP4 writer for a picture wider than 3840: [(offset, the file's word, the new word, or none: the
    width goes in)]. From a step of the kits that fits this file; for a body without one (A7R V) the same words of the same functions, by content."""
    known = c.p["wide"] or c.p["kit"]["wide"]
    for name, rows in sorted(c.tables.items()):
        out = places.wide_of(c.stock, c.p["table"], c.track, rows) if name.startswith("ogfile") else None
        if out:
            c.check(known in ([], [o for o, _, _ in out]), "the words of %s are not those that are known" % name)
            return name, out
    c.check(len(known) == 5, "no step of the kits for a wider picture, and its places are not known")
    return "by the A7 IV's functions" if c.p["wide"] else "places.json", [places.wide_word(c.stock, o) for o in known]


def track(c, size):
    """The track's size as the kits' encoder steps change it: two (height, width) pairs of instructions beside the kit's own 3840x2560 places, and
    five more for a picture wider than 3840 (without them the camera's MP4 writer refuses the format)."""
    out = []
    for o in c.track:
        for at, was, now in ((o, 2160, size[1]), (o + 4, 3840, size[0])):
            w = struct.unpack_from("<I", c.stock, at)[0]
            c.check(w & 0xFFFFFFE0 == 0x52800000 | was << 5, "%#x is not the track's size" % at)
            out.append((at, struct.pack("<I", w), MOVZ(w & 0x1F, now)))
    c.check(len(out) == 4, "the track's size has %d places" % len(out))
    if size[0] > 3840:
        out += [(o, a, b or MOVZ(a[0] & 0x1F, size[0])) for o, a, b in c.wide]
    return out


CLIPS = [                                               # row, picture kind, the stream's levels
    (0, "avc", (51, 60, 61)), (9, "avc", (51, 60)), (5, "hevc 4:2:2 10", (150, 180, 183)), (7, "hevc 4:2:0 10", (150, 183)), (5, "hevc 4:2:0 8", (150,)),
]


FAST = {5: "50p", 7: "59.94p"}                          # the recorder's rates that only 3840x2560 is made for (in the menu item: on the A7R V and the A6700)
FAST_CLIPS = [(0, "avc", (52, 60)), (9, "avc", (52,)), (5, "hevc 4:2:2 10", (153, 180)), (7, "hevc 4:2:0 10", (153,))]


def kind_of(comb):
    return "hevc 4:2:2 10" if comb in HEVC else "avc"


def compare(c, a, b, want, text):
    """Two files that may differ in the level byte only."""
    t, at = level_of(a)
    ok = t is not None and level_of(b) == (t, at) and len(a) == len(b) and a[:at] == b[:at] and a[at + 1:] == b[at + 1:]
    c.check(ok, "%s: more than the level differs" % text)
    c.check(t is not None and b[at] == want, "%s: level %d in the header, should be %d" % (text, b[at], want))
    return a[at], b[at]


def own_level(size, rate=0):
    """What the encoder writes into an HEVC stream of an open gate size (check_menu.py reads it from the encoder's own tables), and what the header has to say
    on a body whose level function has the three words instead of the third routine."""
    return 180 if size != (3840, 2560) else 153 if rate in FAST else 150


def part_mp4(c):
    """Whole files."""
    xml = CLIP.encode()
    all_ = list(c.hooks)
    files = 0
    c.lay()
    c.wide_from, c.wide = wide_places(c)
    c.clip = {r: v for r in range(c.p["rows"]) for v in [c.takes(r)] if v}
    c.check(set(c.first) - set(c.clip) == set(), "rows the MP4 writer does not take: %s" % (set(c.first) - set(c.clip)))
    # Sony's own sizes: the same file with and without the change, also while the open gate is on (HD, DCI 4K, 8K), whatever the stream says
    refused = {}
    for state, what in [(None, "stock")] + [(s, "%dx%d on" % s) for s in SIZES]:
        base = (c.rows(state, state), track(c, state)) if state else ()
        c.lay(*base)
        opens = c.opens()                                                           # the kits' wide steps make the writer refuse some of Sony's formats
        some = [v for r in range(c.p["rows"]) if state is None or r not in FOURK for v in [c.takes(r)] if v]
        some += [c.takes(r, 7) for r in (0, 1, 5, 9)] if state is None else []      # and 59.94p
        if state is None:
            c.check({k[0] for k in some} == set(c.clip), "stock: a row without a file")
            stock = opens
        else:
            c.check({k[0] for k in some} >= {1, 3, 10} & set(c.clip), "%s: no HD file" % what)
            refused[what] = sorted(k for k, v in opens.items() if v and not stock[k])
        odd = lambda k: 62 if kind_of(k) == "avc" else 186
        old = {k: c.movie(*k, kind_of(k[0]), odd(k[0]), xml) for k in some}
        c.lay(*base, c.ours(*all_))
        c.check(c.opens() == opens, "%s: the writer takes other formats" % what)
        for k, a in old.items():
            files += 2
            c.check(c.movie(*k, kind_of(k[0]), odd(k[0]), xml) == a, "%s, %s: the file is another one" % (what, k))
            c.check(level_of(a)[0] is not None and a[level_of(a)[1]] != odd(k[0]), "%s, %s: Sony's level is the stream's" % (what, k))
    # the open gate sizes
    table = {}
    for size in SIZES:
        tr = track(c, size)
        for base, seen, what in (((c.rows(size, size), tr), size, "%dx%d" % size), ((c.rows(size, size),), (3840, 2160), "%dx%d, track size as before" % size)):
            if seen != size and (c.form != "row" or size != (6912, 2880)):
                continue                                                            # only the kits' first 6.9K step leaves the track's size alone
            c.lay(*base)
            clips = [(c.clip[k], kind, v) for k, kind, lv in CLIPS for v in lv]
            if size == (3840, 2560):
                clips += [(c.takes(k, r), kind, v) for k, kind, lv in FAST_CLIPS for r in FAST for v in lv]
            old = {(f, kind, v): c.movie(*f, kind, v, xml) for f, kind, v in clips}
            c.lay(*base, c.ours(*all_))
            for (f, kind, v), a in old.items():
                files += 2
                b = c.movie(*f, kind, v, xml)
                want = v if kind == "avc" or "nal" in c.hooks else own_level(size, f[1])
                x, y = compare(c, a, b, want, "%s, row %d, %s, stream level %d%s" % (what, f[0], kind, v, " at " + FAST[f[1]] if f[1] in FAST else ""))
                table["%s row %d %s%s stream %d" % (what, f[0], kind, " " + FAST[f[1]] if f[1] in FAST else "", v)] = [x, y]
    c.say("%d whole files; in the open gate files only the level byte differs" % files)
    return {"levels, before and after": table, "Sony's formats that the size alone makes the writer refuse, with and without the change": refused, "wide sizes from": c.wide_from}


def part_reader(c):
    """The camera's own readers."""
    def clip(video, model=c.p["model"]):
        return CLIP.replace("@VIDEO@", video.decode()).replace("@MODEL@", model).encode()
    out = {}
    c.lay()
    all_ = list(c.hooks)
    vid = lambda t: re.search(rb"\t<VideoFormat>.*?</VideoFormat>", t, re.S).group(0)
    old = clip(vid(c.old[c.first[0]][2]))
    code0, info0, back0 = c.read(old)
    c.check(set(code0.values()) == {0} and info0[1] == 1 and back0.count(LAYOUT) == 1, "today's text is not read: %s, %d marks" % (code0, info0[1]))
    for size in SIZES:
        new = b'<VideoLayout pixel="%d" numOfVerticalLine="%d"/>' % size
        code, info, back = c.read(old.replace(LAYOUT, new))
        c.check(code == code0 and info == info0, "%s: read as %s" % (size, code))
        c.check(back == back0.replace(LAYOUT, new), "%s: written back as another text" % (size,))
    for text in (b"3:2", b"12:5"):
        code, _, _ = c.read(old.replace(b'"16:9"', b'"%s"' % text))
        out[text.decode()] = code
    c.check(all(v["basic"] and v["marks"] and v["status"] and v["back"] for v in out.values()), "Sony's reader takes 3:2 after all: %s" % out)
    # the record for the clip list and "Recover Image DB", from whole files: today's (16:9, today's level) against the new one
    n = 0
    for size, k, kind, v in (((3840, 2560), 0, "avc", 51), ((5760, 3840), 5, "hevc 4:2:2 10", 183), ((6912, 2880), 9, "avc", 60)):
        base = (c.rows(size, size), track(c, size))
        c.lay(*base)
        t = clip(vid(c.xml(*c.first[k])[2]))
        a = c.movie(*c.clip[k], kind, v, t)
        c.lay(*base, c.ours(*all_))
        u = clip(vid(c.xml(*c.first[k])[2]))
        b = c.movie(*c.clip[k], kind, v, u)
        c.check(t.count(LAYOUT) == 1 and u == t.replace(LAYOUT, b'<VideoLayout pixel="%d" numOfVerticalLine="%d"/>' % size), "%s: the text" % (size,))
        ra, rb = c.record(a), c.record(b)
        n += 1
        c.check(ra[0] == 0 and any(ra[1][0x28:0x60]), "%s: today's clip gives no record: %d" % (size, ra[0]))
        c.check(ra == rb, "%s: another record (%d, %d)" % (size, ra[0], rb[0]))
    rc = c.record(a.replace(t, t.replace(b'"16:9"', b'"3:2"').replace(b"</NonRealTimeMeta>\n", b"</NonRealTimeMeta>\n ")))
    c.check(rc[0] != 0, "a clip with 3:2 in its text gives a record after all")
    c.say("read, listed and written back like today's; a text with 3:2 is refused (code %d, no record for the clip list)" % rc[0])
    return {"refused": out, "record of a clip with 3:2": rc[0], "records compared": n}


def part_half(c):
    """Every half state: the routines are there, any selection of the calls is."""
    xml = CLIP.encode()
    n = 0
    names = [[n] for n in c.hooks if n not in LEVEL] + [list(LEVEL)] * (LEVEL[0] in c.hooks)       # the three words' own half states: see part_level
    for size in (None, (3840, 2560), (6912, 2880)):
        base = (c.rows(size, size), track(c, size)) if size else ()
        c.lay(*base)
        clips = [(0, "avc", 60), (5, "hevc 4:2:2 10", 183), (9, "avc", 60), (1, "avc", 61)]
        old = {x: c.movie(*c.clip[x[0]], x[1], x[2], xml) for x in clips}
        for m in range(1 << len(names)):
            on = [h for i, group in enumerate(names) if m >> i & 1 for h in group]
            c.lay(*base, c.ours(*on))
            for k in (0, 1, 5, 9, 12 if c.p["rows"] > 12 else 10):
                n += 1
                c.check(c.xml(*c.first[k]) == c.expect(c.old[c.first[k]], k, size, size, "layout" in on), "%s with %s: the text of row %d" % (size, on, k))
            for (k, kind, v), a in old.items():
                n += 1
                b = c.movie(*c.clip[k], kind, v, xml)
                t, at = level_of(a)
                want = a[at]
                if size and k in FOURK:
                    if kind == "avc":
                        want = v if "sps" in on else want
                    elif "nal" in on:
                        want = v
                    elif LEVEL[0] in on:
                        want = own_level(size)
                compare(c, a, b, want, "%s with %s, row %d" % (size, on, k))
    c.say("%d half states and sizes, %d clips: each change does its own part or nothing" % (3 << len(names), n))


PARTS = {"tables": part_tables, "routine": part_routine, "xml": part_xml, "level": part_level, "mp4": part_mp4, "reader": part_reader, "half": part_half}
TAKES = {"xml": ("tables",), "level": ("tables", "xml"), "mp4": ("tables", "xml"), "reader": ("tables", "xml", "mp4"), "half": ("tables", "xml", "mp4")}     # from other parts


def run(body, parts, at=None):
    low_priority()
    t0 = time.time()
    said = []
    out = {"body": body, "parts": {}}
    try:
        c = Cam(body, said.append, at)
        out["start"] = round(time.time() - t0, 2)
        for name in [x for x in PARTS if x in parts or any(x in TAKES.get(y, ()) for y in parts)]:
            t, n, b = time.time(), c.done, len(c.bad)
            said.clear()
            r = PARTS[name](c)
            c.lay()
            out["parts"][name] = {"checks": c.done - n, "bad": c.bad[b:], "seconds": round(time.time() - t, 1), "said": list(said), "result": r}
        c.check(not c.L.missing, "functions without a stand-in: %s" % c.L.missing)
        out["checks"], out["bad"] = c.done, c.bad
    except (places.Bad, emu.Stop, AssertionError) as ex:
        out["checks"], out["bad"] = 0, ["%s: %s" % (type(ex).__name__, ex)]
    out["seconds"] = round(time.time() - t0, 1)
    return out


def low_priority():
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)          # below normal: other work goes first
    else:
        os.nice(10)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("body", nargs="*")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--part", action="append", choices=list(PARTS), help="only this part, and those it takes something from (may be given more than once)")
    ap.add_argument("--pair", help="the folder with the pair's tables, as build_clipinfo.py --out wrote it")
    ap.add_argument("--json", help="write the results here")
    places.options(ap)
    a = places.parsed(ap)
    t0 = time.time()
    bodies = a.body or list(places.BODIES)
    res, bad = {}, 0
    with ProcessPoolExecutor(a.jobs) as pool:
        for b, f in [(b, pool.submit(run, b, a.part or list(PARTS), a.pair)) for b in bodies]:
            r = res[b] = f.result()
            print("%-8s %5d checks, %d failed  (%.1f s)" % (b, r["checks"], len(r["bad"]), r["seconds"]), flush=True)
            for n, x in r["parts"].items():
                print("    %-8s %5d checks %5.1f s  %s" % (n, x["checks"], x["seconds"], "; ".join(x["said"])))
            for t in r["bad"][:20]:
                print("    FAILED: %s" % t)
            bad += len(r["bad"])
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("%d bodies, %d checks, %d failed, %.0f s" % (len(res), sum(r["checks"] for r in res.values()), bad, time.time() - t0))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
