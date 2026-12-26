# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Build and check libJit_alkeptlog.so, the app's read-only library for "Why did the camera restart?". NOTHING HERE IS SENT TO A CAMERA.

    python -B apps/desktop/camera/build.py --out DIR [--expect | --pin]

It is one file for every body: al_keptlog.c, with the texts of /version.txt it was checked for (bodies.json, made by recipe.py). It is
no part of the start-up loader: nothing of loader/ is read, built or changed here.

pin.json holds the version and build id (both go into the library's first lines) and the size and SHA-256 of the built file. The app
has pin.json in its core and sends only that file.
  --expect   the built file must be the one pin.json names; anything else stops the build (the packing route and CI use this).
  --pin      write the size and SHA-256 of what was built into pin.json (after a change of the source, bodies.json, version or id).

Every check stops the build:
  - its system calls are read back from the built code: openat, close, read, write, geteuid, mmap and munmap, and no other (no ioctl);
  - every path in it is in the list below: its own result file, /version.txt and /dev/mem;
  - it takes from other files the three functions of the camera's libsencore.so only, each weak, and names no library it needs;
  - it has exactly one constructor and no destructor, no part that is writable and executable, and fits the 65,520 bytes a library may be;
  - it holds the /version.txt texts of bodies.json, all of them and no other.

Needs: Python 3.11 or later with capstone; zig cc from the ziglang package, the loader's own version (loader/requirements-build.txt).
When ziglang is in another Python, name that Python in the environment variable AL_ZIG_PYTHON.
"""

import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import capstone

HERE = Path(__file__).resolve().parent
SOURCE, BODIES, PIN = HERE / "al_keptlog.c", HERE / "bodies.json", HERE / "pin.json"
LIB = "libJit_alkeptlog.so"
LIB_MAX = 65520                                                             # what the camera's service mode takes in one library
TEXT_MAX = 23                                                               # AK_KNOWN's rows are 24 bytes, the zero included
ZIG = [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc"]
# The loader's flags for its own libraries (loader/build.py, LIB_FLAGS), so that this one is made and loaded the same way.
FLAGS = ["-target", "aarch64-linux-gnu", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-nostdlib", "-ffreestanding", "-fno-stack-protector",
         "-fno-builtin", "-fno-asynchronous-unwind-tables", "-g0", "-s", "-Qn", "-Wl,-z,max-page-size=4096", "-Os", "-fPIC", "-shared",
         "-Wl,--no-undefined", "-Wl,-z,now", "-Wl,-soname,libJit.so", "-Wl,--build-id=none", "-fvisibility=hidden"]

NAMES = {56: "openat", 57: "close", 63: "read", 64: "write", 175: "geteuid", 215: "munmap", 222: "mmap"}
PATHS = {"/tmp_wbshd/readcheck_result.txt", "/version.txt", "/dev/mem"}
IMPORTS = {"_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer"}
VERSION_TEXT = re.compile(rb"(?<![0-9A-Za-z_.])[0-9]{5}_[0-9]{2}\.[0-9]{10}(?=\0)")


def stop(text):
    raise SystemExit("STOP: " + text)


def need(ok, text):
    if not ok:
        stop(text)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def known_texts():
    texts = [b["version_txt"] for b in load(BODIES)["bodies"]]
    need(texts and len(set(texts)) == len(texts), "bodies.json names a /version.txt twice, or none")
    need(all(re.fullmatch(r"[!-~]{1,%d}" % TEXT_MAX, t) and '"' not in t and "\\" not in t for t in texts), "a /version.txt text does not fit the library's table")
    return texts


def compile_library(work, pin):
    """The built file's bytes. The generated header lies in the work folder: the repository never holds it."""
    head = "/* Made by build.py from bodies.json. */\n#define AK_KNOWN { %s }\n" % ", ".join('"%s"' % t for t in known_texts())
    (work / "known.h").write_text(head, encoding="utf-8", newline="\n")
    out = work / LIB
    ids = ['-DAK_VERSION="%s"' % pin["version"], '-DAK_BUILD_ID="%s"' % pin["build_id"]]
    # The source is named without its folder, so that no path of the building computer can get into the file.
    r = subprocess.run(ZIG + FLAGS + ids + ["-I", str(work), SOURCE.name, "-o", str(out)], capture_output=True, text=True, cwd=str(HERE))
    need(r.returncode == 0, "the compiler failed:\n" + r.stderr[-5000:])
    return out.read_bytes()


# ---------------------------------------------------------------- reading the built file back

def parts(b):
    need(b[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", b, 16) == (3, 183), "not a shared library for the camera's processor")
    at, = struct.unpack_from("<Q", b, 32)
    size, count = struct.unpack_from("<HH", b, 54)
    out = []
    for k in range(count):
        kind, flags, off, va, _, filled, mem, _ = struct.unpack_from("<IIQQQQQQ", b, at + k * size)
        out.append({"type": kind, "flags": flags, "off": off, "va": va, "size": filled, "mem": mem})
    return out


def dynamic(b, ph):
    d = {}
    p = next(p for p in ph if p["type"] == 2)
    for o in range(p["off"], p["off"] + p["size"], 16):
        tag, value = struct.unpack_from("<QQ", b, o)
        if tag == 0:
            break
        d.setdefault(tag, []).append(value)
    return d


def imports(b):
    """{name: its binding} of every symbol another file must give (2 = weak)."""
    at, = struct.unpack_from("<Q", b, 40)
    size, count = struct.unpack_from("<HH", b, 58)
    sections = [struct.unpack_from("<IIQQQQIIQQ", b, at + k * size) for k in range(count)]
    out = {}
    for s in sections:
        if s[1] == 11:
            names = sections[s[6]][4]
            for o in range(s[4] + 24, s[4] + s[5], 24):
                st_name, info, _, section = struct.unpack_from("<IBBH", b, o)
                if section == 0 and st_name:
                    out[b[names + st_name:b.index(b"\0", names + st_name)].decode("ascii")] = info >> 4
    return out


def system_calls(b, ph):
    """The number put in x8 before every `svc`. One that cannot be read back stops the build."""
    md, found = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM), []
    for p in ph:
        if p["type"] != 1 or not p["flags"] & 1:
            continue
        code = []
        for o in range(0, p["size"] - 3, 4):
            i = next(md.disasm(b[p["off"] + o:p["off"] + o + 4], p["va"] + o), None)
            code.append((i.mnemonic, i.op_str) if i else ("?", ""))
        for k, (name, _) in enumerate(code):
            if name != "svc":
                continue
            number = None
            for before, ops in reversed(code[max(0, k - 40):k]):
                into = re.match(r"^[wx]8, (.*)$", ops)
                if into and before in ("mov", "movz", "orr"):
                    v = re.match(r"^#(0x[0-9a-f]+|\d+)$", into.group(1))
                    number = int(v.group(1), 0) if v else None
                    break
                if into or before in ("svc", "ret", "?"):
                    break
            need(number is not None, "the number of the system call at %#x cannot be read back" % (p["va"] + 4 * k))
            found.append(number)
    return found


def check(b):
    ph = parts(b)
    d = dynamic(b, ph)
    calls = system_calls(b, ph)
    need({NAMES.get(c, "number %d" % c) for c in calls} == set(NAMES.values()), "its system calls are not the ones listed: %s" % sorted(set(calls)))
    texts = re.findall(rb"[ -~]{4,}(?=\0)", b)
    paths = {m.decode() for t in texts for m in re.findall(rb"/[A-Za-z0-9_][A-Za-z0-9_./-]+", t)}
    need({p for p in paths if p != "/version.txt:"} == PATHS, "its paths are not the ones listed: %s" % sorted(paths))
    need(imports(b) == {name: 2 for name in IMPORTS}, "it takes other functions than the three, or one is not weak: %s" % imports(b))
    need(1 not in d, "it names a library it needs")
    need(d.get(27) == [8] and 26 not in d and 28 not in d and 12 not in d and 13 not in d, "not exactly one constructor, or it has a destructor")
    need(not any(p["type"] == 1 and p["flags"] & 3 == 3 for p in ph), "a part of it is writable and executable")
    need(len(b) <= LIB_MAX, "%d bytes: over the %d a library may be" % (len(b), LIB_MAX))
    need(sorted(t.decode() for t in VERSION_TEXT.findall(b)) == sorted(known_texts()), "the /version.txt texts in it are not those of bodies.json")
    return {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()}


def build(pin):
    """Built twice, in two folders: the same source must give the same bytes."""
    got = []
    for _ in range(2):
        with tempfile.TemporaryDirectory() as work:
            got.append(compile_library(Path(work), pin))
    need(got[0] == got[1], "two builds of the same source differ")
    return got[0], check(got[0])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="build.py", description="Build %s and check it. Nothing is sent to a camera." % LIB)
    ap.add_argument("--out", required=True, help="the folder the library goes to")
    how = ap.add_mutually_exclusive_group()
    how.add_argument("--expect", action="store_true", help="the built file must be the one pin.json names")
    how.add_argument("--pin", action="store_true", help="write what was built into pin.json")
    a = ap.parse_args(argv)
    pin = load(PIN)
    need(re.fullmatch(r"\d+\.\d+", pin["version"]) and re.fullmatch(r"[0-9a-f]{32}", pin["build_id"]), "pin.json has no sound version and build id")
    data, made = build(pin)
    if a.pin:
        pin["file"].update(made)
        PIN.write_text(json.dumps(pin, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    elif a.expect:
        want = {k: pin["file"][k] for k in ("size", "sha256")}
        need(want == made, "the built file is not the one pin.json names:\n  built %s\n  pin   %s" % (made, want))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / LIB).write_bytes(data)
    print("%s %s: %d bytes, SHA-256 %s%s" % (LIB, pin["version"], made["size"], made["sha256"], ", as pinned" if a.expect else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
