// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The Setup screen, written out as text: no browser and no camera. This screen is the whole of the Setup edition, so what
// it leaves out, that edition does not have. Here: "Why did the camera restart?", and the line in step 2 that leads to it.

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { StateCreator } from "zustand";
import { RESTART_CARD } from "@/components/feature/RestartCard";
import { TooltipProvider } from "@/components/ui/overlays";
import { BODIES } from "@/lib/bodies";
import { type Catalogue, loadCatalogue, loaderOffer } from "@/lib/catalogue";
import { RESTART_TITLE } from "@/lib/keptlog";
import { SetupPage } from "@/pages/SetupPage";
import { useApp } from "@/store/app";

const held = vi.hoisted(() => ({ cat: undefined as unknown }));

// A page that is written out runs no effects, so the catalogue is handed to it instead of loaded.
vi.mock("@/lib/catalogue", async (original) => ({ ...(await original<object>()), useCatalogue: () => held.cat }));

// React writes a page out with every store as it was made; these stores show what they hold now.
vi.mock("zustand", async (original) => {
  const z = await original<typeof import("zustand")>();
  const make = (init: StateCreator<unknown>) => {
    const api = z.createStore(init);
    return Object.assign((pick: (s: unknown) => unknown = (s) => s) => pick(api.getState()), api);
  };
  return { ...z, create: (init?: StateCreator<unknown>) => (init ? make(init) : make) };
});

const page = (bodyId: string, firmware: string, cameraKnown = true) => {
  useApp.setState({ bodyId, firmware, cameraKnown });
  return renderToStaticMarkup(createElement(TooltipProvider, null, createElement(SetupPage)));
};
const count = (text: string, part: string) => text.split(part).length - 1;
/** Whether the button with these words is off: its own attribute, not the "disabled:" in its style names. */
const isOff = (html: string, words: string) => {
  const at = html.indexOf(words);
  const tag = html.slice(html.lastIndexOf("<button", at), at).match(/^<button[^>]*>/)?.[0];
  if (at < 0 || !tag) throw new Error(`no button with the words ${words}`);
  return tag.includes(' disabled=""');
};

describe(`"${RESTART_TITLE}" on the Setup screen`, () => {
  let cat: Catalogue;
  beforeAll(async () => {
    const c = await loadCatalogue();
    if (!c) throw new Error("no catalogue: npm run catalogue");
    held.cat = cat = c;
  });

  it("is there before a camera is chosen, and says what comes first", () => {
    const html = page("a7iv", "6.02", false);
    expect(count(html, `id="${RESTART_CARD}"`)).toBe(1);
    expect(html).toContain("Choose your camera in step 1 first.");
    expect(html).not.toContain("This has not been checked");
    expect(isOff(html, "Read the log")).toBe(true);
  });

  it("can be pressed on every camera with a start-up loader, and step 2 leads to it", () => {
    const cameras = BODIES.flatMap((b) => b.firmware.map((f) => ({ b, f }))).filter(({ b, f }) => loaderOffer(cat, b.model, f) !== "none");
    expect(cameras.length).toBeGreaterThan(0);
    for (const { b, f } of cameras) {
      const html = page(b.id, f);
      const name = `${b.name} ${f}`;
      expect(count(html, `id="${RESTART_CARD}"`), name).toBe(1);
      // Twice: the line in step 2, and the card's own title after the last step.
      expect(count(html, RESTART_TITLE), name).toBe(2);
      expect(html.indexOf(RESTART_TITLE), name).toBeLessThan(html.indexOf(`id="${RESTART_CARD}"`));
      expect(isOff(html, "Read the log"), name).toBe(false);
    }
  });

  it("says so on a camera it was not checked for, and step 2 does not lead there", () => {
    const cameras = BODIES.flatMap((b) => b.firmware.map((f) => ({ b, f }))).filter(({ b, f }) => loaderOffer(cat, b.model, f) === "none");
    expect(cameras.length).toBeGreaterThan(0);
    for (const { b, f } of cameras) {
      const html = page(b.id, f);
      expect(html, b.name).toContain(`This has not been checked for the ${b.name} on firmware ${f}`);
      expect(count(html, RESTART_TITLE), b.name).toBe(1);
      expect(isOff(html, "Read the log"), b.name).toBe(true);
    }
  });
});
