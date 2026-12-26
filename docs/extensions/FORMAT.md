# Extension format alext/1

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

An **extension** adds a change the Patch Kit doesn't ship: a look (a LUT), a display colour, a menu value, or a whole feature the kit has no support for, in code of its own. Anything that can be said as "these bytes, at this place, on this camera and firmware" is an extension, and that includes a block of new code and the pointer that leads the camera into it (section 3.5). It is a folder while you work on it and a single signed `.alext` file when you share it. The app (and `tools/alext`) turns it into **modules of the card bundle**: the same records `ALANTERN.BIN` already holds, with every option, table and placement worked out on the computer. The camera never sees the extension itself, only plain records it already knows how to check.

```
folder  --alext check-->  sound  --alext pack + sign-->  .alext  --app: add-->  library
library + your choices + camera  --RAM patches > Try extensions-->  ALANTERN.BIN as a try-out: the same records, applied once in RAM over USB (try it first)
library + your choices + cameras  --Card bundle > Build-->  ALANTERN.BIN (signed with your card key, applied at each start)
```

`tools/alext/alext.mjs` is the reference: where this page and the tool disagree, the tool is right and this page is a bug. The JSON schemas in [`schemas/`](../../schemas) give editors completion and hints.

> **Status:** the format, the checker and the builder are written and tested on the computer (`alext selftest`), and the builder's output, for both routes, is accepted by the loader's own card tools. The RAM try-out and the 1 MiB data slot need core API 3 or later of the start-up loader. Its version 1.8 (core API 4) has run on a camera and applied a try-out card that the app built from the catalogue (an A7 IV, 16 December 2026). No extension has run on a camera yet, and the app's Extensions and RAM patches screens are still demo screens.

## 1. The folder

| Path | Needed | What |
|---|---|---|
| `extension.json` | yes | the manifest (section 2) |
| `README.md` | yes | what it does, how every place was found, what ran where |
| `LICENSE` (or `LICENSE.md`, `LICENSE.txt`) | yes | the full text of the extension's licence |
| `targets/*.json` | yes, one per camera body and firmware | the records (section 3) |
| `resources/*` | when the targets use them | files such as a `.cube`; each one listed in the manifest with its SHA-256 |
| `src/*` | for code extensions | the source of every block of code the extension ships, with the build steps in the README, so others can read, check and rebuild the bytes. The checker warns (`W_SOURCE`) when a code extension has none |
| `tools/*` | no | scripts you used to make the resources or find the places. Kept so others can check and redo your work; never run by the app |

Nothing else goes into a package. Names use letters, digits, `.`, `_`, `-` and `/` between parts, no part starts with a dot, at most 8 levels and 200 characters. Limits: 1,024 files, 16 MiB a file, 64 MiB in all.

## 2. `extension.json`

```json
{
  "format": "alext/1",
  "id": "jane.warm-look",
  "name": "Warm look",
  "version": "1.0.0",
  "category": "look",
  "summary": "Warmer skin, softer highlights.",
  "authors": [{ "name": "Jane", "url": "https://example.org/jane" }],
  "licence": "GPL-3.0-only",
  "based_on": [],
  "class": "data",
  "when": ["session", "wake"],
  "routes": ["card", "ram"],
  "options": [],
  "resources": [{ "name": "look", "file": "resources/warm.cube", "type": "cube", "sha256": "…" }],
  "targets": [{ "model": "ILCE-7M4", "firmware": "6.02", "file": "targets/ILCE-7M4_6.02.json", "status": "test" }]
}
```

| Field | Rules |
|---|---|
| `format` | `"alext/1"` |
| `id` | Lower-case words joined by dots, at least two parts, at most 64 characters. The first part is **your** name, so ids never collide: `jane.warm-look`. `arcanelantern.*` is for Arcane Lantern's own releases: the tool accepts it only in a package signed with a listed release key (`RELEASE_KEYS` in `tools/alext/lib.mjs`), and a signature from any other key does not count. While none is listed, nothing can carry that name. `example.*` is for the examples here. |
| `name`, `summary` | 1–60 and 1–200 characters. Name a look by what it does. Don't use another company's product names (film stocks, other makers' picture styles) as a name or id. |
| `version` | `MAJOR.MINOR.PATCH`, each 0–255. Raise it with every change you share. On the card it becomes the module version `MAJOR×65536 + MINOR×256 + PATCH`. |
| `category` | `look`, `display`, `menu`, `recording`, `sensor` or `other`: where the app lists it. |
| `authors` | At least one `{ name, url? }`. |
| `licence` | An SPDX expression, e.g. `GPL-3.0-only`. |
| `based_on` | Every work this one is based on, ported from or copies from: `{ what, by, url?, licence, changes }`, each filled in. **Keep the entries you inherit** when you fork; `alext fork` adds the new one for you. A work based on GPL-3.0-only work stays GPL-3.0-only (the checker warns otherwise). |
| `class` | `data`: changes data only; on the card its modules may write only memory that isn't executable. `code`: places or starts code; trusted, not confined, so the app installs it in Developer mode only. |
| `when` | `["session"]`: applied at each battery start. `["session", "wake"]`: put back after each power-switch wake too. The power switch only puts the camera to sleep: the camera application keeps its memory, but **the coprocessor starts again with its own memory** when the camera wakes. So mark `wake` every extension that writes the coprocessor (the checker warns otherwise, `W_WAKE`); one that only writes the camera application needs no mark. After a wake the loader (version 1.6 and later) puts back the modules marked `wake` that it applied at the battery start, about 7 seconds after the switch-on, and **writes only the coprocessor then**: if a place of the camera application that such a module writes no longer holds the module's bytes, the module is not put back, nor the modules after it. A check that doesn't hold then (section 3.3) keeps its module out as at a start. |
| `routes` | Where it may go, one or both, each once (section 6.1). `card`: built into `ALANTERN.BIN`, applied by the start-up loader at each start. `ram`: the same records, applied once in RAM over USB, to try it before it goes on a card. List both unless one of them can't work for this extension, and say why in the README. |
| `requires` | Optional `{ app: "0.2.0", core_api: 2 }`: the lowest app version and loader core interface. |
| `conflicts`, `after` | Optional lists of other ids: never on one card with these; apply after these (when both are on the card). |
| `options` | Up to 32 settings the app shows as menus (section 4). |
| `resources` | `{ name, file, type, sha256 }`; `type` is `cube`, `bin` or `text`. `alext hash <folder>` fills in the SHA-256s. Every file under `resources/` is listed. |
| `targets` | 1–64 entries `{ model, firmware, file, status, evidence? }`. `model` is the camera's model name (`ILCE-7M4`), `firmware` the version it shows (`6.02`). `status`: `test` (built, not run on that camera), `emulated` (passed an emulator), `works` (ran on that camera; needs `evidence`: who, which camera and firmware, when, and what was seen). Never `works` without a run on a camera. |

## 3. Target files

One file per body and firmware. Places, stock bytes and slot needs differ between firmware versions, so a target is never shared between two versions.

```json
{
  "model": "ILCE-7M4",
  "firmware": "6.02",
  "version_txt": "30181_18.2026041801",
  "core_api_min": 1,
  "values": { "strength": { "soft": "40", "full": "80" } },
  "allocs": [{ "name": "table", "slot": "data", "bytes": 14739 }],
  "modules": [{ "name": "warm_look", "if": { "option": "enable", "is": true }, "ops": [ … ] }]
}
```

| Field | Rules |
|---|---|
| `model`, `firmware` | The same as the manifest's entry. |
| `version_txt` | The camera's `/version.txt`, exactly: the card names firmware this way. |
| `core_api_min` | Optional, default 1. The builder raises it to 2 when a module uses `when`, and to 3 when the card's blocks need more of a slot than the older cores lend (section 3.4) or the bundle is a RAM try-out (section 6.1), and to 4 when a module has a record in the `cp` or `avcam` space or a `check` (section 3.3). A camera whose loader is older applies nothing from that card (it answers "no file"). |
| `values` | Bytes for each option value on this camera: option id → choice id (or `on` / `off` for a switch) → hex. Every value of an option that a record uses must be here. |
| `allocs` | Blocks the extension needs in the loader's **slots**: memory the loader lends inside the camera application. `{ name, slot: data | code, bytes, align? }` (align: a power of two up to 4,096, default 16). The builder places every extension's blocks one after another, so offsets are never written by hand. The `code` slot is for code extensions only. The slots are small and shared: section 3.4. |
| `modules` | 1 or more `{ name, kind?, if?, ops, write_set? }`. The name (1–23 of `A-Z a-z 0-9 . _ -`) is the module's name on the card and must be unique on a card, so start it with something of your own. `kind` defaults to `patchset` (data) or `app-code` (code). `if` leaves the whole module out for some option values. `write_set` adds rows for writes through a register (section 3.3). |

### 3.1 Places

Every record but `wait` names a place:

| Field | Meaning |
|---|---|
| `space` | `app`: the camera application's memory. `avcam`, `vcd`, `cp`: the image engine, the codec and the coprocessor. Spaces other than `app` exist only where a body's loader core allows them (the checker warns). From core API 4 the loader knows `cp` (guards, and writes inside the windows compiled into it) and `avcam` (guards only); the builder then asks for core API 4. |
| `file` | In `app`: a file the application maps (`appFw.so`, `libmpr.so`, …). The address is the one **the file's own ELF headers** give the place, as a disassembler shows it with the file loaded at its own base. The loader checks that the mapping is that file, at that offset. |
| `alloc` | In `app`, instead of `file`: one of the target's blocks; the address is then an offset inside it. The slot files `.data` and `.code` are only reached this way. |
| `reg` | Outside `app` only: the address is an offset from a register set by an earlier `resolve`. |
| `addr` | `0x` and 1–16 lower-case hex digits. |

### 3.2 Bytes

Wherever a record takes bytes (`bytes`, `old`, `new`, `blob`) it accepts one of:

- **hex**: `"e8262bff"` (lower case, whole bytes);
- **an option's bytes**: `{ "option": "colour" }`: this target's `values` entry for the chosen value;
- **a resource**: `{ "resource": "look", "transform": "cube", "params": { … }, "from": 0, "len": 4096 }`: the resource through a transform (section 5), optionally a slice. A setting can follow an option: `"mix": { "option": "strength", "map": { "soft": 0.5, "full": 1 } }`.

### 3.3 Records

Each record is one of the card's own records. The camera does exactly what the right-hand column says, and nothing an extension writes can make it do more.

| `op` | Fields | On the camera |
|---|---|---|
| `when` | place (a mapped file in `app`), `bytes` (≤ 64), `choice?` | If these bytes aren't there, the **whole module is skipped** and the card goes on. `when` records come first in a module. Modules of one extension with the same `choice` name are alternatives (e.g. NTSC / PAL): their first `when` reads the same place with different bytes, so at most one applies, and they may write the same places. Needs core API 2. |
| `guard` | place, `bytes` | These bytes must be there, or the module isn't applied. Put one on stock bytes near every change, so another firmware is refused before anything is written. |
| `write` | place, `old`, `new` | If the place holds `new`, nothing to do. If it holds `old`, write `new` and read it back. Anything else: stop and undo the module. Long writes are split into 4,096-byte records. `old` may be left out only in an alloc (it is then zeros). |
| `ptr` | place in `app`, `old`, `new`, `check?` | An 8-byte pointer. Each value is `{ off }`, `{ file, off }` (a mapped file's place) or `{ alloc, off }`: where that is in memory plus `off`, so the card holds no run-time address. With `check: true` nothing is written: the pointer must already hold `new` (a module that needs what an earlier one placed). |
| `tree` | place (a mapped file in `app`), `key`, `old`, `new` | A 32-bit value in one of the maps the application builds at start-up, found by walking the map as the application does. |
| `resolve` | place outside `app`, `reg` (0–7), `offsets` (≤ 4) | Register := address, then up to four times: register := the 32-bit word at it, plus the next offset. For memory reached through pointers. |
| `load` | place outside `app`, `blob` | Copies the blob to the place (the codec's program area). Code extensions only. |
| `wait` | `ms` (1–1,000) | Waits. |
| `check` | `space` (`cp` only), `check` (a name), `bytes` (4–256, in 32-bit words) | Runs a check that is compiled into the loader, on the data given. It names no place and writes nothing. If it doesn't hold, the module isn't applied, as with a guard that doesn't hold. One check exists, `dmm_units_free`: no unit of the listed keys belongs to a division of the coprocessor's memory manager that is still in force (the camera hasn't been in movie mode since the cold boot). Its data is 32-bit words: the pointer to the workspace, the pointer to the unit objects, the objects' offset in the workspace, their count, the size of one, the number of keys, then 1 to 16 keys. Needs core API 4. |

Any record (but `when`) may carry `"if": { "option": id, "is" | "not" | "in": value }`; the builder leaves it out when the condition doesn't hold.

**Large tables.** A `write` must state the stock bytes it replaces. For a large table, don't ship the camera's own table: put the new one in an **alloc** (its `old` is zeros) and swap the **pointer** that leads to the stock table. Only the pointer's 8-byte old value is then needed. See `extensions/examples/example.slide-look`. A table larger than the data slot can't go this way: see the end of section 3.4.

### 3.4 Slots

The start-up loader makes two blocks of memory inside the camera application when it starts, and lends them to the card's modules:

| Slot | Memory | For |
|---|---|---|
| `data` | read and write, not executable | tables, an extension's state |
| `code` | read and execute | blocks of code, code extensions only |

Their sizes are the loader core's own, the same on every body that has a loader, and depend on the loader's core interface. They are kept in [`catalogue/platform/core_api.json`](../../catalogue/platform/core_api.json), which the loader's build checks against the loader's source; a body has a loader when the catalogue holds a `platform.json` for it. `alext slots` prints the list:

| Body | Firmware | `/version.txt` | Loader | `code` | `data` |
|---|---|---|---|---|---|
| ILCE-7M4 | 6.02 | `30181_18.2026041801` | core API 1–2 | 65,536 bytes (64 KiB) | 16,384 bytes (16 KiB) |
| ILCE-7M4 | 6.02 | `30181_18.2026041801` | core API 3 | 65,536 bytes (64 KiB) | 1,048,576 bytes (1 MiB) |
| ILCE-7M4 | 6.02 | `30181_18.2026041801` | core API 4 and newer | 61,440 bytes (60 KiB) | 1,044,480 bytes (1 MiB less 4 KiB) |

A newer core may lend less: from core API 4 the loader keeps the last 4 KiB of each slot for its own coprocessor writer. A card therefore asks for the **oldest core whose slots, and every newer core's, hold its blocks**: `alext build` raises the camera's `core_api_min` to 3 when the blocks need more than 16 KiB of data, and says why, and it refuses blocks that the newest core doesn't hold (`E_SLOT`), because a camera may carry that one. A camera whose loader is older answers "no file" for it, so nothing is half applied. Other bodies have no loader yet, so their slots are unknown and `alext build` refuses them (`E_SLOT`). For an experiment on the computer, `--slots code=N,data=N` stands in (and raises nothing).

**The slots are shared** by every module on one card for that camera: the kit's own modules first, then the extensions in order. On the A7 IV the kit's De-Squeeze Display menu takes 4 KiB of code and 4 KiB of data, which leaves 56 KiB of code, and 12 KiB of data on a card that asks for core API 1–2 or 1,016 KiB on one that asks for core API 3 or newer. A card with every feature of the kit asks for core API 3 there and takes 36 KiB of code and 64 KiB of data, which leaves 24 KiB of code and 956 KiB of data. The app knows what each kit module takes; on the command line say it with `--kit-uses code=N,data=N`. `alext build` prints each slot's use and refuses a card that doesn't fit the newest core's slots.

**What fits.** A 3D table is grid³ entries × 3 values:

| Grid | 8-bit | 16-bit | In the A7 IV's data slot |
|---|---|---|---|
| 16 points | 12,288 bytes | 24,576 bytes | 8-bit: any core, even beside the kit's menu; 16-bit: core API 3 |
| 17 points | 14,739 bytes | 29,478 bytes | 8-bit: any core on a card without the kit's menu, core API 3 beside it; 16-bit: core API 3 |
| 33 points | 107,811 bytes | 215,622 bytes | core API 3 |
| 65 points | 823,875 bytes | 1,647,750 bytes | 8-bit: core API 3; 16-bit: no |

A table that doesn't fit the data slot needs a **code extension** (section 3.5) that makes the table in memory it asks the application for, at run time, from data it carries in its own block (a smaller table to interpolate up, curve points, a matrix) or by computing it, and then points the camera at it.

### 3.5 Code extensions: a feature the camera doesn't have

When the camera has nothing to change (no setting that takes a new table, no menu that offers a value), a **code extension** brings its own: a block of aarch64 code in the code slot, entered through a pointer the application already calls through. It is still written as records, so the loader checks the stock bytes and places everything before the camera can enter the code. The code itself then runs inside the camera application with nothing confining it: it can do anything the application can. That is why the app takes code extensions in Developer mode only, whoever signed them, and why their source must be in the package.

`alext new --kind code` writes the pattern the kit's own menu blocks use. The block is position-independent, and everything it needs from the camera reaches it through **link words** that `ptr` records fill in:

| In the block | Holds | Filled in by |
|---|---|---|
| +0x00 | `b entry` | the block's bytes (a `write` into the code alloc) |
| +0x08 | where `appFw.so` is | `ptr`, old `{ off: 0 }`, new `{ file: "appFw.so", off: 0 }` |
| +0x10 | the extension's data page | `ptr`, old `{ off: 0 }`, new `{ alloc: "state", off: 0 }` |
| +0x18 | the function the hook replaces | `ptr`, old `{ off: 0 }`, new `{ file: "appFw.so", off: <its place> }` |
| +0x20 | the entry | the **hook**: a `ptr` at a place in `appFw.so` the application calls through, old = the function it held, new `{ alloc: "block", off: "0x20" }` |

Rules:

- **The hook is the module's last record.** Every byte and link word is in place before the camera can enter the code. The hooked place is a pointer the application calls through (a table of functions, a callback), and its `old` is the stock pointer, so a wrong firmware is refused there.
- **Never depend on where the block is.** The loader chooses the address on the camera. Reach everything through link words; another function to call (the application's memory allocator, say) or another table to read is one more `.quad` and one more `ptr`.
- **Go on to the replaced function**, with its arguments kept, unless replacing it is the point (the template's last three instructions do this).
- **Data lives in the block or the data slot**, both covered by the card's signature. Code that reads a file from the card at run time reads something no signature covers, and must check it.
- **Ship the source** in `src/`, the bytes as a `bin` resource with its SHA-256, and the build steps in the README.
- Code runs on the camera application's processor, beside everything else the camera does. It can set up, fill and switch what the camera's hardware does (an image-engine table the menus never use, a mode, a menu item of its own), but it is far too slow to work on every video frame itself.

## 4. Options

```json
{ "id": "colour", "label": "Frame colour", "help": "…", "type": "choice", "default": "amber",
  "choices": [{ "id": "red", "label": "Red (the camera's own)" }, { "id": "amber", "label": "Amber" }] }
```

`type` is `choice` (2–32 choices, `default` = a choice id) or `switch` (`default` true / false). Ids are lower-case letters, digits and `-`. The app draws them as menus; options never take free numbers, so every value a camera can get has been listed, checked and built by the author. An option acts through `values` (bytes per value), `if` (records or modules left out), and transform settings.

## 5. Transforms

A transform turns a resource into bytes on the computer, at build time. Each is a pure function of the file and its settings.

| Transform | Takes | Settings |
|---|---|---|
| `bytes` | any resource | none: the file as it is |
| `cube` | a 3D `.cube` | `grid` (points per side, 2–65, default 33; the LUT is resampled by trilinear interpolation if its size differs), `bits` (8, 10, 12, 14 or 16), `pack` (`u8`, `u16le`, `u16be`, `u32le`), `order` (`rgb` or `bgr` within an entry), `fastest` (`r` or `b`: which input changes fastest from entry to entry), `mix` (0–1: blend with no change). Output: grid³ entries × 3 values, scaled to `bits` and rounded. `DOMAIN_MIN` / `DOMAIN_MAX` and `LUT_3D_INPUT_RANGE` are honoured; 1D files are refused. |
| `wasm` | | Reserved: a sandboxed WebAssembly transform is planned, not in alext/1. |

When a camera's table doesn't fit these settings (a header, padding, another layout), make the bytes with your own script in `tools/`, ship them as a `bin` resource with `bytes`, and ask for a new built-in transform.

## 6. Into `ALANTERN.BIN`

`alext build` (and later the app's Card bundle > Build) takes the chosen extensions, their option values and up to 16 cameras, and gives the **bundle source**: the form the card builder signs. For each camera it:

1. orders the extensions (the user's order, moved only where `after` asks) and refuses `conflicts`;
2. takes the target for that model and firmware (an extension without one is left out of that camera's part, with a warning);
3. places every alloc in its slot, in order and aligned, after what the kit's own modules take, within the body's slot sizes (section 3.4);
4. works in option values, `if`s and transforms; splits long guards and writes into 4,096-byte records; turns allocs into the slot files and offsets; numbers each extension's choice groups;
5. refuses two modules that change the same bytes (unless they are alternatives of one choice), a module name used twice, and anything over the card's limits.

| Card limit | |
|---|---|
| Cameras | 16 |
| Modules (all cameras) | 64 |
| Mapped file names | 64 |
| Records in a module | 65,536 |
| Bytes in one guard or write record | 4,096 (longer ones are split) |
| `when` bytes | 64 |
| `check` data | 256 bytes |
| Wait | 1,000 ms |
| File | 16 MiB |

The bundle source leaves `sequence` and `made_utc` at 0; signing sets them. The card is then signed with **your card key**, the one your camera's loader was installed with: that signature, not the extension's, is what the camera checks.

### 6.1 Routes: try it in RAM, then put it on the card

| Route | `alext build` | On the camera |
|---|---|---|
| `card` (the default) | `--route card` | `ALANTERN.BIN` on the card; the installed start-up loader checks and applies it at each start, until you take it off the card |
| `ram` | `--route ram` | a **try-out**: the app signs it with your card key and writes it to the card as `ALANTERN.BIN` (it keeps the card's own `ALANTERN.BIN`, if there is one, to put back afterwards), then its RAM patches screen starts the **RAM-only loader** over USB, the way the kit's RAM patches are applied. That loader checks the try-out and applies it once. Nothing is installed or written to the camera's flash, the camera needs no loader installed, and a battery pull takes it back to stock |

Both routes build the **same modules and records, byte for byte**, and the camera checks them the same way, so what you try in RAM is what goes on the card. Two things differ in the bundle's header: a try-out carries the **try-out flag** and asks for core API 3 (the core that knows the flag). A build for a route the extension doesn't list in `routes` is refused (`E_ROUTE`).

How a try-out stays a try-out:

- **Both loaders read one file, `ALANTERN.BIN`, and nothing else on the card.** The installed start-up loader never applies a try-out: it answers "no file" for a bundle with the try-out flag. So a try is never applied again at a later start, even if you leave it on the card; put your own `ALANTERN.BIN` back when you're done (the app does this for you).
- **The RAM-only loader applies whatever `ALANTERN.BIN` holds**, a try-out or an ordinary card bundle, once per battery start: take the battery out for 10 seconds before the next try. With an ordinary card bundle, that is how you try the start-up loader itself before installing it: the same file, the same checks, the same writes, all in RAM.
- **It holds no key of its own.** The app writes **your card key** (its public half) into the RAM-only loader before it sends it, so it accepts what you signed and nothing else. One with no key starts nothing.
- **With the start-up loader installed too**, the RAM-only loader waits until the installed loader's own start is over, then applies the try-out beside what the card applied, in the same slots. A try-out that changes the same bytes as a module on the card is refused there ("not applied": the place holds other bytes), so try with the card you mean to use. While a RAM try runs, the installed loader applies nothing at a start, and the start-up loader can't be installed in the battery start of a try.

The order for anything new: the checker, then an emulator where one exists for that body, then RAM, then the card. Cold boot before each try.

## 7. Packing and signing

`alext pack` writes `<id>-<version>.alext`: a ZIP of the files in section 1, sorted, with no times, owners or comments, so the same folder always packs to the same bytes. Readers refuse a package with anything else: a comment, ZIP64, encryption, links, a name twice, a path that leaves the folder or starts with a dot, entries that share bytes, a wrong size or CRC, or more than the limits.

`alext sign` adds a file `SIGNATURE`:

```json
{ "format": "alext-sig/1", "key": "<Ed25519 public key, 64 hex>", "signature": "<128 hex>" }
```

The signature is Ed25519 over the 16 bytes `4e 89 68 00 7d 92 bf 63 b1 a9 6c 95 df 44 fc 35` (fixed by this format) followed by the SHA-256 of the **listing**: one line per file except `SIGNATURE`, sorted by name as UTF-8 bytes, each `<sha256 hex> <size in bytes> <path>\n`. It covers the files, not the ZIP bytes, so a package re-zipped by another tool still verifies.

**Test vector** for other implementations (also in `alext selftest`). Files: `extension.json` = the 3 bytes `{}` and a newline; `resources/a.bin` = the 4 bytes `00 01 02 03`. Key: the RFC 8032 section 7.1 TEST 1 secret key `9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60`.

```text
listing   ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356 3 extension.json\n
          054edec1d0211f624fed0cbca9d4f9400b0e491c43742af2c5b0abebf0c990d8 4 resources/a.bin\n
message   4e8968007d92bf63b1a96c95df44fc35 4a848ef2a8283039e025d333b8fed481abb5cadf6f1e8d7b18cf5f10fccd50b4
key       d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a
signature dac7379e85d39748083c836fd2e5e46aa131abc183270b650e43f080a94c79d71f472470c98686a10adb2e1dd2f80f8ac15f15b21eb5f01ca1b7fba11595710c
```

## 8. Trust in the app

| The package is | The app |
|---|---|
| signed by the Arcane Lantern release key (`arcanelantern.*`) | installs it |
| signed by a key in your trusted keys | installs it |
| signed by another key | shows the key and installs it only after you trust that key |
| not signed | installs it in Developer mode only |
| a code extension | installs it in Developer mode only, whoever signed it |

Before it installs anything, the app shows the checker's answers, the targets and their status, what each module changes, the credit and the licence. Warnings are never hidden.

## 9. The checker's answers

`E_` answers refuse the extension; `W_` answers are shown with it.

| Answer | Meaning |
|---|---|
| `E_PACKAGE` | Not a sound `.alext` file |
| `E_PATH` | A file name isn't allowed |
| `E_FILES` | A file is missing, isn't listed, or isn't one an extension holds |
| `E_MANIFEST` | `extension.json` has a missing, unknown or wrong field |
| `E_FORMAT` | Made for another format version |
| `E_ID` | The id isn't allowed (its form, or `arcanelantern.*` without a release key's signature) |
| `E_VERSION` | The version isn't `MAJOR.MINOR.PATCH` (0–255 each) |
| `E_CREDIT` | Authors, licence or a `based_on` entry is missing or wrong |
| `E_HASH` | A resource doesn't match its SHA-256 |
| `E_TARGET` | A target file is missing, damaged or disagrees with the manifest |
| `E_OPTION` | An option or one of its values is wrong or missing |
| `E_OP` | A record is wrong |
| `E_SPACE` | A space, mapped file or alloc is wrong |
| `E_CLASS` | Not allowed in a data extension (`load`, the code slot, a code kind) |
| `E_TRANSFORM` | A transform is unknown or its settings are wrong |
| `E_NAME` | A module name isn't allowed or is used twice |
| `E_LIMIT` | Over a limit |
| `E_STATUS` | `works` without evidence |
| `E_SLOT` | The allocs don't fit the body's slots (beside the kit's own modules), or its slot sizes aren't known |
| `E_ROUTE` | Built for a route (`card` or `ram`) the extension doesn't list |
| `E_CONFLICT` | Two extensions change the same place, or one excludes the other |
| `E_ORDER` | The `after` rules go round in a circle |
| `E_SIGNATURE` | The signature is damaged or doesn't match |
| `W_CODE` | A code extension |
| `W_SOURCE` | A code extension without the source of its code in `src/` |
| `W_SPACE` | Writes outside the `app` space |
| `W_STATUS` | Not run on a camera yet |
| `W_GUARD` | A module changes memory without a guard or `when` |
| `W_REGISTER` | Writes through a register |
| `W_WAKE` | Writes the coprocessor but isn't marked `wake`: its change is gone after the power switch until the next battery start |
| `W_LICENCE` | The licence differs from the work it's based on |
| `W_TODO` | A text still says TODO |
| `W_UNLISTED` | Files in the folder a package leaves out |
| `W_TARGET` | No target for a camera on the card |
| `W_UNSIGNED` | Not signed |

## 10. Not in alext/1 yet

- **Slot sizes for more bodies**, as each gets its loader.
- **WebAssembly transforms**, for table layouts the built-in transforms don't cover.
- **Hashed stock bytes**: a `write` whose `old` is given as a SHA-256, for changes to large stock tables where a pointer swap isn't possible. This needs a new record in the card format.
- **The catalogue listing**: extensions offered through Updates next to the built-in features.
