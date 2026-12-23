// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Finding the camera: what the found devices mean, in words and in the app's connection state.

import { describe, expect, it } from "vitest";
import { BODIES } from "./bodies";
import { type CameraIdentity, driverOutcome, findOutcome, firmwareOf, identityOutcome, matchBody, type UsbCamera, usbId } from "./usb";

const cam = (o: Partial<UsbCamera> = {}): UsbCamera => ({
  vid: 0x054c,
  pid: 0x0da5,
  mode: "msc",
  access: "ready",
  driver: null,
  product: null,
  text: "054c:0da5 Sony device · Mass Storage · ready",
  ...o,
});
const now = new Date("2026-12-10T12:00:00Z");

describe("matchBody", () => {
  it("names the body only when its model is a whole word of the product name", () => {
    expect(matchBody("ILCE-7M4")?.id).toBe("a7iv");
    expect(matchBody("Sony ILME-FX3 camera")?.id).toBe("fx3");
    expect(matchBody("ILCE-7M4X")).toBeNull();
    // A body with more names than its model (the FX6's firmware files give three): each of them, and no longer or other one.
    const fx6 = BODIES.find((b) => b.model === "ILME-FX6");
    expect(fx6?.names).toEqual(["ILME-FX6", "ILME-FX6T", "ILME-FX6V"]);
    for (const n of ["ILME-FX6", "ILME-FX6V", "Sony ILME-FX6T", "ilme-fx6v"]) expect(matchBody(n)?.id).toBe(fx6?.id);
    for (const n of ["ILME-FX6VK", "ILME-FX6X", "ILME-FX"]) expect(matchBody(n)).toBeNull();
    expect(BODIES.filter((b) => b.names).map((b) => b.model)).toEqual(["ILME-FX6"]);
    expect(matchBody("ILCE-7")).toBeNull();
    expect(matchBody("DSC")).toBeNull();
    expect(matchBody(null)).toBeNull();
  });
});

describe("findOutcome", () => {
  it("one camera in Mass Storage that names itself", () => {
    const o = findOutcome([cam({ product: "ILCE-7M4" })], now);
    expect(o).toMatchObject({ connection: "msc", problem: null, at: now.toISOString() });
    expect(o.body?.id).toBe("a7iv");
    expect(o.text).toBe("Found in Mass Storage. It says it is the Alpha 7 IV.");
  });

  it("asks for the model when the device doesn't name it, and says when Zadig's driver is used", () => {
    const o = findOutcome([cam({ access: "zadig" })], now);
    expect(o.body).toBeNull();
    expect(o.text).toBe("Found in Mass Storage, with the driver Zadig set up. It doesn't say which model it is over USB, so pick it below.");
    expect(findOutcome([cam({ mode: "service", pid: 0x0336 })], now).connection).toBe("service");
  });

  it("says to wait or replug for a camera between its USB modes, and sends nothing", () => {
    const o = findOutcome([cam({ mode: "between", pid: 0x096f, text: "054c:096f Sony device · between USB modes" })], now);
    expect(o).toMatchObject({ connection: "none", problem: "between" });
    expect(o.text).toContain("054C:096F");
    expect(o.text).toContain("within 3 minutes");
    expect(o.text).toContain("unplug the USB cable and plug it in again");
  });

  it("nothing, several, a driver needed, or an error: not connected, and why", () => {
    expect(findOutcome([], now)).toMatchObject({ connection: "none", problem: "none-found" });
    expect(findOutcome([cam(), cam()], now)).toMatchObject({ connection: "none", problem: "several", text: expect.stringContaining("2 Sony devices") });
    const d = findOutcome([cam({ access: "needs-driver", driver: "USBSTOR" })], now);
    expect(d).toMatchObject({ connection: "none", problem: "needs-driver" });
    expect(d.text).toContain("(USBSTOR)");
    expect(d.text).toContain("Nothing was sent.");
    expect(findOutcome({ error: "listing USB devices: denied" }, now)).toMatchObject({ connection: "none", problem: "error", text: expect.stringContaining("denied") });
  });

  it("writes USB ids as the kits do", () => {
    expect(usbId({ vid: 0x054c, pid: 0x336 })).toBe("054C:0336");
  });
});

describe("a camera in PC Remote mode", () => {
  it("is found, not connected for applying, and can be asked", () => {
    const o = findOutcome([cam({ mode: "ptp", pid: 0x0da7 })], now);
    expect(o).toMatchObject({ connection: "none", problem: null });
    expect(o.text).toContain("PC Remote");
  });
});

const id = (o: Partial<CameraIdentity> = {}): CameraIdentity => ({
  route: "windows",
  vid: 0x054c,
  pid: 0x0da7,
  manufacturer: "Sony Corporation",
  model: "ILCE-7M4",
  modelCode: null,
  firmware: "6.02",
  log: [],
  ...o,
});

describe("firmwareOf", () => {
  it("finds the version the app lists", () => {
    expect(firmwareOf("6.02")).toBe("6.02");
    expect(firmwareOf("Ver.6.02")).toBe("6.02");
    expect(firmwareOf("6.02.00")).toBe("6.02");
    expect(firmwareOf("2.1")).toBe("2.01");
    expect(firmwareOf(null)).toBeNull();
    expect(firmwareOf("unknown")).toBeNull();
  });
});

describe("identityOutcome", () => {
  it("a known body on a firmware the app has", () => {
    const o = identityOutcome(id(), undefined, now);
    expect(o).toMatchObject({ firmware: "6.02", firmwareKnown: true, problem: null });
    expect(o.body?.id).toBe("a7iv");
    expect(o.text).toBe("The camera says it is the Alpha 7 IV on firmware 6.02. The app has that.");
  });

  it("a camera that gives another of its firmware's names is that body (an FX6 that says ILME-FX6V)", () => {
    const o = identityOutcome(id({ model: "ILME-FX6V", firmware: "6.02" }), undefined, now);
    expect(o.body?.model).toBe("ILME-FX6");
    expect(o).toMatchObject({ firmware: "6.02", firmwareKnown: true, problem: null });
    expect(identityOutcome(id({ model: "ILME-FX6VK", firmware: "6.02" }), undefined, now).problem).toBe("unknown-body");
  });

  it("another firmware: says which ones the app has", () => {
    const o = identityOutcome(id({ firmware: "2.01" }), undefined, now);
    expect(o).toMatchObject({ firmwareKnown: false, problem: "firmware" });
    expect(o.text).toContain("The app has 6.02 only");
  });

  it("the model only (Mass Storage): points to the menu and to PC Remote", () => {
    const o = identityOutcome(id({ route: "mass-storage", firmware: null, modelCode: "0102030405" }), undefined, now);
    expect(o).toMatchObject({ firmware: null, problem: null });
    expect(o.text).toContain("MENU › Setup › Setup Option › Version");
    expect(o.text).toContain("PC Remote");
  });

  it("a body the app doesn't have, and an error", () => {
    expect(identityOutcome(id({ model: "ILCE-9" }), undefined, now)).toMatchObject({ body: null, problem: "unknown-body" });
    expect(identityOutcome({ error: "no Sony camera" }, undefined, now)).toMatchObject({ problem: "error", text: expect.stringContaining("no Sony camera") });
  });
});

describe("driverOutcome", () => {
  it("set up: unplug, plug in, look again", () => {
    const o = driverOutcome("install", { ok: true, report: "Published Name: oem42.inf", installed: ["oem42.inf"] });
    expect(o).toMatchObject({ ok: true, report: "Published Name: oem42.inf" });
    expect(o.text).toContain("Unplug the camera");
  });

  it("a declined prompt changed nothing, and says so", () => {
    const o = driverOutcome("install", { error: "Windows' permission prompt was declined; nothing was changed" });
    expect(o).toEqual({ ok: false, report: null, text: "You said no to Windows' permission prompt, so nothing was changed." });
  });

  it("a failed step keeps what Windows said; putting back says the card returns", () => {
    expect(driverOutcome("install", { ok: false, report: "FAILED: pnputil ended with 5", installed: [] })).toMatchObject({ ok: false, report: "FAILED: pnputil ended with 5" });
    expect(driverOutcome("restore", { error: "No camera" })).toMatchObject({ ok: false, report: "No camera" });
    expect(driverOutcome("restore", { ok: true, report: "certificates removed: 1", installed: [] }).text).toContain("Zadig's, if it is on this PC");
  });
});

describe("replacing Zadig's driver", () => {
  it("says what it means for the kits, and what a refusal changed", () => {
    expect(driverOutcome("replace", { ok: true, report: "The app's driver now has USB\\VID_054C&PID_0DA5", installed: ["oem42.inf"] }).text).toContain(
      "Kits that use Zadig's driver can't reach it",
    );
    expect(driverOutcome("replace", { error: "The camera doesn't have Zadig's driver" })).toMatchObject({ ok: false, text: "Zadig's driver wasn't replaced. Nothing was changed." });
    expect(driverOutcome("replace", { ok: false, report: "FAILED: putting the driver on the camera failed", installed: [] }).text).toContain("What Windows said");
  });
});
