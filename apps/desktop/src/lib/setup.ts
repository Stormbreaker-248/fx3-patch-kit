// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The start-up loader's setup in three steps (your camera, try it in RAM, install) and the owner's rule for installing
// with the app (loader/RULES.md section 5, "Installing with the app"): Install opens on a camera only when that body's
// installed build is published, this camera's own RAM-only try read back as worked (matched by the card key, never by a
// serial number), the person marked it working and gave the link of the report they sent, and they type the word. The
// core keeps the same rule (src-tauri/src/trial.rs): the screen shows it, the core refuses an install without it.

import { REPO_URL, UPSTREAM_URL } from "@/build";
import type { Catalogue, CatalogueFirmware, LoaderOffer } from "@/lib/catalogue";
import { type StartFacts, startFacts } from "@/lib/loader";
import type { ItemOutcome, ReportItem, ReportKind, ReportLoader } from "@/lib/report";

/** Where reports go: an issue of the app's own repository (src-tauri/src/trial.rs ISSUES is the same). */
export const ISSUES = `${REPO_URL}/issues/`;
/** Local change: a report sent to the original project before this version had its own repository still counts (trial.rs UPSTREAM_ISSUES). */
export const UPSTREAM_ISSUES = `${UPSTREAM_URL}/issues/`;

/** A link the rule takes: an issue of the app's own repository (trial.rs `is_report_link`). */
export function isReportLink(url: string | null | undefined): boolean {
  const t = (url ?? "").trim();
  const base = [ISSUES, UPSTREAM_ISSUES].find((b) => t.startsWith(b));
  if (!base) return false;
  const n = t.slice(base.length).split(/[#?/]/)[0];
  return /^[1-9][0-9]{0,8}$/.test(n);
}

/** The person's card key: its public half and its 8-byte name (src-tauri/src/card.rs KeyInfo). */
export interface CardKeyInfo {
  public: string;
  keyId: string;
}

/** A module of a card the app made, and the catalogue feature it came from. */
export interface CardModule {
  name: string;
  feature: string;
}

/** A card made and written (card.rs CardMade). */
export interface CardMade {
  path: string;
  bytes: number;
  sha256: string;
  keyId: string;
  sequence: number;
  tryOut: boolean;
  modules: CardModule[];
  /** The folder is a drive's top folder, as a card's is. */
  topFolder: boolean;
}

/** An ALANTERN.BIN found in a folder (card.rs CardFound). */
export interface CardFound {
  bytes: number;
  sha256: string;
  keyId: string;
  ours: boolean;
  sequence: number;
  tryOut: boolean;
  targets: { model: string; firmware: string; modules: string[] }[];
}

/** One module of the card, as the gate's report gives it (trial.rs ModuleOutcome). */
export interface ModuleOutcome {
  name: string;
  outcome: "applied" | "skipped" | "refused" | "failed";
  text: string;
}

/** What the gate's final report says of the try (trial.rs TryVerdict). */
export interface TryVerdict {
  worked: boolean;
  keyId: string | null;
  ours: boolean;
  applied: number;
  already: number;
  skipped: number;
  noSlot: number;
  of: number;
  /** The camera application's process id the gate found ("camera application: process N, im.elf, parent 1"). The core
   *  keeps it with a try that worked; the install library takes it (loader 1.9). */
  appPid: number | null;
  modules: ModuleOutcome[];
  end: string | null;
  why: string;
}

/** The card a step wrote, as the screen keeps it. */
export interface WrittenCard {
  features: string[];
  modules: CardModule[];
  tryOut: boolean;
  sequence: number;
  path: string;
  date: string;
}

/** One camera's setup, kept on this computer: one per body, firmware and card key. */
export interface SetupRecord {
  /** The try's verdict, once its final report was read back. */
  verdict: TryVerdict | null;
  /** The day the report was read back, YYYY-MM-DD. */
  triedOn: string | null;
  /** The card the try ran with. */
  tryCard: WrittenCard | null;
  /** The person said the try worked. */
  marked: boolean;
  /** The link of the report they sent. */
  reportLink: string;
  /** The card for every start, written before the install. */
  everyday: WrittenCard | null;
}

export const EMPTY_RECORD: SetupRecord = { verdict: null, triedOn: null, tryCard: null, marked: false, reportLink: "", everyday: null };

/** A camera's place in the setup: its body, its firmware and the card key (never a serial number). */
export const cameraKey = (model: string, firmware: string, keyId: string) => `${model}/${firmware}/${keyId}`;

export interface GateItem {
  id: "build" | "tried" | "marked" | "report";
  done: boolean;
  text: string;
}

/** A try the install can be held to: it worked and its report named the camera application's process (loader 1.9). A try
 *  read back by app 0.2.0 has no id, so it counts for nothing here, as in the core (trial.rs install_allowed). */
export function tryCounts(v: TryVerdict | null | undefined): boolean {
  return !!v?.worked && typeof v.appPid === "number" && Number.isInteger(v.appPid) && v.appPid >= 2 && v.appPid <= 32767;
}

/** The install rule for one camera: each condition, done or not, in plain words. Install opens when all are done. */
export function installGate(offer: LoaderOffer, rec: SetupRecord | undefined): { open: boolean; items: GateItem[] } {
  const r = rec ?? EMPTY_RECORD;
  const items: GateItem[] = [
    {
      id: "build",
      done: offer === "install",
      text:
        offer === "install"
          ? "This camera's installed loader is published, after its whole emulation"
          : offer === "ram-only"
            ? "This camera's installed loader is not in this version of the app: it has the RAM-only try only"
            : "This camera has no start-up loader in the catalogue yet",
    },
    {
      id: "tried",
      done: tryCounts(r.verdict),
      text:
        r.verdict?.worked && !tryCounts(r.verdict)
          ? "Your own RAM-only try worked, but it was read back by an earlier app and does not name the camera application's process, which the install needs: try it in RAM once more"
          : "Your own RAM-only try worked, read back from the camera",
    },
    { id: "marked", done: r.marked, text: "You marked the try working" },
    { id: "report", done: isReportLink(r.reportLink), text: "You gave the link of the report you sent" },
  ];
  return { open: items.every((i) => i.done), items };
}

/** Where the person stands: the first step that is not done (1 camera, 2 try, 3 install), or 4 when all are. */
export function currentStep(cameraReady: boolean, rec: SetupRecord | undefined, installed: boolean): 1 | 2 | 3 | 4 {
  if (!cameraReady) return 1;
  const r = rec ?? EMPTY_RECORD;
  if (!(tryCounts(r.verdict) && r.marked && isReportLink(r.reportLink))) return 2;
  return installed ? 4 : 3;
}

/**
 * Why a feature cannot go on this camera's card, or null when it can. The card builder (src-tauri/src/card.rs, held to
 * catalogue.py card) refuses a record in the coprocessor's memory on a body whose coprocessor facts are not read; the
 * screen says so before the person picks it. The builder still checks everything else when the card is made.
 */
export function cardRefusal(fw: CatalogueFirmware | null, feature: string): string | null {
  const f = fw?.features[feature];
  if (!f) return "not in the catalogue for this camera";
  const touchesCp = (f.spaces ?? []).some((s) => s === "cp" || s === "avcam");
  if (touchesCp && !fw?.loader?.coprocessor) return "it changes the camera's second processor, which this camera's loader does not reach yet";
  return null;
}

/** The names of the features this body's card can carry, in the catalogue's order: what the start-up loader has for it. */
export function cardFeatureNames(cat: Catalogue | null | undefined, fw: CatalogueFirmware | null): string[] {
  return Object.keys(fw?.features ?? {})
    .filter((id) => !cardRefusal(fw, id))
    .map((id) => cat?.features.find((f) => f.id === id)?.name ?? id);
}

/** Where the start-up loader stands on one body, in a sentence, from the Plans tab's own cell for it (camera.toml). The
 * app's loader steps are real on every body with a build; how far they have run on a camera differs by body. */
export function loaderStanding(cell: string): string {
  return cell === "works"
    ? "It has run on this body: the try, the install and starts from the card."
    : cell === "test"
      ? "Testers have run its try on this body; no install is reported on it yet."
      : "On this body it has passed the emulation only: nobody has reported a try on one yet.";
}

/** The features a card holds by default: those that work on this camera and can go on its card. The person may add the others. */
export function defaultFeatures(fw: CatalogueFirmware | null): string[] {
  return Object.entries(fw?.features ?? {})
    .filter(([id, f]) => f.status === "works" && !cardRefusal(fw, id))
    .map(([id]) => id);
}

/** The report's items: each module of the try's card, its feature's design and camera file, and what the camera did. */
export function tryItems(fw: CatalogueFirmware | null, card: WrittenCard, verdict: TryVerdict | null): ReportItem[] {
  return card.modules.map((m) => {
    const seen = verdict?.modules.find((v) => v.name === m.name);
    const f = fw?.features[m.feature];
    const outcome: ItemOutcome = seen ? seen.outcome : "not-run";
    return {
      feature: m.feature,
      design: f?.design ?? null,
      file: f?.file ?? null,
      module: m.name,
      outcome,
      ...(seen && (seen.outcome === "refused" || seen.outcome === "failed") ? { reason: seen.text } : {}),
    };
  });
}

/** The report's items for an installed loader's start: each module the gate's report names, with the feature whose card
 *  module it is (the catalogue's names), its design and camera file, and what the gate did. A module the catalogue does not
 *  know for this body is left out: the count says so. */
export function startItems(fw: CatalogueFirmware | null, start: StartFacts): { items: ReportItem[]; unknown: number } {
  const items: ReportItem[] = [];
  for (const m of start.modules) {
    const hit = Object.entries(fw?.features ?? {}).find(([, f]) => f.modules?.includes(m.name));
    if (!hit) continue;
    const [feature, f] = hit;
    items.push({ feature, design: f.design ?? null, file: f.file ?? null, module: m.name, outcome: m.outcome, ...(m.outcome === "refused" || m.outcome === "failed" ? { reason: m.text } : {}) });
  }
  return { items, unknown: start.modules.length - items.length };
}

/** What the app read of an installed loader's last start, for the report's own line. */
export function startSeen(start: StartFacts, unknown = 0): string {
  const put = start.applied + start.already;
  const bad = start.modules.filter((m) => m.outcome === "refused" || m.outcome === "failed").length;
  return [
    `the installed loader's last start: ${put} module(s) put in place`,
    start.skipped ? `, ${start.skipped} left out (for another setting such as the other video system)` : "",
    bad ? `, ${bad} refused or failed` : "",
    start.stayedUp ? "; the camera stayed up a minute" : "; the report does not say yet that the camera stayed up a minute",
    unknown ? `; ${unknown} module(s) this app's catalogue does not know` : "",
  ].join("");
}

/** The choice a report of an installed loader's start names. */
export const START_CHOICE = "The installed loader's last start, from a status read";

/**
 * A status read's log (the run's lines, each with its clock) that holds an installed loader's own report of its last
 * start, as a report's facts: from the card, each module with what the gate did, and the loader that did it. Null for any
 * other log. Until 0.3.1 such a report named no route and no items, so nothing could be recorded from it (issue 21).
 */
export function startOfLog(log: string[], fw: CatalogueFirmware | null): { items: ReportItem[]; loader: ReportLoader; seen: string } | null {
  const text = log.map((l) => l.replace(/^\d\d:\d\d:\d\d {2}(?: {2}\| )?/, "")).join("\n");
  if (!/^al_install \S+ build [0-9a-f]{32}: STATUS of the loader/m.test(text)) return null;
  const facts = startFacts(text);
  if (!facts) return null;
  const { items, unknown } = startItems(fw, facts);
  return { items, loader: { version: facts.version, build: facts.build, state: "installed" }, seen: startSeen(facts, unknown) };
}

/** The loader that ran the try: the catalogue's build for this body, as the report names it. */
export function tryLoader(fw: CatalogueFirmware | null): ReportLoader | undefined {
  const b = fw?.loader?.builds.at(-1);
  return b ? { version: b.version, build: b.build_id, state: "ram" } : undefined;
}

/** A made-up verdict for the browser preview, where every run is acted out: every module of the card applied. */
export function demoVerdict(card: WrittenCard): TryVerdict {
  return {
    worked: true,
    keyId: "0000000000000000",
    ours: true,
    applied: card.modules.length,
    already: 0,
    skipped: 0,
    noSlot: 0,
    of: card.modules.length,
    appPid: 514,
    modules: card.modules.map((m) => ({ name: m.name, outcome: "applied", text: "applied (demo)" })),
    end: "applied: see the modules above; RAM only: a battery pull puts the camera back to stock",
    why: `everything on the card was put in place (${card.modules.length} module(s)); the camera stayed up a minute (demo: nothing was sent)`,
  };
}

/** How long the camera's gate checks that the camera application stays up before it writes its report's last line, with
 * a margin for the start of the try. Read before that, the report is not whole and the app can only say so. */
export const READ_WAIT_S = 70;

/** Seconds still to wait before the try's report is whole (0: read it now). `triedAt` is when the try's job ended. */
export function readWait(triedAt: number | null, now: number): number {
  if (triedAt === null) return 0;
  const left = READ_WAIT_S - Math.floor((now - triedAt) / 1000);
  return left > 0 && left <= READ_WAIT_S ? left : 0;
}

/** A module's outcome in the screen's words. "skipped" is the report's word for a module the card means for another
 * setting of the camera (a card carries a menu for NTSC and one for PAL): left out on purpose, not a failure. */
export function outcomeWords(outcome: string): string {
  return outcome === "applied" ? "put in place" : outcome === "skipped" ? "left out: it is for another setting of the camera" : outcome;
}

/** The words a report of the try starts with. A test result starts with what the app read, and the person adds to it.
 * A problem or an idea starts empty: what went wrong is the person's to say (the first testers sent problem reports
 * that held only the app's own sentence). */
export function tryNote(kind: ReportKind, verdict: TryVerdict | null): string {
  return kind === "test" && verdict ? `The try: ${verdict.why}.` : "";
}

/** The app's own reading of the try, for the report's own line. */
export function trySeen(verdict: TryVerdict | null): string | undefined {
  return verdict ? `the try ${verdict.worked ? "worked" : "did not count as worked"}: ${verdict.why}` : undefined;
}

export interface UseNote {
  id: string;
  name: string;
  use: string;
}

/** How to use what a worked try put in place: each feature with a module the camera applied, once, in the card's order,
 * with the catalogue's own words for it (feature.toml `use`). A feature that says nothing is left out. */
export function howToUse(cat: Catalogue | null | undefined, card: WrittenCard | null, verdict: TryVerdict | null): UseNote[] {
  if (!cat || !card || !verdict?.worked) return [];
  const applied = new Set(verdict.modules.filter((m) => m.outcome === "applied").map((m) => m.name));
  const out: UseNote[] = [];
  for (const m of card.modules) {
    const f = cat.features.find((x) => x.id === m.feature);
    if (!f?.use || !applied.has(m.name) || out.some((o) => o.id === f.id)) continue;
    out.push({ id: f.id, name: f.name, use: f.use });
  }
  return out;
}
