// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The core's build id. The interface carries the same id in `src/build.ts`; the window shows a warning when the two differ,
//! and `npm run check` fails when the two files disagree. Change both together, never one.

pub const BUILD_ID: &str = "eaa4c99bd847d094d65ec68f81a60356";
