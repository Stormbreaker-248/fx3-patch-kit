# Bright Monitoring with the Focus Magnifier (`brightmag`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Keeps Bright Monitoring on when the Focus Magnifier opens, on 12 bodies: the A1, A1 II, A6700, A7 IV, A7C II, A7CR, A7R V, A7S III, A9 III,
FX2, ZV-E1 and ZV-E10 II. **Emulated only: no camera has run it yet.**

**How to use it:** For photos with manual focus. Switch Bright Monitoring on with its custom key, then open the Focus Magnifier: Bright Monitoring now stays on, where the camera used to switch it off. While the magnifier is open the Bright Monitoring key itself does nothing, as before: close the magnifier to switch it on or off. Movies are not touched: the camera has no Bright Monitoring there.

## How it works

The camera decides which settings can be on together with a rule engine (`exclusion::exclusion_manager` in `appFw.so`). It reads its rules
from tables. A rule asks for one state and has one table entry per value of that state; an entry names a block of actions, or is 0:
nothing to do. The engine runs after every change of a setting, counts how many rules bar each value, and moves a setting off a value that
is barred.

One rule asks for the magnifier's state. For two of its values, the magnifier open in a stills mode (set by hand, or by MF Assist), its
block bars the value "On" of Bright Monitoring. That is what switches it off. The feature changes these two entries and nothing else:

- On ten bodies they become 0. The Bright Monitoring key stays locked while the magnifier is open, because another rule locks it too.
- On the A6700 and the ZV-E10 II no other rule locks the key. There the two entries name a block of Sony's that locks the key alone.

| Camera | Rule | The two entries | They become |
|---|---|---|---|
| `ILCE-1/4.00` | `0x48d11a0` | `0x51dbf78`, `0x51dbf80` | 0: nothing to do |
| `ILCE-1M2/4.00` | `0x4e40a30` | `0x5834308`, `0x5834310` | 0: nothing to do |
| `ILCE-6700/2.00` | `0x45614f8` | `0x51cd708`, `0x51cd710` | `0x453fdf8`: locks the key |
| `ILCE-7CM2/2.01` | `0x52e68c0` | `0x5d2b798`, `0x5d2b7a0` | 0: nothing to do |
| `ILCE-7CR/2.01` | `0x52e68c0` | `0x5d2b798`, `0x5d2b7a0` | 0: nothing to do |
| `ILCE-7M4/6.02` | `0x520dba0` | `0x5b6ec18`, `0x5b6ec20` | 0: nothing to do |
| `ILCE-7RM5/4.00` | `0x51615a0` | `0x5aa3c38`, `0x5aa3c40` | 0: nothing to do |
| `ILCE-7SM3/5.01` | `0x5179d58` | `0x5b08cb0`, `0x5b08cb8` | 0: nothing to do |
| `ILCE-9M3/4.00` | `0x4aa1880` | `0x585af10`, `0x585af18` | 0: nothing to do |
| `ILME-FX2/1.01` | `0x509edd0` | `0x5f79840`, `0x5f79848` | 0: nothing to do |
| `ZV-E1/2.02` | `0x4c26c30` | `0x5ab96d0`, `0x5ab96d8` | 0: nothing to do |
| `ZV-E10M2/1.02` | `0x475ec08` | `0x5525fc8`, `0x5525fd0` | `0x47033e8`: locks the key |

`recipe.py` proves each address from the camera's own file: the names Sony gives its parameters and values, what is in the two blocks, that no
other rule about the magnifier bars "On", and that the file's relocations write these entries. `src/find_rule.py` finds them.

## The FX3, FX3A and FX30 need nothing

Their rules only lock the key while the magnifier is open. Nothing bars "On", so Bright Monitoring stays on already. In the emulation the
twelve bodies behave with the change as these three do without it. The FX6 has no such setting among its rules.

## What the first form did

The feature came as a change to a table of model features: `feature_manager::exclusive_focus_mag_during_bright_monitoring` from 1 to 0.
That is the right question, but the camera copies the answer into the rule engine once, when its application starts, long before a card or a
computer can change the table (read on the A7 IV: `0x24d1a94`, called from `0x252fa28`). In the emulation of the A7 IV's own engine that form
changes nothing: Bright Monitoring goes off as in stock. So since recipe version 3 the rule's entries are changed instead. The table is left
as Sony has it: the Bright Monitoring key's own handler reads it, and with 1 it leaves the magnifier open.

## Emulation

`src/emu_brightmag.py MODEL/FW --firmware DIR` runs the rule engine of the camera's own `appFw.so`, stock and with the feature's records
applied: Bright Monitoring first and then the magnifier, the other way round, switching it off again, each alone, for all four magnifier
steps, in a stills mode and in movies. On all 12 bodies:

- Bright Monitoring stays on, and goes off when it is switched off.
- The key is locked exactly when it is locked in stock.
- Over all parameters and values, only two things differ from stock: "On" is not barred, and what Bright Monitoring itself bars (the Live
  View Display setting) stays barred, because it is still on.
- In movies nothing differs.

If the change goes in while the magnifier is open, "On" stays barred until the camera is switched off and on: the engine takes back only what
the entry says at that moment. The start-up loader is done before anyone can open the magnifier; for a try from the computer, close it first.

**Not shown:** the screen itself. Nobody has seen the magnified picture with Bright Monitoring on, on these twelve cameras.

## Status

- **Not yet run on a camera.**
- The card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`). The whole emulation of
  the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one for this version is `test`.
- Records of 2026-12-23 are of the first form.

## Attribution

The feature, and the search for its table on every body, are by **Maximapple** (`GPL-3.0-only`; this repository's pull request 8). The change to
the rule's entries, the finder and the emulation are Arcane Lantern's.
