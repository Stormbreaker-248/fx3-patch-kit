# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the Open Gate menu's body files, camera files and page (standard library only; no firmware file and no kit is needed).

The feature's page says which camera offers which size, at which rates and in which File Formats, and which clips the camera plays itself.
All of that is in the body files, so the page is held to them here, and the body files to the rules a size has to keep. The camera files
hold the block as it was built: its labels, its sum over its tables, and the few pointers of Sony's it changes are looked for in them. How
the builder puts a state together is tried on made-up steps."""

import json
import re
import struct
import sys
import tomllib
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
FEATURE = CATALOGUE / "features" / "open-gate-menu"
sys.path.insert(0, str(FEATURE / "src"))

import ogmenu as O  # noqa: E402
import steps  # noqa: E402

BODIES = {p.stem: O.load_body(p) for p in sorted((FEATURE / "src" / "bodies").glob("*.toml"))}
PAGE = (FEATURE / "README.md").read_text(encoding="utf-8")
RATE = {"24": 24000 / 1001, "25": 25, "30": 30000 / 1001, "50": 50, "60": 60000 / 1001, "100": 100}
FORMATS = {"XAVC HS 4K": 6, "XAVC S 4K": 7, "XAVC S HD": 8, "XAVC S-I 4K": 9}       # Sony's numbers for them, the same on every body
MOST = 567.1e6                           # pixels a second: the most an A7 IV recorded without a held picture (Max-Sum's measurements)
MORE = {("ILCE-7RM5", "4K 3:2 (60p)")}   # more than that, and shown on that very camera: 22,800 pictures, none lost (lynchseattle)
APSC = {"ILCE-6700", "ILME-FX30"}         # their full sensor height takes longer than one of the sensor's periods at 29.97p
BOTH = {(m, "4K 3:2 (25/50p)") for m in APSC}    # 50p in the row of 25p: one state serves both, as three testers ran it
HD = {("pal", "HD 10-bit"): "100", ("ntsc", "HD from 6K"): "60", ("pal", "HD from 6K"): "50"}      # the Full HD rows and the one rate each is made for
PLAYER = ("play57", "play57end", "avdec8k", "avdec32")      # the steps that let the camera play a size's clips itself


def name_of(b):
    """The camera as the page calls it: A7 IV."""
    return tomllib.loads((CATALOGUE / "cameras" / b["model"] / "camera.toml").read_text(encoding="utf-8"))["name"]


def cell_of(b):
    return json.loads((CATALOGUE / "cameras" / b["model"] / b["firmware"] / "open-gate-menu.json").read_text(encoding="utf-8"))


def families():
    for b in BODIES.values():
        for fam, f in b["families"].items():
            yield b, fam, f, f["states"][1:]


def steps_of(state, levels=("l5", "l16", "l19")):
    return [s for level in levels for s in ([state[level]] if isinstance(state[level], str) else state[level])]


def rates_of(label):
    """4K 3:2 (24/30p): ["24", "30"]."""
    return re.fullmatch(r".+ \(([\d/]+)p\)", label)[1].split("/")


def size_of(state):
    """The size of a row: 4K 3:2. A row whose rate has steps of its own (`4K 3:2 60p`) names that rate after the size."""
    return re.sub(r" \d\dp$", "", state["name"])


def fast(state):
    """That rate, or None."""
    return state["name"][len(size_of(state)) + 1:-1] or None


def wide(state):
    """A row with a picture of Sony's own shape: Full HD, or 4K with more bits."""
    return state.get("shape") == "16:9"


def full_hd(state):
    return "XAVC S HD" in state.get("takes", {})


def table(first):
    """The page's table whose first column is headed so: a list of rows, each a list of cells."""
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in PAGE.split("\n| %s |" % first, 1)[1].split("\n\n", 1)[0].split("\n")]
    return [r for r in rows[2:]]


def cameras(text):
    """A7 IV, A7C II and FX2: the three names."""
    return [n.strip() for n in re.split(r",| and ", text)]


def alloc(module, name):
    """The bytes a module writes into one of its own places in the loader's slots, from the first to the last."""
    out = bytearray()
    for op in module["ops"]:
        if op["op"] == "write" and op.get("alloc") == name:
            at, new = int(op["addr"], 16), bytes.fromhex(op["new"])
            out += bytes(at + len(new) - len(out))
            out[at:at + len(new)] = new
    return bytes(out)


def constants(code):
    """Every 64-bit number the code puts into a register with movz and movk, whole or in part."""
    reg, out = {}, set()
    for w, in struct.iter_unpack("<I", code[:len(code) & ~3]):
        top, value, shift, r = w >> 23, w >> 5 & 0xFFFF, (w >> 21 & 3) * 16, w & 31
        if top == 0b110100101:
            reg[r] = value << shift
        elif top == 0b111100101 and r in reg:
            reg[r] = reg[r] & ~(0xFFFF << shift) | value << shift
        else:
            continue
        out.add(reg[r])
    return out


class BodyFiles(unittest.TestCase):
    def test_every_body_file_has_its_camera_file_and_the_other_way_round(self):
        cells = {(p.parts[-3], p.parts[-2]) for p in (CATALOGUE / "cameras").glob("*/*/open-gate-menu.json")}
        self.assertEqual({(b["model"], b["firmware"]) for b in BODIES.values()}, cells)
        self.assertEqual(len(cells), 13)

    def test_a_row_names_the_rates_its_size_takes(self):
        for b, fam, f, sizes in families():
            for s in sizes:
                with self.subTest(b["model"], family=fam, size=s["name"]):
                    self.assertTrue(s["label"].startswith(size_of(s) + " ("))
                    if full_hd(s):                       # one rate, and the one format its steps were made for
                        rate = HD[fam, s["name"]]
                        self.assertTrue(wide(s))
                        self.assertEqual((rates_of(s["label"]), s["takes"]), ([rate], {"XAVC S HD": [rate + "P"]}))
                        continue
                    if fast(s):                          # one rate, and the one format its steps ran in
                        self.assertEqual((rates_of(s["label"]), s["takes"]), ([fast(s)], {"XAVC HS 4K": [fast(s) + "P"]}))
                        self.assertEqual(fast(s), {"pal": "50", "ntsc": "60"}[fam])
                        continue
                    both = (b["model"], s["label"]) in BOTH
                    self.assertTrue(set(rates_of(s["label"])) <= ({"25", "50"} if both else {"25"} if fam == "pal" else {"24", "30"}))
                    if "takes" in s:                     # XAVC S 4K takes every rate of the name; no format takes one that is not in it
                        self.assertEqual([r[:-1] for r in s["takes"]["XAVC S 4K"]], rates_of(s["label"]))
                        for name, rates in s["takes"].items():
                            self.assertTrue({r[:-1] for r in rates} <= set(rates_of(s["label"])), name)

    def test_no_size_is_offered_at_a_rate_no_camera_was_shown_to_keep_up_with(self):
        pixels = {r[0]: [int(x) for x in r[1].split(" x ")] for r in table("Size")}
        self.assertEqual(set(pixels), {size_of(s) for _b, _fam, _f, sizes in families() for s in sizes})
        self.assertLessEqual(MORE | BOTH, {(b["model"], s["label"]) for b, _fam, _f, sizes in families() for s in sizes})
        for b, _fam, _f, sizes in families():
            for s in sizes:
                w, h = pixels[size_of(s)]
                self.assertEqual((w % 16, h % 2), (0, 0))
                for r in rates_of(s["label"]):
                    much = w * h * RATE[r] > MOST
                    self.assertEqual(much, (b["model"], s["label"]) in MORE, "%s: %s" % (b["model"], s["label"]))
        self.assertGreater(5760 * 3840 * RATE["30"], MOST)

    def test_every_step_has_its_place_and_a_routine_goes_in_before_the_calls_into_it(self):
        for b, fam, f, sizes in families():
            with self.subTest(b["model"], family=fam):
                order, hooks = f.get("order", []), f.get("hooks", [])
                for s in sizes:
                    mine = steps_of(s)
                    self.assertEqual(len(set(mine)), len(mine))
                    for code, calls in hooks:            # both or none: calls without their routine would lead nowhere
                        self.assertEqual(code in mine, calls in mine, s["name"])
                if order:
                    self.assertEqual(sorted(order), sorted({x for s in sizes for x in steps_of(s)}))
                for code, calls in hooks:
                    self.assertLess(order.index(code), order.index(calls))
                for step in order:                       # a step in two parts is always named as such a pair, each part with a version of its own
                    if "_cave_" in step:
                        bare = lambda x: x.rsplit("_v", 1)[0]
                        self.assertEqual([bare(calls) for code, calls in hooks if code == step], [bare(step).replace("_cave", "_commit")])

    def test_every_size_carries_the_step_for_what_its_clip_says_about_itself(self):
        for b, fam, _f, sizes in families():
            for s in sizes:
                clip = sorted(x.split("_")[0] for x in steps_of(s, ("l19",)) if x.startswith("clipinfo_"))
                self.assertEqual(clip, [] if b["model"] == "ILME-FX6" or wide(s) else ["clipinfo"] * 2, "%s %s: %s" % (b["model"], fam, s["name"]))

    def test_a_row_of_sony_s_own_shape_has_no_output_size_and_nothing_for_the_clip_or_the_player(self):
        """Sony's own serve a 16:9 picture. Full HD at 100p changes the sensor's read-out and one encoder row; Full HD from 6K the read-out alone; 4K with more
        bits the encoder alone."""
        found = {}
        for b, fam, f, sizes in families():
            for s in (x for x in sizes if "shape" in x):
                self.assertTrue(wide(s))
                found.setdefault(b["model"], []).append((fam, s["name"]))
                self.assertEqual([len(steps_of(s, (level,))) for level in ("l5", "l16", "l19")], [1, 0, 0] if s["name"] == "HD from 6K" else [1, 0, 1] if full_hd(s) else [0, 0, 1])
                same = [x["name"] for x in sizes if x is not s and set(steps_of(s)) & set(steps_of(x))]
                self.assertEqual(same, [] if full_hd(s) else ["4K 3:2 300M"])
        self.assertEqual(found, {**{m: [("pal", "HD 10-bit")] for m in ("ILCE-7M4", "ILCE-7CM2", "ILME-FX2")},
                                 **{m: [("ntsc", "HD from 6K"), ("pal", "HD from 6K")] for m in APSC}, "ZV-E1": [("ntsc", "4K 16:9 300M"), ("pal", "4K 16:9 300M")]})
        shapes = {r[0]: [int(x) for x in r[1].split(" x ")] for r in table("Size")}
        self.assertEqual([n for n, (w, h) in shapes.items() if w * 9 == h * 16], ["HD 10-bit", "HD from 6K", "4K 16:9 300M"])

    def test_a_size_with_more_bits_is_that_size_with_the_encoder_s_step_on_top(self):
        """4K 3:2 300M is 4K 3:2 with one step more, and without the one for XAVC S-I, whose rate that step leaves alone."""
        rows = 0
        for b, fam, f, sizes in families():
            more = {s["name"]: [x for x in steps_of(s) if x.startswith("hbr_")] for s in sizes}
            for s in sizes:
                self.assertEqual(len(more[s["name"]]), int(s["name"].endswith(" 300M")), s["name"])
                self.assertFalse(more[s["name"]] and "XAVC S-I 4K" in s["takes"], s["name"])
            for s in (x for x in sizes if more[x["name"]] and not wide(x)):
                plain = next(x for x in sizes if x["name"] + " 300M" == s["name"])
                self.assertEqual(steps_of(s, ("l5", "l16")), steps_of(plain, ("l5", "l16")))
                self.assertEqual(set(steps_of(s)) - set(steps_of(plain)), set(more[s["name"]]))
                self.assertEqual({x.split("_")[0] for x in set(steps_of(plain)) - set(steps_of(s))}, {"ogfilesi2560"})
                self.assertEqual({k: v for k, v in plain["takes"].items() if k != "XAVC S-I 4K"}, s["takes"])
                rows += 1
        self.assertEqual(rows, 2)

    def test_a_recording_is_noticed_in_every_file_format(self):
        """Sony has one Rec Frame Rate item per File Format, and only the one of the format in use says that the camera records. So the body file
        names every one; the builder checks on the camera's file which format each belongs to and that Sony has no other (steps.py rate_items)."""
        for b, fam, _f, sizes in families():
            with self.subTest(b["model"], family=fam):
                rfr = b["appfw"].get("rec_frame_rate")
                if "format_words" in b["appfw"]:         # the FX6: its formats are other settings' words
                    self.assertNotIn("formats", rfr or {})
                    continue
                self.assertEqual(rfr["formats"], sorted(set(rfr["formats"])))
                self.assertEqual(len(rfr["items"]), len(rfr["formats"]))
                self.assertEqual(len({tuple(x) for x in rfr["items"]}), len(rfr["items"]))
                self.assertLessEqual({FORMATS[n] for s in sizes for n in s["takes"]}, set(rfr["formats"]))
                self.assertLessEqual({5, 6, 7, 8, 9, 10}, set(rfr["formats"]))                                        # XAVC HS 8K and 4K, S 4K and HD, S-I 4K and HD

    def test_every_3_2_size_carries_the_step_for_the_focus_rows_controller(self):
        """It writes the sensor's receiver too, after the picture's controller and from records of its own: with Sony's number of lines left in them the
        live view goes wrong on the way from stills into movie. A step made for one sensor mode goes with the rates that run in it."""
        part = PAGE.split("\n## A band or a purple picture after going from stills to movie\n")[1].split("\n## ")[0]
        self.assertIn("`zafrec` does that on all %d bodies." % len(BODIES), part)
        for b in BODIES.values():
            all_ = {x for f in b["families"].values() for s in f["states"][1:] for x in steps_of(s)}
            for f in b["families"].values():
                for s in f["states"][1:]:
                    with self.subTest(b["model"], size=s["label"]):
                        mine, rates = [x for x in steps_of(s) if x.startswith("zafrec")], set(rates_of(s["label"]))
                        self.assertEqual(bool(mine), not wide(s))
                        self.assertLessEqual(set(mine), set(steps_of(s, ("l16",))))
                        for name, its in (("zafrec8c0_", {"24"}), ("zafrec880_", {"25", "30"}), ("zafrec50_", {"50"})):
                            if any(x.startswith(name) for x in all_) and not wide(s):
                                self.assertEqual(any(x.startswith(name) for x in mine), bool(its & rates), name)

    def test_the_fx6_keeps_its_notice_quiet_and_one_row_leaves_out_the_lens_correction(self):
        """The other bodies' programs have no code for the late picture, so the step is the FX6's alone. Its two rows differ by nodist and nothing else, and
        the byte the USB kit's option sets instead, which the camera saves, is one the block takes back."""
        for b, fam, f, states in families():
            with self.subTest(b["model"] + " " + fam):
                has = lambda step: [s["name"] for s in states if any(x.startswith(step) for x in steps_of(s))]
                if b["model"] != "ILME-FX6":
                    self.assertEqual((has("e95quiet"), has("nodist")), ([], []))
                    continue
                self.assertEqual((has("e95quiet"), has("nodist")), (["4K 3:2", "4K 3:2 Dist.Off"], ["4K 3:2 Dist.Off"]))
                one, two = states
                self.assertEqual([x for x in steps_of(two) if not x.startswith("nodist")], steps_of(one))
                self.assertEqual(*({k: v for k, v in s.items() if k not in ("name", "label", "l16")} for s in states))
                self.assertIn({"area": "coprocessor", "address": 0x1626DC3, "stock": 0, "value": 0x18}, b["leftover"])

    def test_three_bodies_go_in_through_playback_and_the_page_says_so(self):
        """On these no size goes in on the way from stills into movie: testers' cameras restarted there. The page and the app's short text tell people the other
        way. The player may be running then, so only the size that has to changes it, by the one step the body file names."""
        by = {b["model"]: b for b in BODIES.values() if "way_in" in b["appfw"]}
        self.assertEqual({m: b["appfw"]["way_in"] for m, b in by.items()}, {m: "playback" for m in ("ILME-FX3", "ILME-FX3A", "ZV-E10M2")})
        player = {m: {x.split("_")[0] for f in b["families"].values() for s in f["states"][1:] for x in steps_of(s, ("l19",))} & set(PLAYER) for m, b in by.items()}
        self.assertEqual(player, {"ILME-FX3": set(), "ILME-FX3A": set(), "ZV-E10M2": {"play57", "play57end"}})
        self.assertEqual({b["model"]: b["player"]["step"] for b in BODIES.values() if "player" in b}, {"ZV-E10M2": "play57end_zve10m2_v1"})
        chapter = re.search(r"(?m)^## The (.+): into open gate through playback$", PAGE)[1]
        self.assertEqual(set(re.split(", | and ", chapter)), {name_of(b) for b in by.values()})
        use = tomllib.loads((FEATURE / "feature.toml").read_text(encoding="utf-8"))["use"]
        self.assertIn("%s: in movie, then playback and back" % chapter.replace(" and ", ", "), use)
        self.assertIn('If its name says "go to ...", go there and back.', use)                             # the title of a choice that waits (menu.c, title())
        [ran] = [r[3] for r in table("Body") if r[:2] == ["ZV-E10 II", "5.7K 3:2"]]                       # its clips need the size in place on stills
        self.assertIn("play them on a computer", ran)

    def test_30p_with_the_full_height_of_an_aps_c_sensor_comes_with_two_of_its_periods(self):
        """At 29.97p the FX30 and A6700 give a picture one period of the sensor, 16.7 ms, and its full height takes 19.6: without the step the size would not keep up."""
        rows = 0
        for b, fam, _f, sizes in (x for x in families() if x[0]["model"] in APSC):
            for s in sizes:
                has = [x.startswith("ogsq880n30_") for x in steps_of(s, ("l5",))]      # on top of the window, whose picture it gives more time
                self.assertEqual(has[1:], [True] if "30" in rates_of(s["label"]) else [False] * (len(has) - 1), "%s %s: %s" % (b["model"], fam, s["name"]))
                self.assertFalse(has[0])
                rows += True in has
        self.assertEqual(rows, len(APSC))

    def test_hdmi_shows_the_true_shape_on_the_body_the_page_names(self):
        said = re.findall(r"\*\*On the (\S+) HDMI shows the true 3:2 picture too,\*\*", PAGE)
        self.assertEqual(said, ["FX30"])
        for b, fam, _f, sizes in families():
            for s in sizes:
                self.assertEqual(any(x.startswith("hdmi32_") for x in steps_of(s, ("l16",))), name_of(b) in said and not wide(s), "%s %s: %s" % (b["model"], fam, s["name"]))

    def test_a_size_steps_aside_for_raw_output_on_the_bodies_that_have_it(self):
        """The page names the bodies without it. The others' files name the function that asks for it, and the builder reads there what it asks (steps.py _raw)."""
        none = cameras(re.search(r"Two bodies have no RAW output: the ([^.]+)\.", PAGE)[1])
        self.assertEqual(sorted(none), sorted(name_of(b) for b in BODIES.values() if "raw_out" not in b["appfw"]["steps"]))

    def test_the_page_s_hot_pixel_bodies_are_the_body_files(self):
        """The bodies in the page's table are those whose every size has the step; four need a second one with it, whose routine
        and call go in before the first one's branches."""
        part = PAGE.split("\n## Hot and dead pixels\n")[1].split("\n## ")[0]
        listed = {n for row in re.findall(r"(?m)^\| ([^|]+?) \|", part) for n in row.split(", ")} - {"Body"}
        has, both = set(), set()
        for b, fam, f, states in families():
            for s in (x for x in states if not wide(x)):
                steps = steps_of(s, ("l16",))
                with self.subTest(body=name_of(b), family=fam, size=s["label"]):
                    self.assertEqual(any(x.startswith("ddxbase_") for x in steps), name_of(b) in listed)
                if any(x.startswith("ddxbase_") for x in steps):
                    has.add(name_of(b))
                copy = [x for x in steps if x.startswith("ddxcopy_")]
                if copy:
                    both.add(name_of(b))
                    order = f["order"]
                    self.assertLess(max(map(order.index, copy)), min(order.index(x) for x in steps if x.startswith("ddxbase_")))
        self.assertEqual(has, listed)
        self.assertEqual(both, {"A7R V", "A7CR", "A6700", "ZV-E10 II"})

    def test_the_page_s_sizes_and_rates_are_the_body_files(self):
        rows, seen = table("Camera"), []
        for who, _where, ntsc, pal in rows:
            for b in BODIES.values():
                if "%s %s" % (name_of(b), b["firmware"]) in cameras(who):
                    seen.append(b["model"])
                    offers = {fam: ", ".join(s["label"] for s in f["states"][1:]) for fam, f in b["families"].items()}
                    self.assertEqual(offers.get("ntsc"), ntsc, b["model"])
                    self.assertEqual(offers.get("pal", "no such setting: Frequency 23.98 only"), pal, b["model"])
        self.assertEqual(sorted(seen), sorted(b["model"] for b in BODIES.values()))

    def test_the_page_s_file_formats_are_the_body_files(self):
        what = {r[0].split(" (")[0]: r[1] for r in table("File Format")}
        intra, none = dict(re.findall(r"([\d.]+K 3:2) on the ([^.;]+)", what["XAVC S-I 4K"])), re.search(r"Not on the (.+)", what["XAVC S-I 4K"])[1]
        intra = {size: cameras(names) for size, names in intra.items()}
        quick = cameras(re.search(r"And the ([^.]+)'s 60p and 50p", what["XAVC HS 4K"])[1])
        self.assertEqual(sorted(quick), sorted({name_of(b) for b, _fam, _f, sizes in families() for s in sizes if fast(s)}))
        also = cameras(re.search(r"Also 50p on the ([^.]+)\.", what["XAVC HS 4K"])[1])
        self.assertEqual(sorted(also), sorted({name_of(b) for b, _fam, _f, sizes in families() for s in sizes if not fast(s) and "50" in rates_of(s["label"])}))
        for b, fam, _f, sizes in families():
            for s in (x for x in sizes if "takes" in x):
                with self.subTest(b["model"], family=fam, size=s["name"]):
                    me, takes = name_of(b), s["takes"]
                    self.assertTrue(set(takes) <= {"XAVC S 4K", *what})
                    if full_hd(s):
                        self.assertIn(size_of(s), what["XAVC S HD"])
                        continue
                    hs = "24" in rates_of(s["label"])                                                    # Sony's menu has no 25p or 30p in it
                    hs50 = "50" in rates_of(s["label"]) and me in also
                    self.assertEqual(takes.get("XAVC HS 4K", []), [fast(s) + "P"] if fast(s) else ["24P"] if hs else ["50P"] if hs50 else [])
                    self.assertEqual("XAVC S-I 4K" in takes, not fast(s) and me in intra.get(size_of(s), []))
                    if "XAVC S-I 4K" in takes:           # every rate of the name but the fast ones
                        self.assertEqual(takes["XAVC S-I 4K"], [r + "P" for r in rates_of(s["label"]) if r in ("24", "25", "30")])
                    self.assertFalse("XAVC S-I 4K" in takes and me in cameras(none))

    def test_the_page_s_player_steps_are_the_body_files(self):
        said = {}
        for who, clips, steps, _ran in table("Body"):
            mine = {x for x in re.findall(r"`(\w+)`", steps)} | ({"play57", "play57end"} if "the same two" in steps else set())
            for size in (c.split(" ")[0] for c in clips.split(", ")):
                for me in [n for n in map(name_of, BODIES.values()) if (n, size) not in said] if who == "all others" else cameras(who):
                    said.setdefault((me, size), set()).update(mine)
        for b, fam, _f, sizes in families():
            me = name_of(b)
            for s in sizes:
                has = {x.split("_")[0] for x in steps_of(s, ("l19",))} & set(PLAYER)
                want = set() if wide(s) else said.get((me, s["name"].split(" ")[0]), said.get((me, "any")))
                self.assertEqual(has, want, "%s %s: %s" % (me, fam, s["name"]))


class CameraFiles(unittest.TestCase):
    def test_each_family_is_a_module_that_applies_with_its_own_video_system(self):
        firsts = set()
        for b in BODIES.values():
            with self.subTest(b["model"]):
                t, place = cell_of(b)["target"], b["appfw"]["ntsc_pal"]
                self.assertEqual([m["name"] for m in t["modules"]], [b["design"][fam] for fam in b["families"]])
                self.assertGreaterEqual(t["core_api_min"], 3)            # the first whose data slot has room for the tables
                for m, fam in zip(t["modules"], b["families"]):
                    when = [op for op in m["ops"] if op["op"] == "when"]
                    self.assertEqual([(int(w["addr"], 16), w["bytes"]) for w in when], [(place["place"], struct.pack("<%dI" % len(place[fam]), *place[fam]).hex())])
                    self.assertEqual(struct.unpack_from("<I", alloc(m, "code"))[0], b["magic"])
                firsts.add(b["magic"])
        self.assertEqual(len(firsts), len(BODIES))

    def test_the_block_s_own_sum_is_that_of_the_tables_it_carries(self):
        for b in BODIES.values():
            for m in cell_of(b)["target"]["modules"]:
                with self.subTest(m["name"]):
                    known, tables = constants(alloc(m, "code")), O.Konst()
                    tables.b = bytearray(alloc(m, "data")[0x1000:])
                    self.assertIn(O.KONST_SUM0, known)
                    self.assertIn(tables.sum(), known)
                    tables.b[len(tables.b) // 2] ^= 1                    # one bit elsewhere, and the block would not start (menu.c konst_ok)
                    self.assertNotIn(tables.sum(), known)

    def test_the_labels_lie_in_the_tables_in_the_rows_order(self):
        for b in BODIES.values():
            for m, f in zip(cell_of(b)["target"]["modules"], b["families"].values()):
                # behind the rows' texts, the title while a choice waits: it names the way that puts the choice in place (item.title: local addition, the FX3 only)
                way = "thumbnails" if b["model"] == "ILME-FX6" else "playback" if b["model"] in ("ILME-FX3", "ILME-FX3A", "ZV-E10M2") else "stills"
                labels = b"".join(x.encode("ascii").ljust(28, b"\0") for x in [b["appfw"]["item"].get("title", "Open Gate")] + [s["label"] for s in f["states"][1:]] + ["Open Gate: go to " + way])
                self.assertEqual(alloc(m, "data").count(labels), 1, m["name"])

    def test_only_the_page_s_and_the_steps_pointers_of_sony_s_are_changed(self):
        for b in BODIES.values():
            a = b["appfw"]
            page = (a["hook"]["leaf"] + a["hook"]["at"], a["hook"]["old"]) if "hook" in a else (a["page"] + 0x20, a["page_vis_old"])
            runs = {a["steps"][k] + 0x20 for k in ("mode", "format", "rec", "crop") if k in a["steps"]}
            self.assertEqual(len(runs), 4 if "crop" in a["steps"] else 3)
            for m in cell_of(b)["target"]["modules"]:
                got = {int(op["addr"], 16): int(op["old"]["off"], 16) for op in m["ops"] if op["op"] == "ptr" and op.get("file") == "appFw.so"}
                self.assertEqual(set(got), {page[0]} | runs, m["name"])
                self.assertEqual(got[page[0]], page[1], m["name"])

    def test_the_mode_of_sony_s_step_is_read_at_its_whole_place(self):
        """The step is an object of more than 0xf000 bytes, and Sony's code counts this field from 0xf000 on. With the second part alone the item saw no change of mode (issue 22)."""
        for b in BODIES.values():
            to = b["appfw"]["steps"]["mode_to"]
            self.assertGreater(to, 0xF000, b["model"])
            self.assertIn("mode_new", b["appfw"]["steps"], b["model"])
            for m in cell_of(b)["target"]["modules"]:
                code = alloc(m, "code")
                w = struct.unpack("<%dI" % (len(code) // 4), code)
                reads = lambda place: any(x & ~31 == 0x52800000 | place << 5 and any(y & ~31 == 0xB8606800 | (x & 31) << 16 for y in w[k + 1:k + 8]) for k, x in enumerate(w))
                self.assertTrue(reads(to), m["name"])                    # mov wN, #mode_to; ...; ldr wM, [x0, xN]
                self.assertFalse(reads(to & 0xFFF), m["name"])


class MadeUp:
    """A kit's step tables of our own: `wide` and `tall` write the same places, `tall` one more word, and `late` goes on top of `tall`."""

    def __init__(self, **other):
        self.sites = {"wide": ([(0x1000, b"\1\2", b"\3\4")], {0x8C0: {0: (9, 8)}}), "tall": ([(0x1000, b"\1\2", b"\5\2")], {0x8C0: {0: (9, 7)}})}
        self.words = {"size": ([(0x2000, b"\0\0\0\0", b"\1\0\0\0")], [(0x2010, b"\xaa\xbb"), (0x2020, b"\0\0\0\0")]),
                      "more": ([(0x2020, b"\0\0\0\0", b"\2\0\0\0")], []), "late": ([(0x2020, b"\2\0\0\0", b"\3\0\0\0")], [])}
        self.media = {"file": ({O.A_AV: [(0x100, 1, b"\5\6", b"\7\6"), (0x110, 0, b"\x11", b"")]}, (0x100, 0x20))}
        for name, v in other.items():
            getattr(self, "sites" if name in self.sites else "words").update({name: v})

    def has(self, _name):
        return False

    def sites5(self, step, _fam):
        return self.sites[step]

    def words16(self, step):
        return self.words[step]

    def mp19(self, step):
        return self.media[step]


def made_up(tables=None, states=(), screen=None, **family):
    takes = {"XAVC S 4K": ["24P"]}
    sizes = [{"name": "Wide", "label": "Wide (24p)", "l5": "wide", "l16": "size", "l19": "file", "takes": takes},
             {"name": "Tall", "label": "Tall (24p)", "l5": "tall", "l16": ["size", "more"], "l19": "file", "takes": takes}]
    for k, change in states:
        sizes[k].update(change)
        sizes[k] = {n: v for n, v in sizes[k].items() if v is not None}
    f = {"mode": 0x8C0, "states": [{"name": "Off"}, *sizes], **family}
    return O.Family({"appfw": {}, "tables": {"screen": screen} if screen else {}, "families": {"ntsc": f}}, "ntsc", tables or MadeUp())


class Builder(unittest.TestCase):
    def test_a_field_is_counted_from_the_start_of_the_object(self):
        """steps.py follows the registers that point into the object a function was given, up to the place where a field is read."""
        def follow(*code):
            s = steps.Steps.__new__(steps.Steps)
            s.u32 = lambda va: code[(va - 0x1000) // 4]
            return s.object_registers(0x1000, 0x1000 + 4 * len(code))

        keep, far, call = 0xAA0003F5, 0x91403EB3, 0x94000010          # mov x21, x0; add x19, x21, #0xf, lsl #12; bl
        self.assertEqual(follow(keep, far, call), {21: 0, 19: 0xF000})
        self.assertEqual(follow(keep, 0x910022B3), {21: 0, 19: 8})      # add x19, x21, #8
        self.assertEqual(follow(keep, call, 0x91403C13), {21: 0})        # add x19, x0, ... after a call: x0 is another thing by then
        self.assertEqual(follow(keep, far, 0xF9400AB3), {21: 0})         # ldr x19, [x21, #0x10]
        self.assertEqual(follow(keep, far, 0xF9000AB3), {21: 0, 19: 0xF000})      # str x19, [x21, #0x10] leaves it as it is
        self.assertEqual(follow(keep, far, 0x52800073), {21: 0})         # mov w19, #3

    def test_a_state_holds_the_camera_s_own_bytes_where_another_size_writes(self):
        F = made_up()
        off, wide, tall = ({key: img[k] for k, key in enumerate(F.order)} for img in F.img)
        cp = lambda at: (O.A_CP, at)
        self.assertEqual([x[cp(0x1000)] for x in (off, wide, tall)], [1, 3, 5])
        self.assertEqual([x[cp(0x1001)] for x in (off, wide, tall)], [2, 4, 2])
        self.assertEqual([x[cp(0x2020)] for x in (off, wide, tall)], [0, 0, 2])                  # only the tall size writes it
        self.assertEqual([x[(O.A_REC, 0)] for x in (off, wide, tall)], [9, 8, 7])
        self.assertEqual([x[(O.A_AV, 0x100)] for x in (off, wide, tall)], [5, 7, 7])
        self.assertEqual({(area, at): n for area, at, n in F.gspans}, {(O.A_CP, 0x2010): 2, (O.A_AV, 0x110): 1})      # never a place a size writes

    def test_a_later_step_goes_on_top_of_an_earlier_one_or_not_at_all(self):
        F = made_up(states=[(1, {"l16": ["size", "more", "late"]})])
        self.assertEqual(F.img[2][F.index[(O.A_CP, 0x2020)]], 3)
        with self.assertRaises(O.Refused):               # it expects the earlier step's byte, which is not there
            made_up(states=[(0, {"l16": ["size", "more"]}), (1, {"l16": ["size", "late"]})])
        with self.assertRaises(O.Refused):
            made_up(MadeUp(tall=([(0x1000, b"\1\3", b"\5\2")], {0x8C0: {0: (9, 7)}})))            # two steps that disagree about the camera's own byte

    def test_a_family_that_does_not_add_up_is_refused(self):
        order = ["file", "size", "more", "wide", "tall"]
        self.assertEqual(made_up(order=order, hooks=[["size", "more"]]).step_order, order)
        for why, kw in (("the calls before their routine", {"order": order, "hooks": [["more", "size"]]}), ("a step without a place", {"order": order[1:]}),
                        ("a place for no step", {"order": order + ["none"]}), ("hooks without an order", {"hooks": [["size", "more"]]}),
                        ("a mode no size writes", {"mode2": 0x880}), ("another mode than the steps'", {"mode": 0x880}),
                        ("a size without its settings", {"states": [(0, {"takes": None})]})):
            with self.subTest(why), self.assertRaises(O.Refused):
                made_up(**kw)

    def test_a_state_of_sony_s_own_shape_says_so_and_has_no_output_size(self):
        hd = {"name": "HD", "label": "HD (24p)", "l16": [], "shape": "16:9"}
        self.assertEqual(made_up().wide, [False, False, False])
        F = made_up(states=[(1, hd)])
        self.assertEqual(F.wide, [False, False, True])
        self.assertEqual([F.img[k][F.index[(O.A_CP, 0x2000)]] for k in range(3)], [0, 1, 0])                  # the output size stays the camera's own
        for why, kw in (("with an output size step", {**hd, "l16": "size"}), ("another shape", {**hd, "shape": "3:2"})):
            with self.subTest(why), self.assertRaises(O.Refused):
                made_up(states=[(1, kw)])
        with self.assertRaises(O.Refused):               # no gate left: the item is made for the 3:2 picture
            made_up(states=[(0, hd), (1, hd)])

    def test_a_way_in_through_playback_leaves_the_player_to_the_step_that_is_named(self):
        class Sizes:
            """One size; `steps` change an instruction of the camera's program each, the output size a word of the coprocessor's memory."""

            def __init__(self, *steps):
                self.step_order = ["size", *steps]
                self.order = [(O.A_CP, 0x2000), *((O.A_CODE, 0x100 + 4 * k) for k in range(len(steps)))]
                self.rank = {key: k for k, key in enumerate(self.order)}
                self.stock = dict.fromkeys(self.order, 0)
                self.val = [self.stock, dict.fromkeys(self.order, 1)]

        way, late = {"way_in": "playback", "system_mode": {}}, {"player": {"step": "late"}}
        self.assertFalse(O.from_playback({"appfw": {"system_mode": {}}}, Sizes("late")))                     # the usual way in: the player may be changed
        self.assertTrue(O.from_playback({"appfw": way}, Sizes()))
        self.assertTrue(O.from_playback({"appfw": way, **late}, Sizes("late")))
        for why, body, sizes in (("another way in", {"appfw": {**way, "way_in": "stills"}}, Sizes()), ("no stills mode", {"appfw": {"way_in": "playback"}}, Sizes()),
                                 ("a player's step and the usual way in", {"appfw": {}, **late}, Sizes("late")), ("a step that is not named", {"appfw": way}, Sizes("late")),
                                 ("one more than is named", {"appfw": way, **late}, Sizes("late", "more")), ("a named step that is not there", {"appfw": way, **late}, Sizes())):
            with self.subTest(why), self.assertRaises(O.Refused):
                O.from_playback(body, sizes)

    def test_the_rear_screen_s_guards_leave_out_what_a_size_writes(self):
        """The block looks at the bytes beside the screen's words while a size is in place, so a byte the size itself changes is none of them."""
        rear = lambda at, beside: made_up(MadeUp(rear=([(at, b"\0\0\0\0", b"\1\0\0\0")], beside)), screen="rear")
        F = rear(0x3000, [(0x201C, bytes(12)), (0x2030, b"\7\7"), (0x1001, b"\2\5")])
        self.assertEqual(F.screen_guards, [(0x201C, bytes(4)), (0x2024, bytes(4)), (0x2030, b"\7\7"), (0x1002, b"\5")])
        for why, at in (("a size writes the screen's word", 0x2020), ("a size's step expects the camera's own byte in it", 0x2010)):
            with self.subTest(why), self.assertRaises(O.Refused):
                rear(at, [])

    def test_rows_the_hidden_item_lacks_take_the_numbers_of_another_one(self):
        body = {"appfw": {"item": {"option0": 2360}, "takeover": {"rows": [1, 2, 3], "moved": {"options": [2397]}}}}
        self.assertEqual([O.option_numbers(body, n) for n in (2, 3)], [[2360, 2361], [2360, 2361, 2397]])
        self.assertEqual([O.moved_rows(body, n) for n in (2, 3)], [0, 1])
        self.assertEqual(O.option_numbers({"appfw": {"item": {"option0": 5600}}}, 4), [5600, 5601, 5602, 5603])

    def test_a_setting_s_values_become_a_mask(self):
        self.assertEqual([O.fmt_mask({"codec": [1, 2]}, "codec"), O.fmt_mask(None, "codec")], ["0x6U", "0xffffffffU"])
        for bad in ({"codec": [32]}, {"scan": [1]}):
            with self.assertRaises(O.Refused):
                O.fmt_mask(bad, "codec")


if __name__ == "__main__":
    unittest.main()
