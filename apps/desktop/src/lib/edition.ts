// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Which build this is. One codebase, two builds: the full app (every screen) and the Setup edition (one page,
// pages/SetupPage.tsx, with the start-up loader's three steps: no demo screen). `vite --mode setup` reads .env.setup,
// which sets VITE_EDITION.

import { VERSION } from "@/build";

export type Edition = "full" | "setup";

export const EDITION: Edition = import.meta.env.VITE_EDITION === "setup" ? "setup" : "full";

/** The product's name in this build: the window title, the page title and About. */
export const PRODUCT_NAME = EDITION === "setup" ? "FX3 Patch Kit Setup Test" : "FX3 Patch Kit Test"; // local change (NOTICE term 4)

/** The window's and the page's title: the product and its version (the owner's rule: launchers show their version). */
export const TITLE = `${PRODUCT_NAME} ${VERSION}`;
