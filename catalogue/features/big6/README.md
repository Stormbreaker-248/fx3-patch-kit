# Big 6 Home Screen on a movie custom key

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

The FX2 has a HOME function that a custom key can open: Sony's Big 6 Home Screen (screen 6), with its six large tiles. The other bodies already have the screen and the HOME function in their firmware, but their custom-key lists never offer it. This change makes the movie custom keys offer HOME. Sony's own rules still keep it off in stills and in Direct Rec.

**How to use it:** In the camera's custom key settings for movie, the list of functions now offers HOME. Give it to a key: in movie mode that key opens the Big 6 Home Screen. Sony's own rules keep it off in stills and in Direct Rec.

## What it changes

Sony's custom-key table has one item per function. Each item holds its data index (the menu leaf's number), followed by one column of 14 key-type bytes for each product. The HOME item's bytes are on only in the FX2's column, and only for key type 0x13. The change sets three bytes in the body's own column, for the movie key types 0xe, 0xf and 0x13 (at item + 4 + column × 14 + 6, 7 and 11), from 0 to 1. Nothing else is written.

## How the places are found

For each body and firmware, the places come from a scan of that firmware's own `appFw.so`:

- **The body's column:** the product column the menu uses for this body's class. The recipe re-reads the menu's own lookup in the code: the class's index, then a table of values, then a table of columns. The column must follow from the class. The class itself, meaning which product this camera is, comes from the scan. The camera sets the index at start-up from its model, so `appFw.so` alone can't show it. The custom-key table can't tell the columns apart either: most columns pass every other check.
- **The HOME leaf:** the leaf whose help text says it shows the Home screen.
- **The custom-key item:** the item whose data index is that leaf's number, with custom-key items on both sides.
- **Sony's Home opener:** the function that builds screen 6, the leaf's no-screen value, a shooting-screen id and the Home-state model id, found in its handler-table slot.

The scan's answers are the `inputs` in each camera's `big6.json`. [`recipe.py`](recipe.py) reads every one of them again in the camera's own file and refuses before writing anything if one is not as stated. Its docstring lists each check.

## Records

Records go guards first, then writes:

- **Guards:** the file's first 16 bytes and the data indexes around HOME's item, plus the group header where the inputs give it. For the A7 IV's first design (`table` guards), the table's tab count is guarded as well.
- **Writes:** the three key-type bytes.

These are the records the kits' own libraries apply. They are checked against each kit's library tables.

## What has run

That the HOME key press reaches Sony's opener is read from the code, not emulated. It has since been seen working on a camera, over the USB kit, on all five bodies here: A7 IV, A7S III, A7R V, A7C II and A7CR (the run records in each camera's `runs/`).

- **A7S III and A7R V:** the opener is the A7 IV's code, byte for byte.
- **A7C II and A7CR:** the opener is a recompile with the same constants. Their Home Screen also lacks the two frame-rate guide texts.

## The key's setting is kept

The change itself is in memory only, and a cold boot takes HOME off the key lists. The custom key the user sets to HOME is the camera's own setting, though, and the camera keeps it. After a cold boot that key still opens the Big 6 Home Screen, without the change applied again. The Custom Key menu may then show the key's setting as blank, because HOME is not in its list. To stop it, set the key to another function. Nothing here writes that setting: the user chooses it in Sony's menu.

## Bodies

`catalogue.py matrix` lists every body and how far it has got. The scan also found the following, outside this recipe:

- **Already offered (no change needed):** FX2, FX3 and FX30 have HOME in their own column. The FX6 has its own Big 6 screen.
- **More work needed:** ZV-E1 and A1 II have no opener or Home state, only a screen skeleton.
- **Not present:** A9 III, ZV-E10 II, A1 and A6700.
- **A7 V:** reads its key template once at start-up, so these three bytes do not work there. It needs a different method, which is not in this recipe.
