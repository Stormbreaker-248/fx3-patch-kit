# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""De-Squeeze menu recipe: the De-Squeeze Display item and its ratios in the camera's own menu.

The design's card records through the shared records recipe (catalogue/tools/records.py): every place in appFw.so is checked against the
camera's own file, its stock bytes read back from it. Two sources: on the A7 IV, A7C II, FX2, A7R V, ZV-E1 and ZV-E10 II the records are the USB
kits', imported with catalogue/tools/import_design.py; on the A7S III, A7CR and A6700 they are built here, by src/dsqmenu.py.

    python catalogue/features/desqueeze-menu/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "desqueeze-menu", "version": 1, "build": "bbb2097e6672d908ef34e41ea98a4166"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
