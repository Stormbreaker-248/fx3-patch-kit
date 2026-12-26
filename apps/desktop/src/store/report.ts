// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The one report being written. Any screen opens it (after a run, from a past session, from a screen that broke, or for
// feedback); the report window, shown once by the app shell, watches this store. Nothing here sends anything.

import { create } from "zustand";
import { currentCamera } from "@/lib/api";
import { catalogueNow, firmwareOf } from "@/lib/catalogue";
import type { Ended, ReportSource } from "@/lib/report";
import { START_CHOICE, startOfLog } from "@/lib/setup";
import { SITES } from "@/lib/sites";
import { useApp } from "@/store/app";
import { restartForReport } from "@/store/keptlog";
import { type ActiveRun, stepText } from "@/store/run";
import { runOutcomeText } from "@/lib/runText";

interface ReportStore {
  source: ReportSource | null;
  open: (src: ReportSource) => void;
  close: () => void;
}

export const useReport = create<ReportStore>()((set) => ({
  source: null,
  // Whatever screen opened it: when the camera's own log was read in this session, the report says what it said.
  open: (source) => set({ source: { ...source, restart: source.restart ?? restartForReport(source) } }),
  close: () => set({ source: null }),
}));

/** What every report says about the app that made it: the engine's version and the catalogue it was built with. */
export function madeWith(): Pick<ReportSource, "engine" | "catalogue"> {
  return { engine: useApp.getState().appInfo?.engine ?? undefined, catalogue: SITES?.content };
}

/** Feedback not tied to a run (Support, the command palette): the camera as the app has it now, if the person chose one. */
export function openFeedback(kind: ReportSource["kind"] = "idea") {
  useReport.getState().open({ kind, note: "", camera: currentCamera(), demo: false, ...madeWith() });
}

/** How a run ended, for a report: the app's own codes in the report's words. */
export function endedOf(run: ActiveRun): Ended {
  const r = run.result;
  if (!r) return "unfinished";
  if (r.ok) return "finished";
  if (r.code === "STOPPED") return "stopped";
  if (r.code === "NO_CAMERA" || r.code === "CAMERA_BETWEEN") return "lost";
  return "failed";
}

/** A report about a run that has ended: its camera, choice, steps, how it ended and its log. */
export function reportFromRun(run: ActiveRun, kind: ReportSource["kind"], result?: ReportSource["result"]): ReportSource {
  const r = run.result;
  const outcome = r
    ? runOutcomeText({ code: r.code, mode: run.mode, message: r.message, done: r.done, failedAt: r.failedAt, total: run.steps.length }).title
    : "not finished";
  // A status read that shows an installed loader's last start is a report of that start, from the card (lib/setup.ts).
  const cam = run.about.camera;
  const start = run.real && r?.ok && !run.about.route ? startOfLog(run.log, cam ? firmwareOf(catalogueNow(), cam.model, cam.firmware) : null) : null;
  return {
    kind,
    result,
    note: "",
    camera: run.about.camera,
    choice: start ? START_CHOICE : (run.about.choice ?? run.title),
    items: start ? start.items : run.about.items,
    route: start ? "card" : run.about.route,
    start: run.about.start,
    loader: start ? start.loader : run.about.loader,
    ...(start ? { seen: start.seen } : {}),
    probe: run.about.probe,
    session: run.session,
    ended: endedOf(run),
    date: run.date,
    ...madeWith(),
    run: {
      title: run.title,
      mode: run.mode,
      steps: run.steps.map(stepText),
      outcome,
      code: r?.code ?? "",
      done: r?.done ?? 0,
    },
    log: run.log,
    demo: !run.real,
  };
}
