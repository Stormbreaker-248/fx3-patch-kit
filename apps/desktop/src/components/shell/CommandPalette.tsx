// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useEffect } from "react";
import { Command } from "cmdk";
import { Dialog as DialogPrimitive } from "radix-ui";
import {
  Battery,
  Cable,
  Compass,
  FileUp,
  FlaskConical,
  History,
  KeyRound,
  LifeBuoy,
  MapPin,
  MessageSquareText,
  Moon,
  PackagePlus,
  Puzzle,
  RefreshCw,
  Search,
  ShieldCheck,
  Sun,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { RESTART_TITLE } from "@/lib/keptlog";
import { navigate, type PageId } from "@/lib/router";
import { useApp } from "@/store/app";
import { openFeedback } from "@/store/report";
import { ALL_NAV } from "./nav";

interface Action {
  id: string;
  label: string;
  hint?: string;
  icon: LucideIcon;
  run: () => void;
}

export function CommandPalette() {
  const open = useApp((s) => s.paletteOpen);
  const setOpen = useApp((s) => s.setPaletteOpen);
  const theme = useApp((s) => s.theme);
  const setTheme = useApp((s) => s.setTheme);
  const dev = useApp((s) => s.developerMode);
  const setDev = useApp((s) => s.setDeveloperMode);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(!useApp.getState().paletteOpen);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);

  const go = (page: PageId, params?: Record<string, string>) => () => navigate(page, params);
  const actions: Action[] = [
    { id: "guide", label: "Guide me: pick what I want and apply it", hint: "Start", icon: Compass, run: go("start") },
    { id: "apply", label: "Apply RAM patches", hint: "RAM patches", icon: Zap, run: go("patches") },
    { id: "open-bundle", label: "Open a bundle…", hint: "Card bundle", icon: FileUp, run: go("bundle", { tab: "open" }) },
    { id: "add-ext", label: "Add an extension (.alext)…", hint: "Extensions", icon: PackagePlus, run: go("extensions", { tab: "add" }) },
    { id: "make-ext", label: "Make an extension (a look from a .cube, a byte change, a feature in code, a port)", hint: "Extensions", icon: Puzzle, run: go("extensions", { tab: "create" }) },
    { id: "try-ext", label: "Try extensions in RAM", hint: "RAM patches", icon: FlaskConical, run: go("patches") },
    { id: "new-key", label: "Create a signing key", hint: "Keys", icon: KeyRound, run: go("keys", { new: "1" }) },
    { id: "verify", label: "Verify my camera", hint: "SD loader", icon: ShieldCheck, run: go("loader") },
    { id: "restart", label: RESTART_TITLE, hint: "SD loader", icon: History, run: go("loader") },
    { id: "wiring", label: "Pico wiring", hint: "Pico patcher", icon: Cable, run: go("pico", { tab: "wiring" }) },
    { id: "power", label: "Power the patcher board (power bank, battery)", hint: "Pico patcher", icon: Battery, run: go("pico", { tab: "power" }) },
    { id: "sites", label: "Where each change goes (site map)", hint: "Support matrix", icon: MapPin, run: go("support", { tab: "sites" }) },
    { id: "updates", label: "Check for updates", hint: "Updates", icon: RefreshCw, run: go("updates") },
    { id: "help", label: "Something isn't working (help)", hint: "Camera", icon: LifeBuoy, run: go("camera") },
    { id: "report", label: "Send a test result, a problem or an idea", hint: "Report", icon: MessageSquareText, run: () => openFeedback("idea") },
    {
      id: "theme",
      label: theme === "light" ? "Dark theme" : "Light theme",
      icon: theme === "light" ? Moon : Sun,
      run: () => setTheme(theme === "light" ? "dark" : "light"),
    },
    // Turning it on asks first, on the Settings screen, and says what it unlocks.
    { id: "dev", label: dev ? "Turn developer mode off" : "Turn developer mode on…", icon: FlaskConical, run: () => (dev ? setDev(false) : navigate("settings", { dev: "1" })) },
  ];

  const item = "flex h-9 cursor-default items-center gap-2.5 rounded-md px-2.5 text-[13px] outline-none data-[selected=true]:bg-accent [&_svg]:size-4 [&_svg]:text-muted-foreground";

  return (
    <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/45 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <DialogPrimitive.Content className="fixed top-[14vh] left-1/2 z-50 w-[min(600px,calc(100vw-48px))] -translate-x-1/2 overflow-hidden rounded-xl border bg-popover shadow-2xl outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-[0.98]">
          <DialogPrimitive.Title className="sr-only">Search</DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">Jump to a page or run an action</DialogPrimitive.Description>
          <Command loop>
            <div className="flex items-center gap-2.5 border-b px-4">
              <Search className="size-4 text-muted-foreground" />
              <Command.Input autoFocus placeholder="Jump to a page or run an action…" className="h-12 flex-1 bg-transparent text-[14px] outline-none placeholder:text-muted-foreground" />
            </div>
            <Command.List className="max-h-[380px] overflow-y-auto p-2">
              <Command.Empty className="py-8 text-center text-[13px] text-muted-foreground">Nothing matches.</Command.Empty>
              <Command.Group heading="Actions" className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-muted-foreground">
                {actions.map((a) => (
                  <Command.Item key={a.id} value={`${a.label} ${a.hint ?? ""}`} onSelect={() => (a.run(), setOpen(false))} className={item}>
                    <a.icon />
                    <span className="flex-1">{a.label}</span>
                    {a.hint && <span className="text-[11.5px] text-muted-foreground">{a.hint}</span>}
                  </Command.Item>
                ))}
              </Command.Group>
              <Command.Group heading="Pages" className="mt-1 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-muted-foreground">
                {ALL_NAV.map((n) => (
                  <Command.Item key={n.page} value={`${n.label} ${n.blurb}`} onSelect={() => (navigate(n.page), setOpen(false))} className={item}>
                    <n.icon />
                    <span>{n.label}</span>
                    <span className="ml-auto truncate pl-4 text-[11.5px] text-muted-foreground">{n.blurb}</span>
                  </Command.Item>
                ))}
              </Command.Group>
            </Command.List>
          </Command>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
