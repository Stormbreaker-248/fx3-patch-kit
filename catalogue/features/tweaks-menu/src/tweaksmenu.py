# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (FX3 Patch Kit, 2026-12-27), not in Arcane Lantern's original. Based on Arcane Lantern's work.
"""The page "Tweaks" of the ILME-FX3 7.02 as a card module: tweaks.c with its places, each checked against the camera's own appFw.so.

The battery's instructions come from the designs of the battery patches over USB (apps/desktop/src-tauri/ram/source, battpct_fx3_v1 is
Maximapple's), the menu's records from the Open Gate menu's builder.

    python catalogue/features/tweaks-menu/src/tweaksmenu.py build --firmware DIR --out inputs.json
"""
import argparse
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
OG, NR, BATT = (REPO / "catalogue" / "features" / n for n in ("open-gate-menu/src", "nr-menu/src", "third-party-battery"))
for p in (REPO / "catalogue" / "tools", REPO / "loader" / "tools", BATT, NR, OG):
    sys.path.insert(0, str(p))
import catalib  # noqa: E402
import ogmenu  # noqa: E402
import styles  # noqa: E402
from ogmenu import Refused, need  # noqa: E402

BODY = OG / "bodies" / "ILME-FX3-7.02.toml"
DESIGN, MAGIC = "tweaks_fx3_v2", 0x33585754             # "TWX3"
LABELS = ("Tweaks", "Sensor", "Battery Management", "Third Battery Patch", "OEM Style", "CUSTOM Style")
CHOICES = ("off", "oem", "custom")
START = "custom"                                       # what the card's records put in place
KEEP = 0x26C3010                                       # the header translator's call: in place with every choice (tweaks.c)
GROUP, GROUP_ID, GROUP_TITLE = 0x3D27F88, 4, 0x2006447  # the hidden group of the Shooting tab (Sony's table of tabs: 0x3d24150)
ENTRIES = (208, 209)                                   # its two leaves, never shown on this body: Sensor, Battery Management
LEAF, OPTION0 = 482, 2030                              # a hidden leaf with three rows, for the switch
HOOK, HOOK_OLD = 0x43B1AC0, 0x1E34B14                  # sub-page 139, in the group after Movie Settings' and before ours
PAGE_ARRAY, PAGE_TPL, PAGE_BYTES = 0x480E3C8, 0x43BE420, 0x530   # sub-page by number; sub-page 1158: one child, both modes, Sony's plain list
SCREEN_LIST, SCREEN_NONE = 0x276, 0x407
DESC_AT, ROWS_AT, PAGES_AT = 0xC0, 0x180, 0x380


def battery(raw):
    """(the routines [(place, bytes)], the switch's sites [(place, (off, oem, custom))]): from the two looks' records."""
    looks = {k: {int(o["addr"], 16): bytes.fromhex(o["new"]) for o in styles.ops_of(k, raw) if o["op"] == "write"} for k in ("oem", "custom")}
    rooms, sites = {}, {}
    for k, w in looks.items():
        for at, new in w.items():
            if len(new) > 4 or at == KEEP:
                need(rooms.get(at, new) == new, "the looks differ in the routine at %#x" % at)
                rooms[at] = new
            else:
                sites.setdefault(at, {})[k] = new
    spans = sorted((at, at + len(b)) for at, b in list(rooms.items()) + [(a, b"1234") for a in sites])
    need(all(x[1] <= y[0] for x, y in zip(spans, spans[1:])), "two places overlap")
    word = lambda b: struct.unpack("<I", b)[0]
    out = [(at, (word(raw[at:at + 4]), *(word(v.get(k, raw[at:at + 4])) for k in ("oem", "custom")))) for at, v in sorted(sites.items())]
    need(all(w[0] not in w[1:] for _a, w in out if w[1] == w[2]), "a site without a change")
    # the routines in the order the designs write them: before any call to them
    return sorted(rooms.items(), key=lambda x: x[0] == KEEP), out


def guards(raw, taken):
    """The designs' own guards that none of the places touches."""
    at = {int(o["addr"], 16) for k in ("oem", "custom") for o in styles.ops_of(k, raw) if o["op"] == "guard"}
    return sorted(g for g in at if not any(a < g + 16 and g < b for a, b in taken))


def menu(body, files):
    """(the switch's descriptor, its three rows): the Open Gate item's images with this item's numbers, as the Noise Reduction menu does."""
    a, lay, tk = body["appfw"], ogmenu.LAYOUTS["fx3"], body["appfw"]["takeover"]
    rel = ogmenu.rela(files.app)
    for no in (*ENTRIES, LEAF):
        va = rel[tk["leaf_array"] + 8 * no]
        need(files.at(va + lay["leaf_cols_at"] + a["column"], 1) == b"\0", "leaf %d is shown on this body" % no)
    leaf = rel[tk["leaf_array"] + 8 * LEAF]
    rows = rel[leaf + lay["leaf_count_at"] + 4]
    need(files.u32(leaf + lay["leaf_count_at"]) == 3, "leaf %d has not three rows" % LEAF)
    for k in range(3):
        need(rel[tk["option_array"] + 8 * (OPTION0 + k)] == rows + lay["row_bytes"] * k and files.u32(rows + lay["row_bytes"] * k) == OPTION0 + k and
             files.u32(tk["moved"]["table"] + 4 * (OPTION0 + k)) == LEAF, "row %d is not option %d" % (k, OPTION0 + k))
    d, r = map(bytearray, ogmenu.item_images(body, files, 3))
    struct.pack_into("<I", d, 0x14, ENTRIES[1])
    for k in range(3):
        struct.pack_into("<I", r, lay["row_bytes"] * k, OPTION0 + k)
    return bytes(d), bytes(r), leaf, rows, rel


def pool(body, files):
    a, lo, lay, tk = body["appfw"], body["libobj"], ogmenu.LAYOUTS["fx3"], body["appfw"]["takeover"]
    desc, rows, leaf, row0, rel = menu(body, files)
    need((files.u32(GROUP), files.u32(GROUP + 4), files.u32(GROUP + 8)) == (GROUP_ID, GROUP_TITLE, 2), "the hidden group is not where it should be")
    for k, no in enumerate(ENTRIES):
        need(files.u32(GROUP + 0x10 + 24 * k) == no and rel.get(GROUP + 0x18 + 24 * k) == rel[tk["leaf_array"] + 8 * no], "the group's entry %d" % k)
        need(PAGE_ARRAY + 8 * no not in rel, "sub-page %d exists" % no)
        need(files.u32(tk["group_table"] + 4 * no) == GROUP_ID, "leaf %d is not of the hidden group" % no)
    need(files.u32(PAGE_TPL + a["page_count_off"]) == 1, "the template page has not one child")
    # Sony's own function for the page's visibility is its only pointer. v1 copied one that chooses its screen by a function (+0x28): that address of
    # the file led nowhere on the camera, and opening the page restarted it (27 December 2026).
    need([k for k in range(0, 0x50, 8) if PAGE_TPL + k in rel] == [0x20], "the template page has other functions than its visibility")
    need(struct.unpack("<II", files.at(PAGE_TPL + 0x0C, 8)) == (SCREEN_LIST, SCREEN_NONE), "the template page does not open on Sony's plain list")
    head = bytearray(files.at(PAGE_TPL, 0x50))
    for at, n in ((0, 8), (0x20, 8), (0x30, 8)):        # texts and functions: the block's own; +0x30 goes with the page's own setting
        head[at:at + n] = bytes(n)
    struct.pack_into("<I", head, 0x18, a["item"]["no_setting"])
    for c in range(9):
        head[0x39 + c] = c == a["column"]
    struct.pack_into("<I", head, a["page_count_off"], 0)
    for name, b in (("page", head), ("item", desc), ("rows", rows)):      # an address of the file never goes to the camera as it is
        need(not any(0x10000 <= v < 0x8400000 for v in struct.unpack("<%dQ" % (len(b) // 8), bytes(b[:len(b) // 8 * 8]))), "the %s holds an address of the file" % name)
    so = files.data["libObj.so"]
    words = lambda b: "{ " + ", ".join("0x%xu" % w for w in struct.unpack("<%dI" % (len(b) // 4), b)) + " }"
    _rooms, sites = battery(files.app)
    define = {"MAGIC": MAGIC, "OPTION0": OPTION0, "LEAF": LEAF, "LEAF_VA": leaf, "ROW0_VA": row0, "ROW_BYTES": lay["row_bytes"], "P_SENSOR": ENTRIES[0],
              "P_BATTERY": ENTRIES[1], "P_SENSOR_VA": rel[tk["leaf_array"] + 8 * ENTRIES[0]], "P_BATTERY_VA": rel[tk["leaf_array"] + 8 * ENTRIES[1]],
              "GROUP_ID": GROUP_ID, "GROUP_TITLE": GROUP_TITLE, "LEAF_GROUP": files.u32(tk["group_table"] + 4 * LEAF), "DESC_AT": DESC_AT,
              "DESC_LEN": len(desc), "ROWS_AT": ROWS_AT, "PAGES_AT": PAGES_AT, "PAGE_BYTES": PAGE_BYTES, "PAGE_COUNT": a["page_count_off"], "PAGE_KIDS": 0x50,
              "ROW_TEXT": lay["text_at"], "ROW_HELP": lay["help_at"], "ROW_COND": lay["cond_at"], "ROW_INHIBIT": lay["inhibit_at"],
              "LEAF_ROWS": 0x58 + lay["shift"], "LEAF_FN": 0x70 + lay["shift"], "LEAF_PARENT": 0x14, "OG_LEAF": tk_leaf(a), "OG_LEAF_VA": tk["leaf"],
              "MOVIE_COUNT": a["page_count0"], "MOVIE_MORE": 8, "NSITE": len(sites)}
    longs = {"APPFW_DLSYM": a["dlsym"], "LIBOBJ_INST": lo["inst"], "LIBOBJ_MKTEXT": lo["mktext"], "LIBOBJ_IMPL": lo["impl"], "GROUP_VA": GROUP,
             "MOVIE_VA": a["page"], "GROUP_TABLE": tk["group_table"]}
    arrays = {"LEAF_ARRAY": tk["leaf_array"], "OPTION_ARRAY": tk["option_array"], "PAGE_ARRAY": PAGE_ARRAY}
    return "\n".join(["/* Generated by tweaksmenu.py for the ILME-FX3 7.02. Do not edit. */",
                      *("#define %s 0x%xu" % x for x in define.items()), *("#define %s 0x%xUL" % x for x in longs.items()),
                      *("#define %s 0x%xu" % x for x in arrays.items()),
                      "#define TEXT_OF ((volatile u32 *)(H.data + 0xfe0))      /* the labels' numbers: the data page's last words */",
                      "static const char LABELS[] = %s;" % " ".join('"%s\\0"' % t for t in LABELS),
                      "static const u32 G_INST[7] = %s;" % words(so[lo["inst"]:lo["inst"] + 28]),
                      "static const u32 G_MKTEXT[8] = %s;" % words(so[lo["mktext"]:lo["mktext"] + 32]),
                      "static const u32 TPL_DESC[] = %s;" % words(desc), "static const u32 TPL_ROWS[] = %s;" % words(rows),
                      "static const u32 TPL_PAGE[] = %s;" % words(bytes(head)),
                      "static const struct site SITES[NSITE] = {", *("    { 0x%xu, { 0x%xu, 0x%xu, 0x%xu } }," % (at, *w) for at, w in sites), "};"]) + "\n"


def tk_leaf(a):
    return a["item"]["data_index"]


def compile_block(text):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "tweaks.c").write_bytes((HERE / "tweaks.c").read_bytes())
        (td / "pool.h").write_text(text, encoding="ascii")
        (td / "link.ld").write_text(ogmenu.LINK.replace("ENTRY(og_get)", "ENTRY(tw_hook)"), encoding="ascii")
        obj, elf = td / "t.o", td / "t.elf"
        for cmd in (ogmenu.zig() + ogmenu.CFLAGS + ["-mcmodel=tiny", "-c", str(td / "tweaks.c"), "-o", str(obj)],
                    ogmenu.zig() + ["-target", "aarch64-linux-gnu", "-nostdlib", "-static", "-Wl,-T," + str(td / "link.ld"), str(obj), "-o", str(elf)]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            need(r.returncode == 0, "the block does not compile:\n" + r.stderr[-3000:])
        code, sym = ogmenu.elf_text(elf.read_bytes())
    code += bytes(-len(code) % 16)
    need(struct.unpack_from("<II", code, 0) == (MAGIC, 1) and not any(code[8:24]), "the header is not first")
    need(len(code) <= 8192, "the block is larger than two pages")
    return bytes(code), sym


def header(files, image, sym):
    """What pb2mod.module takes: guards, the battery's routines and first choice, the block and the hook."""
    app, rel = files.app, ogmenu.rela(files.app)
    rooms, sites = battery(app)
    n = CHOICES.index(START)
    writes = [(at, new) for at, new in rooms if at != KEEP] + [(KEEP, dict(rooms)[KEEP])] + \
             [(at, struct.pack("<I", w[n])) for at, w in sites if w[n] != w[0]]
    taken = [(at, at + len(b)) for at, b in writes] + [(at, at + 4) for at, _w in sites]
    s0 = [{"off": g, "kind": 0, "stock": app[g:g + 16], "changed": b""} for g in guards(app, taken)]
    s0 += [{"off": at, "kind": 0, "stock": app[at:at + 4], "changed": b""} for at, w in sites if w[n] == w[0]]   # the other choices' places: Sony's
    s0 += [{"off": at, "kind": 1, "stock": app[at:at + len(new)], "changed": new} for at, new in writes]
    need(rel.get(HOOK + 0x20) == HOOK_OLD, "the hook's function is not Sony's \"always\"")
    ds = [{"off": HOOK + o, "kind": 0, "stock": files.at(HOOK + o, 16), "changed": b""} for o in (0, 0x10)] + \
         [{"off": GROUP, "kind": 0, "stock": files.at(GROUP, 16), "changed": b""}]
    return {"lib": "appFw.so", "s0": s0, "ds": ds, "trees": [], "block": image, "ptr": [{"va": HOOK + 0x20, "old": HOOK_OLD, "new": sym["tw_hook"]}]}


def build(firmware):
    import import_design
    import pb2mod
    import records
    body = ogmenu.load_body(BODY)
    files = ogmenu.Files(body, firmware)
    image, sym = compile_block(pool(body, files))
    m = pb2mod.module(header(files, image, sym), DESIGN, "code")
    modules, allocs = import_design.convert({"targets": [{"modules": [m]}]}, records.Stock(files.app))
    inputs = {"design": DESIGN, "design_build": None, "from": "catalogue/features/tweaks-menu/src/tweaksmenu.py", "core_api_min": 3, "allocs": allocs,
              "modules": modules, "note": "Local addition: emulated only. The battery's two looks ran on an FX3 (see third-party-battery)."}
    records.check_inputs(inputs)
    return inputs, "%s: block %d B, %d switch sites" % (DESIGN, len(image), len(battery(files.app)[1]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("build", "pool"))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "pool":
            body = ogmenu.load_body(BODY)
            catalib.write_text(a.out, pool(body, ogmenu.Files(body, a.firmware)))
        else:
            inputs, line = build(a.firmware)
            catalib.write_text(a.out, catalib.dumps(inputs))
            print(line)
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
