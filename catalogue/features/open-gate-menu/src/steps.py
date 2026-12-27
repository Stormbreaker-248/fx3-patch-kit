# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Stormbreaker-248 (contributor; see NOTICE)

"""The settings a gate depends on, and Sony's four steps the item stands in for (menu.c: unfit, og_run_*), for ogmenu.py.

A gate is made for one or two frame rates, the whole width of the sensor and normal recording. The block reads the camera's settings to know
whether it fits, and it is called before Sony's own steps that open the recorder anew. A wrong address there would make it judge by some
other setting, and no emulation would show it: the emulator puts the values where the body file says. So nothing here is taken on trust:
every place is worked out from tables of the body's own appFw.so by Sony's own names, and a body file that is wrong ends the build.

A body file's [appfw.settings]: the tables of the part of appFw.so that decides which settings exclude each other, and the settings' records.
  names         a table of pointers to names: PRM_<setting>, then FUNC_<...>, then VAL_<setting>_<value>; a name's number is its place in it
  types         per PRM number {u32 kind, u32 number}: kind 0 is a stored setting, and `number` its setting number
  ranges        per PRM number {u32 first, u32 last, u32}: the numbers of its values' names
  records       per setting number a record; its first pointer is the function that gives the word's address, or that calls it first
  record_bytes  a record's size
  kept          the word in use is this many bytes before the one the function gives: that one is the person's own choice
On the FX6's branch `names` is a table of the settings {u32 kind, u32 number, u32 length, u32 place} with the names' text right behind it, and
the item's settings are words of their own: appfw.format_words gives each one's name (`setting`), and its word must be the one the name's
record gives.
[appfw.steps]: the classes' function tables (mode: sequence_mode_transition, format: sequence_set_movie_format, rec:
sequence_set_movie_rec_param, crop: sequence_set_apsc_mode on a body that can crop the sensor in the gates' modes); mode_to: the field of the
mode step's object that holds the mode it enters, counted from the object's start; mode_new: the function that makes a mode step. Such an object
is over 0x10000 bytes long and Sony's code adds 0xf000 to its address before it reads the field: an instruction's own number is only a part of
the place. Until 27 December 2026 the body files had that part alone, and the item noticed no change of mode on any camera. So the field is now
followed through the registers from both ends (_steps); with crop also rec_new, rec_bytes and rec_made: the function that makes the rec step, the
object's size, and one place where Sony makes one. ask_neutral, ask_none, option_to (local addition, FX3 Patch Kit): see _detour. raw_out, on a body that can send RAW to a recorder: a place where Sony asks whether it does;
on the FX6's branch that is in the format step's code, on copies its object holds, and raw_copied is the place where the object gets them.
"""

import re
import struct

CLASSES = {"mode": "sequence_mode_transition", "format": "sequence_set_movie_format", "rec": "sequence_set_movie_rec_param",
           "crop": "sequence_set_apsc_mode"}
END, RUN = 0x10, 0x20                              # a class's function table: +0 0, +8 its type, +0x10 the destructor, +0x18 the deleting one, +0x20 run
RATE = {"ntsc": ("24P", "30P", "60P"), "pal": ("25P", "50P", "100P")}      # the frame rates a gate may be made for
# the File Formats a gate may take, as a body file names them (families.*.states.takes): how Sony's name of the value ends, and the end of the
# name of the setting that holds the format's frame rate
FORMATS = {"XAVC HS 4K": ("XAVC_HS_4K", "xavc_hs_4k"), "XAVC S 4K": ("XAVC_S_4K", "xavc_s_4k"), "XAVC S-I 4K": ("XAVC_SI_4K", "xavc_s_i_4k"),
           "XAVC S HD": ("XAVC_S_HD", "xavc_s_hd")}
NUMBERS = (6, 7, 9, 8)                              # the File Format's number for each: the same on every body
MODES = ["SYSTEM_MODE_" + n for n in ("INIT", "BOOT", "REC_STILL", "REC_MOVIE", "PLAY_STILL", "PLAY_MOVIE_STREAM", "THUMBNAIL")]
PAIRS = 2000                                       # values(): the bodies' own tables have over 4,000 pairs, look-alikes at most a few hundred
RET = 0xD65F03C0


class Wrong(Exception):
    pass


def need(ok, msg):
    if not ok:
        raise Wrong(msg)


def thread(files):
    """The piece of Sony's step thread that runs a step and then deletes it: (first, last, the register that holds the step). `last` is where the
    thread notes that none is at work.

    The thread notes the step it has taken as the one at work (its own field +0x88), runs it, deletes it and clears the note, both calls through
    the class of the step itself. So the deleting function of a class is called once for each of its steps, on that thread, when the run is over."""
    code = lambda pc, n: [files.u32(pc + 4 * k) for k in range(n)]
    found = []
    for r in range(19, 29):
        call = lambda o: struct.pack("<4I", 0xF9400000 | r << 5, 0xF9400001 | o // 8 << 10, 0xAA0003E0 | r << 16, 0xD63F0020)
        at = -1                                          # ldr x0, [xR]; ldr x1, [x0, #run or #delete]; mov x0, xR; blr x1
        while (at := files.app.find(call(RUN - END), at + 1, files.seg0_end)) >= 0:
            gone_at = files.app.find(call(8), at + 16, at + 0x100)
            if at % 4 or gone_at < 0:
                continue
            taken = [x >> 5 & 31 for x in code(at - 0x60, 0x18) if x & 0xFFFFFC1F == 0xF9000000 | 0x88 // 8 << 10 | r]         # str xR, [xT, #0x88]
            clear = [k for k, x in enumerate(code(gone_at + 16, 4)) if taken and x == 0xF9000000 | 0x88 // 8 << 10 | taken[-1] << 5 | 31]
            through = RET not in code(at + 16, (gone_at - at) // 4 - 4)                  # no return between the two
            if taken and clear and through:
                found.append((at, gone_at + 16 + 4 * clear[0], r))
    need(len(found) == 1, "Sony's step thread: %d places that run a step and delete it" % len(found))
    return found[0]


def sign(v, bits):
    return v - (1 << bits) if v >> (bits - 1) else v


class Steps:
    def __init__(self, body, files, pointers):
        """files: ogmenu.Files (appFw.so by address); pointers: ogmenu.rela(appFw.so), {place: value}."""
        a = body["appfw"]
        self.f, self.rv, self.s, self.t = files, pointers, a["settings"], a["steps"]
        self.words = a.get("format_words")
        self.crop = "crop" in self.t
        self._names()
        self._steps()
        self._detour()
        self._raw()
        for w in self.words or ():
            need(self.word(w["setting"]) == w["at"], "format_words: %s is not the word of %s" % (w["name"], w["setting"]))
        if not self.words:
            need(self.word("setting_file_format") == a["file_format"], "the File Format word is not the one the settings' records give")
            need(self.word("system_mode") == self.gives(a["system_mode"]), "the system mode is not the word appfw.system_mode returns")

    # ---- instructions
    def u32(self, va):
        return self.f.u32(va)

    def call(self, va):
        """The function a bl or b at `va` goes to, or None."""
        w = self.u32(va)
        return va + 4 * sign(w & 0x3FFFFFF, 26) if w >> 26 in (0x25, 0x05) else None

    def gives(self, fn):
        """The address a function `adrp x0; [mov x1;] add...; ret` returns, or None for any other function."""
        x = {}
        for k in range(8):
            pc = fn + 4 * k
            w = self.u32(pc)
            rd, rn = w & 31, w >> 5 & 31
            if w == RET:
                return x.get(0)
            if w & 0x9F000000 == 0x90000000:
                x[rd] = (pc & ~0xFFF) + (sign((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21) << 12)
            elif w & 0xFFC00000 == 0xD2800000:                                  # movz, shift 0 or 16
                x[rd] = (w >> 5 & 0xFFFF) << (16 if w & 0x200000 else 0)
            elif w & 0xFF800000 == 0x91000000 and rn in x:
                x[rd] = x[rn] + ((w >> 10 & 0xFFF) << (12 if w & 0x400000 else 0))
            elif w & 0xFFE0FC00 == 0x8B000000 and rn in x and w >> 16 & 31 in x:
                x[rd] = x[rn] + x[w >> 16 & 31]
            else:
                return None
        return None

    def forms(self, fn, target, n=80):
        """Does the function form the address `target` in its first `n` instructions: adrp and add, or adrp and a load of a pointer to it?"""
        page = {}
        for pc in range(fn, fn + 4 * n, 4):
            w = self.u32(pc)
            rd, rn = w & 31, w >> 5 & 31
            if w & 0x9F000000 == 0x90000000:
                page[rd] = (pc & ~0xFFF) + (sign((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21) << 12)
            elif w & 0xFFC00000 == 0x91000000 and rn in page and page[rn] + (w >> 10 & 0xFFF) == target:
                return True
            elif w & 0xFFC00000 == 0xF9400000 and rn in page and self.rv.get(page[rn] + (w >> 10 & 0xFFF) * 8) == target:
                return True
        return False

    # ---- names
    def text(self, va, most=400):
        return self.f.at(va, most).split(b"\0")[0].decode("latin1")

    def _names(self):
        self.prm, self.names = {}, {}
        at, k = self.s["names"], 0
        if self.words:                                                          # the FX6's: a table with the names' text behind it
            size = []
            while self.u32(at + 16 * k + 4) == k:
                size.append((self.u32(at + 16 * k + 8), self.u32(at + 16 * k + 12)))
                k += 1
            self.names = {i: self.text(at + 16 * k + o) for i, (_n, o) in enumerate(size)}
            self.top, self.prm = k - 1, {n: i for i, n in self.names.items()}
            need(k > 10000 and len(self.prm) == k and all(re.fullmatch(r"\w+", n) and len(n) + 1 == size[i][0] for i, n in self.names.items()),
                 "appfw.settings.names is not the table of the settings' names")
            return
        while at + 8 * k in self.rv:
            self.names[k] = self.text(self.rv[at + 8 * k])
            k += 1
        need(k > 300, "appfw.settings.names is not a table of names")
        self.top = k - 1
        self.prm = {n[4:]: i for i, n in self.names.items() if n.startswith("PRM_")}
        head = "".join({"PRM": "P", "FUNC": "F"}.get(n.split("_")[0], "-") for n in self.names.values())      # settings, functions, then values
        need(re.match("P+F+-", head) and head.count("P") == len(self.prm) and list(self.names.values()).count("NUM_OF_PARAM_AND_FUNC_AND_VALUE") == 1,
             "appfw.settings.names is not the table of the settings' names")

    def number(self, name):
        need(name in self.prm, "no setting %s among Sony's names" % name)
        p = self.prm[name]
        if self.words:
            return p
        kind, n = self.u32(self.s["types"] + 8 * p), self.u32(self.s["types"] + 8 * p + 4)
        need(kind == 0 and 0 < n < 0x4000, "%s is not a stored setting" % name)
        return n

    def values(self, name):
        """{what is stored: the name of that value} of a setting, from the long tables of pairs {u32 stored value, u32 number of its name} the
        settings' values are turned into names' numbers with: thousands of pairs, the numbers rising. (Other tables hold the same numbers
        in short runs, or the other way round.)"""
        p = self.prm[name]
        first, last = self.u32(self.s["ranges"] + 12 * p), self.u32(self.s["ranges"] + 12 * p + 4)
        ids = [i for i in range(first, last + 1) if not self.names.get(i, "").endswith("_PRM_ALL")]
        need(1 < len(ids) < 100 and all(self.names[i].startswith("VAL_" + name + "_") for i in ids), "%s: the names of its values" % name)
        app, key, at, found = self.f.app, struct.pack("<I", ids[0]), -1, []
        while True:
            at = app.find(key, at + 1)
            if at < 0:
                break
            if at % 8 != 4 or at + 8 * len(ids) > len(app):
                continue
            w = struct.unpack_from("<%dI" % (2 * len(ids)), app, at - 4)
            if list(w[1::2]) == ids and self.pairs(at - 4) >= PAIRS:
                found.append({v: self.names[i][len("VAL_" + name + "_"):] for v, i in zip(w[0::2], ids)})
        need(len(found) == 1 and len(found[0]) == len(ids) and max(found[0]) < 64, "%s: %d lists of its values" % (name, len(found)))
        return found[0]

    def pairs(self, at):
        """How many pairs lie in the run around the file offset `at` (counted to PAIRS): a value under 4096, a name's number above the one before."""
        app, n = self.f.app, 1
        for step in (-8, 8):
            q, number = at, struct.unpack_from("<I", app, at + 4)[0]
            while n < PAIRS and 0 <= q + step <= len(app) - 8:
                q += step
                v, k = struct.unpack_from("<II", app, q)
                if v >= 4096 or not 0 < k <= self.top or (k >= number if step < 0 else k <= number):
                    break
                number, n = k, n + 1
        return n

    def value(self, name, end):
        """The one stored value whose name ends so."""
        hit = [v for v, n in self.values(name).items() if n.endswith(end)]
        need(len(hit) == 1, "%s: %d values are named ...%s" % (name, len(hit), end))
        return hit[0]

    # ---- words
    def place(self, number):
        """The address the record of a setting number leads to."""
        fn = self.rv.get(self.s["records"] + self.s["record_bytes"] * number)
        need(fn, "setting number %#x has no record" % number)
        got = self.gives(fn)
        if got is None:                                                         # a function that calls the one that gives the address first
            calls = [t for t in (self.call(fn + 4 * k) for k in range(5)) if t]
            got = self.gives(calls[0]) if calls else None
        need(got is not None and got >= self.f.seg1_va, "setting number %#x: its record gives no address" % number)
        return got

    def word(self, name):
        return self.place(self.number(name)) - self.s["kept"]

    # ---- the steps
    def object_registers(self, fn, pc):
        """The registers a call keeps (x19 to x28) that point into the object `fn` was given in x0, when it comes to `pc`: {register: how far past
        the object's start}. Read straight down, the last instruction that sets one counts; one that is set in any other way than by a move or
        an addition of a number is forgotten, but for the pairs a function gives back before an early return."""
        at = {0: 0}
        for a in range(fn, pc, 4):
            w = self.u32(a)
            rd, rn, got = w & 31, w >> 5 & 31, None
            if w >> 26 == 0x25 or w & 0xFFFFFC1F == 0xD63F0000:                  # bl, blr: x0 to x18 are the callee's
                at = {r: v for r, v in at.items() if r >= 19}
                continue
            if w & 0xFFE0FFE0 == 0xAA0003E0:                                     # mov xd, xm
                got = at.get(w >> 16 & 31)
            elif w & 0xFF800000 == 0x91000000:                                   # add xd, xn, #imm{, lsl #12}
                got = at[rn] + ((w >> 10 & 0xFFF) << (12 if w & 0x400000 else 0)) if rn in at else None
            else:
                for r in self.sets(w):
                    at.pop(r, None)
                continue
            at.pop(rd, None)
            if got is not None:
                at[rd] = got
        return {r: v for r, v in at.items() if 19 <= r <= 28}

    @staticmethod
    def sets(w):
        """The registers an instruction sets, for object_registers(): none for a branch, a store and a load into the vector registers, but the base
        where it is written back; none for the pairs a function loads from the stack at its end."""
        rd, rn, second = w & 31, w >> 5 & 31, w >> 10 & 31
        if w >> 26 & 7 == 5:                                                     # branches, nop
            return ()
        if not w >> 27 & 1 or w >> 25 & 1:                                       # not a load or store
            return (rd,)
        loads, kind = not w >> 26 & 1, w >> 27 & 7
        if kind == 5:                                                            # a pair
            return (rn,) * (w >> 23 & 1) + ((rd, second) if loads and w >> 22 & 1 and rn != 31 else ())
        if kind == 7:                                                            # one register
            back = not w >> 24 & 1 and not w >> 21 & 1 and w >> 10 & 1
            return ((rn,) if back else ()) + ((rd,) if loads and w >> 22 & 3 else ())
        return rd, second, w >> 16 & 31                                          # exclusive ones, and those from the code itself

    def hands_on(self, fn, deep=2):
        """The address a function gives, also one that only hands on another's (a frame, one call, perhaps a second value in x1), or None."""
        got, calls = self.gives(fn), []
        if got is not None or not deep:
            return got
        for pc in range(fn, fn + 48, 4):
            if self.u32(pc) == RET:
                return self.hands_on(calls[0], deep - 1) if len(calls) == 1 else None
            if self.u32(pc) >> 26 == 0x25:
                calls.append(self.call(pc))
        return None

    def _steps(self):
        self.run, self.slot = {}, {}
        for k, cls in CLASSES.items():
            if k not in self.t:
                need(k == "crop", "appfw.steps names no %s" % k)
                continue
            at = self.t[k]
            kind = self.rv.get(at + 8)
            need(kind and self.rv.get(kind + 8) and self.text(self.rv[kind + 8]) == "N5model%d%sE" % (len(cls), cls), "steps.%s is not the function table of %s" % (k, cls))
            self.slot[k], self.run[k] = at + RUN, self.rv.get(at + RUN)
            need(self.run[k] and self.run[k] < self.f.seg0_end and self.rv.get(at + END), "%s: its run function" % cls)
        # the mode step: at its end run() stores the mode it entered, a field of its object, as the setting after system_mode
        n = self.number("system_mode") + 1
        self.mode_in, self.mode_to, hits = self.place(n), self.t["mode_to"], 0
        for pc in range(self.run["mode"], self.run["mode"] + 0x3000, 4):
            to = self.call(pc) if self.u32(pc) >> 26 == 0x25 else None
            if to and self.gives(to) == self.mode_in:
                w = [self.u32(pc + 4 * j) for j in range(1, 23)]
                at = self.object_registers(self.run["mode"], pc)                # the field counted from the object's start, not from the load's register
                field = [at[x >> 5 & 31] + (x >> 10 & 0xFFF) * 4 for x in w if x & 0xFFC00000 == 0xB9400000 and x >> 5 & 31 in at]
                hits += self.mode_to in field and any(x & 0xFFE00000 == 0x52800000 and x >> 5 & 0xFFFF == n for x in w)
        need(hits == 1, "the mode step's end does not store the field %#x as setting %#x (%d places)" % (self.mode_to, n, hits))
        if self.words:
            need(self.names[n] == "prev_system_mode", "setting %#x is not prev_system_mode" % n)
        # the same field from the other end: where Sony makes a mode step it puts the class's table into the object, and the mode asked for there
        self.mode_new, asked, made = self.t["mode_new"], {self.word("system_mode"), self.place(n - 1)}, []
        head = self.u32(self.mode_new)                                           # a function's start: sub sp, sp, #n or stp x29, x30, [sp, #-n]!
        need((head & 0xFFC003FF == 0xD10003FF or head & 0xFFC07FFF == 0xA9807BFD) and self.forms(self.mode_new, self.t["mode"]),
             "steps.mode_new is not the function that makes a sequence_mode_transition")
        for pc in range(self.mode_new, self.mode_new + 0x900, 4):               # bl; ldr w0, [x0]; str w0, [xN, #field]
            w = [self.u32(pc + 4 * j) for j in range(3)]
            if w[0] == RET:
                break
            if w[0] >> 26 == 0x25 and w[1] == 0xB9400000 and w[2] & 0xFFC0001F == 0xB9000000 and self.hands_on(self.call(pc)) in asked:
                made.append(self.object_registers(self.mode_new, pc).get(w[2] >> 5 & 31, -0x10000) + (w[2] >> 10 & 0xFFF) * 4)
        need(made == [self.mode_to], "Sony makes a mode step with the mode asked for at %s, mode_to is %#x" % ([hex(x) for x in made], self.mode_to))
        if not self.crop:
            return
        new, size, made = self.t["rec_new"], self.t["rec_bytes"], self.t["rec_made"]
        need(self.forms(new, self.t["rec"]) or self.forms(new, self.t["rec"] + END), "steps.rec_new does not make a sequence_set_movie_rec_param")
        need(self.call(made) == new and size % 8 == 0 and 0xD2800000 | size << 5 in [self.u32(made - 4 * j) for j in range(1, 5)],
             "steps.rec_made: Sony does not make a step of %#x bytes there" % size)       # mov x0, #size; operator new; ...; bl rec_new
        self.rec_new, self.rec_end = new, self.rv[self.t["rec"] + END]

    # ---- the detour through Sony's option NEUTRAL
    def _detour(self):
        """Local addition (FX3 Patch Kit, 2026-12-26). steps.ask_neutral, ask_none, option_to (menu.c, THE DETOUR): each of the two functions must hand
        the mode that is asked for and the option of that name to one and the same function, and the mode step's end must store the field
        option_to as the option the camera is in, as it does with mode_to."""
        keys = [k for k in ("ask_neutral", "ask_none", "option_to") if k in self.t]
        self.detour = bool(keys)
        if not keys:
            return
        need(len(keys) == 3 and not self.words, "steps.ask_neutral, ask_none and option_to belong together")
        name = "system_mode_option"
        n = self.number(name) + 1
        self.opt_asked, self.opt_in, self.opt_to = self.word(name), self.place(n), self.t["option_to"]
        self.neutral, self.none = self.value(name, "_NEUTRAL"), self.value(name, "_NONE")
        need(self.none == 0, "the option NONE is not 0")
        to = set()
        for key, option in (("ask_neutral", self.neutral), ("ask_none", self.none)):
            hit = [pc for pc in range(self.t[key], self.t[key] + 0x40, 4)
                   if self.u32(pc) >> 26 == 0x25 and self.gives(self.call(pc)) == self.word("system_mode")
                   and self.u32(pc + 4) == 0xB9400000                                     # ldr w0, [x0]: the mode asked for
                   and self.u32(pc + 8) == 0x52800001 | option << 5                       # mov w1, #option
                   and self.u32(pc + 12) >> 26 == 0x25]
            need(len(hit) == 1, "steps.%s does not ask for the option %d in the same mode" % (key, option))
            to.add(self.call(hit[0] + 12))
        need(len(to) == 1, "steps.ask_neutral and ask_none ask two functions")
        hits = 0
        for pc in range(self.run["mode"], self.run["mode"] + 0x3000, 4):
            if self.u32(pc) >> 26 == 0x25 and self.gives(self.call(pc)) == self.opt_in:
                w = [self.u32(pc + 4 * j) for j in range(1, 23)]
                at = self.object_registers(self.run["mode"], pc)
                field = [at[x >> 5 & 31] + (x >> 10 & 0xFFF) * 4 for x in w if x & 0xFFC00000 == 0xB9400000 and x >> 5 & 31 in at]
                hits += self.opt_to in field and any(x & 0xFFE00000 == 0x52800000 and x >> 5 & 0xFFFF == n for x in w)
        need(hits == 1, "the mode step's end does not store the field %#x as setting %#x (%d places)" % (self.opt_to, n, hits))

    # ---- RAW output
    def _raw(self):
        """Whether the camera sends RAW to a recorder (over HDMI, the FX6 over SDI). Sony's own question is: RAW Output is On (0) and a RAW
        recorder is connected (1). Both words by Sony's names; what they hold then from the place steps.raw_out, which must ask just that."""
        self.raw, at = "raw_out" in self.t, self.t.get("raw_out")
        if not self.raw:
            return
        self.raw_set, self.raw_dev = self.word("setting_raw_output"), self.word("connect_with_raw_compatible_device")
        w = [self.u32(at + 4 * k) for k in range(8)]
        if not self.words:
            need(self.values("setting_raw_output") == {0: "RAW_OUTPUT_ON", 1: "RAW_OUTPUT_OFF"}, "RAW Output's values")
            asked = [self.gives(self.call(at + 4 * k) or 0) for k in (0, 3)]             # bl; ldr w0, [x0]; cbnz w0; bl; ldr w0, [x0]; cmp w0, #1; cset eq
            need(asked == [self.raw_set, self.raw_dev] and w[1] == w[4] == 0xB9400000 and w[2] & 0xFF00001F == 0x35000000
                 and w[5] == 0x7100041F and w[6] & 0xFFFFFFE0 == 0x1A9F17E0, "steps.raw_out does not ask for RAW Output On and a RAW recorder connected")
            return
        field = {}                                                                      # the object's copies: bl; ldr w0, [x0]; str w0, [xN, #field]
        for pc in range(self.t["raw_copied"], self.t["raw_copied"] + 0x40, 4):
            if self.u32(pc) >> 26 == 0x25 and self.u32(pc + 4) == 0xB9400000 and self.u32(pc + 8) & 0xFFC0001F == 0xB9000000:
                field.setdefault(self.gives(self.call(pc)), (self.u32(pc + 8) >> 10 & 0xFFF) * 4)
        a, b = field.get(self.raw_set), field.get(self.raw_dev)
        load = lambda x, f: f is not None and x & 0xFFC00000 == 0xB9400000 and (x >> 10 & 0xFFF) * 4 == f
        need(load(w[0], a) and w[3] & 0xFF00001F == 0x35000000 | w[0] & 31 and load(w[4], b) and w[5] == 0x7100001F | 1 << 10 | (w[4] & 31) << 5,
             "steps.raw_out does not ask for RAW Output On and a RAW recorder connected")       # ldr wA; ..; cbnz wA; ldr wB; cmp wB, #1

    # ---- the formats and rates of a gate
    def format_number(self, name):
        """The File Format's stored value for a name of FORMATS."""
        return self.value("setting_file_format", FORMATS[name][0])

    def rate_setting(self, name):
        return "setting_movie_rec_frame_rate_" + FORMATS[name][1]

    def takes_checked(self, family, takes):
        """A state's `takes` ({File Format: [frame rates]}, None for Off) with every name known to this body."""
        need(takes and set(takes) <= set(FORMATS), "a state's takes names File Formats of %s" % ", ".join(FORMATS))
        for name, rates in takes.items():
            need(rates and list(rates) == [r for r in RATE[family] if r in rates], "takes, %s: rates of %s, in that order" % (name, RATE[family]))
            have = self.values(self.rate_setting(name)).values()
            need(all("REC_FRAME_RATE_" + r in have for r in rates), "takes: this body has no %s in %s" % (" / ".join(rates), name))
        return {n: list(takes[n]) for n in FORMATS if n in takes}

    # ---- Sony's own Rec Frame Rate items
    def rate_items(self, items, formats, takes):
        """appfw.rec_frame_rate: `items`, a predicate (is it the one the camera shows?) and an availability (is it greyed?) each; `formats`,
        the File Format each is for. Sony has one for each File Format and greys it while the camera records; in Movie the block takes no
        choice then (menu.c sony_inhibit). So every one Sony has must be here: without it the block would not notice a recording in that
        format, nor would the De-Squeeze menu's, which goes by the same list. Each is worked out from the camera's own file: both are functions of one leaf's record (+0x70 and +0xa8, on
        the A6700's branch 0x10 earlier), the predicate compares the File Format with this one number, and the availability is the greying
        byte in the record of that format's own frame rate setting, by Sony's names."""
        need(len(formats) == len(items) and list(formats) == sorted(set(formats)), "appfw.rec_frame_rate.formats: the File Format of each item, rising")
        names, flag = self.values("setting_file_format"), {8: 0x14, 4: 8}[self.s["kept"]]
        at = {shown: [] for shown, _greyed in items}
        for place, value in self.rv.items():
            if value in at:
                at[value].append(place)
        self.grey = {}                                                          # {File Format: the byte Sony greys its item with}
        for n, (shown, greyed) in zip(formats, items):
            need([self.rv.get(place + 0x38) for place in at[shown]] == [greyed], "rec_frame_rate, File Format %d: %#x and %#x are not of one leaf" % (n, shown, greyed))
            compared, given, read = [], [], []
            for fn, pcs in ((shown, 80), (greyed, 40)):
                for pc in range(fn, fn + 4 * pcs, 4):
                    w = self.u32(pc)
                    if w == RET:
                        break
                    if fn == shown and w & 0xFFC0001F == 0x7100001F:                 # cmp wN, #imm
                        compared.append(w >> 10 & 0xFFF)
                    elif fn == greyed and w & 0xFFC00000 == 0x39400000:              # ldrb wT, [xN, #imm]
                        read.append(w >> 10 & 0xFFF)
                    elif fn == greyed and w >> 26 == 0x25 and self.gives(self.call(pc)):
                        given.append(self.gives(self.call(pc)))
                else:
                    need(False, "rec_frame_rate, File Format %d: %#x is not one of Sony's short functions" % (n, fn))
            need(compared == [n, 1, n], "rec_frame_rate, File Format %d: the predicate %#x compares with %s" % (n, shown, compared))
            end = re.sub("^FILE_FO[A-Z]+_", "", names.get(n, "")).lower().replace("xavc_si_", "xavc_s_i_")
            need(given == [self.place(self.number("setting_movie_rec_frame_rate_" + end))] and read == [flag],
                 "rec_frame_rate, File Format %d: %#x does not read the greying of setting_movie_rec_frame_rate_%s" % (n, greyed, end))
            self.grey[n] = given[0] + flag
        there = self.all_rate_items(flag)
        need(there == {tuple(x) for x in items}, "rec_frame_rate: Sony has %d of these items in its menu, the list has %d: a recording in another format would not be noticed" % (len(there), len(items)))
        for n in FORMATS:
            need(not any(n in (x or ()) for x in takes) or self.format_number(n) in formats, "rec_frame_rate: a state takes %s, and no item of Sony's is for it" % n)

    def all_rate_items(self, flag):
        """Every Rec Frame Rate item of Sony's menu, {(predicate, availability)}: any leaf whose availability is a short function that asks one of the
        frame rate settings for its record and reads the greying byte there. Found among all pairs of pointers that lie as in a leaf."""
        code, rates, seen = self.f.seg0_end, set(), {}
        for name, p in self.prm.items():
            if name.startswith("setting_movie_rec_frame_rate_") and self.u32(self.s["types"] + 8 * p) == 0:
                rates.add(self.place(self.number(name)))

        def greys(fn):
            given, read = [], []
            for pc in range(fn, min(fn + 160, code), 4):
                w = self.u32(pc)
                if w == RET:
                    return len(given) == 1 and given[0] in rates and read == [flag]
                if w & 0xFFC00000 == 0x39400000:
                    read.append(w >> 10 & 0xFFF)
                elif w >> 26 == 0x25:
                    to = self.call(pc)
                    got = self.gives(to) if 0 <= to < code else None
                    if got:
                        given.append(got)
            return False
        out = set()
        for place, shown in self.rv.items():
            greyed = self.rv.get(place + 0x38)
            if greyed and not (shown | greyed) & 3 and 0 < shown < code and 0 < greyed < code:
                if greyed not in seen:
                    seen[greyed] = greys(greyed)
                if seen[greyed]:
                    out.add((shown, greyed))
        return out

    # ---- pool.h
    def defines(self, family, takes):
        out = ["/* Sony's settings and steps (steps.py: each place worked out from the camera's own file by Sony's own names) */",
               "#define MODE_IN 0x%xUL" % self.mode_in, "#define MODE_TO 0x%xU" % self.mode_to]
        if self.detour:
            out += ["#define DETOUR 1                      /* the item takes the camera out of Movie and back by itself (menu.c, THE DETOUR) */",
                    "#define OPT_ASKED 0x%xUL" % self.opt_asked, "#define OPT_IN 0x%xUL" % self.opt_in, "#define OPT_TO 0x%xU" % self.opt_to,
                    "#define OPT_NEUTRAL %du" % self.neutral, "#define ASK_NEUTRAL 0x%xUL" % self.t["ask_neutral"], "#define ASK_NONE 0x%xUL" % self.t["ask_none"]]
        out += ["#define RUN_%s 0x%xUL" % (k.upper(), v) for k, v in self.run.items()]
        out += ["#define HAVE_CROP %d" % self.crop]
        if self.crop:
            out += ["#define REC_STEP_NEW 0x%xUL" % self.rec_new, "#define REC_STEP_END 0x%xUL" % self.rec_end, "#define REC_STEP_BYTES 0x%xU" % self.t["rec_bytes"]]
        out += ["#define HAVE_RAW %d" % self.raw]
        if self.raw:
            out += ["#define RAW_OUT 0x%xUL" % self.raw_set, "#define RAW_DEV 0x%xUL" % self.raw_dev]
        if self.words:
            return out
        used = [n for n in FORMATS if any(n in (x or ()) for x in takes)]
        number = {n: self.format_number(n) for n in used}
        need([number.get(n, v) for n, v in zip(FORMATS, NUMBERS)] == list(NUMBERS), "the File Formats' numbers: %s" % number)
        none = {self.value(self.rate_setting(n), "RATE_INVALID") for n in used}
        need(len(none) == 1, "the formats number \"no frame rate\" differently")

        def mask(n, rates):
            bits = [self.value(self.rate_setting(n), "RATE_" + r) for r in rates]
            need(all(b < 8 and b not in none for b in bits), "%s: a frame rate's number is past the mask" % n)
            return sum(1 << b for b in bits)
        rows = [[mask(n, (x or {}).get(n, ())) for n in used] for x in takes]
        mode = self.values("exposure_mode")
        sq = [v for v, n in mode.items() if re.match(r"EXPOSURE_MODE_(SQ|TIMELAPSE)_", n)]
        rest = [n for v, n in mode.items() if v not in sq]
        need(len(sq) >= 6 and max(sq) < 32 and all(re.match(r"EXPOSURE_MODE_(STILL|MOVIE)_", n) for n in rest), "the exposure mode's values")
        system = [n for _v, n in sorted(self.values("system_mode").items())]
        need(system in (MODES, MODES[:6]), "the system mode's values")                # (the FX3's and FX30's have no mode of its own for the thumbnails)
        out += ["#define NFMT %du                       /* %s: the File Format's number, the place of its frame rate */" % (len(used), ", ".join(used)),
                "static const u32 FMT_NO[NFMT] = { %s };" % ", ".join(str(number[n]) for n in used),
                "static const u32 RATE_AT[NFMT] = { %s };" % ", ".join("0x%xU" % self.word(self.rate_setting(n)) for n in used),
                "/* the rates each state takes in each, by Sony's numbers (bit n: rate n): %s */"
                % "; ".join("%d %s" % (k, ", ".join("%s %s" % (n, "/".join(r)) for n, r in x.items())) for k, x in enumerate(takes) if x),
                "static const u8 TAKES[%d][NFMT] = { %s };" % (len(rows), ", ".join("{ %s }" % ", ".join("0x%x" % v for v in r) for r in rows)),
                "#define RATE_KEPT %dU" % self.s["kept"], "#define RATE_NONE %du" % none.pop(),
                "#define EXPOSURE_MODE 0x%xUL" % self.word("exposure_mode"), "#define SQ_MODES 0x%xU" % sum(1 << v for v in sq)]
        if self.crop:
            s35, now = self.values("setting_super_35mm"), self.values("apsc_full_frame_temporary_auto")
            need(s35 == {0: "SUPER_35MM_ON", 1: "SUPER_35MM_AUTO", 2: "SUPER_35MM_OFF"}, "Super 35's values")
            need({k: n.rsplit("_", 1)[1] for k, n in now.items()} == {0: "INVALID", 1: "ON", 2: "OFF"}, "the Super 35 override's values")
            need(self.values("lens_size") == {0: "LENS_SIZE_APSC", 1: "LENS_SIZE_FULL"}, "the lens size's values")
            out += ["#define SUPER35 0x%xUL" % self.word("setting_super_35mm"), "#define SUPER35_NOW 0x%xUL" % self.word("apsc_full_frame_temporary_auto"),
                    "#define LENS_SIZE 0x%xUL" % self.word("lens_size")]
        return out

    def hooks(self, sym):
        """The module's pointers: each step's run function in its class's table, now the block's."""
        return [{"va": self.slot[k], "old": self.run[k], "new": sym["og_run_" + k]} for k in self.run]
