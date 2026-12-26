// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// A report the person sends themself: a test result, a problem or an idea. It is made here, on this computer, and shown
// in full before anything leaves. The app never sends it: the person opens it as a GitHub issue in their own browser,
// copies it or saves it. Serial numbers, MAC addresses, user folders and long hex runs are taken out first.
//
// A test report carries one small block of facts (format alreport/2) that `catalogue.py import-report` reads, so the
// owner can turn a reviewed report into a catalogue run record. Nothing reaches the support matrix any other way.
//
// The block names the data, not only the app: each item's design and the camera file it came from, what the camera did
// with each item (its own word, not the person's), the conditions (NTSC or PAL, the dial at the start), the loader that
// put it in place, and, from a first try on a body, the facts that body's loader data still needs. alreport/1 (apps up
// to 0.1.9) had feature names only, so a report could not say which version of a change had run.
//
// The cleaning rules here and in catalogue/tools/catalogue.py read the same samples (catalogue/tests/reports), so the
// two cannot drift apart.

import { BUILD_ID, REPO_URL, VERSION } from "@/build";
import { PRODUCT_NAME } from "@/lib/edition";

export const REPORT_FORMAT = "alreport/2";
/** The id of this format's own make-up. Every block carries it, and import-report takes an alreport/2 block only with it. */
export const REPORT_SPEC = "d948e4ab5789661ea7611cb919610fb5";
/** GitHub opens long links, but browsers and proxies differ; under this the pre-filled form opens everywhere. */
export const MAX_URL = 6000;
/** At most this many log lines go into a report; the newest are kept. */
export const LOG_TAIL = 400;

export type ReportKind = "test" | "problem" | "idea";
export type TestResult = "works" | "partly" | "fails";
export type Route = "usb-kit" | "card" | "ram";
/** How the app knows the model and firmware: the camera answered both, or the person picked them. */
export type Identity = "read" | "picked";
/** Where the mode dial stood when the change was put in place. */
export type StartMode = "stills" | "movie";
/** What the camera did with one item, in the camera's own word; "not-run" when the run never got to it. */
export type ItemOutcome = "applied" | "skipped" | "refused" | "failed" | "not-run";
/** How a run ended: "lost" is a camera that stopped answering, "unfinished" a run the app did not see the end of. */
export type Ended = "finished" | "failed" | "stopped" | "lost" | "unfinished";

/** At most this many items, and this many characters of a reason or a probe value, go into a report. */
export const MAX_ITEMS = 64;
export const MAX_REASON = 200;
export const MAX_PROBE = 40;

export interface ReportItem {
  /** Catalogue feature id. */
  feature: string;
  /** The design that ran: the catalogue's name for this camera's version of the feature. Null when the app had none. */
  design: string | null;
  /** The camera's feature file the app held: the first 16 hex digits of its SHA-256 (catalogue.py sites). */
  file: string | null;
  /** The card module it went in as, when it came from a card. */
  module?: string;
  outcome: ItemOutcome;
  /** Why it was refused or failed, in the camera's words. */
  reason?: string;
}

/** The start-up loader that put the change in place (card and RAM routes). */
export interface ReportLoader {
  version: string;
  build: string;
  /** A RAM-only try, or the installed loader. */
  state: "ram" | "installed";
  coreApi?: number;
}

/** Facts a first try reads on a body whose loader data is not complete yet (the process id, the card nodes …). */
export type ReportProbe = Record<string, string | number | boolean | null>;

export const KIND_FORM: Record<ReportKind, string> = { test: "test-report.yml", problem: "problem.yml", idea: "idea.yml" };
export const RESULT_TEXT: Record<TestResult, string> = { works: "Works", partly: "Partly works", fails: "Doesn't work" };

export interface ReportCamera {
  /** Sony's model, e.g. ILCE-7M4. */
  model: string;
  /** The everyday name, e.g. Alpha 7 IV. */
  name: string;
  firmware: string;
  video: "ntsc" | "pal" | "ask";
  identity: Identity;
}

export interface ReportRun {
  title: string;
  mode: string;
  steps: string[];
  /** How it ended, in the run window's words. */
  outcome: string;
  code: string;
  done: number;
  /** How many steps the run had, when `steps` doesn't list them (a past session). */
  total?: number;
}

export interface ReportSource {
  kind: ReportKind;
  /** A test report's result. */
  result?: TestResult;
  /** What the person saw, or their problem or idea, in their own words. */
  note: string;
  /** What the app itself read of the run, in one sentence (a try's verdict). It has its own line of the report: it is the
   * app's word, never the person's, so a problem report can start with an empty box. */
  seen?: string;
  /** What the camera's own log says of its restarts, in one line, when it was read in this session (lib/keptlog.ts): counts,
   * task, cause and addresses, never the log. It stands in the text only: the facts block (alreport/2) stays as it is. */
  restart?: string;
  camera?: ReportCamera;
  /** The option or preset, in words. */
  choice?: string;
  /** What the choice used, and what the camera did with each. */
  items?: ReportItem[];
  route?: Route;
  start?: StartMode;
  loader?: ReportLoader;
  probe?: ReportProbe;
  /** The run's own random id (nothing of the camera or the computer is in it), so two reports of one run can be told. */
  session?: string;
  ended?: Ended;
  /** The day of the run, YYYY-MM-DD. */
  date?: string;
  /** The engine's version and the catalogue's content id the app was built with. */
  engine?: string;
  catalogue?: string;
  run?: ReportRun;
  log?: string[];
  /** Error details from a screen that broke. */
  error?: string;
  /** A demo run: nothing was sent to a camera. Such a report never becomes a run record. */
  demo: boolean;
  os?: string;
  /** Extra words to take out, e.g. the computer's or the person's name when the core knows them. */
  hide?: string[];
}

export interface Removed {
  serials: number;
  macs: number;
  folders: number;
  hex: number;
  words: number;
}

export interface MachineBlock {
  format: typeof REPORT_FORMAT;
  spec: typeof REPORT_SPEC;
  app: string;
  build: string;
  engine: string | null;
  catalogue: string | null;
  kind: ReportKind;
  result: TestResult | null;
  demo: boolean;
  date: string | null;
  model: string | null;
  firmware: string | null;
  identity: Identity | null;
  video: "ntsc" | "pal" | null;
  start: StartMode | null;
  route: Route | null;
  items: ReportItem[];
  choice: string | null;
  steps: string | null;
  ended: Ended | null;
  session: string | null;
  loader: { version: string; build: string; state: "ram" | "installed"; core_api: number | null } | null;
  probe: ReportProbe | null;
}

export interface Report {
  kind: ReportKind;
  title: string;
  form: string;
  /** The facts block, also inside `body`. */
  machine: MachineBlock;
  /** The report part of the form (facts, steps, the cleaned log), whole: what goes to the clipboard when the link is cut. */
  full: string;
  /** Title, the person's words and `full`: what Copy and Save give. */
  text: string;
  /** The link that opens the GitHub form filled in. */
  url: string;
  /** False when the log was cut to keep the link short: then the full report goes to the clipboard as well. */
  complete: boolean;
  removed: Removed;
}

// ---------------------------------------------------------------- cleaning

// Each serial rule steps over its own mark, so cleaning what is already clean changes nothing and counts nothing.
const RE_SERIAL_TAG = /<([A-Za-z_:-]*serial[A-Za-z_:-]*)>(?!\[serial removed\]<)[^<]*<\/\1>/gi;
const RE_SERIAL_KV = /\b((?:i?serial|serial[ _-]?(?:number|no)|s\/n)\s*[:=]\s*)(?!\[serial removed\])("[^"]*"|'[^']*'|[^\s,;]+)/gi;
const RE_ISERIAL = /\b(iSerial\s+\d+\s+)(?!\[serial removed\])(\S+)/g;
const RE_USB_INSTANCE = /\b(USB\\VID_[0-9A-Fa-f]{4}&PID_[0-9A-Fa-f]{4}\\)(?!\[serial removed\])([^\\\s"']+)/g;
const RE_MAC =/\b[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}\b/g;
const RE_WIN_USER = /\b([A-Za-z]:[\\/]+(?:Users|Documents and Settings)[\\/]+)(?!\[you\])([^\\/\s"'<>|:*?]+)/gi;
const RE_NIX_USER = /(^|[\s"'=(])(\/(?:home|Users)\/)(?!\[you\])([^/\s"']+)/g;
// 64 bytes or more, written as hex pairs with or without a space or a colon between them. It starts and ends on a pair,
// so the space after a run stays.
const RE_LONG_HEX = /\b[0-9A-Fa-f]{2}(?:[ :]?[0-9A-Fa-f]{2}){63,}\b/g;
const RE_ESC_HEX = /(?:\\x[0-9A-Fa-f]{2}){32,}/g;

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Takes out what could identify the person or their camera, and anything that looks like key material. */
export function clean(text: string, hide: string[] = []): { text: string; removed: Removed } {
  const removed: Removed = { serials: 0, macs: 0, folders: 0, hex: 0, words: 0 };
  let t = text;
  t = t.replace(RE_SERIAL_TAG, (_m, tag: string) => (removed.serials++, `<${tag}>[serial removed]</${tag}>`));
  t = t.replace(RE_ISERIAL, (_m, k: string) => (removed.serials++, `${k}[serial removed]`));
  t = t.replace(RE_SERIAL_KV, (_m, k: string) => (removed.serials++, `${k}[serial removed]`));
  t = t.replace(RE_USB_INSTANCE, (_m, k: string) => (removed.serials++, `${k}[serial removed]`));
  t = t.replace(RE_MAC, () => (removed.macs++, "[MAC removed]"));
  t = t.replace(RE_WIN_USER, (_m, head: string) => (removed.folders++, `${head}[you]`));
  t = t.replace(RE_NIX_USER, (_m, pre: string, head: string) => (removed.folders++, `${pre}${head}[you]`));
  t = t.replace(RE_LONG_HEX, () => (removed.hex++, "[long hex removed]"));
  t = t.replace(RE_ESC_HEX, () => (removed.hex++, "[long hex removed]"));
  for (const w of hide.filter((h) => h.trim().length >= 3)) {
    t = t.replace(new RegExp(escapeRe(w.trim()), "gi"), () => (removed.words++, "[name removed]"));
  }
  return { text: t, removed };
}

export function removedText(r: Removed): string {
  const parts = [
    r.serials && `${r.serials} serial number${r.serials === 1 ? "" : "s"}`,
    r.macs && `${r.macs} MAC address${r.macs === 1 ? "" : "es"}`,
    r.folders && `${r.folders} user folder${r.folders === 1 ? "" : "s"}`,
    r.hex && `${r.hex} long hex run${r.hex === 1 ? "" : "s"}`,
    r.words && `${r.words} name${r.words === 1 ? "" : "s"}`,
  ].filter(Boolean);
  return parts.length ? `Taken out: ${parts.join(", ")}.` : "Nothing needed taking out.";
}

const addRemoved = (a: Removed, b: Removed): Removed => ({
  serials: a.serials + b.serials,
  macs: a.macs + b.macs,
  folders: a.folders + b.folders,
  hex: a.hex + b.hex,
  words: a.words + b.words,
});

// ---------------------------------------------------------------- the report

const stepCount = (r: ReportRun) => r.total ?? r.steps.length;

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** The facts block. Give it a cleaned source (buildReport does): what a camera or a person wrote goes in as it is. */
export function machineBlock(src: ReportSource): MachineBlock {
  const cam = src.camera;
  return {
    format: REPORT_FORMAT,
    spec: REPORT_SPEC,
    app: VERSION,
    build: BUILD_ID,
    engine: src.engine ?? null,
    catalogue: src.catalogue ?? null,
    kind: src.kind,
    result: src.kind === "test" ? (src.result ?? null) : null,
    demo: src.demo,
    date: src.date && DAY.test(src.date) ? src.date : null,
    model: cam?.model ?? null,
    firmware: cam?.firmware ?? null,
    identity: cam?.identity ?? null,
    // "ask" is no answer: the block says the video system only when the app knows it.
    video: cam && cam.video !== "ask" ? cam.video : null,
    start: src.start ?? null,
    route: src.route ?? null,
    items: (src.items ?? []).map((i) => ({
      feature: i.feature,
      design: i.design,
      file: i.file,
      ...(i.module ? { module: i.module } : {}),
      outcome: i.outcome,
      ...(i.reason ? { reason: i.reason } : {}),
    })),
    choice: src.choice ?? null,
    steps: src.run ? `${src.run.done}/${stepCount(src.run)}` : null,
    ended: src.ended ?? null,
    session: src.session ?? null,
    loader: src.loader ? { version: src.loader.version, build: src.loader.build, state: src.loader.state, core_api: src.loader.coreApi ?? null } : null,
    probe: src.probe && Object.keys(src.probe).length ? src.probe : null,
  };
}

const OUTCOME_TEXT: Record<ItemOutcome, string> = { applied: "applied", skipped: "skipped", refused: "refused", failed: "failed", "not-run": "not run" };

const fence = (lang: string, body: string) => {
  // A fence longer than any run of backticks inside, so a log can't end it early.
  const longest = Math.max(2, ...(body.match(/`+/g) ?? []).map((m) => m.length));
  const f = "`".repeat(longest + 1);
  return `${f}${lang}\n${body}\n${f}`;
};

function titleOf(src: ReportSource): string {
  const cam = src.camera ? `${src.camera.model} ${src.camera.firmware}` : "";
  const line = src.note.trim().split(/\r?\n/)[0] ?? "";
  // A title keeps to about 70 characters and ends on a whole word.
  const first = line.length <= 70 ? line : `${line.slice(0, 70).replace(/\s+\S*$/, "")}…`;
  if (src.kind === "test") return `[Test] ${cam}${cam ? ": " : ""}${src.choice ?? "a change"}, ${RESULT_TEXT[src.result ?? "works"].toLowerCase()}`;
  if (src.kind === "problem") {
    const what = first || src.choice || "";
    return `[Problem] ${cam}${cam && what ? ": " : ""}${what}`.trim();
  }
  return `[Idea] ${first || "an idea"}`;
}

/** The report text (Markdown). `logLines` of the log are included; `cutNote` says the full log was copied instead. */
function body(src: ReportSource, log: string[], cutNote: boolean, error: string | null): string {
  const lines: string[] = [];
  const made = [`build ${BUILD_ID}`, src.engine && `engine ${src.engine}`, src.catalogue && `catalogue ${src.catalogue}`].filter(Boolean).join("; ");
  lines.push(`${PRODUCT_NAME} ${VERSION} (${made})${src.os ? ` on ${src.os}` : ""}`);
  if (src.camera) {
    const video = src.camera.video === "ask" ? "NTSC/PAL not set" : src.camera.video.toUpperCase();
    const how = src.camera.identity === "read" ? "read from the camera" : "picked in the app";
    const dial = src.start ? `, dial on ${src.start.toUpperCase()} at the start` : "";
    lines.push(`Camera: ${src.camera.name} (${src.camera.model}), firmware ${src.camera.firmware} (${how}), ${video}${dial}`);
  }
  if (src.loader) lines.push(`Loader: ${src.loader.version} (build ${src.loader.build}), ${src.loader.state === "ram" ? "a RAM-only try" : "installed"}`);
  if (src.choice) lines.push(`Chose: ${src.choice}`);
  if (src.seen) lines.push(`The app read: ${src.seen}`);
  if (src.restart && src.kind !== "idea") lines.push(src.restart);
  if (src.run) {
    lines.push(`Run: ${src.run.title}, ended "${src.run.outcome}" after ${src.run.done} of ${stepCount(src.run)} steps`);
    if (src.run.steps.length) lines.push("Steps:", ...src.run.steps.map((s, i) => `${i + 1}. ${s}`));
  }
  if (src.items?.length)
    lines.push(
      "What the camera did:",
      ...src.items.map((i) => `- ${i.feature}${i.design ? ` (${i.design})` : ""}: ${OUTCOME_TEXT[i.outcome]}${i.reason ? ` (${i.reason})` : ""}`),
    );
  if (src.demo) lines.push("", "This was a demo run: nothing was sent to a camera.");
  lines.push("", fence("alreport", JSON.stringify(machineBlock(src))));
  if (error) lines.push("", "Error details:", fence("text", error));
  if (log.length || cutNote) {
    lines.push("", `Log (${log.length ? `last ${log.length} line${log.length === 1 ? "" : "s"}` : "not included"}):`);
    if (log.length) lines.push(fence("text", log.join("\n")));
    if (cutNote) lines.push("", "The full log is longer than a link can carry. The app copied the whole report to your clipboard: paste it below.");
  }
  return lines.join("\n");
}

function fields(src: ReportSource, report: string): Record<string, string> {
  const cam = src.camera;
  const common: Record<string, string> = cam ? { camera: `${cam.name} (${cam.model})`, firmware: cam.firmware } : {};
  // The form's Result is a dropdown: its option's own words fill it.
  if (src.kind === "test") return { ...common, option: src.choice ?? "", ...(src.result ? { result: RESULT_TEXT[src.result] } : {}), seen: src.note, report };
  if (src.kind === "problem") return { ...common, what: src.note, report };
  return { idea: src.note, report };
}

export function issueUrl(form: string, title: string, values: Record<string, string>): string {
  const q = new URLSearchParams({ template: form, title });
  for (const [k, v] of Object.entries(values)) if (v) q.set(k, v);
  return `${REPO_URL}/issues/new?${q.toString()}`;
}

/** Builds the cleaned report, and a GitHub link under MAX_URL (the log is cut from the oldest end when it must be). */
export function buildReport(src: ReportSource): Report {
  const hide = src.hide ?? [];
  const note = clean(src.note, hide);
  const err = src.error ? clean(src.error, hide) : null;
  const log = clean((src.log ?? []).slice(-LOG_TAIL).join("\n"), hide);
  const logLines = log.text ? log.text.split("\n") : [];
  // What a camera wrote (an item's reason, a probe's values) is cleaned like what a person wrote, and kept short.
  const taken: Removed[] = [note.removed, log.removed];
  // The app's own reading can quote the camera (a module's refusal): cleaned like the rest, and kept on one line.
  const seen = src.seen ? clean(src.seen, hide) : null;
  if (seen) taken.push(seen.removed);
  // The same for its line about the camera's own log, which names the camera's task and cause.
  const restart = src.restart ? clean(src.restart, hide) : null;
  if (restart) taken.push(restart.removed);
  if (err) taken.push(err.removed);
  const tidy = (v: string) => {
    const c = clean(v, hide);
    taken.push(c.removed);
    const one = c.text.split(/\s+/).filter(Boolean).join(" ");
    return one.length <= MAX_REASON ? one : `${one.slice(0, MAX_REASON - 1).trimEnd()}…`;
  };
  const items = src.items?.slice(0, MAX_ITEMS).map((i) => ({ ...i, reason: i.reason ? tidy(i.reason) : undefined }));
  const probe = src.probe
    ? Object.fromEntries(
        Object.entries(src.probe)
          .slice(0, MAX_PROBE)
          .map(([k, v]) => [k, typeof v === "string" ? tidy(v) : v]),
      )
    : undefined;
  const s: ReportSource = {
    ...src,
    note: note.text,
    seen: seen ? seen.text.split(/\s+/).filter(Boolean).join(" ") : undefined,
    restart: restart ? restart.text.split(/\s+/).filter(Boolean).join(" ") : undefined,
    choice: src.choice ? clean(src.choice, hide).text : undefined,
    items,
    probe,
  };
  const removed = taken.reduce<Removed>(addRemoved, { serials: 0, macs: 0, folders: 0, hex: 0, words: 0 });
  // Everything the title is made of is cleaned already (the note, the choice) or the app's own (model, firmware).
  const title = titleOf(s);
  const form = KIND_FORM[s.kind];
  const full = body(s, logLines, false, err?.text ?? null);

  let keep = logLines.length;
  let url = issueUrl(form, title, fields(s, full));
  while (url.length > MAX_URL && keep > 0) {
    keep = keep > 8 ? Math.floor(keep / 2) : keep - 1;
    url = issueUrl(form, title, fields(s, body(s, logLines.slice(logLines.length - keep), true, err?.text ?? null)));
  }
  let complete = keep === logLines.length;
  if (url.length > MAX_URL) {
    // Still too long (a very long note or error): the form gets the facts only; the rest goes by the clipboard.
    complete = false;
    const short = { ...s, note: s.note.slice(0, 1500) };
    url = issueUrl(form, title, fields(short, body(short, [], true, null)));
  }
  const said = s.kind === "test" ? "What I saw" : s.kind === "problem" ? "What went wrong" : "The idea";
  const text = [
    `# ${title}`,
    "",
    ...(s.kind === "test" && s.result ? [`Result: ${RESULT_TEXT[s.result]}`, ""] : []),
    `${said}:`,
    s.note.trim() || "(nothing written)",
    "",
    full,
    "",
  ].join("\n");
  return { kind: s.kind, title, form, machine: machineBlock(s), full, text, url, complete, removed };
}

/** Reads the facts block back out of a report or an issue's text (null when there is none, or it isn't alreport/2). */
export function readMachineBlock(text: string): MachineBlock | null {
  const m = text.match(/(`{3,})alreport\s*\n([\s\S]*?)\n\1/);
  if (!m) return null;
  try {
    const v = JSON.parse(m[2]) as MachineBlock;
    return v && v.format === REPORT_FORMAT && v.spec === REPORT_SPEC ? v : null;
  } catch {
    return null;
  }
}
