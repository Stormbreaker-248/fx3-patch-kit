# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 jeromykovatana (contributor; see NOTICE)

"""recipe.py: bodies.json, what the app must know of a camera before it reads the log its camera core keeps, read out of the camera's
own files. Nothing here talks to a camera.

    python -B apps/desktop/camera/recipe.py --firmware-root <folder of extracted updates> [--check]

Each update lies in the folder under the name its firmware.toml gives (extracted_as). --check writes nothing and says whether
bodies.json is what the files give. The recipe stops at the first thing that is not as it is written here: a body it cannot show
stays out, and then the app has no button for it (it says why), and the library refuses that camera by its /version.txt.

What it reads of each body, and how:
  /version.txt   as in the catalogue (the library reads it on the camera and refuses any other).
  tomco.txt      the camera core's start-up settings: klog_addr and klog_size say where the log is, 0xe0000 and 128 KB.
  cpapp-b.bin    the camera core's program (load address 0x108000).
                 - The code that keeps the log at a start: it does so if the log begins with GOLK, its write position (word 1) is
                   below klog_size and its flag (word 2) is 0 or 1; it then writes "Detect & keep kprint log", else it starts the
                   log afresh ("Initialize kprint log"). The code that writes it: the text begins at byte 16; at the end of the
                   room it goes on at the start and sets the flag to 1. Both must be the same in every body, addresses aside.
                 - The camera core's own stop: the task CAM_VD_SEQUENCE counts the frames that did not finish, and when it has
                   counted 11 it writes a line ("FW: S-Ele Refresh ng force exception") and then a word to address 0, on purpose.
                   jeromykovatana worked this out on the ZV-E10 II (zve10ii-open-gate-test, issues 3, 4 and 6). The recipe finds the
                   text, the only code that uses it, and from there the addresses a crash record holds: pc (the write) and lr
                   (behind the call that writes the line).
                 - The way from the function that runs at every frame to the stop: its return address (at sp + 0x14 of the record),
                   and where the record then holds the number of frames counted (a register) and the last frame's time stamp (a
                   register, or the word at sp + 4 when the stop saved it there). Followed instruction by instruction: neither may
                   be written over on the way.
  libsencore.so  the three functions the library calls, by name: they must be there, and their code must be the same in every body,
                 the addresses in it aside.
  libGetLog.so   defines two of the three as well (dmm_alloc and dmm_free: the same messages to the same memory manager, without the
                 log lines). Which of the two files gives them to a library depends on what the camera application has loaded first, so
                 these must be the same code in every body too, and test_keptlog.py runs both.
"""

import argparse
import hashlib
import json
import re
import struct
import sys
from array import array
from pathlib import Path

import capstone

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "catalogue" / "tools"))
import catalib  # noqa: E402

OUT = HERE / "bodies.json"
FORMAT = "alkeptlog/1"
LOG_AT, LOG_BYTES = 0xE0000, 0x20000
BASE = 0x108000                                                             # where cpapp-b.bin runs
STOP_TEXT = b"FW: S-Ele Refresh ng force exception"
SEN = {"dmm_alloc": "_Z9dmm_allocjPj", "dmm_free": "_Z8dmm_freej", "sen_dma_transfer": "sen_dma_transfer"}

# What no file of an update holds: what has been seen on cameras. log_read: a USB kit's own read of this log has run on a camera of this
# model (never this library, which is new). switch_clears_log: there the power switch was seen to clear the log; null: nobody has looked.
SEEN = {
    "ILCE-1": {"log_read": True, "switch_clears_log": True},
    "ILCE-1M2": {"log_read": True, "switch_clears_log": True},
    "ILCE-6700": {"log_read": False, "switch_clears_log": None},
    "ILCE-7CM2": {"log_read": False, "switch_clears_log": None},
    "ILCE-7CR": {"log_read": False, "switch_clears_log": None},
    "ILCE-7M4": {"log_read": True, "switch_clears_log": True},
    "ILCE-7RM5": {"log_read": False, "switch_clears_log": None},
    "ILCE-7SM3": {"log_read": True, "switch_clears_log": None},
    "ILCE-9M3": {"log_read": True, "switch_clears_log": True},
    "ILME-FX2": {"log_read": True, "switch_clears_log": None},
    "ILME-FX3": {"log_read": True, "switch_clears_log": None},
    "ILME-FX30": {"log_read": True, "switch_clears_log": None},
    "ILME-FX3A": {"log_read": False, "switch_clears_log": None},
    "ILME-FX6": {"log_read": False, "switch_clears_log": None},
    "ZV-E1": {"log_read": True, "switch_clears_log": None},
    "ZV-E10M2": {"log_read": True, "switch_clears_log": None},
}

# The lines of the log's two routines that carry what is said above, in their order. The rest is held equal from body to body.
KEEPS = ["ldr r2, [r4]", "movt r0, #0x4b4c", "cmp r2, r0", "bne *", "ldr r2, [r4, #4]", "cmp r2, r1", "bhs *", "ldr r1, [r4, #8]", "cmp r1, #0",
         "ldrne r1, [r4, #8]", "cmpne r1, #1", "bne *", "str r0, [r4]", "mov r0, #0", "str r0, [r4, #4]", "str r0, [r4, #8]", "movt r0, #0xa0a",
         "str r0, [r4, #0xc]"]
WRITES = ["ldr r0, [r7, #4]", "add r2, r0, r5", "cmp r2, r1", "bls *", "sub r6, r1, r0", "mov r0, #0", "mov r1, #1", "sub r5, r5, r6",
          "add r4, r4, r6", "stmib r7, {r0, r1}", "ldr r0, [r7, #4]", "add r0, r0, r5", "str r0, [r7, #4]"]
KEEPS_BYTES, WRITES_AT, WRITES_BYTES = 0xD0, 0x11C, 0xCC

ARM = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
THUMB = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
THUMB.detail = True
A64 = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)


class Refused(Exception):
    pass


def need(ok, what):
    if not ok:
        raise Refused(what)


def line(i):
    return ("%s %s" % (i.mnemonic, i.op_str)).strip()


def in_order(lines, wanted):
    """Whether the wanted lines stand among `lines` in this order ("bne *": any target)."""
    at = 0
    for w in wanted:
        fits = (lambda x, w=w: x.startswith(w[:-1])) if w.endswith("*") else (lambda x, w=w: x == w)
        at = next((k + 1 for k in range(at, len(lines)) if fits(lines[k])), None)
        if at is None:
            return False
    return True


# ---------------------------------------------------------------- the log's two routines

def without_addresses(code, va):
    """ARM code as text, with every address in it left out: branch targets, and the halves of an address that movw and movt load."""
    out = []
    for i in ARM.disasm(code, va):
        t = line(i)
        if i.mnemonic.startswith("b") and i.op_str.startswith("#"):
            t = i.mnemonic + " *"
        elif i.mnemonic == "movw" or (i.mnemonic == "movt" and not t.endswith(("#0x4b4c", "#0xa0a"))):
            t = i.mnemonic + " " + i.op_str.split(",")[0]
        out.append(t)
    return out


def log_routines(img):
    """The code that keeps the log at a start and the code that writes it, as text without addresses. Refused when not as described."""
    text = b"\nDetect & keep kprint log @ 0x%0*lX\n\0"
    need(img.count(text) == 1, "the program has not exactly one text of a kept log")
    at = img.index(text)
    push = img.rfind(struct.pack("<I", 0xE92D4070), 0, at)                     # push {r4, r5, r6, lr}
    need(push % 4 == 0 and 0 < at - push < 0x200, "the code that keeps the log is not where it is expected")
    # the text is the one this code uses: add r0, pc, #... to it
    uses = [i for i in ARM.disasm(img[push:push + KEEPS_BYTES], BASE + push) if i.mnemonic == "add" and i.op_str.startswith("r0, pc, #")
            and i.address + 8 + int(i.op_str.split("#")[1], 0) == BASE + at]
    need(len(uses) == 1, "the code before the kept log's text does not use it")
    keeps = without_addresses(img[push:push + KEEPS_BYTES], BASE + push)
    writes = without_addresses(img[push + WRITES_AT:push + WRITES_AT + WRITES_BYTES], BASE + push + WRITES_AT)
    need(len(keeps) == KEEPS_BYTES // 4 and in_order(keeps, KEEPS), "the code that keeps the log is not the known one")
    need(len(writes) == WRITES_BYTES // 4 and writes[0] == "push {r4, r5, r6, r7, fp, lr}" and in_order(writes, WRITES), "the code that writes the log is not the known one")
    return keeps, writes


# ---------------------------------------------------------------- the camera core's own stop

def code_of(img, start, stop):
    return list(THUMB.disasm(img[start - BASE:stop - BASE], start))


def writes_to(i):
    return {i.reg_name(r) for r in i.regs_access()[1]}


def function_of(img, inside, limit):
    """The start of the function `inside` lies in: the nearest `push {r4-r7, lr}` before it whose code runs straight to it."""
    for at in range(inside - 2, inside - limit, -2):
        if img[at - BASE:at - BASE + 2] == b"\xf0\xb5" and any(i.address == inside for i in code_of(img, at, inside + 4)):
            return at
    raise Refused("no function of the known form around %#x" % inside)


def callers(img, targets):
    """{target: [the addresses of every `bl` to it]}."""
    h, found = array("H", img[:len(img) & ~1]), {t: [] for t in targets}
    for k, a in enumerate(h):
        if 0xF000 <= a < 0xF800 and k + 1 < len(h) and h[k + 1] & 0xD000 == 0xD000:
            b = h[k + 1]
            s = a >> 10 & 1
            i1, i2 = 1 - ((b >> 13 & 1) ^ s), 1 - ((b >> 11 & 1) ^ s)
            to = BASE + 2 * k + 4 - (s << 24) + (i1 << 23) + (i2 << 22) + ((a & 0x3FF) << 12) + ((b & 0x7FF) << 1)
            if to in found:
                found[to].append(BASE + 2 * k)
    return found


def own_stop(img):
    """What a crash record of the camera core's own stop holds, or None when this program has no such stop."""
    if STOP_TEXT not in img:
        return None
    need(img.count(STOP_TEXT) == 1, "the stop's text is there more than once")
    text = BASE + img.index(STOP_TEXT)
    near = code_of(img, text - 0x124, text)
    uses = [k for k, i in enumerate(near) if i.mnemonic == "adr" and ((i.address + 4) & ~3) + int(i.op_str.split("#")[1], 0) == text]
    need(len(uses) == 1, "not exactly one place uses the stop's text")
    k = uses[0]
    need(near[k + 1].mnemonic == "bl", "the stop's text does not go straight to the call that writes it")
    lr = near[k + 1].address + near[k + 1].size | 1
    pc = next((i.address for i in near[k + 2:k + 9] if line(i) == "str r0, [r0]"), None)
    need(pc is not None and [line(i) for i in near[k - 2:k]][0] == "cmp r0, #0xb" and any(line(i) == "movs r0, #0" for i in near[k + 2:k + 6]),
         "the write to address 0 after a count of 11 is not there")
    stop = function_of(img, pc, 0x200)
    head = code_of(img, stop, pc)
    need(line(head[0]) == "push {r4, r5, r6, r7, lr}" and line(head[2]) == "str fp, [sp, #-0x4]!", "the stop's function does not begin as known")
    # Up from the stop: the small function that calls it, and the one that runs at every frame and calls that. The other way to the stop
    # has no time stamp: a record of it has another return address, and then no time is given.
    ways = []
    by = callers(img, [stop])[stop]
    small = {}
    for a in by:
        try:
            small.setdefault(function_of(img, a, 0x100), []).append(a)
        except Refused:
            continue
    above = callers(img, small)
    for s, at in small.items():
        for c in above[s]:
            try:
                frame = function_of(img, c, 0x600)
            except Refused:
                continue
            code = code_of(img, frame, c)
            t = [line(i) for i in code]
            count = next((x.split()[1].rstrip(",") for x in t if x.startswith("mov ") and x.endswith(", r0")), None)
            read = next((n for n, x in enumerate(t) if re.fullmatch(r"ldr(\.w)? (r[4-9]|sb|sl|fp), \[r0, #8\]", x)), None)
            if count is None or read is None or "cmp r1, %s" % count not in t[:read + 1]:
                continue
            stamp = code[read].op_str.split(",")[0]
            over = [i for i in code[read + 1:] if {count, stamp} & writes_to(i) and not line(i).startswith("pop.w {")]
            over += [i for i in code_of(img, s, at[0]) if {count, stamp} & writes_to(i)]
            need(not over, "the frame count or the time stamp is written over on the way to the stop: %s" % [line(i) for i in over])
            need(len(at) == 1, "two calls of the stop in one function")
            saved = {"r4": 4, "r5": 8, "r6": 12, "r7": 16}.get(stamp)       # the stop's function saves r4 to r7 above its own word
            need(count not in ("r4", "r5", "r6", "r7") and (saved or not any(stamp in writes_to(i) for i in head)), "the stop's own code uses these registers")
            ways.append({"from": "0x%x" % (at[0] + 4 | 1), "frames": NAMES.get(count, count), "stamp": saved or NAMES.get(stamp, stamp)})
    need(len(ways) == 1, "not exactly one way from the function that runs at every frame (%d)" % len(ways))
    return {"pc": "0x%x" % pc, "lr": "0x%x" % lr, **ways[0]}


NAMES = {"sb": "r9", "sl": "r10"}                                           # as a crash record writes them


# ---------------------------------------------------------------- the camera's three functions

def copy_functions(blob, wanted=tuple(SEN), file="libsencore.so"):
    """{name: address in the file} and the functions' code without the addresses in it."""
    elf = catalib.Elf(blob)
    shoff, = struct.unpack_from("<Q", blob, 40)
    size, count = struct.unpack_from("<HH", blob, 58)
    sections = [struct.unpack_from("<IIQQQQIIQQ", blob, shoff + k * size) for k in range(count)]
    dynsym = next(s for s in sections if s[1] == 11)
    names = sections[dynsym[6]][4]
    found = {}
    for o in range(dynsym[4], dynsym[4] + dynsym[5], 24):
        st_name, info, _, section, value, length = struct.unpack_from("<IBBHQQ", blob, o)
        name = blob[names + st_name:blob.index(b"\0", names + st_name)].decode("ascii", "replace")
        if section and info & 15 == 2:
            found[name] = (value, length)
    where, code = {}, []
    for name in wanted:
        symbol = SEN[name]
        need(symbol in found, "%s has no %s" % (file, symbol))
        at, length = found[symbol]
        where[name] = "0x%x" % at
        page = set()                                                        # registers that hold the page of an address
        for i in A64.disasm(elf.at(at, length), at):
            ops = i.op_str.split(", ")
            t = line(i)
            if i.mnemonic == "adrp":
                page.add(ops[0])
                t = "adrp %s" % ops[0]
            elif i.mnemonic == "add" and len(ops) == 3 and ops[1] in page and ops[2].startswith("#"):
                t = "add %s, %s, *" % (ops[0], ops[1])
            elif i.mnemonic == "bl":
                t = "bl *"
            elif i.op_str.startswith("#") or ops[-1].startswith("#0x") and i.mnemonic in ("cbz", "cbnz", "tbz", "tbnz"):
                t = "%s %s" % (i.mnemonic, ", ".join(ops[:-1] + ["%+d" % (int(ops[-1][1:], 16) - i.address)]))      # a branch: how far it goes
            code.append(t)
    return where, hashlib.sha256("\n".join(code).encode()).hexdigest()


# ---------------------------------------------------------------- one body, and all of them

def body(model, firmware, root):
    fw = catalib.load_toml(catalib.ROOT / "cameras" / model / firmware / "firmware.toml")
    where = Path(root) / fw["extracted_as"]
    need((where / fw["version_txt_path"]).read_bytes() == fw["version_txt"].encode("ascii"), "/version.txt is not the catalogue's")

    def read(name):
        f = fw["files"][name]
        data = (where / f["update_path"]).read_bytes()
        need(hashlib.sha256(data).hexdigest() == f["sha256"], "%s is not the catalogue's file" % name)
        return data
    core = read("cpapp-b.bin")
    settings = (where / fw["files"]["cpapp-b.bin"]["update_path"]).with_name("tomco.txt").read_bytes()
    said = dict(re.findall(rb"\b(klog_addr|klog_size)=(0x[0-9A-Fa-f]+)", settings))
    need(len(re.findall(rb"klog_(?:addr|size)=", settings)) == 2 and int(said[b"klog_addr"], 16) == LOG_AT and int(said[b"klog_size"], 16) == LOG_BYTES,
         "the start-up settings do not put the log at %#x, %#x bytes" % (LOG_AT, LOG_BYTES))
    functions, code = copy_functions(read("libsencore.so"))
    second = (where / fw["files"]["libsencore.so"]["update_path"]).with_name("libGetLog.so").read_bytes()
    _, also = copy_functions(second, ("dmm_alloc", "dmm_free"), "libGetLog.so")
    out = {"model": model, "firmware": firmware, "version_txt": fw["version_txt"],
           "files": {"cpapp-b.bin": fw["files"]["cpapp-b.bin"]["sha256"], "libsencore.so": fw["files"]["libsencore.so"]["sha256"],
                     "tomco.txt": hashlib.sha256(settings).hexdigest()},
           "copy": {**functions, "code": code, "also_in_libGetLog.so": also}, "own_stop": own_stop(core), **SEEN[model]}
    return out, log_routines(core)


def with_loader():
    """(model, firmware) of every body whose loader the catalogue has, in order."""
    return sorted((p.parent.parent.name, p.parent.name) for p in (catalib.ROOT / "cameras").glob("*/*/platform.json"))


def make(root):
    bodies, routines = [], None
    for model, firmware in with_loader():
        try:
            need(model in SEEN, "nothing is written here about what was seen on it")
            one, own = body(model, firmware, root)
            routines = routines or own
            need(own == routines, "its log is not kept or written by the same code as the others'")
        except Refused as e:
            raise SystemExit("STOP: %s %s: %s" % (model, firmware, e))
        bodies.append(one)
        print("%-10s %s  copy functions %s  own stop %s" % (model, firmware, one["copy"]["code"][:8], one["own_stop"] or "none"), flush=True)
    for part in ("code", "also_in_libGetLog.so"):
        forms = {b["copy"][part] for b in bodies}
        if len(forms) != 1:
            raise SystemExit("STOP: the camera's copy functions are not the same code in every body: %s" % sorted(f[:8] for f in forms))
    return {"$comment": "Made by apps/desktop/camera/recipe.py from the cameras' own files: run it again rather than editing this file.",
            "format": FORMAT, "credit": catalib.CREDIT, "log": {"at": "0x%x" % LOG_AT, "bytes": LOG_BYTES}, "bodies": bodies}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="recipe.py", description="bodies.json from the cameras' own files")
    ap.add_argument("--firmware-root", required=True, help="a folder holding extracted updates, each under its firmware.toml extracted_as name")
    ap.add_argument("--check", action="store_true", help="write nothing: say whether bodies.json is what the files give")
    a = ap.parse_args(argv)
    text = json.dumps(make(a.firmware_root), indent=1, ensure_ascii=False) + "\n"
    if a.check:
        same = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("bodies.json is %s" % ("what the cameras' files give" if same else "NOT what the cameras' files give"))
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print("wrote %s: %d bodies" % (OUT.name, len(with_loader())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
