# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local change (not in Arcane Lantern's catalogue): this feature's recipe, a copy of features/desqueeze-menu/recipe.py with its
# RECIPE changed. The design battpct_fx3_v1 is Maximapple's, from https://github.com/ArcaneLantern/fx3-open-gate-test/pull/34.

"""Third-party battery percentage recipe: battpct_fx3_v1's six guarded instruction writes in appFw.so, as card records.

The design's records, through the shared records recipe (catalogue/tools/records.py): every guard and every write's stock bytes
are read back from the camera's own appFw.so, and nothing is written unless all of them hold.

    python catalogue/features/third-party-battery/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

# The build id is a local one (not issued by Arcane Lantern's maintainers).
RECIPE = {"feature": "third-party-battery", "version": 1, "build": "736ac2c12e3d420bac355587c53becf1"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
