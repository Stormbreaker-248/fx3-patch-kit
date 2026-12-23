// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Shapes the screens use. These are interface types for the demo, NOT the catalogue format: the real data format is
// designed later, and the stubs in this folder will be replaced by calls to the core.

/** How far a feature has come on one body. */
export type Status = "works" | "test" | "emulated" | "putback" | "planned" | "unknown" | "none";

export interface Body {
  id: string;
  /** The full name ("Alpha 7 IV"). */
  name: string;
  /** The short name the catalogue and the matrix use ("A7 IV"). */
  short: string;
  model: string;
  /** Every name a read firmware's own files give this body, when they give more than its model (the FX6's: ILME-FX6,
   *  ILME-FX6T, ILME-FX6V). A camera says the one it was sold as. */
  names?: string[];
  family: string;
  /** The firmware the app offers for this body. */
  firmware: string[];
  /** Of those, the ones whose facts the catalogue has read; the others are offered by name only. */
  read: string[];
  line: "Alpha" | "Cinema Line" | "ZV";
  /** One line on where the work stands, from the public kit's README. */
  stage: string;
  /** The public kit's version, when it has one. */
  kit?: string;
  /** The public kit's repository. */
  repo?: string;
  /** Where this body's menus keep the version and the USB mode. */
  menus: BodyMenus;
  /** The Plans tab's cells: where the public kit stands, in its own words (catalogue/plans.toml's columns). */
  plans: Record<string, Status>;
}

/** Menu paths a person follows on the camera. `usb` is left out when the kit's README doesn't give it. */
export interface BodyMenus {
  version: string;
  usb?: string;
}

export type Connection = "none" | "msc" | "service";

export interface RunStep {
  id: string;
  label: string;
  detail?: string;
}

/**
 * How a run ended. The interface turns a code into plain words and one next thing to do (src/lib/runText.ts), so the
 * core never has to send sentences and the words can be translated.
 */
/** CAMERA_BETWEEN: no camera in a mode a job can use, but one between its USB modes (after a run it shows as another
 * device for a while). */
export type RunCode = "OK" | "STOPPED" | "NO_CAMERA" | "CAMERA_BETWEEN" | "STEP_REFUSED";

export type RunEvent =
  | { kind: "log"; line: string }
  | { kind: "step"; index: number; state: "running" | "done" | "failed" }
  | { kind: "wait"; message: string }
  | { kind: "done"; ok: boolean; code: RunCode; message: string; failedAt?: number; done?: number };
