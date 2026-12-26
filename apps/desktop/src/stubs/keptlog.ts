// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO: a made-up answer to "Why did the camera restart?", for a browser preview. Nothing was read from a camera, the
// addresses are no camera's, and the store marks it as a demo, so no report carries it.

import type { LoaderOutcome } from "@/lib/loader";

export const demoRestart = (model: string, firmware: string): LoaderOutcome => ({
  ok: true,
  code: "OK",
  message: "demo",
  done: 1,
  failedAt: null,
  steps: [],
  log: [],
  deviceinfoSha256: null,
  report: null,
  finalReport: false,
  restart: {
    model,
    firmware,
    kept: true,
    restarts: 1,
    afterCrash: 1,
    newestAfterCrash: true,
    openCrash: false,
    crashes: [{ task: "CAM_VD_SEQUENCE", cause: "data abort", pc: "0x00123456", lr: "0x00123449", ownStop: true, seconds: 41.7, frameRate: 59.9 }],
    overwritten: false,
    switchClearsLog: null,
    text: "A made-up log of the browser preview: nothing was read from a camera.\n",
  },
});
