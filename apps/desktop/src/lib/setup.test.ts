// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The owner's install rule on the interface's side (lib/setup.ts). The core keeps the same rule (src-tauri/src/trial.rs):
// the report links here are the core test's own.

import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { type Catalogue, type CatalogueFirmware, firmwareOf, withoutRecords } from "./catalogue";
import {
  cardFeatureNames,
  cardRefusal,
  currentStep,
  defaultFeatures,
  demoVerdict,
  EMPTY_RECORD,
  howToUse,
  installGate,
  tryCounts,
  isReportLink,
  ISSUES,
  loaderStanding,
  outcomeWords,
  READ_WAIT_S,
  readWait,
  type SetupRecord,
  tryItems,
  tryLoader,
  tryNote,
  trySeen,
  type TryVerdict,
  type WrittenCard,
  startOfLog,
} from "./setup";

const LINK = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12";

const CARD: WrittenCard = {
  features: ["big6", "open-gate-menu"],
  modules: [
    { name: "big6", feature: "big6" },
    { name: "ogmenu-v7", feature: "open-gate-menu" },
    { name: "ogmenu-pal-v7", feature: "open-gate-menu" },
  ],
  tryOut: true,
  sequence: 3,
  path: "E:\\ALANTERN.BIN",
  date: "2026-12-16",
};

const verdict = (worked: boolean): TryVerdict => ({
  ...demoVerdict(CARD),
  worked,
  modules: [
    { name: "big6", outcome: "applied", text: "applied (2 sites)" },
    { name: "ogmenu-v7", outcome: "applied", text: "applied (menu)" },
    { name: "ogmenu-pal-v7", outcome: worked ? "skipped" : "refused", text: worked ? "skipped: NTSC" : "not applied: a site differs" },
  ],
});

const FW = {
  firmware: "6.02",
  version_txt: "x",
  deviceinfo: null,
  loader: { builds: [{ version: "1.8", build_id: "ab734c95" }] },
  features: {
    big6: { design: "big6_v1", file: "0123456789abcdef", status: "works", result: "", evidence: null, runs: [], target: null },
    "open-gate-menu": { design: "ogmenu_v7", file: "fedcba9876543210", status: "test", result: "", evidence: null, runs: [], target: null },
    "log-gamut-rows": { design: "ppitems_v4", file: "00112233445566ff", status: "emulated", result: "", evidence: null, runs: [], target: null },
  },
} as unknown as CatalogueFirmware;

const rec = (p: Partial<SetupRecord>): SetupRecord => ({ ...EMPTY_RECORD, ...p });
const ALL: SetupRecord = rec({ verdict: verdict(true), marked: true, reportLink: LINK, tryCard: CARD });

describe("the report link", () => {
  it("is an issue of the app's own repository, as the core says", () => {
    expect(ISSUES).toBe("https://github.com/Stormbreaker-248/fx3-patch-kit/issues/");
    expect(isReportLink("https://github.com/Stormbreaker-248/fx3-patch-kit/issues/1")).toBe(true);
    expect(isReportLink("https://github.com/Stormbreaker-248/fx3-patch-kit/pull/1")).toBe(false);
    expect(isReportLink(LINK)).toBe(true);
    expect(isReportLink(" https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/7#issuecomment-1 ")).toBe(true);
    for (const bad of [
      "",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/new",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/012",
      "https://github.com/someone/arcane-lantern-patch-kit/issues/12",
      "http://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/pull/12",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/1234567890",
    ]) {
      expect(isReportLink(bad), bad).toBe(false);
    }
  });

  it("is the core's ISSUES", () => {
    const rs = readFileSync(new URL("../../src-tauri/src/trial.rs", import.meta.url), "utf8");
    expect(rs).toContain(`pub const ISSUES: &str = "${ISSUES}";`);
  });
});

describe("the install rule", () => {
  it("opens only with every condition", () => {
    expect(installGate("install", ALL).open).toBe(true);
    expect(installGate("install", ALL).items.every((i) => i.done)).toBe(true);
    for (const missing of [
      rec({ ...ALL, verdict: null }),
      rec({ ...ALL, verdict: verdict(false) }),
      rec({ ...ALL, marked: false }),
      rec({ ...ALL, reportLink: "" }),
      rec({ ...ALL, reportLink: "https://example.com/issues/12" }),
      undefined,
    ]) {
      expect(installGate("install", missing).open).toBe(false);
    }
  });

  it("stays shut on a try read back by app 0.2.0, which names no process id", () => {
    // The record such an app kept: a verdict with no appPid field at all.
    const { appPid: _none, ...old } = verdict(true);
    for (const v of [old as TryVerdict, { ...verdict(true), appPid: null }, { ...verdict(true), appPid: 1 }]) {
      const g = installGate("install", rec({ ...ALL, verdict: v }));
      expect(g.open).toBe(false);
      expect(g.items.find((i) => i.id === "tried")?.done).toBe(false);
      expect(g.items.find((i) => i.id === "tried")?.text).toMatch(/try it in RAM once more/);
      expect(currentStep(true, rec({ ...ALL, verdict: v }), false)).toBe(2);
    }
    expect(tryCounts(verdict(true))).toBe(true);
    expect(tryCounts(verdict(false))).toBe(false);
  });

  it("stays shut on a body whose installed build is not published, whatever the try", () => {
    const g = installGate("ram-only", ALL);
    expect(g.open).toBe(false);
    expect(g.items.find((i) => i.id === "build")?.done).toBe(false);
    expect(g.items.find((i) => i.id === "build")?.text).toMatch(/RAM-only try only/);
    expect(installGate("none", ALL).open).toBe(false);
  });

  it("names the step the person is on", () => {
    expect(currentStep(false, ALL, false)).toBe(1);
    expect(currentStep(true, undefined, false)).toBe(2);
    expect(currentStep(true, rec({ ...ALL, marked: false }), false)).toBe(2);
    expect(currentStep(true, ALL, false)).toBe(3);
    expect(currentStep(true, ALL, true)).toBe(4);
  });
});

describe("what a card can carry", () => {
  const gen = (f: string) => new URL(`../generated/${f}`, import.meta.url);
  const made = existsSync(gen("catalogue.json")) && existsSync(gen("card_vectors.json"));

  it.skipIf(!made)("refuses on screen exactly what the card builder refuses (catalogue.py card-vectors)", () => {
    const cat = withoutRecords(JSON.parse(readFileSync(gen("catalogue.json"), "utf8")));
    const vectors = JSON.parse(readFileSync(gen("card_vectors.json"), "utf8")) as { cases: { model: string; firmware: string; features: string[]; refused?: string }[] };
    let refused = 0;
    for (const c of vectors.cases) {
      const fw = firmwareOf(cat, c.model, c.firmware);
      const screen = c.features.some((f) => cardRefusal(fw, f));
      expect(screen, `${c.model} ${c.firmware} ${c.features.join(" ")}: ${c.refused ?? "made"}`).toBe(!!c.refused);
      if (c.refused) refused += 1;
    }
    expect(refused).toBeGreaterThan(0);
  });

  it("never ticks by default what the card can't carry", () => {
    const fw = { ...FW, loader: { builds: [], coprocessor: null }, features: { ...FW.features, big6: { ...FW.features.big6, spaces: ["app", "avcam"] } } } as unknown as CatalogueFirmware;
    expect(cardRefusal(fw, "big6")).toMatch(/second processor/);
    expect(defaultFeatures(fw)).toEqual([]);
    const withCp = { ...fw, loader: { builds: [], coprocessor: { windows: [{ lo: "0x0", hi: "0x10" }] } } } as unknown as CatalogueFirmware;
    expect(cardRefusal(withCp, "big6")).toBeNull();
  });
});

describe("the card and its report", () => {
  it("ticks what works first", () => {
    expect(defaultFeatures(FW)).toEqual(["big6"]);
    expect(defaultFeatures(null)).toEqual([]);
  });

  it("names each module with its feature's design and camera file, and what the camera did", () => {
    const items = tryItems(FW, CARD, verdict(false));
    expect(items).toEqual([
      { feature: "big6", design: "big6_v1", file: "0123456789abcdef", module: "big6", outcome: "applied" },
      { feature: "open-gate-menu", design: "ogmenu_v7", file: "fedcba9876543210", module: "ogmenu-v7", outcome: "applied" },
      { feature: "open-gate-menu", design: "ogmenu_v7", file: "fedcba9876543210", module: "ogmenu-pal-v7", outcome: "refused", reason: "not applied: a site differs" },
    ]);
    // Before the report is read back, no module has had the camera's say.
    expect(tryItems(FW, CARD, null).every((i) => i.outcome === "not-run")).toBe(true);
  });

  it("names the loader that ran the try", () => {
    expect(tryLoader(FW)).toEqual({ version: "1.8", build: "ab734c95", state: "ram" });
    expect(tryLoader(null)).toBeUndefined();
  });
});

describe("after the try: the wait, the words, and what to do now", () => {
  it("counts down the camera's minute, from when the try's job ended", () => {
    const t0 = 1_000_000;
    expect(readWait(null, t0)).toBe(0);
    expect(readWait(t0, t0)).toBe(READ_WAIT_S);
    expect(readWait(t0, t0 + 10_400)).toBe(READ_WAIT_S - 10);
    expect(readWait(t0, t0 + (READ_WAIT_S - 1) * 1000)).toBe(1);
    expect(readWait(t0, t0 + READ_WAIT_S * 1000)).toBe(0);
    expect(readWait(t0, t0 + 3_600_000)).toBe(0);
    // A clock that went back never makes the wait longer than it is.
    expect(readWait(t0, t0 - 5000)).toBe(0);
    expect(READ_WAIT_S).toBeGreaterThan(60);
  });

  it("never shows a module the card means for another setting as a failure", () => {
    expect(outcomeWords("applied")).toBe("put in place");
    expect(outcomeWords("skipped")).toMatch(/^left out: it is for another setting/);
    expect(outcomeWords("refused")).toBe("refused");
    expect(outcomeWords("failed")).toBe("failed");
  });

  it("starts a test result with what the app read, and a problem with an empty box", () => {
    const v = verdict(true);
    expect(tryNote("test", v)).toBe(`The try: ${v.why}.`);
    expect(tryNote("problem", v)).toBe("");
    expect(tryNote("idea", v)).toBe("");
    expect(tryNote("test", null)).toBe("");
    expect(trySeen(v)).toBe(`the try worked: ${v.why}`);
    expect(trySeen(verdict(false))).toMatch(/^the try did not count as worked: /);
    expect(trySeen(null)).toBeUndefined();
  });

  it("says how to use each feature the camera took, once, in the card's order", () => {
    const cat = {
      features: [
        { id: "open-gate-menu", name: "Open Gate menu", use: "Choose the size in stills mode." },
        { id: "big6", name: "Big 6 Home Screen", use: "Give a movie custom key the HOME function." },
        { id: "log-gamut-rows", name: "Log and gamut rows", use: "Open a Picture Profile." },
      ],
    } as unknown as Catalogue;
    expect(howToUse(cat, CARD, verdict(true))).toEqual([
      { id: "big6", name: "Big 6 Home Screen", use: "Give a movie custom key the HOME function." },
      { id: "open-gate-menu", name: "Open Gate menu", use: "Choose the size in stills mode." },
    ]);
    // A try that did not count as worked, no card, no catalogue: nothing to say.
    expect(howToUse(cat, CARD, verdict(false))).toEqual([]);
    expect(howToUse(cat, CARD, null)).toEqual([]);
    expect(howToUse(cat, null, verdict(true))).toEqual([]);
    expect(howToUse(null, CARD, verdict(true))).toEqual([]);
    // A feature whose only module was left out is not one to use; a feature that says nothing is left out.
    const leftOut = { ...verdict(true), modules: [{ name: "big6", outcome: "skipped" as const, text: "skipped" }] };
    expect(howToUse(cat, CARD, leftOut)).toEqual([]);
    const silent = { features: [{ id: "big6", name: "Big 6 Home Screen" }] } as unknown as Catalogue;
    expect(howToUse(silent, CARD, verdict(true))).toEqual([]);
  });

  it("names what a body's card can carry, for the Start screen's loader card", () => {
    const cat = { features: [{ id: "big6", name: "Big 6 Home Screen" }, { id: "open-gate-menu", name: "Open Gate menu" }] } as unknown as Catalogue;
    // A feature the catalogue does not name keeps its id; the order is the body's own.
    expect(cardFeatureNames(cat, FW)).toEqual(["Big 6 Home Screen", "Open Gate menu", "log-gamut-rows"]);
    expect(cardFeatureNames(null, FW)).toEqual(["big6", "open-gate-menu", "log-gamut-rows"]);
    expect(cardFeatureNames(cat, null)).toEqual([]);
    // What the card can't carry on this body is not named.
    const noCp = { ...FW, loader: { builds: [], coprocessor: null }, features: { big6: { ...FW.features.big6, spaces: ["app", "cp"] } } } as unknown as CatalogueFirmware;
    expect(cardFeatureNames(cat, noCp)).toEqual([]);
  });

  it("says how far the loader has run on a body, and never more", () => {
    expect(loaderStanding("works")).toMatch(/^It has run on this body/);
    expect(loaderStanding("test")).toMatch(/no install is reported/);
    for (const cell of ["emulated", "none", "planned", ""]) expect(loaderStanding(cell)).toMatch(/passed the emulation only/);
  });

  it("the demo's verdict never reads as a part of the card", () => {
    expect(demoVerdict(CARD).why).toMatch(/^everything on the card was put in place \(3 module\(s\)\)/);
    expect(demoVerdict(CARD).why).not.toMatch(/ of /);
  });
});

// An installed gate's report as a status read gives it back, in a run's log: the lines of issue 21 (an FX30 on 6.01; the
// second module's line as the same gate prints it in a try), each with the run's clock. The two module names are the
// catalogue's own for the FX30's Open Gate menu, whichever design it holds.
const START_CAT = withoutRecords(JSON.parse(readFileSync(new URL("../generated/catalogue.json", import.meta.url), "utf8")));
const [M_NTSC, M_PAL] = firmwareOf(START_CAT, "ILME-FX30", "6.01")?.features["open-gate-menu"]?.modules ?? ["", ""];
const START_LOG = [
  "03:51:50  Camera: 054c:0000 ILME-FX30 · Mass Storage · ready",
  "03:51:56  The camera's report of the loader's status:",
  ...[
    "al_install 1.9 build c1f47589f24da1952bff608077f8a2f6: STATUS of the loader (reads only)",
    "folder /etc/alboot: there",
    "pid 534",
    "  gates running now: 0",
    "algate 1.9 build c1f47589f24da1952bff608077f8a2f6: the gate of ArcaneLantern Boot 1.9, installed on flash: it applies ALANTERN.BIN (never a try-out bundle)",
    "[26.32] camera application: process 534, im.elf, parent 1, start time 169",
    "[31.60] bundle check: 0 = sound, and for this camera",
    `module 1 ${M_NTSC}: applied (to write 11, there already 0, other 0, written 11)`,
    `module 2 ${M_PAL}: skipped: for another state of the camera (its WHEN record does not hold); nothing written (to write 0, there already 0, other 0, written 0)`,
    "[31.93] applied 1, there already 0, skipped (for another state of the camera) 1, not applied for want of the slots 0, of 2",
    "[92.05] the camera application stayed up 60 seconds: try notes cleared",
    "[92.05] END: applied: see the modules above; the loader stays installed",
    "DONE: status read; nothing is written",
  ].map((l) => `03:51:56    | ${l}`),
];

describe("an installed loader's start, read back by a status read", () => {
  const fx30 = firmwareOf(START_CAT, "ILME-FX30", "6.01");

  it("is a report from the card: each module with its feature, design and camera file, and the loader that did it", () => {
    const s = startOfLog(START_LOG, fx30);
    const f = fx30?.features["open-gate-menu"];
    expect(f?.modules).toEqual([M_NTSC, M_PAL]);
    expect(M_NTSC).toMatch(/^ogmenu-fx30-v\d+$/);
    expect(M_PAL).toMatch(/^ogmenu-pal-fx30-v\d+$/);
    expect(s?.loader).toEqual({ version: "1.9", build: "c1f47589f24da1952bff608077f8a2f6", state: "installed" });
    expect(s?.items).toEqual([
      { feature: "open-gate-menu", design: f?.design, file: f?.file, module: M_NTSC, outcome: "applied" },
      { feature: "open-gate-menu", design: f?.design, file: f?.file, module: M_PAL, outcome: "skipped" },
    ]);
    expect(s?.seen).toBe("the installed loader's last start: 1 module(s) put in place, 1 left out (for another setting such as the other video system); the camera stayed up a minute");
  });

  it("says what it cannot: a module the catalogue does not know, a start whose minute is not over, a module refused", () => {
    const early = START_LOG.filter((l) => !l.includes("stayed up") && !l.includes("END: "));
    expect(startOfLog(early, fx30)?.seen).toContain("the report does not say yet that the camera stayed up a minute");
    const other = START_LOG.map((l) => l.replace(`module 1 ${M_NTSC}`, "module 1 somebody-elses-v9"));
    const s = startOfLog(other, fx30);
    expect(s?.items.map((i) => i.module)).toEqual([M_PAL]);
    expect(s?.seen).toContain("1 module(s) this app's catalogue does not know");
    const refused = START_LOG.map((l) => l.replace(": applied (to write 11, there already 0, other 0, written 11)", ": GUARD: a guard does not hold; nothing written"));
    expect(startOfLog(refused, fx30)?.items[0]).toMatchObject({ outcome: "refused", reason: "GUARD: a guard does not hold; nothing written" });
  });

  it("is nothing else: a status read with no installed gate's report, a RAM-only gate's report, a log that is no status read", () => {
    expect(startOfLog(START_LOG.filter((l) => !l.includes("| algate ")), fx30)).toBeNull();
    expect(startOfLog(START_LOG.map((l) => l.replace("installed on flash", "started in RAM")), fx30)).toBeNull();
    expect(startOfLog(START_LOG.filter((l) => !l.includes("STATUS of the loader")), fx30)).toBeNull();
    expect(startOfLog(START_LOG.filter((l) => !l.includes("| module ")), fx30)).toBeNull();
    expect(startOfLog([], fx30)).toBeNull();
  });
});
