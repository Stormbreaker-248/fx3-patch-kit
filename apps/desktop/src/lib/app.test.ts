// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Small pure pieces: addresses, the screens table, the words for how a run ended, the glossary, slot room.

import { describe, expect, it } from "vitest";
import { ALL_NAV, MORE_ITEMS, NAV_PRIMARY, inMoreTools, navItem } from "@/components/shell/nav";
import { coreForUse, slotsFor, slotsFrom, TRY_CORE_API } from "@/stubs/extensions";
import type { RunMode } from "@/stubs/runs";
import type { RunCode } from "@/stubs/types";
import { GLOSSARY } from "./glossary";
import { PAGES, parseRoute } from "./router";
import { runOutcomeText } from "./runText";

describe("parseRoute", () => {
  it("opens the home page for an empty or unknown address", () => {
    expect(parseRoute("").page).toBe("start");
    expect(parseRoute("#/").page).toBe("start");
    expect(parseRoute("#/nowhere").page).toBe("start");
    expect(parseRoute("", "camera").page).toBe("camera");
    expect(parseRoute("#/nowhere", "patches").page).toBe("patches");
  });

  it("reads the page and its parameters", () => {
    const r = parseRoute("#/pico?tab=power&x=1");
    expect(r.page).toBe("pico");
    expect(r.params.get("tab")).toBe("power");
    expect(r.params.get("x")).toBe("1");
    expect(parseRoute("#/patches", "camera").page).toBe("patches");
  });
});

describe("the screens table", () => {
  it("lists every page once", () => {
    expect(ALL_NAV.map((n) => n.page).sort()).toEqual([...PAGES].sort());
  });

  it("keeps the first tier short and puts the rest under More tools", () => {
    expect(NAV_PRIMARY.map((n) => n.page)).toEqual(["start", "camera", "patches", "support"]);
    expect(MORE_ITEMS).toHaveLength(8);
    expect(inMoreTools("loader")).toBe(true);
    expect(inMoreTools("setup")).toBe(true);
    expect(inMoreTools("start")).toBe(false);
    expect(inMoreTools("settings")).toBe(false);
  });

  it("says what is and isn't real on every screen that is not real yet, and what it waits for", () => {
    for (const n of ALL_NAV) {
      if (n.readiness === "real") continue;
      expect(n.state, n.page).toBeTruthy();
      expect(n.waitsFor, n.page).toBeTruthy();
    }
    expect(navItem("settings").readiness).toBe("real");
  });
});

describe("runOutcomeText", () => {
  const text = (code: RunCode, mode: RunMode = "apply", extra: { done?: number; failedAt?: number } = {}) => runOutcomeText({ code, mode, message: "raw message", total: 6, ...extra });

  it("says how to undo after an apply", () => {
    const t = text("OK", "apply", { done: 6 });
    expect(t.tone).toBe("ok");
    expect(t.next).toMatch(/battery out for 10 seconds/);
  });

  it("gives one next thing to do for every problem", () => {
    for (const code of ["NO_CAMERA", "CAMERA_BETWEEN", "STEP_REFUSED"] as const) {
      const t = text(code, "apply", { done: 2, failedAt: 2 });
      expect(t.tone, code).toBe("problem");
      expect(t.next, code).toBeTruthy();
    }
  });

  it("names the refused step and what is still in place", () => {
    const t = text("STEP_REFUSED", "apply", { done: 2, failedAt: 2 });
    expect(t.title).toBe("Step 3 was refused");
    expect(t.what).toMatch(/The 2 steps before it are in place until a cold boot/);
    expect(text("STEP_REFUSED", "apply", { done: 0, failedAt: 0 }).what).toMatch(/Nothing was changed/);
  });

  it("gives the core's reason when a check refused the run before any step", () => {
    const t = runOutcomeText({ code: "STEP_REFUSED", mode: "try", message: "The camera says it is a ILCE-1, not the ILCE-7M4 this was set up for. Nothing was sent.", total: 3 });
    expect(t.title).toBe("Refused before it began");
    expect(t.what).toMatch(/not the ILCE-7M4/);
  });

  it("tells a stopped apply to cold boot when something was already written", () => {
    const stopped = (mode: RunMode, done: number) => runOutcomeText({ code: "STOPPED", mode, message: "Stopped", total: 6, done });
    expect(stopped("apply", 3).next).toMatch(/Cold boot/);
    expect(stopped("apply", 0).next).toBeUndefined();
    expect(stopped("dry-run", 3).next).toBeUndefined();
    expect(stopped("apply", 0).what).toMatch(/You stopped it/);
  });

  it("says a stopped try did not start and a stopped install installed nothing", () => {
    const stopped = (mode: RunMode, done: number) => runOutcomeText({ code: "STOPPED", mode, message: "Stopped", total: 3, done });
    expect(stopped("try", 1).what).toBe("You stopped it after 1 of 3 steps, so the try did not start. What was sent lies unused on the camera's RAM disk.");
    expect(stopped("install", 2).what).toMatch(/after 2 of 3 steps, so nothing was installed/);
    for (const mode of ["try", "install"] as const) {
      expect(stopped(mode, 1).tone).toBe("neutral");
      expect(stopped(mode, 1).next).toMatch(/battery out for 10 seconds/);
      expect(stopped(mode, 0).what).toBe("You stopped it. Nothing more was sent.");
      expect(stopped(mode, 0).next).toBeUndefined();
    }
  });

  it("gives the reason, not the person, when a check stopped the run", () => {
    const t = runOutcomeText({ code: "STOPPED", mode: "verify", message: "step 1 (status): a result file is already on the RAM disk", total: 1 });
    expect(t.tone).toBe("problem");
    expect(t.what).toMatch(/^Step 1 \(status\): a result file/);
    expect(t.what).not.toMatch(/You stopped/);
  });

  it("says a camera between its USB modes needs a wait or a replug, not a cable check", () => {
    const t = text("CAMERA_BETWEEN", "install");
    expect(t.title).toBe("The camera is between USB modes");
    expect(t.next).toContain("within 3 minutes");
    expect(t.next).toContain("unplug the USB cable and plug it in again");
    expect(t.next).not.toContain("cable carries data");
  });

  it("never tells the person to clear the log that a reading is about", () => {
    const every = (["OK", "STOPPED", "NO_CAMERA", "CAMERA_BETWEEN", "STEP_REFUSED"] as const).flatMap((code) =>
      ["", "Stopped", "the camera's copy function failed"].flatMap((message) =>
        [0, 1].flatMap((done) => [undefined, 0].map((failedAt) => ({ code, t: runOutcomeText({ code, mode: "read-log", message, done, failedAt, total: 1 }) }))),
      ),
    );
    for (const { code, t } of every) {
      expect(`${t.title} ${t.what} ${t.next}`, code).not.toMatch(/cold boot|10 seconds|dial|cable, then/i);
      if (code === "NO_CAMERA" || code === "STEP_REFUSED") expect(t.next, code).toMatch(/do not switch the camera off, and leave the battery in/);
    }
    const t = text("STEP_REFUSED", "read-log", { failedAt: 0 });
    expect([t.tone, t.title, t.what]).toEqual(["problem", "The log was not read", "Raw message"]);
    // The person's own Stop is no problem.
    expect(runOutcomeText({ code: "STOPPED", mode: "read-log", message: "Stopped", total: 1 }).tone).toBe("neutral");
  });

  it("talks about the board, not the camera, when flashing", () => {
    expect(text("NO_CAMERA", "flash").title).toBe("No board found");
  });
});

describe("the glossary", () => {
  it("explains each word in a sentence or two", () => {
    for (const [id, g] of Object.entries(GLOSSARY)) {
      expect(g.term.length, id).toBeGreaterThan(2);
      expect(g.text.length, id).toBeGreaterThan(40);
      expect(g.text.length, id).toBeLessThan(280);
    }
  });
});

describe("slot room", () => {
  it("knows the A7 IV 6.02 loader's slots per core, and none for a body without a loader build", () => {
    expect(slotsFor("a7iv", "6.02", 1)).toEqual({ code: 0x10000, data: 0x4000 });
    expect(slotsFor("a7iv", "6.02", TRY_CORE_API)).toEqual({ code: 0x10000, data: 0x100000 });
    // From core API 4 the loader keeps the last 4 KiB of each slot for itself.
    expect(slotsFor("a7iv", "6.02", 4)).toEqual({ code: 0xf000, data: 0xff000 });
    expect(slotsFor("a7iv", "6.02")).toEqual({ code: 0xf000, data: 0xff000 });
    expect(slotsFor("a7iv", "6.03")).toBeNull();
    expect(slotsFor("a7iii", "4.04")).toBeNull();
  });

  it("says what a card can count on: the least its core and every newer one lend", () => {
    expect(slotsFrom("a7iv", "6.02", 1)).toEqual({ code: 0xf000, data: 0x4000 });
    expect(slotsFrom("a7iv", "6.02", TRY_CORE_API)).toEqual({ code: 0xf000, data: 0xff000 });
    expect(slotsFrom("a7iii", "4.04", 1)).toBeNull();
  });

  it("asks for the oldest core whose slots, and every newer core's, hold the blocks", () => {
    expect(coreForUse("a7iv", "6.02", { code: 8192, data: 4096 })).toBe(1);
    expect(coreForUse("a7iv", "6.02", { code: 0, data: 0x4001 })).toBe(3);
    expect(coreForUse("a7iv", "6.02", { code: 0, data: 0x100001 })).toBeNull();
    expect(coreForUse("a7iv", "6.02", { code: 0x10001, data: 0 })).toBeNull();
    // Core API 3 alone would hold these; the newest core doesn't, and a camera may carry it.
    expect(coreForUse("a7iv", "6.02", { code: 0, data: 0xff001 })).toBeNull();
    expect(coreForUse("a7iv", "6.02", { code: 0xf001, data: 0 })).toBeNull();
    expect(coreForUse("a7iv", "6.02", { code: 0xf000, data: 0xff000 }, TRY_CORE_API)).toBe(TRY_CORE_API);
    expect(coreForUse("a7iv", "6.02", { code: 0, data: 0 }, 2)).toBe(2);
    expect(coreForUse("a7iii", "4.04", { code: 0, data: 0 })).toBeNull();
  });
});
