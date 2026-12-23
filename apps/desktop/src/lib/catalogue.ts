// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The catalogue the app ships: one file of format alcatalogue/1, made from the checked catalogue by `npm run catalogue`
// (catalogue/tools/catalogue.py compile) into src/generated/catalogue.json, which is not committed. The core builds the
// same file in and takes from it what the loader commands check (src-tauri/src/catalogue.rs); the screens read it here.
// It is loaded when a screen first asks for it, as its own chunk, and kept without the records (each feature's target),
// which only the core and the card builder need. Without the file the screens say how to make it; the app still builds.

import { useEffect, useState } from "react";

export type CatalogueStatus = "works" | "test" | "emulated";

export interface CatalogueRun {
  date: string;
  on: "camera" | "emulator";
  who: string;
  route: string | null;
  result: string;
  seen: string;
  ref: string;
  /** The conditions a report gave (video system, where the dial stood, …), when it gave them. */
  [condition: string]: unknown;
}

export interface CatalogueFeatureOnCamera {
  design: string;
  /** The camera's feature file, named by the first 16 hex digits of its SHA-256: a report carries it. */
  file: string;
  status: CatalogueStatus;
  /** The support matrix's own words for this camera, route by route. */
  result: string;
  /** The run that makes the status, in one line; null when nothing has run. */
  evidence: string | null;
  runs: CatalogueRun[];
  /** The memory its card records touch ("app", "cp", "avcam" …), kept when the records themselves are dropped (withoutRecords). */
  spaces?: string[];
  /** Its card modules' names, as a card and a gate's report give them ("ogmenu-fx30-v1"), kept the same way. */
  modules?: string[];
}

/** A feature's card records on one camera (catalogue.py target), as the file has them; the screens keep only their spaces. */
interface FeatureTarget {
  modules?: { name?: string; ops?: { space?: string }[] }[];
}

export interface CatalogueLoader {
  /** The body's installed route passed its whole emulation (loader 1.9 takes the camera's facts on the camera, at the
   *  install); otherwise this body has the RAM-only try only. */
  installable: boolean;
  recipe: string;
  /** The loader builds whose whole emulation passed on this body's own files (loader/bodies); never empty here. */
  builds: { version: string; build_id: string }[];
  /** The coprocessor windows this body's loader may write, or null when its coprocessor facts are not read. */
  coprocessor?: { windows: { lo: string; hi: string }[] } | null;
}

export interface CatalogueFirmware {
  firmware: string;
  /** Null for a firmware the camera lists whose facts are not read yet: nothing can be applied there. */
  version_txt: string | null;
  /** The DeviceInfo.xml the service mode gives (the same on every body read so far: it does not tell bodies apart). */
  deviceinfo: { size: number; sha256: string } | null;
  /** The start-up loader, when this body and firmware has one. */
  loader: CatalogueLoader | null;
  features: Record<string, CatalogueFeatureOnCamera>;
}

export interface CatalogueCamera {
  model: string;
  /** The app's id for the body (src/lib/bodies.ts). */
  id: string;
  name: string;
  full_name: string;
  family: string;
  line: "Alpha" | "Cinema Line" | "ZV";
  /** The body's public test kit repository, when it has one. */
  kit: string | null;
  firmware: CatalogueFirmware[];
}

export interface CatalogueFeature {
  id: string;
  name: string;
  version: string;
  category: string;
  summary: string;
  /** How to use it and how to check it on the camera, in a few sentences (feature.toml `use`), when the feature says. */
  use?: string;
  class: "code" | "data";
  when: string;
  routes: string[];
  recipe: { version: string; build: string };
}

export interface CatalogueFamily {
  id: string;
  name: string;
  cpu: string;
  note?: string;
}

export interface Catalogue {
  format: "alcatalogue/1";
  made_by: string;
  credit: unknown;
  families: CatalogueFamily[];
  features: CatalogueFeature[];
  cameras: CatalogueCamera[];
  /** The file's content, named by the first 16 hex digits of a SHA-256: the core's catalogue_info gives the same. */
  content: string;
}

/** The catalogue as the screens keep it: every feature on a camera without its records (`target`), only the memory they touch. */
export function withoutRecords(raw: unknown): Catalogue | null {
  const c = raw as Catalogue | null;
  if (c?.format !== "alcatalogue/1" || !Array.isArray(c.cameras) || !Array.isArray(c.features)) return null;
  return {
    ...c,
    cameras: c.cameras.map((cam) => ({
      ...cam,
      firmware: cam.firmware.map((fw) => ({
        ...fw,
        features: Object.fromEntries(
          Object.entries(fw.features).map(([id, f]) => {
            const { target, ...rest } = f as CatalogueFeatureOnCamera & { target?: FeatureTarget | null };
            const spaces = [...new Set((target?.modules ?? []).flatMap((m) => (m.ops ?? []).map((o) => o.space ?? "app")))].sort();
            const modules = (target?.modules ?? []).map((m) => (m.name ?? "").replace(/_/g, "-")).filter(Boolean);
            return [id, { ...rest, spaces, modules }];
          }),
        ),
      })),
    })),
  };
}

const files = import.meta.glob<unknown>("../generated/catalogue.json", { import: "default" });
let loading: Promise<Catalogue | null> | null = null;

/** The generated catalogue, or null when `npm run catalogue` has not made it. Loaded once. */
export function loadCatalogue(): Promise<Catalogue | null> {
  const load = Object.values(files)[0];
  loading ??= (load ? load().then(withoutRecords, () => null) : Promise.resolve(null)).then((c) => {
    loaded = c;
    return c;
  });
  return loading;
}

let loaded: Catalogue | null = null;
/** The catalogue when a screen has loaded it already, else null: for code that cannot wait (a report being opened). */
export const catalogueNow = (): Catalogue | null => loaded;

/** The catalogue for a screen: undefined while it loads, null when it was not made. */
export function useCatalogue(): Catalogue | null | undefined {
  const [cat, setCat] = useState<Catalogue | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    void loadCatalogue().then((c) => live && setCat(c));
    return () => {
      live = false;
    };
  }, []);
  return cat;
}

/** One body and firmware of the catalogue, or null. */
export function firmwareOf(cat: Catalogue | null | undefined, model: string, firmware: string): CatalogueFirmware | null {
  return cat?.cameras.find((c) => c.model === model)?.firmware.find((f) => f.firmware === firmware) ?? null;
}

/** What the start-up loader offers on one body and firmware: install (and the RAM try), the RAM try only, or nothing yet. */
export type LoaderOffer = "install" | "ram-only" | "none";

export function loaderOffer(cat: Catalogue | null | undefined, model: string, firmware: string): LoaderOffer {
  const l = firmwareOf(cat, model, firmware)?.loader;
  return !l ? "none" : l.installable ? "install" : "ram-only";
}

export interface CatalogueRow {
  camera: CatalogueCamera;
  firmware: CatalogueFirmware;
}

/** Every body and firmware, in the catalogue's order, for the support matrix. */
export const catalogueRows = (cat: Catalogue): CatalogueRow[] => cat.cameras.flatMap((camera) => camera.firmware.map((firmware) => ({ camera, firmware })));

/** A cell's words when pointed at: the matrix's result and the run that makes the status. */
export function cellText(f: CatalogueFeatureOnCamera): string {
  return f.evidence ? `${f.result}\n\n${f.evidence}` : f.result;
}
