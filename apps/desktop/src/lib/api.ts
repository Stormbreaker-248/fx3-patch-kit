// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The one door between the screens and the core. Real today: app_info, file pickers, links, saving a text file, finding
// the camera, asking it its model and firmware, the Windows driver steps, the run journal, the built-in catalogue, the
// start-up loader's jobs and reading the camera's own log of its restarts. Everything else is a demo stub. Real commands
// replace stubs here one at a time, and the screens don't change.

import type { CameraIdentity, DriverChange, DriverKind, DriverStatus, UsbCamera } from "@/lib/usb";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { BUILD_ID, VERSION } from "@/build";
import { PRODUCT_NAME } from "@/lib/edition";
import { useApp } from "@/store/app";
import type { ReportCamera } from "@/lib/report";
import { RAM_NAME, RAM_STEPS, type RamAction, type RamStyle, ramRunner, ramTitle } from "@/lib/ram";
import { useRun, type RunAbout, type RunRequest } from "@/store/run";
import { bodyById } from "@/lib/bodies";
import { LOADER_MODE, LOADER_STEPS, loaderJobWrites, loaderRunner, type LoaderOutcome, type LoaderRequest } from "@/lib/loader";
import type { CardFound, CardKeyInfo, CardMade } from "@/lib/setup";

export const inTauri = () => isTauri();

export interface AppInfo {
  product: string;
  version: string;
  buildId: string;
  os: string;
  arch: string;
  /** The engine's version (crates/engine); null in a browser preview, which has none. */
  engine: string | null;
  inTauri: boolean;
}

export async function getAppInfo(): Promise<AppInfo> {
  if (isTauri()) {
    const info = await invoke<Omit<AppInfo, "inTauri">>("app_info");
    return { ...info, inTauri: true };
  }
  const ua = navigator.userAgent;
  const os = /Mac/.test(ua) ? "macos" : /Linux/.test(ua) ? "linux" : "windows";
  return { product: PRODUCT_NAME, version: VERSION, buildId: BUILD_ID, os, arch: "browser preview", engine: null, inTauri: false };
}

export async function openExternal(url: string) {
  if (isTauri()) {
    const { openUrl } = await import("@tauri-apps/plugin-opener");
    await openUrl(url);
  } else {
    window.open(url, "_blank", "noopener");
  }
}

/** Opens a file picker. In a browser preview returns the first suggested name so the demo still flows. */
export async function pickFile(title: string, extensions: string[], demoName: string): Promise<string | null> {
  if (isTauri()) {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const r = await open({ title, multiple: false, directory: false, filters: [{ name: title, extensions }] });
    return typeof r === "string" ? r : null;
  }
  return demoName;
}

export async function pickSavePath(title: string, defaultName: string, extensions: string[]): Promise<string | null> {
  if (isTauri()) {
    const { save } = await import("@tauri-apps/plugin-dialog");
    return await save({ title, defaultPath: defaultName, filters: [{ name: title, extensions }] });
  }
  return defaultName;
}

/** Opens a folder picker (the card's top folder). In a browser preview returns `demo` so the demo still flows. */
export async function pickFolder(title: string, demo: string): Promise<string | null> {
  if (isTauri()) {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const r = await open({ title, multiple: false, directory: true });
    return typeof r === "string" ? r : null;
  }
  return demo;
}

/** Applies the window's own light/dark (title bar on Windows and macOS). */
export async function setNativeTheme(theme: "dark" | "light" | null) {
  if (!isTauri()) return;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  await getCurrentWindow().setTheme(theme);
}

export const baseName = (p: string) => p.split(/[\\/]/).pop() ?? p;

/**
 * Saves text the person asked to save (a report, logs) where they choose. Returns the path, or null when they cancelled.
 * In a browser preview the browser downloads it instead.
 */
export async function saveText(title: string, defaultName: string, extensions: string[], text: string): Promise<string | null> {
  if (isTauri()) {
    const path = await pickSavePath(title, defaultName, extensions);
    if (!path) return null;
    await invoke("save_text", { path, text });
    return path;
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  a.download = defaultName;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  return defaultName;
}

/**
 * The camera as the app has it now (the body chosen, its firmware, NTSC/PAL, and whether the camera itself gave the model
 * and firmware), for a run or a report. Undefined until the person has found or picked one: a report never names a
 * camera nobody chose.
 */
export function currentCamera(): ReportCamera | undefined {
  const { bodyId, firmware, patches, cameraKnown, cameraFrom, lastApplied } = useApp.getState();
  if (!cameraKnown && !lastApplied) return undefined;
  const b = bodyById(bodyId);
  return { model: b.model, name: b.name, firmware, video: patches.video, identity: cameraFrom };
}

/**
 * Starts a run from the user's click. Returns false, and starts nothing, while another run has not ended.
 * In developer mode a demo run ends the way the demo switch says, so the failure screens can be seen.
 */
export function startRun(req: RunRequest): boolean {
  const { developerMode, demoOutcome } = useApp.getState();
  const about: RunAbout = { camera: currentCamera(), ...req.about };
  // In developer mode a demo run is kept in the run journal too, so that path can be seen without a camera.
  return useRun.getState().start({ ...req, about, outcome: developerMode ? demoOutcome : "ok", journal: req.journal ?? (developerMode || undefined) });
}

/**
 * Calls back with the files dropped on the window and where (CSS pixels). Desktop app only: there the window, not the
 * page, receives dropped files. Returns a function that stops listening.
 */
export async function onWindowFileDrop(handler: (paths: string[], x: number, y: number) => void): Promise<() => void> {
  if (!isTauri()) return () => {};
  const { getCurrentWebview } = await import("@tauri-apps/api/webview");
  return await getCurrentWebview().onDragDropEvent((e) => {
    if (e.payload.type !== "drop") return;
    const k = window.devicePixelRatio || 1;
    handler(e.payload.paths, e.payload.position.x / k, e.payload.position.y / k);
  });
}

// The camera, read-only (src-tauri/src/usb.rs): nothing is sent to it and nothing on the computer changes. Null
// outside the desktop app, where there is no USB and the pages keep their demo.

/** The connected Sony devices, or null outside the desktop app (no USB in a browser). */
export async function findCameras(): Promise<UsbCamera[] | { error: string } | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<UsbCamera[]>("find_cameras");
  } catch (e) {
    return { error: String(e) };
  }
}

/** The camera driver on this computer, or null outside the desktop app. */
export async function driverStatus(): Promise<DriverStatus | { error: string } | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<DriverStatus>("driver_status");
  } catch (e) {
    return { error: String(e) };
  }
}

/** Ask the one connected camera its model (and in PC Remote mode its firmware), read-only. Null outside the app. */
export async function identifyCamera(): Promise<CameraIdentity | { error: string } | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<CameraIdentity>("identify_camera");
  } catch (e) {
    return { error: String(e) };
  }
}

/** The catalogue built into the core (src-tauri/src/catalogue.rs): what it holds and whether a release key signed it. */
export interface CatalogueInfo {
  builtIn: boolean;
  content: string | null;
  bytes: number;
  sha256: string;
  signed: { state: "unsigned" } | { state: "release"; key: string } | { state: "other-key"; key: string } | { state: "bad"; problem: string };
  cameras: number;
  features: number;
  /** Bodies and firmware with a start-up loader, as "MODEL FIRMWARE". */
  loaders: string[];
  problem: string | null;
}

/** The core's catalogue, or null outside the desktop app. */
export async function catalogueInfo(): Promise<CatalogueInfo | { error: string } | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<CatalogueInfo>("catalogue_info");
  } catch (e) {
    return { error: String(e) };
  }
}

// The card key and the card (src-tauri/src/card.rs). In a browser preview they are acted out: a made-up key, kept for the
// page's life only, and a card that is written nowhere.
let demoKey: CardKeyInfo | null = null;

/** This computer's card key, or null when none is made yet. */
export async function cardKeyInfo(): Promise<CardKeyInfo | null | { error: string }> {
  if (!isTauri()) return demoKey;
  try {
    return await invoke<CardKeyInfo | null>("card_key_info");
  } catch (e) {
    return { error: String(e) };
  }
}

/** Make this computer's card key (the core never replaces one). */
export async function cardKeyMake(): Promise<CardKeyInfo | { error: string }> {
  if (!isTauri()) {
    demoKey ??= { public: `${"0".repeat(63)}1`, keyId: "demo0000demo0000" };
    return demoKey;
  }
  try {
    return await invoke<CardKeyInfo>("card_key_make");
  } catch (e) {
    return { error: String(e) };
  }
}

export interface CardRequest {
  model: string;
  firmware: string;
  features: string[];
  dir: string;
  tryOut: boolean;
  replace: boolean;
}

let demoSequence = 0;

/** Make a card for one camera from the catalogue, sign it with this computer's key and write it into `dir`. */
export async function cardMake(req: CardRequest, demoModules: { name: string; feature: string }[]): Promise<CardMade | { error: string }> {
  if (!isTauri()) {
    demoSequence += 1;
    const sep = req.dir.includes("\\") ? "\\" : "/";
    return {
      path: `${req.dir.replace(/[\\/]$/, "")}${sep}ALANTERN.BIN`,
      bytes: 4096 * (2 + demoModules.length),
      sha256: "0".repeat(64),
      keyId: demoKey?.keyId ?? "demo0000demo0000",
      sequence: demoSequence,
      tryOut: req.tryOut,
      modules: demoModules,
      topFolder: true,
    };
  }
  try {
    return await invoke<CardMade>("card_make", { request: req });
  } catch (e) {
    return { error: String(e) };
  }
}

/** What the ALANTERN.BIN in a folder holds, or null when it has none (and in a browser preview). */
export async function cardRead(dir: string): Promise<CardFound | null | { error: string }> {
  if (!isTauri()) return null;
  try {
    return await invoke<CardFound | null>("card_read", { dir });
  } catch (e) {
    return { error: String(e) };
  }
}

const LOADER_WAIT = "Waiting for the camera in Mass Storage… plug it in now.";

/**
 * Starts one of the start-up loader's jobs from the user's click (src-tauri/src/loader.rs). In the desktop app it runs on
 * the camera through the core: the status read, the probe, reading a try's report back and "Why did the camera restart?"
 * (src-tauri/src/keptlog.rs, no part of the loader, but it runs the same way) always; the RAM-only try,
 * install and remove where the screen allows them (`allowed`: the setup steps, which keep the install rule) or in
 * developer mode. The core keeps the install rule too. Anywhere else it is the demo, which ends with `demo` as its outcome.
 * The caller asks the person first for every job that writes. Returns false, and starts nothing, while another run has
 * not ended.
 */
export function startLoaderJob(
  req: LoaderRequest,
  o: { title: string; onDone?: RunRequest["onDone"]; onOutcome?: (out: LoaderOutcome) => void; allowed?: boolean; demo?: LoaderOutcome; about?: RunAbout },
): boolean {
  const base = { title: o.title, mode: LOADER_MODE[req.job], steps: LOADER_STEPS[req.job], onDone: o.onDone };
  const real = isTauri() && (!loaderJobWrites(req.job) || !!o.allowed || useApp.getState().developerMode);
  if (!real) {
    const demo = o.demo;
    return startRun({
      ...base,
      waitFor: LOADER_WAIT,
      about: o.about,
      onDone: (r) => {
        if (r.ok && demo) o.onOutcome?.(demo);
        o.onDone?.(r);
      },
    });
  }
  const about: RunAbout = { camera: currentCamera(), ...o.about };
  return useRun.getState().start({ ...base, about, journal: true }, loaderRunner(req, o.onOutcome));
}

/**
 * One of the FX3's two battery warning patches over USB, from the user's click (src-tauri/src/ram.rs; local addition). The caller asks the
 * person first for an apply and a put back. Desktop app only; false while another run has not ended.
 */
export function startRamPatch(req: { action: RamAction; style: RamStyle; model: string; firmware: string }): boolean {
  if (!isTauri()) return false;
  const about: RunAbout = { camera: currentCamera(), choice: `${RAM_NAME[req.style]} (battpct_fx3_v1, battpct_gallery_fx3_v1${req.style === "custom" ? ", battpct_inside_fx3_v3" : ""})`, route: "usb-kit" };
  return useRun.getState().start({ title: ramTitle(req.style, req.action), mode: req.action === "check" ? "verify" : "apply", steps: RAM_STEPS[req.style][req.action], about, journal: true }, ramRunner(req));
}

/**
 * Windows: set up the camera driver for the one camera in Mass Storage, replace Zadig's driver on it with the app's
 * (developer mode), or put the drivers back. These change the computer: the caller asks the person first, and Windows
 * asks for administrator rights. Null outside the app.
 */
export async function changeDriver(kind: DriverKind): Promise<DriverChange | { error: string } | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<DriverChange>({ install: "driver_install", replace: "driver_replace", restore: "driver_restore" }[kind]);
  } catch (e) {
    return { error: String(e) };
  }
}
