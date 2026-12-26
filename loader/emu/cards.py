# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""cards.py: the cards of the loader's emulation for one body (emu.py). Nothing here touches a camera, and no card made here is for one:
every card is signed with the emulation's own key (SEED below), which no camera holds.

A card holds what the catalogue has for that body (its features' modules, as `catalogue.py card` makes them; a feature the card builder
refuses for that body, such as one with av-cam guards on a body whose coprocessor facts are not read, is left off and named in the result)
and five test modules made from the body's own appFw.so, so that every kind of record the RAM-only gate applies is tried on every body, whatever its features:
  emu-data-v1     class data: writes 8 bytes of appFw.so's writable data (a word whose bytes are all set, past the part made read-only
                  after relocation); a guard on the ELF header first;
  emu-code-v1     class code: one word of appFw.so's code, and 16 bytes into its zero tail after the code (four returns: nothing calls
                  them) where the loader lends that tail: only a tail that runs to the end of its page (core/appmem.c app_where); a body
                  whose next segment's bytes start inside that page has no tail to lend, and its card has no tail write;
  emu-slots-v1    class code: the two slots the stub makes (".code", ".data"): bytes, and two pointers placed by the interpreter; in the
                  code slot's first page after the features' own, or, on a body whose features take every page the loader lends, in the free
                  bytes after the last of their code (slot_place below): the same records and the same checks at another place;
  emu-state-a-v1  and emu-state-b-v1, one choice (the number after the catalogue's own choices on the card): a module for each "state"
                  of the camera, told apart by bytes of appFw.so; only the first matches (the ELF header as it is), so one is applied and the
                  other skipped, as the A7 IV's NTSC and PAL menus.
  emu-wake-v1     (the card "wake" only) class data, marked session and WAKE: a gate that applied it stays for the battery session.
The cards:
  main    the catalogue's modules and the five;            try     the same, marked as a try-out bundle;
  wake    main and emu-wake-v1;                            cp      main and a module that writes the coprocessor (the check refuses it);
  other   main's modules for another model only;           badsig  main with one byte it signs changed;
  nofile  a card without ALANTERN.BIN.
"""

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
REPO = LOADER.parent
sys.path.insert(0, str(LOADER / "tools"))
sys.path.insert(0, str(REPO / "catalogue" / "tools"))
import alb  # noqa: E402
import model as M  # noqa: E402

SEED = hashlib.sha256(b"ArcaneLantern loader emulation: no camera holds this key").digest()
MADE = 1765756800                                                   # a fixed time: the same cards every run
NOT_FILES = {"firmware.toml", "platform.json"}


def catalogue_modules(model, firmware):
    """The catalogue's modules for this body (every feature it has a file for that the card builder takes for this body, in name
    order), the slot bytes they use, the core they ask for, those features, and [(feature, why)] of the ones it refuses here."""
    import catalogue as CAT
    vd = REPO / "catalogue" / "cameras" / model / firmware
    feats, left = [], []
    for f in sorted(p.stem for p in vd.glob("*.json") if p.name not in NOT_FILES):
        try:
            CAT.card_source(model, firmware, [f], 1, MADE)
            feats.append(f)
        except CAT.Refused as e:
            left.append((f, str(e)))
    if not feats:
        return [], {"code": 0, "data": 0}, 1, feats, left
    src, used = CAT.card_source(model, firmware, feats, 1, MADE)
    return src["targets"][0]["modules"], used, src["targets"][0]["core_api_min"], feats, left


def _taken(modules):
    """The byte ranges of appFw.so the catalogue's modules write or guard (vaddr, end)."""
    out = []
    for m in modules:
        for o in m["ops"]:
            if o.get("space") == "app" and o.get("file") == "appFw.so" and "addr" in o and o["op"] in ("guard", "write", "when"):
                n = len(bytes.fromhex(o.get("bytes") or o.get("new") or "00"))
                out.append((int(o["addr"], 16), int(o["addr"], 16) + n))
    return out


def sites(appfw, code, taken, n):
    """`n` words of 8 bytes in appFw.so's writable data, past its read-only-after-relocation part and its code range: each byte set
    and not 0xff, 64 bytes apart, none in a range the catalogue's modules use. As (vaddr, file bytes)."""
    ph = M.phdrs(appfw)
    rw = [p for p in ph if p[0] == 1 and p[1] & 2]
    relro = [p for p in ph if p[0] == 0x6474E552]
    assert rw, "appFw.so has no writable segment"
    _t, _f, off, va, fsz, _m = rw[0]
    start = va
    if relro:
        start = max(start, relro[0][3] + relro[0][5])
    out, a = [], (start + 7) & ~7
    while len(out) < n and a + 8 <= va + fsz:
        b = appfw[off + a - va:off + a - va + 8]
        clear = all(not (lo < a + 8 and a < hi) for lo, hi in taken) and not (code[0] <= a < code[1])
        if clear and all(0 < x < 0xFF for x in b) and (not out or a >= out[-1][0] + 64):
            out.append((a, b))
            a += 64
        else:
            a += 8
    assert len(out) == n, "appFw.so's writable data holds too few words for the test modules"
    return out


CODE_LENT = 0xF000                                                  # what the loader lends a card's modules of the code slot (core API 4 keeps the rest)


def slot_place(modules, used):
    """Where emu-slots-v1's 24 bytes of the code slot go: (offset, True if that page is its own). The page after the features' blocks; if
    the loader lends no such page, the first free 16-byte step after the last byte any of the features' records names there."""
    c0 = (used + 0xFFF) & ~0xFFF
    if c0 + 24 <= CODE_LENT:
        return c0, True
    end = 0
    for m in modules:
        for o in m["ops"]:
            if o.get("space") == "app" and o.get("file") == ".code":
                n = 8 if o["op"] == "ptr" else len(bytes.fromhex(o.get("new") or o.get("bytes") or ""))
                assert n, "a record of the code slot whose length is not known: %s in %s" % (o["op"], m["name"])
                end = max(end, int(o["addr"], 16) + n)
    c0 = (end + 15) & ~15
    assert end and c0 + 24 <= CODE_LENT, "the features leave the test module no room in the code slot"
    return c0, False


def choice_after(modules):
    """The first choice number the modules' WHEN records do not use (the card builder numbers a card's choices from 1)."""
    used = [int(o["choice"], 0) if isinstance(o["choice"], str) else int(o["choice"]) for m in modules for o in m["ops"]
            if o["op"] == "when" and o.get("choice")]
    return max(used, default=0) + 1


def expected(modules, read):
    """What the loader's interpreter answers for each module of a card, in order: SKIPPED for one whose WHEN records do not all match
    appFw.so as the model holds it (`read(vaddr, n)`) or whose choice an earlier module already took; else APPLIED."""
    out, taken = [], set()
    for m in modules:
        whens = [o for o in m["ops"] if o["op"] == "when"]
        assert all(o.get("space") == "app" and o.get("file") == "appFw.so" for o in whens), "a WHEN record outside appFw.so: %s" % m["name"]
        match = all(read(int(o["addr"], 16), len(bytes.fromhex(o["bytes"]))) == bytes.fromhex(o["bytes"]) for o in whens)
        choices = {o.get("choice") for o in whens if o.get("choice")}
        if match and not choices & taken:
            out.append("APPLIED")
            taken |= choices
        else:
            out.append("SKIPPED")
    return out


def test_modules(body, appfw, taken, slot_at, choice=1):
    h = M.h
    hdr = appfw[:16].hex()
    code = (h(body["appfw"]["code"][0]), h(body["appfw"]["code"][1]))
    tail = body["coprocessor"]["appfw_exec_tail"]
    t_lo = (h(tail["from"]) + 15) & ~15
    tail_lent = h(tail["to"]) & 0xFFF == 0 and tail["all_zero"] and tail["memsz_equals_filesz"] and t_lo + 16 <= h(tail["to"])
    cw = (code[0] + 3) & ~3
    old_cw = appfw[cw:cw + 4]                                       # the code's first segment starts at file offset 0, vaddr 0
    new_cw = bytes.fromhex("1f2003d5") if old_cw != bytes.fromhex("1f2003d5") else bytes.fromhex("c0035fd6")
    (d1, b1), (d2, b2), (d3, b3), (d4, b4) = sites(appfw, code, taken, 4)
    flip = lambda b: bytes(x ^ 0x5A for x in b)                     # noqa: E731
    guard = {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x0", "bytes": hdr}
    c0, d0 = slot_at
    mods = [
        {"name": "emu-data-v1", "class": "data", "kind": "patchset", "when": ["session"],
         "ops": [guard, {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(d1), "old": b1.hex(), "new": flip(b1).hex()}]},
        {"name": "emu-code-v1", "class": "code", "kind": "app-code", "when": ["session"],
         "ops": [guard] + ([{"op": "write", "space": "app", "file": "appFw.so", "addr": hex(t_lo), "old": "00" * 16, "new": "c0035fd6" * 4}] if tail_lent else [])
                + [{"op": "write", "space": "app", "file": "appFw.so", "addr": hex(cw), "old": old_cw.hex(), "new": new_cw.hex()}]},
        {"name": "emu-slots-v1", "class": "code", "kind": "app-code", "when": ["session"],
         "ops": [guard, {"op": "write", "space": "app", "file": ".code", "addr": hex(c0), "old": "00" * 8, "new": b"ALEMU1\0\0".hex()},
                 {"op": "ptr", "space": "app", "file": ".code", "addr": hex(c0 + 8), "old": {"off": "0x0"}, "new": {"file": "appFw.so", "off": "0x0"}},
                 {"op": "ptr", "space": "app", "file": ".code", "addr": hex(c0 + 16), "old": {"off": "0x0"}, "new": {"file": ".data", "off": hex(d0)}},
                 {"op": "write", "space": "app", "file": ".data", "addr": hex(d0), "old": "00" * 16, "new": bytes(range(1, 17)).hex()}]},
        {"name": "emu-state-a-v1", "class": "data", "kind": "patchset", "when": ["session"],
         "ops": [{"op": "when", "space": "app", "file": "appFw.so", "addr": "0x0", "bytes": hdr, "choice": choice},
                 {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(d2), "old": b2[:4].hex(), "new": flip(b2[:4]).hex()}]},
        {"name": "emu-state-b-v1", "class": "data", "kind": "patchset", "when": ["session"],
         "ops": [{"op": "when", "space": "app", "file": "appFw.so", "addr": "0x0", "bytes": hdr[:-2] + "%02x" % (int(hdr[-2:], 16) ^ 1), "choice": choice},
                 {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(d3), "old": b3[:4].hex(), "new": flip(b3[:4]).hex()}]},
    ]
    wake = {"name": "emu-wake-v1", "class": "data", "kind": "patchset", "when": ["session", "wake"],
            "ops": [guard, {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(d4), "old": b4[:4].hex(), "new": flip(b4[:4]).hex()}]}
    return mods, wake, {"lent": tail_lent, "from": tail["from"], "to": tail["to"], "bytes": h(tail["to"]) - h(tail["from"])}


def make(body, appfw):
    """{card name: bundle bytes or None (no file)}, the sources, and what the cases need to know of them."""
    model, fw = body["model"], body["firmware"]
    cat, used, core, feats, left = catalogue_modules(model, fw)
    code_at, own_page = slot_place(cat, used["code"])
    slot_at = (code_at, (used["data"] + 0xFFF) & ~0xFFF)
    state_choice = choice_after(cat)
    mods, wake, tail = test_modules(body, appfw, _taken(cat), slot_at, state_choice)
    core = max(core, 2)                                             # a choice: core API 2

    def src(modules, seq, try_out=False, target_model=None):
        s = {"sequence": seq, "made_utc": MADE}
        if try_out:
            s["try"] = True
        s["targets"] = [{"model": target_model or model, "firmware": body["version_txt"], "core_api_min": max(core, 3 if try_out else 1),
                         "modules": json.loads(json.dumps(modules))}]
        return s

    cp_mod = {"name": "emu-cp-v1", "class": "data", "kind": "patchset", "when": ["session"],
              "ops": [{"op": "write", "space": "cp", "addr": "0x108000", "old": "00000000", "new": "01000000"}]}
    sources = {"main": src(cat + mods, 1), "try": src(cat + mods, 2, try_out=True), "wake": src(cat + mods + [wake], 3),
               "cp": src(cat + mods + [cp_mod], 4), "other": src(cat + mods, 5, target_model="ILCE-0000")}
    sources["cp"]["targets"][0]["core_api_min"] = 4
    cards = {n: alb.build(s, SEED) for n, s in sources.items()}
    bad = bytearray(cards["main"])
    at = bytes(bad).find(appfw[:16])                                 # a guard's bytes: inside what the signature covers
    assert at > 0
    bad[at + 4] ^= 1
    cards["badsig"] = bytes(bad)
    cards["nofile"] = None
    info = {"tail": tail, "catalogue_features": feats, "catalogue_left": left, "catalogue_modules": [m["name"] for m in cat],
            "test_modules": [m["name"] for m in mods], "state_choice": state_choice,
            "wake_site": [int(wake["ops"][1]["addr"], 16), wake["ops"][1]["old"], wake["ops"][1]["new"]], "slot_at": slot_at,
            "slot_own_page": own_page}
    return cards, sources, info


def public_key():
    return alb.public_key(SEED)


def policy(body, core_api=4, try_ok=True):
    """The policy the body's RAM-only gate has (core/policy.h), for alb.py's check."""
    import build as B
    return {"model": body["model"], "firmware": body["version_txt"], "core_api": core_api, "try_ok": try_ok,
            "windows": [["cp", hex(lo), hex(hi - lo)] for lo, hi in B.body_windows(body)], "app_files": ["appFw.so", ".code", ".data"]}

