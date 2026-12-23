// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original.

import { describe, expect, it } from "vitest";
import type { RunEvent } from "@/stubs/types";
import { isProven } from "./confirm";
import type { LoaderEvent, LoaderOutcome } from "./loader";
import { RAM_STATUS, RAM_STEPS, type RamStyle, ramPatchFor, ramRunner, ramStepStatus, ramTitle } from "./ram";

describe("the battery patches over USB", () => {
  it("is for the FX3 on 7.02 only", () => {
    expect(ramPatchFor("ILME-FX3", "7.02")).toBe(true);
    for (const [m, f] of [["ILME-FX3", "7.01"], ["ILME-FX3A", "2.02"], ["ILME-FX30", "7.02"], ["ILCE-7M4", "6.02"]]) expect(ramPatchFor(m, f)).toBe(false);
  });

  it("checks everything before it writes", () => {
    const ids = (s: RamStyle) => RAM_STEPS[s].apply.map((x) => x.id);
    const checks = ["check", "check playback", "check oem", "check custom"];
    expect(ids("oem")).toEqual([...checks, "put back custom", "apply", "apply playback", "apply oem"]);
    expect(ids("custom")).toEqual([...checks, "put back oem", "apply", "apply playback", "apply custom"]);
  });

  it("removes either patch completely, with the same steps", () => {
    for (const s of ["oem", "custom"] as const) expect(RAM_STEPS[s].putback.map((x) => x.id)).toEqual(["put back custom", "put back oem", "put back playback", "put back"]);
    expect(ramTitle("oem", "putback")).toBe("Remove: Battery Warning Patch - OEM Style");
  });

  it("calls both patches proven: every step has run on an FX3", () => {
    const proven = (s: RamStyle) => isProven(RAM_STEPS[s].apply.map((x) => ({ status: ramStepStatus("apply", x) })));
    expect([proven("oem"), RAM_STATUS.oem]).toEqual([true, "works"]);
    expect([proven("custom"), RAM_STATUS.custom]).toEqual([true, "works"]);
  });

  it("asks the core for its own command and passes the camera's answer on", async () => {
    const asked: unknown[] = [];
    const ch = { onmessage: (_: LoaderEvent) => {} };
    const out: LoaderOutcome = {
      ok: false, code: "STEP_REFUSED", message: "refused", done: 0, failedAt: 0, log: [], deviceinfoSha256: null, report: null, finalReport: false,
      steps: [{ name: "check", library: "", sha256: "", ok: false, text: "", report: "sites: 0 stock\n" }],
    };
    const events: RunEvent[] = [];
    await ramRunner({ action: "apply", style: "custom", model: "ILME-FX3", firmware: "7.02" }, {
      channel: () => ch,
      invoke: async <T,>(cmd: string, args: Record<string, unknown>) => {
        asked.push([cmd, args.request]);
        ch.onmessage({ kind: "step", index: 0, state: "failed", text: "" });
        return out as T;
      },
    })({ onEvent: (e) => events.push(e), signal: new AbortController().signal });
    expect(asked).toEqual([["ram_run", { action: "apply", style: "custom", model: "ILME-FX3", firmware: "7.02" }]]);
    expect(events[0]).toEqual({ kind: "step", index: 0, state: "failed" });
    expect(events.some((e) => e.kind === "log" && e.line.includes("sites: 0 stock"))).toBe(true);
    expect(events.at(-1)).toMatchObject({ kind: "done", ok: false, code: "STEP_REFUSED", failedAt: 0 });
  });
});
