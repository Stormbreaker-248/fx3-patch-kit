# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern
"""emu_brightmag.py MODEL/FW --firmware DIR [--file brightmag.json]: does Bright Monitoring stay on when the Focus Magnifier opens?

DIR holds the camera's own appFw.so. Its rule engine (exclusion::exclusion_manager) runs here instruction by instruction, on the rule tables
of the same file: init, then run_exclusion after every change of a setting, as the camera does it. Each case runs twice, on the stock tables
and with the feature's own records applied (the camera's file in the catalogue, or --file).

Stood in for: memory (new, delete, memset, memcpy), the hash map's question whether it should grow, and the settings store behind the engine,
which only receives calls. The settings a case is about are given to the engine the way the store does it: the new value and the changed mark.
Not here: the screen, the live view, and the key itself.

Needs unicorn (pip install unicorn). Reads the firmware file, writes nothing."""

import argparse
import collections
import importlib.util
import json
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CATALOGUE = HERE.parents[2]
# the engine's two functions: init(), run_exclusion(). Checked below by what they do.
ENGINE = {
    "ILCE-1/4.00": (0x20C227C, 0x20C28FC), "ILCE-1M2/4.00": (0x22E9E34, 0x22EA4B4), "ILCE-6700/2.00": (0x2CA8A78, 0x2CA90F8),
    "ILCE-7CM2/2.01": (0x24712A8, 0x247192C), "ILCE-7CR/2.01": (0x247146C, 0x2471AF0), "ILCE-7M4/6.02": (0x24D2118, 0x24D2718),
    "ILCE-7RM5/4.00": (0x2492C48, 0x2493248), "ILCE-7SM3/5.01": (0x2490B24, 0x2491124), "ILCE-9M3/4.00": (0x24CB710, 0x24CBD90),
    "ILME-FX2/1.01": (0x27DD2F4, 0x27DD978), "ILME-FX3/7.02": (0x2703378, 0x2703948), "ILME-FX30/6.01": (0x2703004, 0x27035D4),
    "ILME-FX3A/2.02": (0x2703378, 0x2703948), "ZV-E1/2.02": (0x2517888, 0x2517EC4), "ZV-E10M2/1.02": (0x23152CC, 0x2315908),
}
HEAP, STACK, STUBS, BACK = 0x20000000, 0x30080000, 0x31000000, 0x31001000


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Engine:
    """The camera's rule engine in memory: the file's segments, relocated to address 0, and the few things it calls outside them."""

    def __init__(self, app, init, run):
        from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_ARM, Uc
        from unicorn import arm64_const as reg
        self.reg, self.init, self.run_fn, self.app = reg, init, run, app
        phoff, = struct.unpack_from("<Q", app, 0x20)
        entsize, count = struct.unpack_from("<HH", app, 0x36)
        ph = [struct.unpack_from("<IIQQQQQQ", app, phoff + k * entsize) for k in range(count)]
        loads = [p for p in ph if p[0] == 1]
        self.rw = (loads[1][3] & ~0xFFF, (max(p[3] + p[6] for p in loads) + 0xFFFF) & ~0xFFFF)
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.mem_map(0, self.rw[1])
        for p in loads:
            uc.mem_write(p[3], app[p[2]:p[2] + p[5]])
        for base, size in ((HEAP, 0x1000000), (STACK - 0x80000, 0x100000), (STUBS, 0x2000)):
            uc.mem_map(base, size)
        uc.reg_write(reg.UC_ARM64_REG_CPACR_EL1, 3 << 20)

        def off(va):
            p = next(p for p in loads if p[3] <= va < p[3] + p[5])
            return va - p[3] + p[2]
        dyn = next(p for p in ph if p[0] == 2)
        dt = {}
        for k in range(dyn[5] // 16):
            tag, val = struct.unpack_from("<qQ", app, dyn[2] + 16 * k)
            dt.setdefault(tag, val)
        strtab, symtab = off(dt[5]), off(dt[6])

        def symbol(n):
            name, _i, _o, _s, value, _z = struct.unpack_from("<IBBHQQ", app, symtab + 24 * n)
            return app[strtab + name:app.index(b"\0", strtab + name)].decode("ascii", "replace"), value
        for r_off, info, addend in struct.iter_unpack("<QQq", app[off(dt[7]):off(dt[7]) + dt[8]]):
            kind = info & 0xFFFFFFFF
            if kind == 1027:
                uc.mem_write(r_off, struct.pack("<Q", addend))
            elif kind in (1025, 257):
                value = symbol(info >> 32)[1]
                if value:
                    uc.mem_write(r_off, struct.pack("<Q", value + addend))
        # the calls out of the file go through its table of linked functions (.plt): one entry per relocation, 16 bytes each, after a 32-byte head
        sh_off, = struct.unpack_from("<Q", app, 0x28)
        sh_size, sh_n, sh_names = struct.unpack_from("<HHH", app, 0x3A)
        sec = [struct.unpack_from("<IIQQQQIIQQ", app, sh_off + k * sh_size) for k in range(sh_n)]
        for s in sec:
            at = sec[sh_names][4] + s[0]
            if app[at:at + 5] == b".plt\0":
                plt = s
        jump = off(dt[23])
        self.outside = {plt[3] + 32 + 16 * k: symbol(struct.unpack_from("<Q", app, jump + 24 * k + 8)[0] >> 32)[0] for k in range(dt[2] // 24)}
        self.other, self.cleared, self.brk = collections.Counter(), [], HEAP + 0x1000
        uc.hook_add(UC_HOOK_CODE, self._outside, begin=plt[3], end=plt[3] + plt[5])
        uc.hook_add(UC_HOOK_CODE, self._store, begin=STUBS, end=STUBS + 0x400)
        # the engine's object: the settings store (a table of functions) and its hash map, empty
        store, table = self.alloc(0x10), self.alloc(0x200)
        self.obj, self.stocker = self.alloc(0x200), self.alloc(0x400)
        uc.mem_write(table, b"".join(struct.pack("<Q", STUBS + 8 * k) for k in range(0x40)))
        uc.mem_write(store, struct.pack("<Q", table))
        buckets = self.obj + 0x10
        uc.mem_write(self.obj, struct.pack("<Q", store))
        uc.mem_write(buckets, struct.pack("<QQQQfIQQ", buckets + 0x30, 1, 0, 0, 1.0, 0, 0, 0))
        first = []
        hook = uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, t, a, n, v, _: first.append(a) if len(first) < 9 and a < self.rw[1] else None)
        self.call(init, self.obj)
        uc.hook_del(hook)
        self.state = min(first)                                                # 24 bytes per parameter; init fills its entry 0 first, with nine stores
        if len(self.cleared) != 1 or [struct.unpack("<i", bytes(uc.mem_read(self.state + 24 * p, 4)))[0] for p in range(4)] != [0, 1, 2, 3]:
            raise SystemExit("init() did not do what it does on the other cameras: the places in ENGINE are not this firmware's")
        self.bars = self.cleared[0]                                            # 4 bytes per value and parameter: how many rules bar it now
        self.run()
        self.keep()

    def alloc(self, n):
        at = self.brk
        self.brk += (n + 0x1F) & ~0xF
        return at

    def keep(self):
        """Remember everything as it is now; back() returns to it."""
        self.saved = bytes(self.uc.mem_read(self.rw[0], self.rw[1] - self.rw[0])), bytes(self.uc.mem_read(HEAP, self.brk - HEAP)), self.brk

    def back(self):
        data, heap, self.brk = self.saved
        self.uc.mem_write(self.rw[0], data)
        self.uc.mem_write(HEAP, heap)

    def x(self, n):
        return self.uc.reg_read(getattr(self.reg, "UC_ARM64_REG_X%d" % n))

    def _return(self, value=None):
        if value is not None:
            self.uc.reg_write(self.reg.UC_ARM64_REG_X0, value)
        self.uc.reg_write(self.reg.UC_ARM64_REG_PC, self.x(30))

    def _store(self, _uc, _at, _n, _user):
        self._return(0)

    def _outside(self, uc, at, _n, _user):
        name = self.outside.get(at, "?")
        if name in ("_Znwm", "_Znam"):
            self._return(self.alloc(self.x(0)))
        elif name in ("_ZdlPv", "_ZdlPvm", "_ZdaPv", "_ZdaPvm"):
            self._return()
        elif name == "memset":
            if self.x(1) & 0xFF == 0 and self.x(2) > 0x8000:
                self.cleared.append(self.x(0))
            uc.mem_write(self.x(0), bytes([self.x(1) & 0xFF]) * self.x(2))
            self._return(self.x(0))
        elif name in ("memcpy", "memmove"):
            if self.x(2):
                uc.mem_write(self.x(0), bytes(uc.mem_read(self.x(1), self.x(2))))
            self._return(self.x(0))
        elif name.endswith("_M_need_rehashEmmm"):
            uc.reg_write(self.reg.UC_ARM64_REG_X1, 0)
            self._return(0)
        elif "throw" in name or name == "_ZSt9terminatev":
            raise RuntimeError("the firmware called " + name)
        else:
            self.other[name] += 1
            self._return(0)

    def call(self, fn, *args):
        for k, a in enumerate(args):
            self.uc.reg_write(getattr(self.reg, "UC_ARM64_REG_X%d" % k), a)
        self.uc.reg_write(self.reg.UC_ARM64_REG_SP, STACK)
        self.uc.reg_write(self.reg.UC_ARM64_REG_X30, BACK)
        self.uc.emu_start(fn, BACK, count=600_000_000)
        if self.uc.reg_read(self.reg.UC_ARM64_REG_PC) != BACK:
            raise RuntimeError("%#x did not return" % fn)

    def run(self):
        self.call(self.run_fn, self.obj, self.stocker)

    def give(self, parameter, value):
        at = self.state + 24 * parameter
        self.uc.mem_write(at + 4, struct.pack("<I", value))
        self.uc.mem_write(at + 0x10, b"\x01")

    def value(self, parameter):
        return struct.unpack("<i", bytes(self.uc.mem_read(self.state + 24 * parameter + 8, 4)))[0]

    def barred(self, i):
        return struct.unpack("<i", bytes(self.uc.mem_read(self.bars + 4 * i, 4)))[0]

    def everything(self, parameters, ids):
        s = bytes(self.uc.mem_read(self.state, 24 * parameters))
        return [struct.unpack_from("<i", s, 24 * p + 8)[0] for p in range(parameters)], struct.unpack("<%di" % ids, bytes(self.uc.mem_read(self.bars, 4 * ids)))


def apply(e, modules):
    """The feature's records, as the loader does them: every guard and old value first, then the writes."""
    writes = []
    for m in modules:
        for o in m["ops"]:
            at = int(o["addr"], 16)
            if o["op"] == "guard":
                want, new = bytes.fromhex(o["bytes"]), None
            elif o["op"] == "ptr":                                             # the file is at address 0 here
                want, new = struct.pack("<Q", int(o["old"]["off"], 16)), struct.pack("<Q", int(o["new"]["off"], 16))
            else:
                want, new = bytes.fromhex(o["old"]), bytes.fromhex(o["new"])
            if bytes(e.uc.mem_read(at, len(want))) != want:
                raise SystemExit("the record at %#x does not find what it expects" % at)
            if new:
                writes.append((at, new))
    for at, new in writes:
        e.uc.mem_write(at, new)
    return writes


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("body", help="MODEL/FW, for example ILCE-7M4/6.02")
    ap.add_argument("--firmware", required=True, help="a folder with this body's own appFw.so")
    ap.add_argument("--file", help="the camera's file for the feature (default: the catalogue's)")
    ap.add_argument("-v", action="store_true", help="also list everything that differs from the stock engine")
    a = ap.parse_args()
    t0, app = time.time(), (Path(a.firmware) / "appFw.so").read_bytes()
    path = Path(a.file) if a.file else CATALOGUE / "cameras" / a.body / "brightmag.json"
    recipe, finder = load("recipe_brightmag_emu", HERE.parent / "recipe.py"), load("find_rule_emu", HERE / "find_rule.py")
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    table = recipe.Tables(app, doc["inputs"] if doc else finder.find(app))
    name = table.name
    bm = table.id("PRM_setting_bright_monitoring_state")
    magnifier, status = table.id("PRM_focus_magnification_mode"), table.id("PRM_focus_magnification_status", None)
    flag = table.id("PRM_FEATURE_MANAGER_exclusive_focus_mag_during_bright_monitoring", None)

    def value(parameter, end):
        got = [v for v in table.values(parameter) if name(v).endswith(end)]
        if len(got) != 1:
            raise SystemExit("%s: %d values end with %s" % (name(parameter), len(got), end))
        return got[0]
    on, off, closed = value(bm, "STATE_ON"), value(bm, "STATE_OFF"), value(magnifier, "MODE_OFF")
    steps = [v for v in table.values(magnifier) if v != closed and "_ON_" in name(v)]
    e = Engine(app, *ENGINE[a.body])

    def start(mode, changed):
        e.back()
        kind = "STILL" if mode == "stills" else "MOVIE"
        for parameter, end in (("PRM_exposure_mode", "EXPOSURE_MODE_%s_M" % kind), ("PRM_exposure_mode_still_movie_sq_for_setting_file_format", "EXPOSURE_MODE_" + kind),
                               ("PRM_still_image_shooting_status", "NOT_DURING_STILL_IMAGE_SHOOTING"), ("PRM_focus_magnification_status", "NOT_DURING_FOCUS_MAGNIFICATION")):
            p = table.id(parameter, None)
            if p is not None:
                e.give(p, value(p, end))
        if flag is not None:                                                   # what this body's own feature table says: magnifier and Bright Monitoring exclude each other
            e.give(flag, table.values(flag)[1])
        e.give(magnifier, closed)
        e.give(bm, off)
        e.run()
        if changed:
            apply(e, doc["target"]["modules"])

    def do(what, step):
        if what == "bright on":
            e.give(bm, on)
        elif what == "bright off":
            e.give(bm, off)
        else:
            opened = what == "magnifier opens"
            e.give(magnifier, step if opened else closed)
            if status is not None:
                e.give(status, next(v for v in table.values(status) if ("NOT_DURING" in name(v)) != opened))
        e.run()

    def seen():
        v = e.value(bm)
        return {on: "on", off: "off"}.get(v, hex(v)) + (", On barred" if e.barred(on) else "") + (", the key barred" if e.barred(bm) else "")
    cases = {"Bright Monitoring on, the magnifier opens, closes": ["bright on", "magnifier opens", "magnifier closes"],
             "the magnifier opens, Bright Monitoring on, the magnifier closes": ["magnifier opens", "bright on", "magnifier closes"],
             "both, then Bright Monitoring off, the magnifier closes": ["bright on", "magnifier opens", "bright off", "magnifier closes"],
             "Bright Monitoring on and off, no magnifier": ["bright on", "bright off"], "only the magnifier": ["magnifier opens", "magnifier closes"]}
    n_par, n_ids, bad, differs = table.parameters, max(v for p in range(table.parameters) for v in table.values(p)) + 1, 0, collections.Counter()
    print("%s, %s: Bright Monitoring is parameter %d; %d magnifier steps; %s" % (a.body, doc["inputs"]["design"] if doc else "no file in the catalogue", bm, len(steps),
          "this body's rules never bar it" if not doc else "%d slots changed" % sum(o["op"] == "ptr" for m in doc["target"]["modules"] for o in m["ops"])))
    for mode in ("stills", "movie"):
        for title, todo in cases.items():
            rows = collections.OrderedDict()
            for step in steps:
                traces = []
                for changed in ((False, True) if doc else (False,)):
                    start(mode, changed)
                    trace, whole = [], []
                    for what in todo:
                        do(what, step)
                        trace.append(seen())
                        whole.append(e.everything(n_par, n_ids))
                    traces.append((tuple(trace), whole))
                rows.setdefault(tuple(t[0] for t in traces), []).append(step)
                if doc and mode == "stills":
                    # stock: the magnifier switches it off. Changed: it is on exactly when it was chosen, and nothing else moves but what Bright Monitoring itself moves
                    want, chosen = [], "off"
                    for what in todo:
                        chosen = {"bright on": "on", "bright off": "off"}.get(what, chosen)
                        want.append(chosen)
                    bad += [t.split(",")[0] for t in traces[1][0]] != want
                    bad += any("On barred" in t for t in traces[1][0])
                    if "bright on" in todo and "magnifier opens" in todo:
                        bad += not any(t.startswith("off, On barred") for t in traces[0][0])
                    bad += ["the key barred" in t for t in traces[0][0]] != ["the key barred" in t for t in traces[1][0]]
                elif doc:
                    bad += traces[0][0] != traces[1][0]
                if doc:
                    for (p0, b0), (p1, b1) in zip(traces[0][1], traces[1][1]):
                        for k in (k for k in range(n_par) if p0[k] != p1[k]):
                            differs["%s: %s" % (mode, name(k)[4:])] += 1
                        for k in (k for k in range(n_ids) if (b0[k] > 0) != (b1[k] > 0)):
                            differs["%s: %s %s" % (mode, "barred now:" if b1[k] else "free now:", name(k)[4:])] += 1
            for traces, which in rows.items():
                print("  %s, %s (%d steps)" % (mode, title, len(which)))
                for label, t in zip(("stock  ", "changed"), traces):
                    print("      %s %s" % (label, " | ".join(t)))
    if doc:
        # with the change, Bright Monitoring on and the magnifier open must be the engine's own state for Bright Monitoring on: the same bars as without the magnifier, and the magnifier's own
        start("stills", True)
        plain = e.everything(n_par, n_ids)
        do("bright on", steps[0])
        bright = e.everything(n_par, n_ids)
        start("stills", True)
        do("magnifier opens", steps[0])
        mag = e.everything(n_par, n_ids)
        do("bright on", steps[0])
        both = e.everything(n_par, n_ids)
        extra = [k for k in range(n_ids) if both[1][k] != plain[1][k] + (bright[1][k] - plain[1][k]) + (mag[1][k] - plain[1][k])]
        print("  the bars with both on are Bright Monitoring's and the magnifier's together: %s" % ("yes" if not extra else "no, %d differ: %s" % (len(extra), ", ".join(name(k)[4:] for k in extra[:6]))))
        # the change goes in while the magnifier is open: the bar set before stays until the next start
        start("stills", False)
        do("magnifier opens", steps[0])
        apply(e, doc["target"]["modules"])
        do("magnifier closes", steps[0])
        print("  if the change goes in while the magnifier is open, after closing it: %s" % seen())
    if a.v:
        for k, n in sorted(differs.items()):
            print("     differs %3d times, %s" % (n, k))
    if e.other:
        print("  other calls out of the file, answered 0:", dict(e.other))
    print("%s: %s, %d s" % (a.body, "no change needed" if not doc else "all as it should be" if not bad else "%d WRONG" % bad, time.time() - t0))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
