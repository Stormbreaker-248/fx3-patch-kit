// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The cameras the app knows, as data: made from the catalogue's camera.toml files by `npm run catalogue`
// (catalogue/tools/catalogue.py bodies) into src/generated/bodies.json, which is not committed. It is small and loaded with
// the app. Each body says its names, line, the firmware the app offers, its public kit and where the kit stands, the menu
// paths a person follows, and the Plans tab's cells (the kits' own words, not the catalogue's statuses: those come only from
// run records, src/lib/catalogue.ts). A body with a firmware whose facts are not read yet offers that firmware by name only.
// Without the file the list is empty and the app says how to make it (main.tsx).

import type { Body, BodyMenus, Status } from "@/stubs/types";

interface BodiesFile {
  format: "albodies/1";
  /** The content name of the catalogue file made from the same catalogue. */
  catalogue: string;
  plans: { id: string; label: string }[];
  bodies: {
    model: string;
    id: string;
    name: string;
    full_name: string;
    family: string;
    line: Body["line"];
    firmware: string[];
    kit: string | null;
    kit_version: string | null;
    stage: string;
    menus: BodyMenus;
    plans: Record<string, Status>;
    read: string[];
    names?: string[];
  }[];
}

const found = import.meta.glob<BodiesFile>("../generated/bodies.json", { eager: true, import: "default" });
const FILE: BodiesFile | null = (() => {
  const f = Object.values(found)[0];
  return f?.format === "albodies/1" && Array.isArray(f.bodies) ? f : null;
})();

/** The bodies from a bodies file, as the screens use them. */
export function bodiesFrom(file: BodiesFile | null): Body[] {
  return (file?.bodies ?? []).map((b) => ({
    id: b.id,
    name: b.full_name,
    short: b.name,
    model: b.model,
    ...(b.names?.length ? { names: b.names } : {}),
    family: b.family,
    firmware: b.firmware,
    read: b.read,
    line: b.line,
    stage: b.stage,
    kit: b.kit_version ?? undefined,
    repo: b.kit ?? undefined,
    menus: b.menus,
    plans: b.plans,
  }));
}

/** Every body the catalogue has, in its order. Empty when `npm run catalogue` has not made the file. */
export const BODIES: Body[] = bodiesFrom(FILE);

/** The catalogue content the list was made with (a report can name it), or null. */
export const BODIES_CATALOGUE: string | null = FILE?.catalogue ?? null;

/** The Plans tab's columns (catalogue/plans.toml). */
export const PLAN_COLUMNS: { id: string; label: string }[] = FILE?.plans ?? [];

/** The body with this id, or the first one when it is gone (a body kept in settings that the catalogue no longer has). */
export const bodyById = (id: string): Body => BODIES.find((b) => b.id === id) ?? BODIES[0];

/** Where this body keeps the version and the USB mode. */
export const menusOf = (b: Body): BodyMenus => b.menus;

/** The Plans tab's cell for one body and column ("none" when the kit says nothing there). */
export const planOf = (b: Body, column: string): Status => b.plans[column] ?? "none";
