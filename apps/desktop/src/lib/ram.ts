// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work.

// The one RAM patch this app really sends over USB, with no card and no loader: the FX3's battery patch
// (src-tauri/src/ram.rs; design battpct_fx3_v1 by Maximapple). Version 2 goes on top of it and puts the number inside the
// battery (design battpct_inside_fx3_v1). The steps are the core's own, in its order.

import { type LoaderCore, type LoaderOutcome, sessionRunner } from "@/lib/loader";
import type { RunStep, Status } from "@/stubs/types";

export type RamAction = "check" | "apply" | "putback";

/** 1: the number beside the battery icon. 2: the number inside it. */
export type RamVersion = 1 | 2;

const CHECK: RunStep = { id: "check", label: "Check the camera's memory", detail: "writes nothing" };
const APPLY: RunStep = { id: "apply", label: "Write the battery patch", detail: "six places in memory, gone after a cold boot" };
const CHECK_2: RunStep = { id: "check 2", label: "Check the battery display's code", detail: "writes nothing" };
const APPLY_2: RunStep = { id: "apply 2", label: "Move the number into the battery", detail: "27 places in memory, gone after a cold boot" };

export const RAM_STEPS: Record<RamVersion, Record<RamAction, RunStep[]>> = {
  1: { check: [CHECK], apply: [CHECK, APPLY], putback: [{ id: "put back", label: "Put the stock bytes back" }] },
  2: { check: [CHECK_2], apply: [CHECK, APPLY, CHECK_2, APPLY_2], putback: [{ id: "put back 2", label: "Move the number beside the battery again", detail: "version 1 stays" }] },
};

export const RAM_TITLE: Record<RamVersion, Record<RamAction, string>> = {
  1: { check: "Check the battery patch", apply: "Apply the battery patch in RAM", putback: "Put the battery patch back" },
  2: { check: "Check battery patch version 2", apply: "Apply battery patch version 2 in RAM", putback: "Put battery patch version 2 back" },
};

/** Both versions' check and apply ran on an FX3 on 7.02 on 23 December 2026; put back has run in the emulator only. */
export const RAM_STATUS: Record<RamVersion, Status> = { 1: "works", 2: "works" };

/** What a step's own confirmation shows: putting back restores stock, any other step has its version's status. */
export const ramStepStatus = (action: RamAction, step: RunStep): Status => (action === "putback" ? "putback" : RAM_STATUS[step.id.endsWith(" 2") ? 2 : 1]);

/** The body and firmware the patch is for: the core refuses any other. */
export const ramPatchFor = (model: string, firmware: string) => model === "ILME-FX3" && firmware === "7.02";

export const ramRunner = (req: { action: RamAction; version: RamVersion; model: string; firmware: string }, core?: LoaderCore) =>
  sessionRunner((invoke, onEvent) => invoke<LoaderOutcome>("ram_run", { request: req, onEvent }), undefined, core);
