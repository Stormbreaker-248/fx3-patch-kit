// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Finding the camera, read-only. In the desktop app the core lists the Sony devices on USB (src-tauri/src/usb.rs);
// nothing is sent to the camera and nothing on the computer changes. In a browser there is no USB, and the pages keep
// their demo. `findOutcome` turns what was found into one plain sentence and the app's connection state.
//
// Reading the model and firmware asks the camera, read-only (src-tauri/src/usb.rs identify_camera): in Mass Storage
// Sony's model query gives the model only; in PC Remote mode PTP's GetDeviceInfo gives model and firmware.
// `identityOutcome` compares the answer with what the app has.

import { findCameras, identifyCamera } from "@/lib/api";
import { BETWEEN_WAIT } from "@/lib/runText";
import { useApp } from "@/store/app";
import { BODIES, menusOf } from "@/lib/bodies";
import type { Body, Connection } from "@/stubs/types";

/** One connected Sony device (src-tauri/src/usb.rs, UsbCamera). */
export interface UsbCamera {
  vid: number;
  pid: number;
  /** "between": a camera between its USB modes after a run (another USB id for a while); nothing can be sent to it. */
  mode: "msc" | "service" | "ptp" | "between";
  access: "ready" | "zadig" | "needs-driver";
  driver: string | null;
  product: string | null;
  text: string;
}

export interface DriverStatus {
  needed: boolean;
  installed: string[];
}

export type FindProblem = "none-found" | "several" | "needs-driver" | "between" | "error";

export interface FindOutcome {
  connection: Connection;
  /** The one camera found, when there is exactly one. */
  camera: UsbCamera | null;
  /** The body the device named itself as, when its product name says so. */
  body: Body | null;
  problem: FindProblem | null;
  /** What happened, in one or two plain sentences. */
  text: string;
  at: string;
}

const hex = (n: number) => n.toString(16).toUpperCase().padStart(4, "0");
export const usbId = (c: Pick<UsbCamera, "vid" | "pid">) => `${hex(c.vid)}:${hex(c.pid)}`;

/** The model and every other name the catalogue's firmware files give a body (Body.names). */
export const namesOf = (b: Body): string[] => [b.model, ...(b.names ?? []).filter((n) => n !== b.model)];

/** The body one of whose names appears, as a whole word, in the device's product name. */
export function matchBody(product: string | null, bodies: Body[] = BODIES): Body | null {
  if (!product) return null;
  const p = product.toUpperCase();
  const word = (n: string) => new RegExp(`(^|[^A-Z0-9-])${n.toUpperCase().replace(/[-]/g, "\\-")}($|[^A-Z0-9-])`).test(p);
  const hits = bodies.filter((b) => namesOf(b).some(word));
  return hits.length === 1 ? hits[0] : null;
}

/** What the found devices mean for the person. */
export function findOutcome(found: UsbCamera[] | { error: string }, now = new Date()): FindOutcome {
  const at = now.toISOString();
  const none = { camera: null, body: null, at };
  if (!Array.isArray(found)) return { ...none, connection: "none", problem: "error", text: `Looking for the camera didn't work: ${found.error}` };
  if (found.length === 0)
    return {
      ...none,
      connection: "none",
      problem: "none-found",
      text: "No Sony camera was found. Check it is switched on, USB Connection Mode is Mass Storage, and the cable is one that carries data.",
    };
  if (found.length > 1)
    return { ...none, connection: "none", problem: "several", text: `${found.length} Sony devices are connected. Leave only the camera plugged in, then look again.` };
  const camera = found[0];
  const body = matchBody(camera.product);
  const which = body ? `It says it is the ${body.name}.` : "It doesn't say which model it is over USB, so pick it below.";
  if (camera.mode === "between")
    return {
      connection: "none",
      camera,
      body,
      at,
      problem: "between",
      text: `The camera is on USB as ${usbId(camera)}, between modes: after a run it shows as another device for a while. ${BETWEEN_WAIT}, then look again. Nothing was sent.`,
    };
  if (camera.access === "needs-driver")
    return {
      connection: "none",
      camera,
      body,
      at,
      problem: "needs-driver",
      text: `A Sony camera is connected, but Windows has its own driver on it (${camera.driver ?? "none"}), so the app can't reach it yet. The app can set up a driver for it: press “Set up the camera driver”. Nothing was sent.`,
    };
  if (camera.mode === "ptp")
    return {
      connection: "none",
      camera,
      body,
      at,
      problem: null,
      text: "Found in PC Remote mode. The app can read its model and firmware now. To apply, set USB Connection Mode to Mass Storage afterwards.",
    };
  const where = camera.mode === "msc" ? "Found in Mass Storage" : "Found in service mode";
  const how = camera.access === "zadig" ? ", with the driver Zadig set up" : "";
  return { connection: camera.mode, camera, body, at, problem: null, text: `${where}${how}. ${which}` };
}

/**
 * Look for the camera and keep the answer in the app: the connection state, the outcome, and the body when the device
 * named it (the firmware stays the person's pick: it is only read from the camera in a session). Null outside the
 * desktop app, where the pages keep their demo.
 */
export async function lookForCamera(): Promise<FindOutcome | null> {
  const found = await findCameras();
  if (found === null) return null;
  const out = findOutcome(found);
  const app = useApp.getState();
  app.setConnection(out.connection);
  app.setLastFind(out);
  if (out.body) app.setBody(out.body.id, out.body.id === app.bodyId && out.body.firmware.includes(app.firmware) ? app.firmware : out.body.firmware[0]);
  return out;
}

/** What the camera said about itself (src-tauri/src/usb.rs, CameraIdentity). No serial number. */
export interface CameraIdentity {
  route: "mass-storage" | "ptp" | "windows";
  vid: number;
  pid: number;
  manufacturer: string | null;
  model: string;
  modelCode: string | null;
  firmware: string | null;
  log: string[];
}

export type IdentityProblem = "unknown-body" | "firmware" | "error";

export interface IdentityOutcome {
  identity: CameraIdentity | null;
  body: Body | null;
  /** The firmware as the app lists it ("6.02"), when the camera gave one. */
  firmware: string | null;
  /** The camera's firmware is one the app has for this body. */
  firmwareKnown: boolean;
  problem: IdentityProblem | null;
  text: string;
  at: string;
}

/** "6.02" from "6.02", "Ver.6.02" or "6.02.00"; null when there is no version in it. */
export function firmwareOf(s: string | null): string | null {
  const m = s?.match(/(\d+)\.(\d{1,2})/);
  return m ? `${Number(m[1])}.${m[2].padStart(2, "0")}` : null;
}

/** What the camera's answer means: which body, and whether the app has its firmware. */
export function identityOutcome(found: CameraIdentity | { error: string }, bodies: Body[] = BODIES, now = new Date()): IdentityOutcome {
  const at = now.toISOString();
  if ("error" in found)
    return { identity: null, body: null, firmware: null, firmwareKnown: false, problem: "error", text: `Asking the camera didn't work: ${found.error}`, at };
  const said = found.model.trim().toUpperCase();
  const body = bodies.find((b) => namesOf(b).some((n) => n.toUpperCase() === said)) ?? matchBody(found.model, bodies);
  const firmware = firmwareOf(found.firmware);
  const base = { identity: found, body, firmware, at };
  if (!body)
    return { ...base, firmwareKnown: false, problem: "unknown-body", text: `The camera says it is a ${found.model}, which this app doesn't have yet.` };
  if (!firmware)
    return {
      ...base,
      firmwareKnown: false,
      problem: null,
      text: `The camera says it is the ${body.name}. Its firmware isn't in this answer: check ${menusOf(body).version}, or read it again with USB Connection Mode on PC Remote.`,
    };
  if (!body.firmware.includes(firmware))
    return {
      ...base,
      firmwareKnown: false,
      problem: "firmware",
      text: `The camera says it is the ${body.name} on firmware ${firmware}. The app has ${body.firmware.join(" or ")} only, so nothing would apply.`,
    };
  return { ...base, firmwareKnown: true, problem: null, text: `The camera says it is the ${body.name} on firmware ${firmware}. The app has that.` };
}

/**
 * Ask the camera its model and firmware and keep the answer: the body (and the firmware, when the app has it) are set
 * from it. Null outside the desktop app.
 */
export async function readCamera(): Promise<IdentityOutcome | null> {
  const found = await identifyCamera();
  if (found === null) return null;
  const out = identityOutcome(found);
  const app = useApp.getState();
  app.setLastIdentity(out);
  // "read" only when the camera gave both the model and a firmware the app has; otherwise the firmware is the person's pick.
  if (out.body && out.firmwareKnown && out.firmware) app.setBody(out.body.id, out.firmware, "read");
  else if (out.body) app.setBody(out.body.id, out.body.id === app.bodyId ? app.firmware : out.body.firmware[0]);
  return out;
}

/** What a driver change did (src-tauri/src/usb.rs, DriverChange). */
export interface DriverChange {
  ok: boolean;
  /** The elevated step's report, device serials removed. */
  report: string;
  /** The app's driver packages afterwards. */
  installed: string[];
}

/** Set up the app's driver, replace Zadig's with it (developer mode), or put the drivers back. */
export type DriverKind = "install" | "replace" | "restore";

export interface DriverOutcome {
  ok: boolean;
  text: string;
  /** What Windows said, for "show details". */
  report: string | null;
}

/** A driver change in plain words. */
export function driverOutcome(kind: DriverKind, r: DriverChange | { error: string }): DriverOutcome {
  if ("error" in r) {
    const declined = /declined/i.test(r.error);
    return {
      ok: false,
      report: declined ? null : r.error,
      text: declined
        ? "You said no to Windows' permission prompt, so nothing was changed."
        : kind === "restore"
          ? "The drivers weren't put back. Nothing was changed."
          : kind === "replace"
            ? "Zadig's driver wasn't replaced. Nothing was changed."
            : "The driver wasn't set up. Nothing was changed.",
    };
  }
  if (!r.ok)
    return {
      ok: false,
      report: r.report,
      text:
        kind === "restore"
          ? "Putting the drivers back didn't finish. What Windows said is in the details."
          : kind === "replace"
            ? "Zadig's driver wasn't replaced. What Windows said is in the details."
            : "The driver wasn't set up. What Windows said is in the details.",
    };
  return {
    ok: true,
    report: r.report,
    text:
      kind === "install"
        ? "The camera driver is set up. Unplug the camera, plug it in again, then look for it again."
        : kind === "replace"
          ? "The app's driver now has the camera. Unplug it, plug it in again, then look again. Kits that use Zadig's driver can't reach it until you put the drivers back."
          : "The camera goes back to the driver it had before: Zadig's, if it is on this PC, otherwise Windows' own (and its card shows as a drive). Unplug it and plug it in again.",
  };
}
