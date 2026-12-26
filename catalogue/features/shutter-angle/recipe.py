# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Shutter angle recipe: C1 switches the shutter between speed and angle in movie mode.

The routine is Maximapple's shutterangle3 with changes of ours (src/shutter.S). src/build_shutter.py checks its places in the camera's own file, assembles it
and writes the inputs; the shared records recipe (catalogue/tools/records.py) reads every guard's bytes and every write's stock bytes back from that file.

    python catalogue/features/shutter-angle/src/build_shutter.py MODEL/FIRMWARE --firmware DIR --build ID --out inputs.json
    python catalogue/features/shutter-angle/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "shutter-angle", "version": 1, "build": "dcd973929b0119bdafa17714287354bf"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
