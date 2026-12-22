// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Shown once, on the first run: what the app does in three sentences, and one choice between the guided path and the
// full view. Both stay available afterwards (Settings > Open on, and "More tools" in the sidebar).

import { BatteryCharging, Compass, LayoutGrid, ShieldCheck, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/overlays";
import { navigate, setHome } from "@/lib/router";
import { useApp } from "@/store/app";
import { LanternMark } from "./Logo";

const POINTS = [
  { icon: Zap, title: "The changes are temporary.", text: "They live in the camera's working memory. Nothing is stored in the camera." },
  { icon: BatteryCharging, title: "A cold boot undoes everything.", text: "Battery out for 10 seconds, and the camera is exactly as Sony made it." },
  { icon: ShieldCheck, title: "Nothing stays unless you ask for it.", text: "Only the optional start-up loader stays after power-off. It has its own screen and is never part of a normal apply." },
];

export function Welcome() {
  const welcomed = useApp((s) => s.welcomed);
  const setWelcomed = useApp((s) => s.setWelcomed);
  const setOpenOn = useApp((s) => s.setOpenOn);
  const setMoreTools = useApp((s) => s.setMoreTools);

  const choose = (guided: boolean) => {
    setWelcomed(true);
    setOpenOn(guided ? "start" : "camera");
    setHome(guided ? "start" : "camera");
    // Also when the welcome is shown again from Settings: "Guide me" folds More tools back.
    setMoreTools(!guided);
    navigate(guided ? "start" : "camera");
  };

  return (
    // Closing it any other way counts as the guided path: the gentler default.
    <Dialog open={!welcomed} onOpenChange={(v) => !v && choose(true)}>
      <DialogContent hideClose className="w-[min(560px,calc(100vw-48px))] gap-5 p-7">
        <DialogHeader className="pr-0">
          <div className="mb-1 flex items-center gap-3">
            <LanternMark className="h-11 w-8" />
            <DialogTitle className="text-[20px]">Welcome to FX3 Patch Kit Test</DialogTitle>
          </div>
          <DialogDescription className="text-[13.5px]">It adds features to your Sony camera over a USB cable, such as recording the whole 3:2 sensor.</DialogDescription>
        </DialogHeader>

        <ul className="space-y-3">
          {POINTS.map((p) => (
            <li key={p.title} className="flex gap-3">
              <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg border bg-card text-primary">
                <p.icon className="size-4" />
              </span>
              <div className="text-[13.5px] leading-relaxed">
                <span className="font-medium text-foreground">{p.title}</span> <span className="text-muted-foreground">{p.text}</span>
              </div>
            </li>
          ))}
        </ul>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <Button size="lg" className="h-auto flex-col items-start gap-0.5 py-3 text-left whitespace-normal" onClick={() => choose(true)} autoFocus>
            <span className="flex items-center gap-2 text-[14px]">
              <Compass /> Guide me
            </span>
            <span className="text-[12px] font-normal opacity-80">Three steps: camera, what you want, apply.</span>
          </Button>
          <Button size="lg" variant="secondary" className="h-auto flex-col items-start gap-0.5 py-3 text-left whitespace-normal" onClick={() => choose(false)}>
            <span className="flex items-center gap-2 text-[14px]">
              <LayoutGrid /> Show me everything
            </span>
            <span className="text-[12px] font-normal text-muted-foreground">Every screen and option, straight away.</span>
          </Button>
        </div>
        <p className="text-[12px] text-muted-foreground">You can switch at any time: Settings › Open on, and “More tools” in the sidebar.</p>
      </DialogContent>
    </Dialog>
  );
}
