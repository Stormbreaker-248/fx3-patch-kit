// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original.

import { describe, expect, it } from "vitest";
import type { RunEvent } from "@/stubs/types";
import { isProven } from "./confirm";
import type { LoaderEvent, LoaderOutcome } from "./loader";
import { RAM_STEPS, ramPatchFor, ramRunner, ramStepStatus } from "./ram";

describe("the battery patch over USB", () => {
  it("is for the FX3 on 7.02 only", () => {
    expect(ramPatchFor("ILME-FX3", "7.02")).toBe(true);
    for (const [m, f] of [["ILME-FX3", "7.01"], ["ILME-FX3A", "2.02"], ["ILME-FX30", "7.02"], ["ILCE-7M4", "6.02"]]) expect(ramPatchFor(m, f)).toBe(false);
  });

  it("checks before it writes", () => {
    expect(RAM_STEPS[1].apply.map((s) => s.id)).toEqual(["check", "apply"]);
    expect(RAM_STEPS[2].apply.map((s) => s.id)).toEqual(["check", "apply", "check 2", "apply 2"]);
  });

  it("calls both versions proven: each ran on an FX3", () => {
    const status = (v: 1 | 2) => RAM_STEPS[v].apply.map((s) => ramStepStatus("apply", s));
    expect(status(1)).toEqual(["works", "works"]);
    expect(status(2)).toEqual(["works", "works", "works", "works"]);
    expect(isProven(status(1).map((s) => ({ status: s })))).toBe(true);
    expect(isProven(status(2).map((s) => ({ status: s })))).toBe(true);
  });

  it("asks the core for its own command and passes the camera's answer on", async () => {
    const asked: unknown[] = [];
    const ch = { onmessage: (_: LoaderEvent) => {} };
    const out: LoaderOutcome = {
      ok: false, code: "STEP_REFUSED", message: "refused", done: 0, failedAt: 0, log: [], deviceinfoSha256: null, report: null, finalReport: false,
      steps: [{ name: "check", library: "", sha256: "", ok: false, text: "", report: "sites: 0 stock\n" }],
    };
    const events: RunEvent[] = [];
    await ramRunner({ action: "apply", version: 2, model: "ILME-FX3", firmware: "7.02" }, {
      channel: () => ch,
      invoke: async <T,>(cmd: string, args: Record<string, unknown>) => {
        asked.push([cmd, args.request]);
        ch.onmessage({ kind: "step", index: 0, state: "failed", text: "" });
        return out as T;
      },
    })({ onEvent: (e) => events.push(e), signal: new AbortController().signal });
    expect(asked).toEqual([["ram_run", { action: "apply", version: 2, model: "ILME-FX3", firmware: "7.02" }]]);
    expect(events[0]).toEqual({ kind: "step", index: 0, state: "failed" });
    expect(events.some((e) => e.kind === "log" && e.line.includes("sites: 0 stock"))).toBe(true);
    expect(events.at(-1)).toMatchObject({ kind: "done", ok: false, code: "STEP_REFUSED", failedAt: 0 });
  });
});
