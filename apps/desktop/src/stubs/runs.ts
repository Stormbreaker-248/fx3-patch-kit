// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO: timed runs that look like the real thing (waiting for the camera, one USB session, step n of m) and send nothing.
// A demo run can also end badly, so the failure screens are seen and tested: Settings > Developer mode > Demo run outcome.

import { sleep } from "@/lib/utils";
import type { RunEvent, RunStep } from "./types";

/** `try`: the start-up loader started from the camera's RAM disk once (nothing goes to its storage). `read-log`: the log
 *  the camera's image processor keeps is read; nothing about such a run may tell the person to clear it. */
export type RunMode = "apply" | "dry-run" | "self-test" | "flash" | "try" | "install" | "verify" | "remove" | "read-log";

/** What a demo run does: finish, have one step refused, or never find the device. */
export type DemoOutcome = "ok" | "refuse" | "no-camera";

export interface RunOptions {
  steps: RunStep[];
  mode: RunMode;
  waitFor?: string;
  signal: AbortSignal;
  onEvent: (e: RunEvent) => void;
  outcome?: DemoOutcome;
  /** Time scale: 1 in the app, 0 in tests. */
  pace?: number;
}

const stamp = () => new Date().toTimeString().slice(0, 8);

/** The step a "refuse" demo run stops at: the middle one, so some steps are done before it. */
export const refusedStep = (count: number) => Math.floor(count / 2);

export async function simulateRun({ steps, mode, waitFor, signal, onEvent, outcome = "ok", pace = 1 }: RunOptions): Promise<void> {
  const log = (line: string) => onEvent({ kind: "log", line: `${stamp()}  ${line}` });
  const wait = (ms: number) => sleep(ms * pace);
  let done = 0;
  const stopped = () => {
    if (signal.aborted) {
      log("STOPPED: nothing more was sent.");
      onEvent({ kind: "done", ok: false, code: "STOPPED", message: "Stopped", done });
      return true;
    }
    return false;
  };

  log(`Demo ${mode}: nothing is sent to any device.`);
  if (mode === "dry-run" || mode === "self-test") {
    for (let i = 0; i < steps.length; i++) {
      if (stopped()) return;
      onEvent({ kind: "step", index: i, state: "running" });
      await wait(160);
      log(`${mode === "dry-run" ? "dry run" : "self-test"} ${String(i + 1).padStart(2)}/${steps.length}  ${steps[i].label}  … ok`);
      onEvent({ kind: "step", index: i, state: "done" });
      done = i + 1;
    }
    onEvent({ kind: "done", ok: true, code: "OK", message: `All ${steps.length} steps passed their ${mode}. Nothing was sent.`, done });
    return;
  }

  if (waitFor) {
    onEvent({ kind: "wait", message: waitFor });
    log(waitFor);
    for (let t = 0; t < 8; t++) {
      if (stopped()) return;
      await wait(150);
    }
    if (outcome === "no-camera") {
      log("No device answered. Nothing was sent.");
      onEvent({ kind: "done", ok: false, code: "NO_CAMERA", message: "No device was found. Nothing was sent.", done });
      return;
    }
    log("Found it. Opening one session.");
  }

  for (let i = 0; i < steps.length; i++) {
    if (stopped()) return;
    onEvent({ kind: "step", index: i, state: "running" });
    log(`Step ${i + 1} of ${steps.length}: ${steps[i].label}${steps[i].detail ? ` (${steps[i].detail})` : ""}`);
    await wait(380 + Math.random() * 320);
    if (stopped()) return;
    if (outcome === "refuse" && i === refusedStep(steps.length)) {
      log("  guard differs: this step was refused, nothing written by it");
      onEvent({ kind: "step", index: i, state: "failed" });
      onEvent({
        kind: "done",
        ok: false,
        code: "STEP_REFUSED",
        message: `Step ${i + 1} was refused: what it found is not what it expects. Nothing was written by that step.`,
        failedAt: i,
        done,
      });
      return;
    }
    log(`  guard ok · written · read back ok`);
    onEvent({ kind: "step", index: i, state: "done" });
    done = i + 1;
  }
  const text =
    mode === "apply"
      ? `ALL ${steps.length} STEPS ARE IN PLACE (RAM only: a cold boot returns the camera to stock).`
      : mode === "flash"
        ? "Flashed and verified. The Pico restarts into the patcher."
        : mode === "try"
          ? "The loader started in RAM. Read its report back in a minute; taking the battery out undoes the try."
          : mode === "install"
            ? "Installed and read back: every file matches."
            : mode === "remove"
              ? "Removed: the camera starts stock from now on."
              : mode === "read-log"
                ? "The image processor's log was read. Nothing was changed on the camera."
                : "Read back: the camera's report came back whole. Nothing was written.";
  log(text);
  onEvent({ kind: "done", ok: true, code: "OK", message: text, done });
}
