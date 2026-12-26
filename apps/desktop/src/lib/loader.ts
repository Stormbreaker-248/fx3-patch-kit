// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

// The start-up loader's jobs as the screens run them: their steps (the libraries the core sends, in order, one service
// session each: src-tauri/src/loader.rs), what the status library's report says, and the runner that calls the core.

import { Channel, invoke as tauriInvoke } from "@tauri-apps/api/core";
import { restartAnswer, restartFacts, type RestartReading } from "@/lib/keptlog";
import type { TryVerdict } from "@/lib/setup";
import type { RunMode } from "@/stubs/runs";
import type { RunCode, RunEvent, RunStep } from "@/stubs/types";

/** A loader job: the core's five, the read-back of a RAM-only try's report, and "Why did the camera restart?", which is no
 *  part of the loader but runs the same way (src-tauri/src/keptlog.rs). */
export type LoaderJob = "status" | "probe" | "try" | "install" | "remove" | "fetch" | "restart";

/** The steps of each job, as the core sends them (the names are the core's step names). */
export const LOADER_STEPS: Record<LoaderJob, RunStep[]> = {
  status: [{ id: "status", label: "Read the loader's status", detail: "writes nothing" }],
  probe: [{ id: "probe", label: "Read the camera's facts for its platform file", detail: "writes nothing" }],
  try: [
    { id: "part 1", label: "Put part 1 of the gate on the RAM disk" },
    { id: "part 2", label: "Put the gate together on the RAM disk", detail: "its SHA-256 checked" },
    { id: "start", label: "Start the gate in RAM", detail: "with your card key" },
  ],
  install: [
    { id: "part 1", label: "Put part 1 of the gate on the RAM disk" },
    { id: "part 2", label: "Put the gate together on the RAM disk", detail: "its SHA-256 checked" },
    { id: "install", label: "Write the loader to the camera's storage", detail: "the load line last" },
  ],
  remove: [{ id: "remove", label: "Remove the load line and the loader's folder", detail: "the next start is stock" }],
  fetch: [{ id: "read", label: "Read the try's report", detail: "writes nothing" }],
  restart: [{ id: "read the log", label: "Read the log the image processor keeps", detail: "changes nothing" }],
};

/** The run screen's kind of run for each job. */
export const LOADER_MODE: Record<LoaderJob, RunMode> = {
  status: "verify",
  probe: "verify",
  try: "try",
  install: "install",
  remove: "remove",
  fetch: "verify",
  restart: "read-log",
};

/** It writes to the camera beyond the session's own library and result: the person is asked first. */
export const loaderJobWrites = (job: LoaderJob) => job === "try" || job === "install" || job === "remove";

/** What the core sends back as a job goes. */
export type LoaderEvent = { kind: "log"; line: string } | { kind: "step"; index: number; state: "running" | "done" | "failed"; text: string };

export interface LoaderStepOutcome {
  name: string;
  library: string;
  sha256: string;
  ok: boolean;
  text: string;
  /** The library's report, as the camera left it. */
  report: string | null;
}

/** How a job ended (src-tauri/src/loader.rs LoaderOutcome). */
export interface LoaderOutcome {
  ok: boolean;
  code: RunCode;
  message: string;
  done: number;
  failedAt: number | null;
  steps: LoaderStepOutcome[];
  log: string[];
  deviceinfoSha256: string | null;
  /** A fetch: the gate's report, final or not. */
  report: string | null;
  finalReport: boolean;
  /** A fetch of the final report: what it says of the try (src-tauri/src/trial.rs). */
  verdict?: TryVerdict | null;
  /** "Why did the camera restart?": what the image processor's log says. The log is in it for the person's own save. */
  restart?: RestartReading | null;
}

/** The report the person is shown after a job: the last step's own report, or a fetch's. */
export const outcomeReport = (o: LoaderOutcome): string | null => o.report ?? o.steps.at(-1)?.report ?? null;

export interface LoaderRequest {
  job: LoaderJob;
  model: string;
  firmware: string;
  /** A public card key typed in (developer mode), 64 hex digits; left out, the core uses this computer's own. */
  cardKey?: string;
  /** Install: the link of the report the person sent of this camera's RAM-only try. */
  reportLink?: string;
  /** Install with a typed card key (developer mode): the camera application's process id the try's report names. With
   *  this computer's own key the core takes it from the kept try. */
  appPid?: number;
}

/** A process id as the loader takes it: 2 to 32767, no leading zero. */
export const isAppPid = (text: string) => /^[1-9][0-9]{0,4}$/.test(text.trim()) && Number(text.trim()) >= 2 && Number(text.trim()) <= 32767;

/** A card key's public half: 64 hex digits, not all zero. */
export const isCardKey = (hex: string) => /^[0-9a-fA-F]{64}$/.test(hex.trim()) && !/^0+$/.test(hex.trim());

/** What the status library's report says, read from its own lines (loader/core/al_install.c, the status mode). */
export interface LoaderStatusFacts {
  /** The load line and the loader's folder: both this loader's, both absent, or anything else. */
  loader: "installed" | "absent" | "other";
  /** A RAM-only try ran in this battery session (its lock is on the RAM disk). */
  ramTryRan: boolean;
  /** Gates running now, when the report says. */
  gatesRunning: number | null;
}

export function statusFacts(report: string): LoaderStatusFacts | null {
  const lines = report.split("\n");
  // The library prints the load line's file as it is, between quotes, its own newline too: so the entry runs from
  // "load line " to the folder's line ('load line /etc/ld.so.preload: "/etc/alboot/alhook.so' + newline + '" = this loader's').
  const from = lines.findIndex((l) => l.startsWith("load line "));
  const to = lines.findIndex((l, i) => i > from && l.startsWith("folder /etc/alboot: "));
  const load = from >= 0 && to > from ? lines.slice(from, to).join("\n") : undefined;
  const folder = to > from ? lines[to] : undefined;
  if (!load || !folder || !lines.includes("DONE: status read; nothing is written")) return null;
  const loadOurs = load.endsWith("\" = this loader's");
  const loadAbsent = load.endsWith(": absent");
  const folderThere = folder.endsWith(": there");
  const ram = lines.find((l) => l.startsWith("RAM disk: "));
  const gates = lines.map((l) => /^ {2}gates running now: (\d+)$/.exec(l)).find(Boolean);
  return {
    loader: loadOurs && folderThere ? "installed" : loadAbsent && !folderThere ? "absent" : "other",
    ramTryRan: !!ram?.includes("RAM-only try's lock there"),
    gatesRunning: gates ? Number(gates[1]) : null,
  };
}

/** One module of the card, as an installed gate's report gives it: a report item's word, as the core reads a try's
 *  (src-tauri/src/trial.rs module_line). */
export interface StartModule {
  name: string;
  outcome: "applied" | "skipped" | "refused" | "failed";
  text: string;
}

/** What an installed loader's gate reported of its last start (loader/core/algate.c), as a status read gives it back. */
export interface StartFacts {
  version: string;
  build: string;
  modules: StartModule[];
  applied: number;
  already: number;
  skipped: number;
  noSlot: number;
  of: number;
  /** "the camera application stayed up 60 seconds" is in it. */
  stayedUp: boolean;
  /** The gate's END line, without "END: ". */
  end: string | null;
}

/**
 * The installed gate's own report in a status read's text, or null when there is none (no loader installed, or no start
 * since the install). Only lines after the gate names itself as "installed on flash" count: a RAM-only gate's report is
 * a try's, read by the core.
 */
export function startFacts(report: string): StartFacts | null {
  const lines = report.split("\n").map((l) => l.trimStart().replace(/^\[\d+\.\d+\] /, ""));
  const at = lines.findIndex((l) => /^algate \S+ build [0-9a-f]{32}: .*installed on flash/.test(l));
  const gate = at < 0 ? null : /^algate (\S+) build ([0-9a-f]{32}): /.exec(lines[at]);
  if (!gate) return null;
  const f: StartFacts = { version: gate[1], build: gate[2], modules: [], applied: 0, already: 0, skipped: 0, noSlot: 0, of: 0, stayedUp: false, end: null };
  for (const l of lines.slice(at + 1)) {
    const m = /^module \d+ (\S+): (.*)$/.exec(l);
    const counts = /^applied (\d+), there already (\d+), skipped \(for another state of the camera\) (\d+), not applied for want of the slots (\d+), of (\d+)$/.exec(l);
    if (m) {
      const text = m[2];
      const outcome =
        text === "applied" || text.startsWith("applied (") || text.startsWith("applied already")
          ? "applied"
          : text.startsWith("skipped")
            ? "skipped"
            : text.startsWith("FAILED") || text.startsWith("written in the same call")
              ? "failed"
              : "refused";
      f.modules.push({ name: m[1], outcome, text });
    } else if (counts) [f.applied, f.already, f.skipped, f.noSlot, f.of] = counts.slice(1).map(Number);
    else if (l.startsWith("the camera application stayed up 60 seconds")) f.stayedUp = true;
    else if (l.startsWith("END: ")) f.end = l.slice(5);
  }
  return f.modules.length ? f : null;
}

type Invoke = <T>(cmd: string, args: Record<string, unknown>) => Promise<T>;
interface ChannelLike<T> {
  onmessage: (m: T) => void;
}
export interface LoaderCore {
  invoke: Invoke;
  channel: () => ChannelLike<LoaderEvent>;
}

const TAURI_CORE: LoaderCore = { invoke: (cmd, args) => tauriInvoke(cmd, args), channel: () => new Channel<LoaderEvent>() };

/**
 * A runner (store/run.ts) that runs one loader job through the core and turns its events into the run screen's. A step
 * on the camera is never cut off halfway: Stop goes to the core, which ends the session after the step in hand.
 */
/** A report from the camera, into the run's log: a header line, then its lines as they are, indented. */
function logReport(log: (line: string) => void, what: string, report: string) {
  log(`The camera's report of ${what}:`);
  for (const line of report.replace(/\n$/, "").split("\n")) log(`  | ${line}`);
}

export function loaderRunner(req: LoaderRequest, onOutcome?: (o: LoaderOutcome) => void, core?: LoaderCore) {
  const request = { model: req.model, firmware: req.firmware, cardKey: req.cardKey?.trim() || null };
  // Only an install carries the report's link: the core holds an install with the app's own key to it.
  const link = req.job === "install" ? { reportLink: req.reportLink?.trim() || null, appPid: req.appPid ?? null } : {};
  return sessionRunner(
    (invoke, onEvent) =>
      req.job === "fetch"
        ? invoke<LoaderOutcome>("loader_fetch", { request, onEvent })
        : req.job === "restart"
          ? invoke<LoaderOutcome>("keptlog_read", { request: { model: req.model, firmware: req.firmware }, onEvent })
          : invoke<LoaderOutcome>("loader_run", { request: { ...request, ...link, job: req.job }, onEvent }),
    onOutcome,
    core,
    req.job !== "fetch",
  );
}

/** A runner for one service session of the core: a loader job (above), or the RAM patch over USB (src/lib/ram.ts), which
 * can not be ended between two steps (`cancellable` false): a half applied patch helps nobody. */
export function sessionRunner(call: (invoke: Invoke, onEvent: ChannelLike<LoaderEvent>) => Promise<LoaderOutcome>, onOutcome?: (o: LoaderOutcome) => void, core?: LoaderCore, cancellable = false) {
  return async ({ onEvent, signal }: { onEvent: (e: RunEvent) => void; signal: AbortSignal }): Promise<void> => {
    const stamp = () => new Date().toTimeString().slice(0, 8);
    const log = (line: string) => onEvent({ kind: "log", line: `${stamp()}  ${line}` });
    const { invoke, channel } = core ?? TAURI_CORE;
    signal.addEventListener(
      "abort",
      () => {
        log(cancellable ? "Stop asked: the step in hand ends first; nothing after it is sent." : "Stop asked: this session ends first.");
        if (cancellable) void invoke("loader_cancel", {}).catch(() => {});
      },
      { once: true },
    );
    const ch = channel();
    ch.onmessage = (e: LoaderEvent) => (e.kind === "log" ? log(e.line) : onEvent({ kind: "step", index: e.index, state: e.state }));
    try {
      const o = await call(invoke, ch);
      onOutcome?.(o);
      // The camera's reports go into the run's log, so the journal and a report the person makes keep them.
      for (const [i, s] of o.steps.entries()) if (s.report) logReport(log, `step ${i + 1} (${s.name})`, s.report);
      if (o.report) logReport(log, o.finalReport ? "the try (final)" : "the try (so far)", o.report);
      if (o.verdict) log(`The try ${o.verdict.worked ? "worked" : "did not count as worked"}: ${o.verdict.why}`);
      // The facts of the image processor's log go there too, never the log itself; the run window says the answer.
      if (o.restart) log(restartFacts(o.restart, new Date()));
      const message = o.restart ? restartAnswer(o.restart).title : o.message;
      log(message);
      onEvent({ kind: "done", ok: o.ok, code: o.code, message, failedAt: o.failedAt ?? undefined, done: o.done });
    } catch (e) {
      log(String(e));
      onEvent({ kind: "done", ok: false, code: "STOPPED", message: String(e), done: 0 });
    }
  };
}
