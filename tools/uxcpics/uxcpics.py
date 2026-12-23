#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work.
"""Lists and shows the pictures in a camera's own image_*.uxc files. Reads only; standard library only. See README.md here.

    uxcpics.py list <image_*.uxc ...> [--size 65x32]
    uxcpics.py sheet <out.png> <image_*.uxc ...> [--size 65x32] [--id 0x200434b ...] [--zoom 4]

The pictures are Sony's: never commit or share what this writes.
"""
import argparse
import os
import struct
import zlib

LENGTHS = [*range(3, 17), 32, 64]  # a copy's 4-bit length code
RECORD = struct.Struct("<HHIHHII")  # id, type, flags, width, height, size, offset from the record
PICTURE, PLAIN = 0x1A00, 0xC0000000
IDS = 0x2000000  # the application names picture 0x434b as 0x200434b
INDEX = range(0x1000, 0x70000, 4)  # where the picture records were found


def unpack(d, p):
    """One packed piece at p: (bytes, end). 0x0f: stored, 0xf0: LZ with a 4 KB window."""
    if d[p] == 0x0F:
        n = struct.unpack_from("<H", d, p + 2)[0]
        return bytes(d[p + 4 : p + 4 + n]), p + 4 + n
    if d[p] != 0xF0:
        raise ValueError("not a packed piece")
    out, p = bytearray(), p + 1
    while True:
        flags, p = d[p], p + 1
        for bit in range(8):
            if not flags >> bit & 1:
                out.append(d[p])
                p += 1
                continue
            a, c = d[p], d[p + 1]
            p += 2
            back = (a & 15) << 8 | c
            if not back:
                return bytes(out), p
            if back > len(out):
                raise ValueError("a copy from before the start")
            for _ in range(LENGTHS[a >> 4]):
                out.append(out[-back])


def records(d):
    """The picture records of a file, by id: (width, height, size, start)."""
    found = {}
    for o in INDEX:
        if o + RECORD.size > len(d):
            break
        i, kind, flags, w, h, size, off = RECORD.unpack_from(d, o)
        start = o + off
        if kind == PICTURE and flags == PLAIN and 0 < w < 1300 and 0 < h < 1000 and size > 8 and start + size <= len(d) and d[start + 4] in (0xF0, 0x0F):
            found.setdefault(i, (w, h, size, start))
    return found


def pixels(d, record):
    """Rows of (r, g, b, a), 0 to 15 each; None for a picture this does not understand."""
    w, h, size, start = record
    p, data = start + 4, b""
    try:
        while len(data) < 2 * w * h and p < start + size:
            piece, p = unpack(d, p)
            data += piece
    except (IndexError, ValueError, struct.error):
        return None
    if len(data) < 2 * w * h or len(data) % h:
        return None
    row = len(data) // h  # a row may be padded
    return [[(v >> 12, v >> 8 & 15, v >> 4 & 15, v & 15) for v in struct.unpack_from(f"<{w}H", data, y * row)] for y in range(h)]


def write_png(path, w, h, rgb):
    def chunk(t, b): return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3 : (y + 1) * w * 3]) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def sheet(path, pics, zoom, columns=8):
    """All pictures in one PNG on a grey-blue ground, in the order given."""
    cw, ch = (max(len(p[0]) for p in pics) + 4) * zoom, (max(len(p) for p in pics) + 4) * zoom
    w, h = cw * min(columns, len(pics)), ch * -(-len(pics) // columns)
    im = bytearray(b"\x50\x50\x70" * (w * h))
    for k, pic in enumerate(pics):
        left, top = k % columns * cw + 2 * zoom, k // columns * ch + 2 * zoom
        for y in range(len(pic) * zoom):
            for x in range(len(pic[0]) * zoom):
                *rgb, a = pic[y // zoom][x // zoom]
                t = ((top + y) * w + left + x) * 3
                for j, v in enumerate(rgb):
                    im[t + j] = (v * 17 * a + im[t + j] * (15 - a)) // 15
    write_png(path, w, h, im)


def main():
    ap = argparse.ArgumentParser(description="Lists and shows the pictures in image_*.uxc files (reads only).")
    sub = ap.add_subparsers(dest="do", required=True)
    for name in ("list", "sheet"):
        s = sub.add_parser(name)
        if name == "sheet":
            s.add_argument("out")
            s.add_argument("--zoom", type=int, default=4)
            s.add_argument("--id", type=lambda t: int(t, 16) & 0xFFFF, action="append")
        s.add_argument("files", nargs="+")
        s.add_argument("--size", type=lambda t: tuple(map(int, t.split("x"))))
    a = ap.parse_args()
    pics, seen, unread = [], set(), 0
    for path in a.files:
        with open(path, "rb") as f:
            d = f.read()
        for i, r in sorted(records(d).items()):
            if (a.size and r[:2] != a.size) or (a.do == "sheet" and a.id and i not in a.id):
                continue
            if a.do == "list":
                print(f"{IDS | i:#x} {r[0]}x{r[1]} {os.path.basename(path)}")
            elif i not in seen:
                p = pixels(d, r)
                unread += p is None
                if p:
                    seen.add(i)
                    pics.append(p)
                    print(f"{len(pics)}: {IDS | i:#x} {r[0]}x{r[1]} {os.path.basename(path)}")
    if a.do == "sheet":
        if not pics:
            raise SystemExit("no such picture")
        sheet(a.out, pics, a.zoom)
        print(f"{len(pics)} pictures in {a.out}, left to right, top to bottom; {unread} not understood")


if __name__ == "__main__":
    main()
