// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The screens, in two tiers, and how real each one is. One table, read by the sidebar, the command palette and every
// screen's banner, so what a screen says about itself can't drift from what the sidebar says.

import {
  Camera,
  CloudDownload,
  Cpu,
  HardDrive,
  House,
  KeyRound,
  LayoutGrid,
  ListChecks,
  Package,
  Puzzle,
  ScrollText,
  Settings,
  Zap,
  type LucideIcon,
} from "lucide-react";
import type { PageId } from "@/lib/router";

/**
 * real:      does what it says.
 * simulated: the choices and rules are real; the action is acted out and sends nothing.
 * not-yet:   shown so you can see what is coming; it does nothing yet.
 */
export type Readiness = "real" | "simulated" | "not-yet";

export interface NavItem {
  page: PageId;
  label: string;
  icon: LucideIcon;
  blurb: string;
  readiness: Readiness;
  /** Plain words on what is and isn't real on this screen. */
  state?: string;
  /** What it waits for. */
  waitsFor?: string;
}

const USB = "the app's own USB connection to the camera";
const APPLY = "applying through the app's own USB session with the camera";

/** The short list a first-time user needs. */
export const NAV_PRIMARY: NavItem[] = [
  {
    page: "start",
    label: "Start",
    icon: House,
    blurb: "Pick what you want and apply it, step by step",
    readiness: "simulated",
    state:
      "The choices and their rules are real for the Alpha 7 IV. In the desktop app, Find my camera really looks (the USB device list, nothing sent), and “Read its model and firmware” asks the camera about itself, read-only. Applying is acted out: nothing is sent.",
    waitsFor: APPLY,
  },
  {
    page: "camera",
    label: "Camera",
    icon: Camera,
    blurb: "Connect a camera and get it ready",
    readiness: "simulated",
    state:
      "In the desktop app, “Detect camera” really looks: it reads the USB device list and the driver list, and sends nothing to the camera. “Read its model and firmware” then asks the camera about itself, read-only: the model in Mass Storage, the model and firmware in PC Remote mode (both have run on an Alpha 7 IV). On Windows, “Set up the camera driver”, “Put Windows' drivers back” and, in developer mode, “Use the app's driver instead of Zadig's” change the computer, each after asking. In a browser, “Detect camera” steps through the three connection states.",
    waitsFor: USB,
  },
  {
    page: "patches",
    label: "RAM patches",
    icon: Zap,
    blurb: "Temporary changes over USB: gone after a cold boot",
    readiness: "simulated",
    state: "The two Battery Warning Patches for the FX3 are real: the desktop app sends them over USB (both have run on an FX3, and so has their removal). Everything else here is a preview: the choices, rules and the plan are real to the A7 IV kit 2.2, but applying is acted out and nothing is sent.",
    waitsFor: USB,
  },
  {
    page: "support",
    label: "Support matrix",
    icon: LayoutGrid,
    blurb: "Which feature works on which camera",
    readiness: "simulated",
    state: "Every tab is made from the catalogue this app ships: all 18 bodies, with the firmware facts of 16. The Catalogue and “Where it changes” tabs are the catalogue's own features and run records; the Plans tab is where each body's public kit stands, by its own pages and its testers' reports (catalogue/plans.toml and each camera.toml).",
    waitsFor: "the kits' designs moving into the catalogue as features with their run records, which will replace the Plans tab",
  },
];

/** Everything else: one click away under "More tools". */
export const NAV_MORE: { title: string; items: NavItem[] }[] = [
  {
    title: "Card",
    items: [
      {
        page: "bundle",
        label: "Card bundle",
        icon: Package,
        blurb: "Build, sign and open ALANTERN.BIN",
        readiness: "not-yet",
        state: "Nothing here reads or writes a card or a file yet. The bundle shown is an example.",
        waitsFor: "this screen's own use of the card writer (Set up the loader already writes and signs cards)",
      },
      {
        page: "extensions",
        label: "Extensions",
        icon: Puzzle,
        blurb: "Looks, changes and features from anyone",
        readiness: "not-yet",
        state: "These extensions are made up. The format and its checker are real (tools/alext); this screen doesn't read .alext files yet.",
        waitsFor: "the card writer, and a first extension run on a camera",
      },
      {
        page: "keys",
        label: "Keys",
        icon: KeyRound,
        blurb: "Your signing keys and the keys you trust",
        readiness: "not-yet",
        state: "No keys are made or stored by this version. The keys shown are examples.",
        waitsFor: "the card writer",
      },
    ],
  },
  {
    title: "On the camera",
    items: [
      {
        page: "setup",
        label: "Set up the loader",
        icon: ListChecks,
        blurb: "Your camera, a try in RAM, then install",
        readiness: "real",
        state:
          "The start-up loader in three steps, the same screen as the Setup edition. In the desktop app it is real: it makes your card key, writes the card from the catalogue (signed with your key and checked the loader's own way before it is written), and runs the RAM-only try, reading its report back, install and remove on the camera. Install opens only after your own try read back as worked, you marked it working and gave the link of the report you sent, on a body whose installed build is published (the A7 IV today); the core keeps the same rule. On an A7 IV this screen's steps have run together (16 December 2026): remove, the card key, a try card, the try and its report, the card for every start and the install. After the steps, “Why did the camera restart?” reads the camera's own log over USB and changes nothing (checked in an emulator on every camera with a loader, not yet run on one). In a browser preview every step is acted out.",
      },
      {
        page: "loader",
        label: "SD loader",
        icon: HardDrive,
        blurb: "Install, check or remove the start-up loader; why the camera restarted",
        readiness: "simulated",
        state: "“Why did the camera restart?” is real: it reads the camera's own log over USB and changes nothing (checked in an emulator on every camera with a loader, not yet run on one). The rest are the loader's tools for maintainers: read status, the probe and reading a try's report back run on the camera for a body whose start-up loader is in the catalogue (a body is there once its build has passed the whole emulation on its own files: the A7 IV, with install; the others with the RAM-only try, which installs nothing, so they have no status to read). Here the RAM-only try, install and remove run on the camera only in developer mode, with a card key typed in, and are not held to the install rule; everyone else uses Set up the loader. In a browser preview every run is acted out.",
        waitsFor: "nothing for the maintainers' route: people set up the loader on its own screen",
      },
      {
        page: "pico",
        label: "Pico patcher",
        icon: Cpu,
        blurb: "Flash, connect and power a Pico 2 or RP2350 board",
        readiness: "not-yet",
        state: "Nothing is flashed and no board is looked for by this version.",
        waitsFor: "a patcher firmware that has run on a camera",
      },
    ],
  },
  {
    title: "Library",
    items: [
      {
        page: "updates",
        label: "Updates",
        icon: CloudDownload,
        blurb: "Patches and data from GitHub",
        readiness: "not-yet",
        state: "Nothing is downloaded by this version.",
        waitsFor: "the signed catalogue",
      },
      {
        page: "sessions",
        label: "Sessions",
        icon: ScrollText,
        blurb: "Past runs and their logs",
        readiness: "simulated",
        state: "These sessions are examples. A run on a camera is written to a journal on this computer as it goes, so one that never ended can be reported at the next start; this list does not read that journal yet. Report and Export all logs are real: they make the cleaned text, and nothing is sent.",
        waitsFor: USB,
      },
    ],
  },
];

export const SETTINGS_ITEM: NavItem = { page: "settings", label: "Settings", icon: Settings, blurb: "Theme, developer mode, about", readiness: "real" };

export const MORE_ITEMS: NavItem[] = NAV_MORE.flatMap((g) => g.items);

export const ALL_NAV: NavItem[] = [...NAV_PRIMARY, ...MORE_ITEMS, SETTINGS_ITEM];

export const navItem = (page: PageId): NavItem => ALL_NAV.find((n) => n.page === page) ?? SETTINGS_ITEM;

export const inMoreTools = (page: PageId) => MORE_ITEMS.some((n) => n.page === page);

export const READINESS_LABEL: Record<Readiness, string> = { real: "", simulated: "Simulated", "not-yet": "Not yet" };
