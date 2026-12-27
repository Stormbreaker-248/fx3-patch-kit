# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (FX3 Patch Kit, 2026-12-27), not in Arcane Lantern's catalogue. Based on Arcane Lantern's work: the shared records recipe.

"""Tweaks page recipe: the module's card records, as src/tweaksmenu.py builds them, through the shared records recipe
(catalogue/tools/records.py): every place is checked against the camera's own appFw.so, its stock bytes read back from it.

    python catalogue/features/tweaks-menu/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

# The build id is a local one (not issued by Arcane Lantern's maintainers).
RECIPE = {"feature": "tweaks-menu", "version": 1, "build": "02ad26c5fe1f45ef800df9b09750127c"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
