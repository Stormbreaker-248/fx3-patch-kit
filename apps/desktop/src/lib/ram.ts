// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work.

// The two RAM patches this app really sends over USB, with no card and no loader: the FX3's battery warning patches
// (src-tauri/src/ram.rs, which says what each is made of; design battpct_fx3_v1 by Maximapple). The person picks one by its
// look, and either is removed completely. The steps are the core's own, in its order.

import { type LoaderCore, type LoaderOutcome, sessionRunner } from "@/lib/loader";
import type { RunStep, Status } from "@/stubs/types";

export type RamAction = "check" | "apply" | "putback";
export type RamStyle = "oem" | "custom";

export const RAM_NAME: Record<RamStyle, string> = {
  oem: "Battery Warning Patch - OEM Style",
  custom: "Battery Warning Patch - Custom Style",
};

const CHECKS: RunStep[] = [
  { id: "check", label: "Check the battery warning and display", detail: "writes nothing" },
  { id: "check playback", label: "Check the playback and menu display", detail: "writes nothing" },
  { id: "check oem", label: "Check the display's OEM look", detail: "writes nothing" },
  { id: "check custom", label: "Check the display's Custom look", detail: "writes nothing" },
];
const APPLY: RunStep[] = [
  { id: "apply", label: "Skip the warning, show the percentage", detail: "six places in memory, gone after a cold boot" },
  { id: "apply playback", label: "Show the percentage in playback and menus", detail: "15 places in memory, gone after a cold boot" },
];
const APPLY_OEM: RunStep = { id: "apply oem", label: "Put the percentage beside the battery in movie, playback and menus", detail: "14 places in memory, gone after a cold boot" };
const APPLY_CUSTOM: RunStep = { id: "apply custom", label: "Put the smaller number inside the battery", detail: "32 places in memory, gone after a cold boot" };
const OUT_OEM: RunStep = { id: "put back oem", label: "Take the OEM look out", detail: "nothing to do unless OEM Style is on" };
const OUT_CUSTOM: RunStep = { id: "put back custom", label: "Take the Custom look out", detail: "nothing to do unless Custom Style is on" };
const PUT_BACK: RunStep[] = [
  OUT_CUSTOM,
  OUT_OEM,
  { id: "put back playback", label: "Put the playback and menu display back" },
  { id: "put back", label: "Put the battery warning and display back" },
];

export const RAM_STEPS: Record<RamStyle, Record<RamAction, RunStep[]>> = {
  oem: { check: CHECKS, apply: [...CHECKS, OUT_CUSTOM, ...APPLY, APPLY_OEM], putback: PUT_BACK },
  custom: { check: CHECKS, apply: [...CHECKS, OUT_OEM, ...APPLY, APPLY_CUSTOM], putback: PUT_BACK },
};

export const ramTitle = (style: RamStyle, action: RamAction) => `${{ check: "Check", apply: "Apply", putback: "Remove" }[action]}: ${RAM_NAME[style]}`;

/** Both patches and their put back ran on an FX3 on 7.02 on 23 December 2026, in stills, movie and playback, and the owner of
    that camera set both to Works. */
export const RAM_STATUS: Record<RamStyle, Status> = { oem: "works", custom: "works" };

/** What a step's own confirmation shows: putting back restores stock, everything else has run on that camera. */
export const ramStepStatus = (action: RamAction, step: RunStep): Status => (action === "putback" || step.id.startsWith("put back") ? "putback" : "works");

/** The body and firmware the patches are for: the core refuses any other. */
export const ramPatchFor = (model: string, firmware: string) => model === "ILME-FX3" && firmware === "7.02";

export const ramRunner = (req: { action: RamAction; style: RamStyle; model: string; firmware: string }, core?: LoaderCore) =>
  sessionRunner((invoke, onEvent) => invoke<LoaderOutcome>("ram_run", { request: req, onEvent }), undefined, core);
