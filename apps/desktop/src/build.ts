// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

/** Product name, shown in the window title and the About screen. */
// Local change: a modified version may not carry the name Arcane Lantern (NOTICE term 4).
export const PRODUCT = "FX3 Patch Kit Test";

/** App version; the same value is in package.json, Cargo.toml and tauri.conf.json. */
export const VERSION = "0.3.2";

/**
 * The interface's build id. The core carries the same id (`src-tauri/src/build_id.rs`); the window warns when they differ and
 * `npm run check` fails when the two files disagree. Change both together, never one.
 */
export const BUILD_ID = "aa828d2cefa149105150be4f28ba5879";

export const HOME_URL = "https://github.com/ArcaneLantern";
export const REPO_URL = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit";
/** Where people can support the project if they wish: only ever opened when the person clicks it. */
export const SUPPORT_URL = "https://ko-fi.com/arcanelantern";
export const COPYRIGHT = "Copyright (C) 2026 Arcane Lantern";
