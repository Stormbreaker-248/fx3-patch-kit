# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Does every clip that the Open Gate menu item makes say what it is? The two steps inside the finished item, for every body, family and size.

    python -B check_menu.py [BODY ...] --firmware DIR --tables DIR[;DIR] [--jobs 2] [--json result.json]

The item's own builder (ogmenu.py) loads the body's file and says which bytes each size writes into libmpr.so and av-cam.bin. With exactly these bytes:
  menu     the two steps are in the item as they have to be: the routines one write, each call a write of its own after them, the camera's own bytes with
           Off; and the built camera file (open-gate-menu.json) has the same tables
  stream   for every File Format and rate the size is made for: the picture and the codec level that the encoder's own tables (av-cam.bin) give the stream
  xml      the clip's XML of these formats: the size's width and lines, no aspect ratio, and everything else as with Sony's own size
  mp4      whole MP4 files of these formats: the size in the track header and in the codec's entry, and the stream's own level in avcC or hvcC; everything
           else as it is without the two steps
  reader   the camera's own record of such a clip: the same with and without the two steps
  others   Sony's own sizes, the proxy clip's too, while this size is on: the XML byte for byte Sony's; the MP4 the same with and without the two steps, and
           Sony's own file. (For a picture wider than 3840 the encoder's step changes the MP4 writer itself: then Sony's profile box may say another level,
           and the writer refuses some formats. The item takes the size out before such a recording; a proxy clip is recorded beside the open gate clip,
           so its formats must be taken at the size's own rates.)
A size in Sony's own shape (16:9: Full HD, and the ZV-E1's 300 Mb/s) has neither step:
  own      it writes nothing into libmpr.so, so every text and file is Sony's own. What the stream then says of its level is printed beside the header's.

Each format is tried at the first and the last bit rate code that the camera's own table of codec names has for it (H.264 has no others). Which of the
encoder's entries a bit rate takes is not worked out: every level that the size's entries have for the format and the rate is tried. The parameter sets
are the camera's own with that level put in; the picture data are left empty.

--firmware is the body's extracted update (av-cam.bin is needed too) and --tables the folders with the tables of every step the item uses, this pair's among
them (or in tab/<body> beside this file); the top of clipinfo_places.py explains both. Nothing is written but the result file.
"""
import argparse
import json
import re
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import clipinfo_places as places
import emu_clipinfo as E
import emu_core as emu
import numpy as np                                      # after clipinfo_places, which keeps it from setting memory aside for every processor core

try:
    sys.path.insert(0, str(places.folder("AL_MENU", 0)))
except places.Bad as ex:
    sys.exit(str(ex))
import ogmenu  # noqa: E402

LM, AV, L19 = ogmenu.A_LM, ogmenu.A_AV, ogmenu.L19
ROWS = {"XAVC HS 4K": (5, 7), "XAVC S 4K": (0, 2), "XAVC S-I 4K": (9,)}        # Sony's name of a File Format -> its parameter rows (4:2:0 and 4:2:2)
# Sony's name of a frame rate -> the recorder's code, the encoder's, and the name in a clip's XML (prepare() shows that the three belong together)
RATE = {"24P": (0, 5, "23.98p"), "25P": (2, 3, "25p"), "30P": (3, 2, "29.97p"), "50P": (5, 1, "50p"), "60P": (7, 0, "59.94p")}
LEVEL = lambda codec, v: "%.1f" % (v / (10 if codec == "avc" else 30))
AVCAM = "0700_part_image/dev/nflasha3/av-cam.bin"


class Encoder:
    """The encoder's tables in av-cam.bin. A recording asks for a codec, a rate, a colour format and a bit rate class; the entry that has them gives the
    picture's size and names a profile, and the profile holds the codec level that goes into the stream.

    Found by content: a profile (0x100 bytes) has the picture's size twice, as halves at +4 and as words at +0x34, and a key at +0x20; the entries lie right
    before the first table of profiles, each with such a key at +0x28."""

    def __init__(self, d):
        self.d = d
        n = len(d) // 4 - 0x40
        half, word = np.frombuffer(d, "<u2", 2 * n + 0x80), np.frombuffer(d, "<u4", n + 0x40)
        wide, high = half[2:2 * n + 2:2].astype("<u4"), half[3:2 * n + 3:2].astype("<u4")
        is_one = set(np.nonzero((wide == word[13:13 + n]) & (high == word[14:14 + n]) & (wide >= 160) & (wide <= 8192) & (high >= 120) & (high <= 4352)
                                & (word[8:8 + n] != 0))[0].tolist())
        tables = []
        for i in sorted(is_one):
            if i - 0x40 not in is_one:
                k = i
                while k in is_one:
                    k += 0x40
                if k - i >= 0x40 * 100:
                    tables.append((4 * i, 4 * k))
        places.need(len(tables) >= 2, "the encoder's profiles are not found in av-cam.bin")
        self.profile = {}
        for lo, hi in tables:
            for o in range(lo, hi, 0x100):
                self.profile.setdefault(struct.unpack_from("<I", d, o + 0x20)[0], o)
        best = []
        for step in (0x90, 0x88):
            o, got = tables[0][0] - step, []
            while struct.unpack_from("<I", d, o + 0x28)[0] in self.profile:
                got.append(o)
                o -= step
            best = max(best, got, key=len)
            if best is got:
                self.size_at = 0x7E - (0x90 - step)
        places.need(len(best) > 500, "the encoder's entries are not found in av-cam.bin")
        self.entries = best[::-1]

    def speeds(self, rate):
        """Pictures a second of the HEVC entries with this rate code: their profiles have the time of one picture at +0xCE, in 240000ths of a second."""
        at = {self.profile[struct.unpack_from("<I", self.d, o + 0x28)[0]] for o in self.entries if struct.unpack_from("<3I", self.d, o)[::2] == (14, rate)}
        return {round(240000 / max(1, struct.unpack_from("<H", self.d, p + 0xCE)[0]), 2) for p in at}

    def asked(self, mem, row, rate):
        """The entries for a parameter row at a rate, recorded at normal speed: [(width, height, level)]."""
        codec, _, _, _, chroma, depth, intra = row
        want = (14 if codec else 24 if intra else 4, 0, rate, chroma, depth)
        out = []
        for o in self.entries:
            c, into, rate_, _, _, chroma_, depth_ = struct.unpack_from("<7I", mem, o)
            if (c, into, rate_, chroma_, depth_) == want:
                p = self.profile[struct.unpack_from("<I", mem, o + 0x28)[0]]
                out.append((*struct.unpack_from("<HH", mem, o + self.size_at), mem[p + (0x9E if codec else 0xA7)]))
        return out


def pieces(change):
    """{place: (the file's byte, the new one)} as runs of neighbouring bytes: [(place, the file's bytes, the new bytes)]."""
    out = []
    for o in sorted(change):
        if out and o == out[-1][0] + len(out[-1][1]):
            out[-1][1].append(change[o][0])
            out[-1][2].append(change[o][1])
        else:
            out.append((o, bytearray([change[o][0]]), bytearray([change[o][1]])))
    return [(o, bytes(a), bytes(b)) for o, a, b in out]


def sizes_in(d):
    """The picture's size in an MP4: (in the track header, in the codec's entry)."""
    head = entry = None
    for t, a, z in E.boxes(d):
        if t == b"tkhd":
            w, h = struct.unpack_from(">II", d, z - 8)
            if w:
                head = (w >> 16, h >> 16)
        elif t in (b"avc1", b"hvc1"):
            entry = struct.unpack_from(">HH", d, a + 24)
    return head, entry


def profile_only(a, b):
    """Whether two files differ in nothing but Sony's profile box (uuid, PROF)."""
    box = next(((p, z) for t, p, z in E.boxes(a) if t == b"uuid" and a[p:p + 4] == b"PROF"), None)
    return bool(box) and len(a) == len(b) and a[:box[0]] == b[:box[0]] and a[box[1]:] == b[box[1]:]


def item(c):
    """The item's families of one body: {family: ogmenu.Family}; the body's file; the built modules by name."""
    p = c.p
    body = ogmenu.load_body(Path(ogmenu.__file__).parent / "bodies" / ("%s-%s.toml" % (p["model"], p["firmware"])))
    places.need(places.table_folders(), "give the tables of every step the menu item uses with --tables (see the top of clipinfo_places.py)")
    own = E.HERE / "tab" / c.body
    tables = ogmenu.Tables(([own] if own.is_dir() else []) + places.table_folders())
    built = json.loads((places.folder("AL_CAMERAS", 3, "cameras") / p["model"] / p["firmware"] / "open-gate-menu.json").read_text(encoding="utf-8"))
    return {fam: ogmenu.Family(body, fam, tables) for fam in body["families"]}, body, {m["name"]: m for m in built["target"]["modules"]}


def part_menu(c, fam, F, module):
    """The two steps inside the item."""
    names = tuple("clipinfo_%s_%s_v1" % (c.p["suffix"], k) for k in ("cave", "commit"))
    code = {(LM, o + i): (a[i], b[i]) for o, k, a, b in c.cave if k for i in range(len(a))}
    calls = {o: (a, b) for o, k, a, b in c.commit if k}
    c.check(names in F.hooks, "%s: `hooks` does not name the pair" % fam)
    lo, n = min(o for _, o in code), len(code)
    where = {s[:3]: i for i, s in enumerate(F.spans)}
    c.check((LM, lo, n) in where and all((LM, o, 4) in where and where[LM, lo, n] < where[LM, o, 4] for o in calls), "%s: not the routines in one write, then each call in its own" % fam)
    for k, (state, _, steps) in enumerate(F.states):
        v, on = F.val[k], bool(steps) and not F.wide[k]
        c.check(all(v.get(x) == b[on] for x, b in code.items()), "%s, %s: the routines" % (fam, state))
        c.check(all(v.get((LM, o + i)) == b[on][i] for o, b in calls.items() for i in range(4)), "%s, %s: the calls" % (fam, state))
    c.check(all(F.stock[x] == c.stock[x[1]] for x in F.stock if x[0] == LM), "%s: the item's stock bytes are not the file's" % fam)
    # the built file: the writes, the camera's own bytes and the sizes' bytes lie at the start of its data pages
    pad = lambda b: b + bytes(-len(b) % 8)
    want = pad(b"".join(struct.pack("<IHBB", at, size, area, level) for area, at, size, level in F.spans)) + pad(F.img[0]) + pad(b"".join(F.delta))
    data, at = b"", 0x1000
    for o in module["ops"]:
        if o["op"] == "write" and o.get("alloc") == "data":
            c.check(int(o["addr"], 16) == at, "%s: the built file's data pages" % fam)
            data, at = data + bytes.fromhex(o["new"]), at + len(o["new"]) // 2
    c.check(data.startswith(want), "%s: the built camera file has other tables than these sources and steps give" % fam)
    return {x for x in code} | {(LM, o + i) for o in calls for i in range(4)}


def part_own(c, fam, F, k, enc):
    """A size in Sony's own shape."""
    state, label, _ = F.states[k]
    say, mem, out = "%s %s" % (fam, label), bytearray(enc.d), {"size": "Sony's own", "formats": {}}
    c.check(all(v == F.stock[a, o] for (a, o), v in F.val[k].items() if a == LM), "%s: changes libmpr.so" % say)
    for (a, o), v in F.val[k].items():
        if a == AV:
            places.need(mem[o] == F.stock[a, o], "%s: the item's stock bytes are not av-cam.bin's" % say)
            mem[o] = v
    c.lay()
    for name, rates in F.takes[k].items():
        for r in rates if name in ROWS else ():                                     # Full HD at 100p is not in these tables: the item's README says what its header is
            x = out["formats"]["%s %s" % (name, r)] = {"stream": [], "header": [], "header without the two steps": []}
            for row in ROWS[name]:
                asks = struct.unpack_from("<I2H4I", c.stock, c.p["table"] + 0x18 * row)
                levels = {v for w, h, v in enc.asked(mem, asks, RATE[r][1]) if (w, h) == asks[1:3]}
                c.check(levels, "%s, %s %s: the encoder has no picture of this size for row %d" % (say, name, r, row))
                for y in [y for y in c.rates_ if y[:2] == (row, RATE[r][0])]:
                    for v in levels:
                        d = c.movie(*y, c.kinds[row], v, E.CLIP.encode())
                        x["stream"].append(LEVEL(c.kinds[row], v))
                        x["header"].append(LEVEL(c.kinds[row], d[E.level_of(d)[1]]))
            x["stream"], x["header"] = sorted({*x["stream"]}), sorted({*x["header"]})
            x["header without the two steps"] = x["header"]
    return label, out


def part_size(c, fam, F, k, own, enc):
    """One size of one family."""
    L, t, n = c.L, c.p["table"], c.p["rows"]
    state, label, _ = F.states[k]
    say = "%s %s" % (fam, label)
    change = lambda area: {o: (F.stock[a, o], v) for (a, o), v in F.val[k].items() if a == area and v != F.stock[a, o]}
    lib = change(LM)
    full, bare = pieces(lib), pieces({o: v for o, v in lib.items() if (LM, o) not in own})
    mem = bytearray(enc.d)
    for o, (a, b) in change(AV).items():
        places.need(mem[o] == a, "%s: the item's stock bytes are not av-cam.bin's" % say)
        mem[o] = b
    now = bytearray(c.stock)
    for o, a, b in full:
        now[o:o + len(b)] = b
    rows = [struct.unpack_from("<I2H4I", now, t + 0x18 * i) for i in range(n)]
    size = rows[0][1:3]
    c.check(size[1] > 2160, "%s: no open gate size in the parameter rows" % say)
    out = {"size": "%dx%d" % size, "formats": {}}
    # ---- the stream
    offered = {}                                                                    # (row, the recorder's rate) -> the levels the stream may have
    for name, rates in F.takes[k].items():
        for r in rates:
            for row in ROWS[name]:
                c.check(rows[row][1:3] == size, "%s, %s: row %d has %s" % (say, name, row, rows[row][1:3]))
                got = enc.asked(mem, rows[row], RATE[r][1])
                levels = sorted({v for w, h, v in got if (w, h) == size})
                if not c.check(levels, "%s, %s %s: the encoder has no picture of this size for row %d" % (say, name, r, row)):
                    continue
                offered[row, RATE[r][0]] = levels
                x = out["formats"].setdefault("%s %s" % (name, r), {"stream": [], "header": [], "header without the two steps": []})
                x["stream"] = sorted({*x["stream"], *(LEVEL(c.kinds[row], v) for v in levels)})
    # ---- the texts
    c.lay(full)
    texts = 0
    for f in c.formats_:
        if f[0] in E.FOURK and f[:2] not in offered:                                # the item takes the size out before such a recording
            continue
        texts += 1
        want = c.expect(c.old[f], f[0], size, rows[9][1:3] if rows[9][2] > 2160 else None, True)
        c.check(c.xml(*f) == want, "%s, %s: not the text it should be" % (say, f))
    # ---- the files
    files, clip, other = 0, E.CLIP.encode(), []
    c.lay(bare)
    opens = {x: c.begin(*x)[0] for x in c.rates_}
    ours = [x for x in c.rates_ if x[:2] in offered]
    c.check({x[:2] for x in ours} == set(offered) and all(opens[x] == 0 for x in ours), "%s: the MP4 writer does not take every format of the size" % say)
    before = {(x, v): c.movie(*x, c.kinds[x[0]], v, clip) for x in ours for v in offered[x[:2]]}
    sony = {x: c.movie(*x, c.kinds[x[0]], c.odd[x[0]], clip) for x in c.sony if opens[x] == 0}
    c.lay(full)
    c.check({x: c.begin(*x)[0] for x in c.rates_} == opens, "%s: with the two steps the MP4 writer takes other formats" % say)
    for (x, v), a in before.items():
        files += 1
        b = c.movie(*x, c.kinds[x[0]], v, clip)
        levels = E.compare(c, a, b, v, "%s, %s, stream level %d" % (say, x, v))
        c.check(sizes_in(b) == (size, size), "%s, %s: the MP4 says %s" % (say, x, sizes_in(b)))
        name = next(f for f in F.takes[k] if x[0] in ROWS[f])
        rate = next(r for r in RATE if RATE[r][0] == x[1])
        for k_, s in zip(("header without the two steps", "header"), levels):
            h = out["formats"]["%s %s" % (name, rate)][k_]
            if LEVEL(c.kinds[x[0]], s) not in h:
                h.append(LEVEL(c.kinds[x[0]], s))
    for x, a in sony.items():
        files += 1
        b = c.movie(*x, c.kinds[x[0]], c.odd[x[0]], clip)
        c.check(b == a, "%s, Sony's own %s: another file with the two steps" % (say, x))
        if b != c.sony[x]:
            other.append(x[:2])
            c.check(size[0] > 3840 and profile_only(b, c.sony[x]), "%s, Sony's own %s: not Sony's own file" % (say, x))
    for row, rate in c.proxy:                                                       # the clip recorded beside the open gate clip
        if any(rate == y for _, y in offered):
            c.check(any(x[:2] == (row, rate) for x in sony), "%s: the MP4 writer does not take the proxy clip, row %d" % (say, row))
    # ---- the record, for the clip list
    records = 0
    vid = lambda text: re.search(rb"\t<VideoFormat>.*?</VideoFormat>", text, re.S).group(0).decode()
    for row, rate in offered:
        x = next(y for y in ours if y[:2] == (row, rate))
        f = next(y for y in c.formats_ if y[:2] == (row, rate) and not y[3])
        got = []
        for parts in (bare, full):
            c.lay(parts)
            text = E.CLIP.replace("@VIDEO@", vid(c.xml(*f)[2])).replace("@MODEL@", c.p["model"]).encode()
            got.append((text, c.record(c.movie(*x, c.kinds[row], offered[row, rate][-1], text))))
        records += 1
        c.check(got[0][0] != got[1][0], "%s, %s: the text is the same without the two steps" % (say, x))
        c.check(got[0][1][0] == 0 and got[0][1] == got[1][1], "%s, %s: the camera's record of the clip: %d, %d" % (say, x, got[0][1][0], got[1][1][0]))
    refused = sorted({x[:2] for x, v in opens.items() if v})
    out.update({"texts": texts, "files": files, "records": records, "Sony's formats the writer refuses while the size is on": refused,
                "Sony's formats with another profile box while the size is on": other})
    for f in out["formats"].values():
        f["header"].sort()
        f["header without the two steps"].sort()
    return label, out


def prepare(c, enc):
    """The formats the camera records, and Sony's own texts and files of them."""
    c.lay()
    c.formats_ = c.formats()
    c.rates_ = [x for x in sorted({f[:3] for f in c.formats_}) if c.begin(*x)[0] == 0]      # what the camera's own MP4 writer takes
    c.proxy = sorted({f[:2] for f in c.formats_ if f[3]} & {x[:2] for x in c.rates_})
    c.formats_ = list({f[:2] + f[3:]: f for f in c.formats_}.values())              # the bit rate is not in the text: one for each codec name
    c.old = {f: c.xml(*f) for f in c.formats_}
    for name, (rate, code, text) in RATE.items():                                   # the recorder's code by Sony's own text, the encoder's by its own profiles
        said = {m for f, v in c.old.items() if f[:2] == (5, rate) for m in re.findall(rb' formatFps="([^"]*)"', v[2])}
        c.check(said == {text.encode()}, "%s is not the recorder's rate %d: %s" % (name, rate, said))
        c.check(enc.speeds(code) == {float(text[:-1])}, "%s is not the encoder's rate %d: %s" % (name, code, enc.speeds(code)))
    c.kinds, c.odd = {}, {}                                                         # a row's parameter sets, and a level no clip has: in a file it would show
    for row in range(c.p["rows"]):
        codec, chroma = (struct.unpack_from("<I", c.stock, c.p["table"] + 0x18 * row + o)[0] for o in (0, 0xC))
        c.kinds[row] = "hevc 4:2:%d 10" % (2 * chroma) if codec else "avc"
        c.odd[row] = 186 if codec else 62
    one = {}
    for x in c.rates_:
        if x[0] not in E.FOURK:
            one.setdefault(x[:2], x)
    c.sony = {x: c.movie(*x, c.kinds[x[0]], c.odd[x[0]], E.CLIP.encode()) for x in one.values()}      # Sony's own files, without any change


def run(body):
    E.low_priority()
    t0, out = time.time(), {"sizes": {}}
    try:
        c = E.Cam(body, lambda s: None)
        fams, toml, modules = item(c)
        at = places.camera_file(c.p["build"], AVCAM)
        places.need(at, "no %s in the folder of the extracted update" % AVCAM)
        enc = Encoder(at.read_bytes())
        prepare(c, enc)
        for fam, F in fams.items():
            mine = part_menu(c, fam, F, modules[toml["design"][fam]])
            for k in range(1, len(F.states)):
                label, r = part_own(c, fam, F, k, enc) if F.wide[k] else part_size(c, fam, F, k, mine, enc)
                out["sizes"]["%s %s" % (fam, label)] = r
        c.check(not c.L.missing, "functions without a stand-in: %s" % c.L.missing)
        out.update({"checks": c.done, "bad": c.bad, "entries": len(enc.entries)})
    except (places.Bad, ogmenu.Refused, emu.Stop, AssertionError, OSError) as ex:
        out.update({"checks": 0, "bad": ["%s: %s" % (type(ex).__name__, ex)]})
    out["seconds"] = round(time.time() - t0, 1)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("body", nargs="*")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--json", help="write the results here")
    places.options(ap)
    a = places.parsed(ap)
    t0, res, bad = time.time(), {}, 0
    with ProcessPoolExecutor(a.jobs) as pool:
        for b, f in [(b, pool.submit(run, b)) for b in a.body or list(places.BODIES)]:
            r = res[b] = f.result()
            print("%-8s %5d checks, %d failed  (%.1f s)" % (b, r["checks"], len(r["bad"]), r["seconds"]), flush=True)
            for name, x in r["sizes"].items():
                print("    %-24s %-10s %s" % (name, x["size"], "; ".join("%s: %s%s, was %s" % (
                    f, "/".join(v["header"]), "" if v["header"] == v["stream"] else " (the stream: %s)" % "/".join(v["stream"]), "/".join(v["header without the two steps"]))
                    for f, v in x["formats"].items())))
            for s in r["bad"][:20]:
                print("    FAILED: %s" % s)
            bad += len(r["bad"])
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("%d bodies, %d sizes, %d checks, %d failed, %.0f s" % (len(res), sum(len(r["sizes"]) for r in res.values()), sum(r["checks"] for r in res.values()), bad, time.time() - t0))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
