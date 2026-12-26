# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""test_records.py: the loader's interpreter (core/alb.c, appmem.c, interp.c) against the catalogue's own records, on one body's own
files. It needs no firmware map: only the body's extracted update and zig. Nothing here touches a camera, and no card made here is for
one: every card is signed with this test's own key, which no camera holds.

  python -B loader/tests/test_records.py [MODEL/FW] --firmware <extracted update>     (default ILCE-7M4/6.02; or set AL_FIRMWARE)

The model of the camera application is the emulation's (loader/emu/model.py: the body's appFw.so at its addresses, relocated, the maps
its tree records name, the state words its choices read), and the interpreter is the loader's own C built for this PC
(loader/emu/reference.py). The card holds the catalogue's modules for the body that reach only the camera application's memory (the
others, with coprocessor or av-cam records, are named and left to tests/test_cpw.py and the emulation). The reference is the records
themselves:
  1. the card applied once: the check accepts it; each module is APPLIED, or SKIPPED when its choice is for another state of the
     camera; every byte the interpreter changed is one a write, pointer or tree record of an applied module names, and holds what that
     record says; every such byte holds it;
  2. the card again on what the first run left: every applied module answers ALREADY, a skipped one SKIPPED, and nothing changes;
  3. each choice in its other states: the model set to the other module's state, that module applied and the first skipped, the
     changes again only what the records name;
  4. each applied module last on a card of the modules before it, with its first write and its middle write failing part-way (the
     interpreter's test switch): the module is put back (FAILED_UNDONE), and the only bytes changed are the earlier modules';
  5. the same card on a spoilt model: one byte of the module's first plain write's place neither the old nor the new byte, and one
     byte of its last guard changed (not the ELF header the loader finds the file by): the module is refused (OTHER, GUARD), and
     the only bytes changed are the earlier modules'.
The card is the one the catalogue builds for the body's features whose modules all reach only the application, so each module has
the places in the slots the card builder gave it.
Writes loader/out/tests/RESULT_test_records_<MODEL>_<FW>.txt.
"""

import hashlib
import os
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
REPO = LOADER.parent
sys.path[:0] = [str(LOADER), str(LOADER / "emu"), str(LOADER / "tools"), str(REPO / "catalogue" / "tools")]
import alb  # noqa: E402
import build as B  # noqa: E402
import catalogue as CAT  # noqa: E402
import model as M  # noqa: E402
import reference as R  # noqa: E402

SEED = hashlib.sha256(b"ArcaneLantern interpreter records test: no camera holds this key").digest()
PUB = alb.public_key(SEED)
MADE = 1765756800                                                   # a fixed time: the same cards every run
CODE_LEN, DATA_LEN = 0x10000, 0x100000
SLOTS = (0x6000000000, 0xF000, 0x6000200000, DATA_LEN - 0x1000)     # as the emulation lends them: any place outside the model
BASES = {"appFw.so": M.BASE, ".code": SLOTS[0], ".data": SLOTS[2]}
NOT_FILES = {"firmware.toml", "platform.json"}
results = []


def ok(cond, text):
    results.append(("PASS  " if cond else "FAIL  ") + text)
    print(results[-1], flush=True)
    return bool(cond)


def num(v):
    return int(v, 0) if isinstance(v, str) else int(v)


def app_only(m):
    return all(o["op"] == "wait" or o.get("space") == "app" for o in m["ops"])


def expected(m):
    """What a module's records write, as the records say: ({address: byte}, [(tree key, new value)])."""
    want, trees = {}, []
    for o in m["ops"]:
        if o["op"] == "write" and "reg" not in o:
            a = BASES[o["file"]] + num(o["addr"])
            for k, b in enumerate(bytes.fromhex(o["new"])):
                want[a + k] = b
        elif o["op"] == "ptr" and not o.get("check"):
            v = o["new"]
            val = (BASES[v["file"]] if v.get("file") else 0) + num(v["off"])
            for k, b in enumerate(struct.pack("<Q", val & (2 ** 64 - 1))):
                want[BASES[o["file"]] + num(o["addr"]) + k] = b
        elif o["op"] == "tree":
            trees.append((num(o["key"]) & 0xFFFFFFFF, num(o["new"]) & 0xFFFFFFFF))
    return want, trees


def writes(m):
    """How many writes the interpreter makes for a module: one per write, pointer and tree record."""
    return sum(1 for o in m["ops"] if (o["op"] == "write" and "reg" not in o) or (o["op"] == "ptr" and not o.get("check")) or o["op"] == "tree")


def card(target, modules):
    src = {"sequence": 1, "made_utc": MADE, "targets": [dict(target, modules=modules)]}
    return alb.build(src, SEED)


def run(ref, model, data, fail=0):
    """The interpreter on the model (which has the slots); returns (check, answers, {address: (before, after)} of every changed byte)."""
    lines, after, _ = ref.apply(model, data, PUB, SLOTS, fail=fail)
    if any(ln.startswith("CRASH") for ln in lines):
        return None, lines, {}
    base = model.copy()
    changed = {}
    for a, pg in after.items():
        old = base.page(a)
        if old is None:
            continue
        for k in range(len(pg)):
            if pg[k] != old[k]:
                changed[a + k] = (old[k], pg[k])
    return R.check_code(lines), R.answers(lines), changed


def node_value(mem_pages, key):
    """The value of the tree node whose key is `key`, in the model's maps (nodes NODE bytes apart from HEAP), as the pages hold it."""
    a = M.HEAP
    while True:
        pg = mem_pages(a & ~0xFFF)
        if pg is None:
            return None
        o = a & 0xFFF
        if o + M.NODE > len(pg):
            return None
        colour, _pad, _p, _l, _r, k, v = struct.unpack_from("<IIQQQiI", bytes(pg), o)
        if colour == 0 and k == 0 and v == 0:
            return None
        if k & 0xFFFFFFFF == key:
            return v
        a += M.NODE


def explained(mods, answers, changed, mem):
    """Whether every changed byte is one the applied modules' records name, holding what they say, and every byte they name holds it.
    Returns (True, '') or (False, why)."""
    want, trees = {}, []
    for m, a in zip(mods, answers):
        if a == "APPLIED":
            w, t = expected(m)
            want.update(w)
            trees += t
    tree_values = {k: v for k, v in trees}
    model = mem.copy()                                  # one copy for the whole look: reading fills the copy's page cache, never `mem`'s

    def now(a):
        return changed[a][1] if a in changed else model.read(a, 1)[0]

    for a, (_old, new) in sorted(changed.items()):
        if a in want:
            if want[a] != new:
                return False, "%#x holds %02x, its record says %02x" % (a, new, want[a])
            continue
        r = model.region(a)
        if r is not None and r[0] == M.HEAP:
            off = (a - M.HEAP) % M.NODE
            node = a - off
            key = struct.unpack("<i", bytes(now(node + 0x20 + i) for i in range(4)))[0] & 0xFFFFFFFF
            if 0x24 <= off < 0x28 and key in tree_values:
                continue
        return False, "%#x changed (%02x -> %02x) and no record of an applied module names it" % (a, _old, new)
    for a, b in want.items():
        if now(a) != b:
            return False, "%#x should hold %02x by its record and holds %02x" % (a, b, now(a))
    pages = {}

    def page(p):
        if p not in pages:
            pg = model.page(p)
            pages[p] = None if pg is None else bytearray(pg)
            if pages[p] is not None:
                for a, (_o, n) in changed.items():
                    if a & ~0xFFF == p:
                        pages[p][a & 0xFFF] = n
        return pages[p]

    for k, v in tree_values.items():
        got = node_value(page, k)
        if got is None or got & 0xFFFFFFFF != v:
            return False, "the map node of key %d holds %s, its tree record says %d" % (k, got, v)
    return True, ""


def state_after(mem, changed):
    m = mem.copy()
    for a, (_o, n) in changed.items():
        if m.region(a) is not None:
            m.write(a, bytes([n]))
    return m


def main(argv):
    t0 = time.time()
    body_arg = next((a for a in argv[1:] if "/" in a and not a.startswith("-") and not Path(a).exists()), "ILCE-7M4/6.02")
    model_name, fw = body_arg.split("/", 1)
    firmware = argv[argv.index("--firmware") + 1] if "--firmware" in argv else os.environ.get("AL_FIRMWARE")
    if not firmware:
        raise SystemExit("give --firmware <extracted update> (the folder that holds 0700_part_image), or set AL_FIRMWARE")
    body = B.load_body(model_name, fw)
    files = {}
    for n, f in body["files"].items():
        b = (Path(firmware) / f["update_path"]).read_bytes()
        if hashlib.sha256(b).hexdigest() != f["sha256"]:
            raise SystemExit("STOP: %s is not the file the body's facts name" % n)
        files[n] = b

    # the catalogue's features for this body whose modules all reach only the application, on one card as the catalogue builds it
    feats, left = [], []
    vd = REPO / "catalogue" / "cameras" / model_name / fw
    for f in sorted(p.stem for p in vd.glob("*.json") if p.name not in NOT_FILES):
        try:
            src, _used = CAT.card_source(model_name, fw, [f], 1, MADE)
        except CAT.Refused as e:
            left.append("%s (the card builder refuses it here: %s)" % (f, e))
            continue
        bad = [m["name"] for m in src["targets"][0]["modules"] if not app_only(m)]
        (left.append("%s (%s: coprocessor or av-cam records)" % (f, ", ".join(bad))) if bad else feats.append(f))
    if not ok(bool(feats), "%s %s: the features whose modules reach only the camera application: %s; left to other tests: %s"
              % (model_name, fw, ", ".join(feats) or "none", "; ".join(left) or "none")):
        return finish(model_name, fw, t0)
    src, _used = CAT.card_source(model_name, fw, feats, 1, MADE)
    target = {k: v for k, v in src["targets"][0].items() if k != "modules"}
    mods = src["targets"][0]["modules"]

    def fresh(pick=None):
        m = M.build(body, files)
        M.seed_maps(m, mods)
        seeded = M.seed_states(m, mods, pick=pick)
        return m.with_slots(SLOTS[0], SLOTS[2]), seeded

    mem, first = fresh()
    ref = R.Reference(model_name, fw, LOADER / "out" / "tests" / ("records_%s_%s" % (model_name, fw)))
    data = card(target, mods)

    # 1. once
    chk, ans, changed = run(ref, mem, data)
    choice_of = {m["name"]: next((num(o["choice"]) for o in m["ops"] if o["op"] == "when" and o.get("choice")), 0) for m in mods}
    want = ["SKIPPED" if choice_of[m["name"]] and first.get(choice_of[m["name"]]) not in (None, m["name"]) else "APPLIED" for m in mods]
    good, why = explained(mods, ans, changed, mem) if chk == 0 else (False, "")
    ok(chk == 0 and ans == want and good,
       "the card once (%d modules): check %s; %s; %d byte(s) changed, each one a record of an applied module names, holding what it says%s"
       % (len(mods), chk, ", ".join("%s %s" % (m["name"], a) for m, a in zip(mods, ans)), len(changed), "" if good else ": " + why))

    # 2. again on what it left
    after1 = state_after(mem, changed)
    chk2, ans2, changed2 = run(ref, after1, data)
    want2 = ["ALREADY" if a == "APPLIED" else a for a in want]
    ok(chk2 == 0 and ans2 == want2 and not changed2,
       "the card again on what the first run left: %s; %d byte(s) changed" % (", ".join(ans2), len(changed2)))

    # 3. each choice in its other states
    for ch in sorted({c for c in choice_of.values() if c}):
        names = [m["name"] for m in mods if choice_of[m["name"]] == ch]
        for other in names[1:]:
            alt, _ = fresh(pick={ch: other})
            c3, a3, ch3 = run(ref, alt, data)
            w3 = ["APPLIED" if m["name"] == other or (choice_of[m["name"]] != ch and w == "APPLIED") else "SKIPPED" for m, w in zip(mods, want)]
            g3, why3 = explained(mods, a3, ch3, alt) if c3 == 0 else (False, "")
            ok(c3 == 0 and a3 == w3 and g3, "choice %d in the state of %s: %s; %d byte(s) changed, each named by a record%s"
               % (ch, other, ", ".join(a3), len(ch3), "" if g3 else ": " + why3))

    # 4 and 5. each applied module last on a card of the modules before it
    for i, (m, w) in enumerate(zip(mods, want)):
        if w != "APPLIED":
            continue
        part = card(target, mods[:i + 1])
        before = sum(writes(x) for x, wx in zip(mods[:i], want[:i]) if wx == "APPLIED")
        earlier = want[:i]
        n = writes(m)

        def case(text, model, fail, expect):
            c, a, chg = run(ref, model, part, fail=fail)
            g, why = explained(mods[:i + 1], a, chg, model) if c == 0 else (False, "")
            ok(c == 0 and a == earlier + [expect] and g, "%s: %s; the bytes changed (%d) are the earlier modules' records only%s"
               % (text, ", ".join(a[i:]) if len(a) > i else "no answer", len(chg), "" if g else ": " + why))

        for k in sorted({1, n // 2 + 1}):
            case("%s, its write %d of %d failing part-way" % (m["name"], k, n), mem, before + k, "FAILED_UNDONE")
        plain = next((o for o in m["ops"] if o["op"] == "write" and o.get("file") == "appFw.so" and "reg" not in o), None)
        if plain is not None:
            a = M.BASE + num(plain["addr"])
            o_b, n_b = bytes.fromhex(plain["old"])[0], bytes.fromhex(plain["new"])[0]
            spoilt = mem.copy()
            spoilt.write(a, bytes([next(v for v in range(256) if v not in (o_b, n_b))]))
            case("%s, one byte of its first write's place neither old nor new" % m["name"], spoilt, 0, "OTHER")
        guard = next((o for o in reversed(m["ops"]) if o["op"] == "guard" and o.get("file") == "appFw.so" and num(o["addr"]) >= 0x1000), None)
        if guard is not None:
            a = M.BASE + num(guard["addr"])
            spoilt = mem.copy()
            spoilt.write(a, bytes([bytes.fromhex(guard["bytes"])[0] ^ 0xFF]))
            case("%s, one byte of its last guard changed" % m["name"], spoilt, 0, "GUARD")
    return finish(model_name, fw, t0)


def finish(model_name, fw, t0):
    bad = sum(1 for r in results if r.startswith("FAIL"))
    out = LOADER / "out" / "tests"
    out.mkdir(parents=True, exist_ok=True)
    text = "test_records.py %s %s: %d checks, %d failed, %.0f s\n%s\n" % (model_name, fw, len(results), bad, time.time() - t0, "\n".join(results))
    (out / ("RESULT_test_records_%s_%s.txt" % (model_name, fw))).write_text(text, encoding="utf-8", newline="\n")
    print("ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
