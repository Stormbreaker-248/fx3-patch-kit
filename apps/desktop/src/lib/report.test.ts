// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Reports: what is taken out, the facts block, and a GitHub link that stays short enough to open.
//
// Some of this is checked against files the catalogue's tests read too (catalogue/tests/reports): the cleaning cases, and
// a whole report as the app makes it and as GitHub shows it once submitted. So the app's cleaner and the catalogue's
// cannot drift apart, and `catalogue.py import-report` is tested on what the app really writes.
// After a deliberate change to the report's text, remake the two report samples with ALPK_UPDATE_SAMPLES=1 (then the
// catalogue's tests have to pass on them).

import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { BUILD_ID, VERSION } from "@/build";
import { PRODUCT_NAME } from "@/lib/edition";
import { DEFAULT_SELECTION, featuresOf } from "@/stubs/patches";
import { buildReport, clean, MAX_ITEMS, MAX_REASON, MAX_URL, readMachineBlock, REPORT_SPEC, type ReportSource, removedText } from "./report";

const camera = { model: "ILCE-7M4", name: "Alpha 7 IV", firmware: "6.02", video: "ntsc" as const, identity: "read" as const };

const base = (o: Partial<ReportSource> = {}): ReportSource => ({
  kind: "test",
  result: "works",
  note: "The key opens the Big 6 Home Screen.",
  camera,
  choice: "Big 6 Home Screen on a movie custom key",
  items: [{ feature: "big6", design: "big6_v1", file: "0123456789abcdef", outcome: "applied" }],
  route: "usb-kit",
  run: { title: "Applying to the camera", mode: "apply", steps: ["Big 6 Home Screen"], outcome: "Finished", code: "OK", done: 1 },
  log: ["Found 054C:0DA5. Switching to service mode … 054C:0336", "Step 1 of 1 … ok"],
  demo: false,
  os: "windows",
  ...o,
});

const repoFile = (path: string) => fileURLToPath(new URL(`../../../../${path}`, import.meta.url));
const sample = (name: string) => repoFile(`catalogue/tests/reports/${name}`);

describe("clean", () => {
  it("takes out serial numbers in their usual forms", () => {
    const { text, removed } = clean(
      [
        "<SerialNumber>3812345</SerialNumber>",
        "serial: 0123ABCD",
        'Serial Number = "99887766"',
        "iSerial                 3 0123456789AB",
        "USB\\VID_054C&PID_0DA5\\5A1B2C3D4E5F",
      ].join("\n"),
    );
    expect(text).not.toMatch(/3812345|0123ABCD|99887766|0123456789AB|5A1B2C3D4E5F/);
    expect(removed.serials).toBe(5);
    expect(text).toContain("USB\\VID_054C&PID_0DA5\\[serial removed]");
  });

  it("takes out MAC addresses and user folders, and keeps the rest of the path", () => {
    const { text, removed } = clean("wifi 00:1A:2b:3C:4d:5E\nC:\\Users\\jane.doe\\Desktop\\kit\nC:/Users/jane/x\n/home/sam/kit and /Users/kim/kit");
    expect(text).not.toMatch(/jane|sam|kim|00:1A/);
    expect(text).toContain("C:\\Users\\[you]\\Desktop\\kit");
    expect(text).toContain("/home/[you]/kit");
    expect(removed).toMatchObject({ macs: 1, folders: 4 });
  });

  it("never lets a key-sized hex run through, in any spelling", () => {
    const hex = "a5".repeat(512);
    const spaced = Array.from({ length: 80 }, () => "7f").join(" ");
    const escaped = "\\x41".repeat(64);
    const { text, removed } = clean(`k=${hex}\n${spaced}\nb'${escaped}'`);
    expect(text).not.toContain("a5a5a5");
    expect(text).not.toContain("7f 7f 7f");
    expect(text).not.toContain("\\x41\\x41");
    expect(removed.hex).toBe(3);
  });

  it("keeps the short hex a log needs (build ids, guards, USB ids)", () => {
    const line = "build 6e3881bef4e79192755008b689918250 guard 0x1234 = 8a05 USB 054C:0336";
    expect(clean(line).text).toBe(line);
  });

  it("takes out names it is given, whatever their case", () => {
    const { text, removed } = clean("PC DESKTOP-ABC123 user Jane", ["desktop-abc123", "jane", "x"]);
    expect(text).toBe("PC [name removed] user [name removed]");
    expect(removed.words).toBe(2);
    expect(removedText(removed)).toBe("Taken out: 2 names.");
    expect(removedText(clean("nothing").removed)).toBe("Nothing needed taking out.");
  });

  it("cleaning twice changes nothing more", () => {
    const once = clean("serial: 3812345 at C:\\Users\\jane\\x, 00:1A:2B:3C:4D:5E").text;
    expect(clean(once)).toEqual({ text: once, removed: { serials: 0, macs: 0, folders: 0, hex: 0, words: 0 } });
  });

  // The same cases the catalogue's cleaner is tested on (test_import_report.py).
  const cases = (JSON.parse(readFileSync(sample("cleaning.json"), "utf8")) as { cases: { name: string; in: string; out: string }[] }).cases;

  it("has the shared cases to read", () => {
    expect(cases.length).toBeGreaterThanOrEqual(10);
  });

  it.each(cases)("the shared case: $name", (c) => {
    const once = clean(c.in);
    expect(once.text).toBe(c.out);
    // Clean text stays as it is, and nothing is counted as taken out of it.
    expect(clean(once.text)).toEqual({ text: c.out, removed: { serials: 0, macs: 0, folders: 0, hex: 0, words: 0 } });
  });
});

describe("titles", () => {
  it("a problem's title is its first line, cut on a whole word, cleaned once", () => {
    const r = buildReport(base({ kind: "problem", note: "The camera froze. serial: 3812345, log at C:\\Users\\jane\\Desktop\\x.txt and more words\nsecond line" }));
    expect(r.title).toBe("[Problem] ILCE-7M4 6.02: The camera froze. serial: [serial removed], log at…");
    expect(r.title).not.toContain("removed] removed]");
  });

  it("a report without a camera has no empty place where one would stand", () => {
    expect(buildReport(base({ camera: undefined, choice: undefined })).title).toBe("[Test] a change, works");
    expect(buildReport(base({ camera: undefined })).title).toBe("[Test] Big 6 Home Screen on a movie custom key, works");
  });

  it("a problem with no note yet is titled with the choice, after a colon", () => {
    expect(buildReport(base({ kind: "problem", note: "", choice: "4K open gate" })).title).toBe("[Problem] ILCE-7M4 6.02: 4K open gate");
  });
});

describe("featuresOf (the demo's typed-in list)", () => {
  it("names what the choice uses", () => {
    expect(featuresOf({ ...DEFAULT_SELECTION, gate: "off", big6: true })).toEqual(["big6"]);
    expect(featuresOf({ ...DEFAULT_SELECTION, dsq: true, nr: "off" })).toEqual(["open-gate", "desqueeze", "nr"]);
  });
});

describe("buildReport", () => {
  it("gives the app's own reading a line of its own, cleaned, and never as the person's words", () => {
    const seen = "the try worked: everything on the card was put in place (2 module(s)); the camera stayed up a minute";
    const r = buildReport(base({ kind: "problem", note: "", seen, choice: "The start-up loader's RAM-only try" }));
    expect(r.full).toContain(`The app read: ${seen}`);
    expect(r.text).toContain("What went wrong:\n(nothing written)");
    expect(r.title).toBe("[Problem] ILCE-7M4 6.02: The start-up loader's RAM-only try");
    // What the camera wrote can be inside it: cleaned like everything else, and on one line.
    const dirty = buildReport(base({ seen: "the try did not count as worked: module x was refused: serial: 3812345\nat C:\\Users\\jane\\x" }));
    expect(dirty.full).not.toContain("3812345");
    expect(dirty.full).not.toContain("jane");
    expect(dirty.full).toMatch(/^The app read: the try did not count as worked: module x was refused: .*$/m);
    expect(dirty.removed.serials + dirty.removed.folders).toBeGreaterThan(0);
    // Without one, the report has no such line.
    expect(buildReport(base()).full).not.toContain("The app read:");
  });

  it("gives what the camera's own log says one line, cleaned, and leaves the facts block as it is", () => {
    const restart = "The camera's own log (read 2026-12-25 09:05:07, ILCE-7M4 6.02): 1 restart since the log was last cleared, 1 of them after a crash; newest crash: task CAM_VD_SEQUENCE, cause data abort, pc 0x00432342, lr 0x00432335.";
    const r = buildReport(base({ kind: "problem", restart }));
    expect(r.full.split("\n")).toContain(restart);
    expect(r.text.split("\n")).toContain(restart);
    const facts = (o: Partial<ReportSource>) => readMachineBlock(buildReport(base({ kind: "problem", ...o })).full);
    expect(facts({ restart })).toEqual(facts({}));
    const dirty = buildReport(base({ restart: "The camera's own log: task X serial: 3812345\nat C:\\Users\\jane\\x" }));
    expect(dirty.full).not.toMatch(/3812345|jane/);
    expect(dirty.full).toMatch(/^The camera's own log: task X serial: .*$/m);
    expect(dirty.removed.serials + dirty.removed.folders).toBeGreaterThan(0);
    // An idea is about no run; and without a reading there is no such line.
    expect(buildReport(base({ kind: "idea", restart })).full).not.toContain("own log");
    expect(buildReport(base()).full).not.toContain("own log");
  });

  it("carries a facts block that reads back the same", () => {
    const r = buildReport(base());
    const m = readMachineBlock(r.full);
    expect(m).toEqual(r.machine);
    expect(m).toMatchObject({
      format: "alreport/2",
      spec: REPORT_SPEC,
      kind: "test",
      result: "works",
      demo: false,
      model: "ILCE-7M4",
      firmware: "6.02",
      identity: "read",
      video: "ntsc",
      route: "usb-kit",
      items: [{ feature: "big6", design: "big6_v1", file: "0123456789abcdef", outcome: "applied" }],
      steps: "1/1",
    });
    expect(r.title).toBe("[Test] ILCE-7M4 6.02: Big 6 Home Screen on a movie custom key, works");
  });

  it("names the data: each item's design, the camera file it came from, and what the camera did with it", () => {
    const r = buildReport(
      base({
        items: [
          { feature: "big6", design: "big6_v1", file: "0123456789abcdef", module: "big6-v1", outcome: "applied" },
          { feature: "example-step", design: "example_step_v2", file: null, outcome: "refused", reason: "a guard did not match" },
          { feature: "example-menu", design: null, file: null, outcome: "not-run" },
        ],
      }),
    );
    expect(r.machine.items).toEqual([
      { feature: "big6", design: "big6_v1", file: "0123456789abcdef", module: "big6-v1", outcome: "applied" },
      { feature: "example-step", design: "example_step_v2", file: null, outcome: "refused", reason: "a guard did not match" },
      { feature: "example-menu", design: null, file: null, outcome: "not-run" },
    ]);
    expect(r.full).toContain("What the camera did:\n- big6 (big6_v1): applied\n- example-step (example_step_v2): refused (a guard did not match)\n- example-menu: not run");
  });

  it("says under which conditions: the video system, the dial at the start, the loader, the day, how it ended", () => {
    const r = buildReport(
      base({
        camera: { ...camera, video: "pal" },
        start: "movie",
        route: "card",
        loader: { version: "1.8", build: "0f".repeat(16), state: "installed", coreApi: 4 },
        session: "1a2b3c4d",
        ended: "finished",
        date: "2026-12-13",
        engine: "0.5.0",
        catalogue: "fedcba9876543210",
      }),
    );
    expect(r.machine).toMatchObject({
      video: "pal",
      start: "movie",
      route: "card",
      loader: { version: "1.8", build: "0f".repeat(16), state: "installed", core_api: 4 },
      session: "1a2b3c4d",
      ended: "finished",
      date: "2026-12-13",
      engine: "0.5.0",
      catalogue: "fedcba9876543210",
    });
    expect(r.full).toContain("firmware 6.02 (read from the camera), PAL, dial on MOVIE at the start");
    expect(r.full).toContain(`Loader: 1.8 (build ${"0f".repeat(16)}), installed`);
    expect(r.full).toContain("; engine 0.5.0; catalogue fedcba9876543210) on windows");
  });

  it("never guesses a fact: what the app does not know is null", () => {
    const m = buildReport(base({ camera: { ...camera, video: "ask", identity: "picked" }, date: "13 December" })).machine;
    expect(m).toMatchObject({ video: null, identity: "picked", start: null, loader: null, probe: null, session: null, ended: null, date: null, engine: null, catalogue: null });
    expect(buildReport(base({ camera: { ...camera, video: "ask", identity: "picked" } })).full).toContain("(picked in the app), NTSC/PAL not set");
  });

  it("names no camera unless one was given", () => {
    const r = buildReport(base({ kind: "problem", camera: undefined, note: "The window is blank" }));
    expect(r.machine).toMatchObject({ model: null, firmware: null, identity: null, video: null });
    expect(r.full).not.toContain("Camera:");
    expect(new URL(r.url).searchParams.get("camera")).toBeNull();
  });

  it("carries a first try's facts about the body, cleaned and kept short", () => {
    const r = buildReport(
      base({
        route: "ram",
        probe: { app_pid: 514, etc_free_kb: 2048, boot_mode: "normal", card: "serial: 3812345 /dev/mmcblk0p1", long: "x".repeat(500), there: true, none: null },
      }),
    );
    expect(r.machine.probe).toMatchObject({ app_pid: 514, etc_free_kb: 2048, boot_mode: "normal", card: "serial: [serial removed] /dev/mmcblk0p1", there: true, none: null });
    expect(String(r.machine.probe?.long).length).toBe(MAX_REASON);
    expect(r.removed.serials).toBe(1);
    expect(buildReport(base({ probe: {} })).machine.probe).toBeNull();
  });

  it("cleans and shortens what the camera wrote about an item, and keeps the list bounded", () => {
    const many = Array.from({ length: MAX_ITEMS + 10 }, (_, n) => ({ feature: `f${n}`, design: null, file: null, outcome: "failed" as const, reason: `at C:\\Users\\jane\\x\n  line two ${"y".repeat(400)}` }));
    const r = buildReport(base({ items: many }));
    expect(r.machine.items.length).toBe(MAX_ITEMS);
    const reason = r.machine.items[0].reason ?? "";
    expect(reason.startsWith("at C:\\Users\\[you]\\x line two yyy")).toBe(true);
    expect(reason.length).toBe(MAX_REASON);
    expect(decodeURIComponent(r.url)).not.toContain("jane");
  });

  it("opens the right form with the fields filled, the required Result among them", () => {
    const r = buildReport(base());
    const u = new URL(r.url);
    expect(u.origin + u.pathname).toBe("https://github.com/Stormbreaker-248/fx3-patch-kit/issues/new");
    expect(u.searchParams.get("template")).toBe("test-report.yml");
    expect(u.searchParams.get("camera")).toBe("Alpha 7 IV (ILCE-7M4)");
    expect(u.searchParams.get("firmware")).toBe("6.02");
    expect(u.searchParams.get("result")).toBe("Works");
    expect(u.searchParams.get("seen")).toBe("The key opens the Big 6 Home Screen.");
    expect(u.searchParams.get("report")).toContain("```alreport");
    expect(r.complete).toBe(true);
    expect(new URL(buildReport(base({ result: "partly" })).url).searchParams.get("result")).toBe("Partly works");
    expect(new URL(buildReport(base({ result: "fails" })).url).searchParams.get("result")).toBe("Doesn't work");

    const p = new URL(buildReport(base({ kind: "problem", note: "It froze" })).url);
    expect(p.searchParams.get("template")).toBe("problem.yml");
    expect(p.searchParams.get("what")).toBe("It froze");
    expect(p.searchParams.get("result")).toBeNull();
    const i = new URL(buildReport(base({ kind: "idea", note: "Add a 4:3 size" })).url);
    expect(i.searchParams.get("template")).toBe("idea.yml");
    expect(i.searchParams.get("idea")).toBe("Add a 4:3 size");
    expect(i.searchParams.get("camera")).toBeNull();
  });

  it("keeps the link short: a long log is cut from the oldest end and the whole report goes by the clipboard", () => {
    const log = Array.from({ length: 3000 }, (_, n) => `line ${n} ${"x".repeat(40)}`);
    const r = buildReport(base({ log }));
    expect(r.url.length).toBeLessThanOrEqual(MAX_URL);
    expect(r.complete).toBe(false);
    const sent = new URL(r.url).searchParams.get("report") ?? "";
    expect(sent).toContain("copied the whole report to your clipboard");
    expect(sent).toContain("line 2999");
    expect(sent).not.toContain("line 0 ");
    // The facts block is never what is cut.
    expect(readMachineBlock(sent)).toEqual(r.machine);
    // The full report keeps the newest lines the report carries.
    expect(r.full).toContain("line 2999");
  });

  it("stays under the limit even when the note itself is huge", () => {
    const r = buildReport(base({ note: "y".repeat(20000) }));
    expect(r.url.length).toBeLessThanOrEqual(MAX_URL);
    expect(r.complete).toBe(false);
  });

  it("cleans everything that leaves: note, log, error, title", () => {
    const r = buildReport(
      base({
        kind: "problem",
        note: "My serial: 3812345, see C:\\Users\\jane\\log.txt",
        log: ["<SerialNumber>3812345</SerialNumber>", "a5".repeat(200)],
        error: "at C:\\Users\\jane\\app",
      }),
    );
    for (const s of [r.full, decodeURIComponent(r.url), r.title]) {
      expect(s).not.toContain("3812345");
      expect(s).not.toContain("jane");
      expect(s).not.toContain("a5a5a5a5");
    }
    expect(r.removed.serials).toBe(2);
    expect(r.removed.hex).toBe(1);
  });

  it("marks a demo run, so it never becomes a run record", () => {
    const r = buildReport(base({ demo: true }));
    expect(r.machine.demo).toBe(true);
    expect(r.full).toContain("demo run: nothing was sent to a camera");
  });

  it("a log with backticks cannot end its own fence", () => {
    const r = buildReport(base({ log: ["```", "after"] }));
    expect(readMachineBlock(r.full)).not.toBeNull();
    expect(r.full).toContain("````text\n```\nafter\n````");
  });

  it("counts the steps a past session had, though it doesn't list them", () => {
    const r = buildReport(base({ run: { title: "4K open gate", mode: "apply", steps: [], outcome: "Stopped", code: "", done: 3, total: 7 } }));
    expect(r.machine.steps).toBe("3/7");
    expect(r.full).toContain("after 3 of 7 steps");
  });

  it("only a test report with a result carries one", () => {
    expect(buildReport(base({ result: undefined })).machine.result).toBeNull();
    expect(buildReport(base({ kind: "problem" })).machine.result).toBeNull();
  });
});

describe("the GitHub forms", () => {
  // The forms live in the repository's .github/ISSUE_TEMPLATE; a field the link fills must exist there, or GitHub drops it.
  const formText = (name: string) => readFileSync(repoFile(`.github/ISSUE_TEMPLATE/${name}`), "utf8");
  const formIds = (name: string) => new Set([...formText(name).matchAll(/^\s+id: ([a-z-]+)$/gm)].map((m) => m[1]));
  /** The ids of the fields a form will not submit without. */
  const required = (name: string) =>
    formText(name)
      .split(/^ {2}- type: /m)
      .filter((part) => /required: true/.test(part))
      .map((part) => part.match(/^\s+id: ([a-z-]+)$/m)?.[1]);

  it.each(["test", "problem", "idea"] as const)("every field the %s link fills is in its form", (kind) => {
    const r = buildReport(base({ kind }));
    const ids = formIds(r.form);
    const filled = [...new URL(r.url).searchParams.keys()].filter((k) => k !== "template" && k !== "title");
    expect(filled.length).toBeGreaterThan(0);
    for (const k of filled) expect(ids, `${r.form} has no field ${k}`).toContain(k);
  });

  it.each(["test", "problem", "idea"] as const)("the %s link fills every field its form requires", (kind) => {
    const r = buildReport(base({ kind }));
    const filled = new Set(new URL(r.url).searchParams.keys());
    const need = required(r.form);
    expect(need.length).toBeGreaterThan(0);
    for (const id of need) expect(filled, `${r.form} requires ${id}, which the link leaves empty`).toContain(id);
  });

  it("the Result the link fills is one of the form's own options", () => {
    const options = [...formText("test-report.yml").matchAll(/^ {8}- (.+)$/gm)].map((m) => m[1]);
    for (const result of ["works", "partly", "fails"] as const)
      expect(options).toContain(new URL(buildReport(base({ result })).url).searchParams.get("result"));
  });
});

describe("a whole report, as the catalogue's tests read it", () => {
  // A card of three modules on an installed loader, read back after a start on MOVIE. Every value is made up, and the
  // two features the catalogue does not have are there so import-report's skipping is tested on a real report.
  const source: ReportSource = {
    kind: "test",
    result: "works",
    note: "The key opens the Big 6 Home Screen.\nMy serial: 3812345",
    camera: { model: "ILCE-7M4", name: "Alpha 7 IV", firmware: "6.02", video: "pal", identity: "read" },
    choice: "My card: Big 6 and two made-up modules",
    items: [
      { feature: "big6", design: "big6_v1", file: "0123456789abcdef", module: "big6-v1", outcome: "applied" },
      { feature: "example-menu", design: null, file: null, module: "example-menu-v1", outcome: "applied" },
      { feature: "example-step", design: null, file: null, module: "example-step-v1", outcome: "refused", reason: "a check before the write did not pass" },
    ],
    route: "card",
    start: "movie",
    loader: { version: "1.8", build: "0f".repeat(16), state: "installed", coreApi: 4 },
    session: "1a2b3c4d",
    ended: "finished",
    date: "2026-12-13",
    engine: "0.5.0",
    catalogue: "fedcba9876543210",
    run: { title: "Reading the loader's report", mode: "verify", steps: ["Read the report over USB"], outcome: "Finished", code: "OK", done: 1 },
    log: ["module big6-v1: applied", "module example-step-v1: refused"],
    demo: false,
    os: "windows",
  };
  // The app's own version and build id change with every release; the samples carry stand-ins, so they don't.
  const steady = (text: string) => text.replaceAll(BUILD_ID, "0".repeat(32)).replaceAll(`${PRODUCT_NAME} ${VERSION} `, "Arcane Lantern Patch Kit 0.0.0 ").replaceAll(`"app":"${VERSION}"`, '"app":"0.0.0"');
  const report = buildReport(source);
  const saved = steady(report.text);
  // What GitHub shows for a submitted form: each field's label as a heading, then what was filled in.
  const form = readFileSync(repoFile(".github/ISSUE_TEMPLATE/test-report.yml"), "utf8");
  const labels = new Map([...form.matchAll(/^ {4}id: ([a-z-]+)\n {4}attributes:\n {6}label: (.+)$/gm)].map((m) => [m[1], m[2]]));
  const fields = new URL(report.url).searchParams;
  const issue = `${[...labels].map(([id, label]) => `### ${label}\n\n${steady(fields.get(id) ?? "_No response_")}`).join("\n\n")}\n`;

  it("reads the form's six fields", () => {
    expect([...labels.keys()]).toEqual(["camera", "firmware", "option", "result", "seen", "report"]);
  });

  it.each([
    ["test_v2_saved.md", saved],
    ["test_v2_issue.md", issue],
  ])("%s is what the app makes", (name, text) => {
    if (process.env.ALPK_UPDATE_SAMPLES === "1") writeFileSync(sample(name), text, "utf8");
    expect(readFileSync(sample(name), "utf8")).toBe(text);
  });

  it("the sample holds no serial number and no line ending but LF", () => {
    for (const text of [saved, issue]) {
      expect(text).not.toContain("3812345");
      expect(text).not.toContain("\r");
    }
  });
});

describe("readMachineBlock", () => {
  it("ignores text that is not an alreport/2 block", () => {
    expect(readMachineBlock("no block")).toBeNull();
    expect(readMachineBlock('```alreport\n{"format":"other/1"}\n```')).toBeNull();
    expect(readMachineBlock('```alreport\n{"format":"alreport/1"}\n```')).toBeNull();
    // alreport/2 without its format's own id, or with another, was not made by the app.
    expect(readMachineBlock('```alreport\n{"format":"alreport/2"}\n```')).toBeNull();
    expect(readMachineBlock(`\`\`\`alreport\n{"format":"alreport/2","spec":"${"0".repeat(32)}"}\n\`\`\``)).toBeNull();
    expect(readMachineBlock(`\`\`\`alreport\n{"format":"alreport/2","spec":"${REPORT_SPEC}"}\n\`\`\``)).toEqual({ format: "alreport/2", spec: REPORT_SPEC });
    expect(readMachineBlock("```alreport\nnot json\n```")).toBeNull();
  });
});
