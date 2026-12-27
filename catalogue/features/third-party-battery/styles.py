# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (FX3 Patch Kit, 2026-12-27), not in Arcane Lantern's original. Based on Arcane Lantern's work.
"""The inputs of this feature for one of the two looks, made from the designs of the battery patches over USB (apps/desktop/src-tauri/ram).

battpct_fx3_v1 (Maximapple's), battpct_gallery_fx3_v1 and one look, battpct_inside_fx3_v4 (custom) or battpct_beside_fx3_v1 (oem), become one
card module: every guard first, then each design's writes in its own order (its routines before the calls to them).

    python catalogue/features/third-party-battery/styles.py custom|oem <appFw.so> <current third-party-battery.json> <inputs.json to write>
"""
import json
import sys
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[3] / "apps" / "desktop" / "src-tauri" / "ram" / "source"
sys.path.insert(0, str(SOURCES))
import build_battpct_beside_fx3 as beside  # noqa: E402
import build_battpct_gallery_fx3 as gallery  # noqa: E402
import build_battpct_inside_fx3 as inside  # noqa: E402

LOOKS = {"custom": inside, "oem": beside}
BASE_WRITES = [(0x26C338C, "00008052"), (0x26C3628, "01008052"), (0x1D29664, "20008052"), (0x1D296D8, "20008052"),
               (0x2324F24, "36008052"), (0x2325380, "3a008052")]
BASE_GUARDS = [0x0, 0x1D29640, 0x1D296B4, 0x2324F04, 0x2325360, 0x26C335C, 0x26C3614]


def ops_of(look, raw):
    guards, writes = {g: 16 for g in BASE_GUARDS}, [(a, bytes.fromhex(n)) for a, n in BASE_WRITES]
    for design in (gallery, LOOKS[look]):
        g, sites = design.entries(raw)
        guards.update({a: 16 for a, _, _ in g})
        for a, _, new, _ in sites:
            if writes and writes[-1][0] + len(writes[-1][1]) == a and len(new) + len(writes[-1][1]) <= 4096:
                writes[-1] = (writes[-1][0], writes[-1][1] + new)  # one routine block in one write
            else:
                writes.append((a, new))
    spans = sorted([(a, a + n, "guard") for a, n in guards.items()] + [(a, a + len(n), "write") for a, n in writes])
    for x, y in zip(spans, spans[1:]):
        if x[1] > y[0] and (x[2], y[2]) != ("guard", "guard"):
            raise SystemExit("%#x (%s) and %#x (%s) overlap" % (x[0], x[2], y[0], y[2]))
    place = {"space": "app", "file": "appFw.so"}
    return [{"op": "guard", **place, "addr": hex(a), "len": n} for a, n in sorted(guards.items())] + \
           [{"op": "write", **place, "addr": hex(a), "new": n.hex()} for a, n in writes]


def main(look, appfw, current, out):
    raw = Path(appfw).read_bytes()
    inputs = json.loads(Path(current).read_text(encoding="utf-8"))["inputs"]
    name = {"custom": "battpct_custom_fx3_v2", "oem": "battpct_oem_fx3_v1"}[look]
    inputs.update({
        "design": name, "design_build": None,
        "from": "apps/desktop/src-tauri/ram: battpct_fx3_v1 (Maximapple, fx3-open-gate-test PR #34), battpct_gallery_fx3_v1 and %s" % LOOKS[look].DESIGN,
        "modules": [{"name": name, "kind": "app-code", "ops": ops_of(look, raw)}],
        "note": "Local change: the places of the Battery Warning Patch over USB, %s Style, as one card module (styles.py). %s" % {
            "custom": ("Custom", "Its v1 ran on an FX3 from a card, in RAM, on 2026-12-27: the display is right, menu texts became small; v2 puts that right and ran there the same day, in RAM and from the card for every start."),
            "oem": ("OEM", "The same bytes ran on an FX3 over USB on 2026-12-23; from a card they have not run yet.")}[look]})
    Path(out).write_text(json.dumps(inputs, indent=1) + "\n", encoding="utf-8", newline="\n")
    n = inputs["modules"][0]["ops"]
    print(name, sum(o["op"] == "guard" for o in n), "guards,", sum(o["op"] == "write" for o in n), "writes")


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] not in LOOKS:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
