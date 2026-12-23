<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: https://github.com/ArcaneLantern -->

# uxcpics: the pictures of the camera's own interface

Based on Arcane Lantern's work (https://github.com/ArcaneLantern), GPL-3.0-only with the terms in NOTICE.

The camera's icons are in `/usr/share/app/image_*.uxc`. They are packed, not encrypted: no key is involved. This tool lists them and puts
them on one sheet, so that a patch can use a picture the camera already has instead of bringing its own. It reads files on the computer
only, and needs Python's standard library only. The files come from Sony's firmware update ([docs/FIRMWARE.md](../../docs/FIRMWARE.md)).

**The pictures are Sony's.** Neither they nor a sheet of them belongs in this repository, in an issue or in a pull request. Share the ids.

```
python uxcpics.py list  image_02_43.uxc --size 65x32
python uxcpics.py sheet battery.png image_00_43.uxc image_01_43.uxc image_02_43.uxc --size 65x32
python uxcpics.py sheet battery.png image_01_43.uxc --id 0x2003b1d --id 0x20037d9
```

Read so far from one body: ILME-FX3 7.02, the three `_43` files, 16,909 records. All 42 battery pictures named below unpack.
The other pictures were not all looked at, and other bodies were not tried.

## The file format, as far as it is known

Worked out from the FX3's files; the names are ours. All numbers are little-endian.

A picture record is 20 bytes, found on 4-byte steps in the first part of a file:

| Offset | Type | What it is |
|---|---|---|
| 0 | u16 | the picture's id, for example `0x434b` |
| 2 | u16 | `0x1a00` for a picture |
| 4 | u32 | `0xc0000000` for all pictures read here |
| 8, 10 | u16 | width, height |
| 12 | u32 | size of the packed data |
| 16 | u32 | where the data starts, counted from the record itself |

The camera application names the picture `0x2000000 | id`, so `0x434b` is `0x200434b` in `appFw.so`.

The data has 4 bytes in front, then one or more packed pieces until the picture is full:

- `0x0f`: stored. One byte is skipped, a u16 is the length, then the bytes.
- `0xf0`: LZ with a 4 KB window. A flag byte stands before each group of eight, lowest bit first. Bit 0: one byte as it is. Bit 1: two bytes
  `a`, `c`, a copy from `(a & 15) << 8 | c` bytes back. The length is `(a >> 4) + 3` for codes 0 to 13, 32 for 14 and 64 for 15. A distance of 0 ends the piece.

Unpacked, a pixel is a u16 with 4 bits each of red, green, blue and alpha, red highest. Rows may be padded: a row's length is the unpacked length divided by the height.

## How the ids were found

1. `appFw.so` keeps its C++ class names. `view_battery` is the widget of the battery display; its methods lead to its draw function.
2. That function takes the picture from a table at `0x2fc9060` (ILME-FX3 7.02): 5 sizes, 2 plug states, 6 levels, one u32 each. The ids are there.
3. The ids lead to the records above. Looking at the pictures says which one is which.
4. The widget was then run from the camera's own `appFw.so` in an emulator (`apps/desktop/src-tauri/ram/source/test_battpct_inside_fx3.py`)
   to see which size, place and picture each state gives.

The same way should work for another icon: find the widget by its class name, find its table, look the ids up here.

## The battery pictures of the ILME-FX3 7.02

Levels 1 to 5; level 0 is no picture (`0xffffffff`). Level 1 is the empty battery, orange and struck through.

| Size | Look | Plug | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|---|
| 0 | stills, 49x32, number beside it | no | `0x2000018` | `0x2000019` | `0x200001a` | `0x200001b` | `0x200001c` |
| 0 | | yes | `0x2002b16` | `0x2002b0e` | `0x2002b10` | `0x2002b12` | `0x2002b14` |
| 1 | small, 28x17, number beside it | no | `0x2003b19` | `0x2003b1a` | `0x2003b1b` | `0x2003b1c` | `0x2003b1d` |
| 1 | | yes | `0x20037da` | `0x20037d6` | `0x20037d7` | `0x20037d8` | `0x20037d9` |
| 2, 4 | movie, 65x32, number inside | no | `0x200435e` | `0x200434b` | `0x200434b` | `0x200434b` | `0x200434b` |
| 2, 4 | | yes | `0x2004342` | `0x2004350` | `0x200434f` | `0x200432e` | `0x2004353` |
| 3 | as 2, dimmed | no | `0x2004334` | `0x2004333` | `0x2004333` | `0x2004333` | `0x2004333` |
| 3 | | yes | `0x200433b` | `0x2004355` | `0x2004357` | `0x2004356` | `0x2004358` |

`0x200434b` is the empty wide frame. The file also has the wide battery with bars and without a plug, which this table never uses:
`0x200434a`, `0x200434d`, `0x200434c`, `0x2004349` (one to four bars), dimmed `0x2004332`, `0x2004331`, `0x2004330`, `0x200432f`.

What the two battery patches make of them: [ram/README.md](../../apps/desktop/src-tauri/ram/README.md).
