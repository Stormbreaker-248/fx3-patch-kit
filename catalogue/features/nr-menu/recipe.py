# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Noise Reduction and Roll Lock menu recipe: Noise Reduction and its four parts, and the Roll Lock, each On or Off, in the camera's own movie menu.

The module's card records, as src/nrmenu.py builds them, through the shared records recipe (catalogue/tools/records.py): every
place in appFw.so is checked against the camera's own file, its stock bytes read back from it. The coprocessor's places are in the
block's constants; nrmenu.py checks each against the body's own coprocessor program when it builds, and the block checks them again
in the camera before it writes.

    python catalogue/features/nr-menu/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "nr-menu", "version": 1, "build": "8ae525af5a794cc946568e49f0952ef6"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
