// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work.

// The two battery warning patches, sent to the camera's memory over USB: the one part of the RAM patches screen that is real.

import { BatteryCharging, ScanSearch, Undo2, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Note, StatusBadge, Term } from "@/components/shell/bits";
import type { ConfirmRequest } from "@/components/feature/ConfirmApply";
import { inTauri, startRamPatch } from "@/lib/api";
import { bodyById } from "@/lib/bodies";
import { RAM_NAME, RAM_STATUS, RAM_STEPS, type RamAction, type RamStyle, ramPatchFor, ramStepStatus, ramTitle } from "@/lib/ram";
import { useApp } from "@/store/app";

const ABOUT: { style: RamStyle; about: string }[] = [
  {
    style: "oem",
    about: "Sony's own look: the battery icon as you know it with the percentage beside it. In movie, playback and menus Sony's smaller icon, because there is less room. No percentage while charging, as Sony does it.",
  },
  {
    style: "custom",
    about: "One look everywhere: a smaller percentage in the middle of the battery, in stills, movie, playback and menus. While charging it stays, with Sony's plug picture.",
  },
];

export function BatteryRam({ ask }: { ask: (r: ConfirmRequest) => void }) {
  return ABOUT.map((p) => <BatteryPatch key={p.style} {...p} ask={ask} />);
}

function BatteryPatch({ style, about, ask }: { style: RamStyle; about: string; ask: (r: ConfirmRequest) => void }) {
  const { bodyId, firmware } = useApp();
  const { model } = bodyById(bodyId);
  const app = inTauri();
  const run = (action: RamAction) => startRamPatch({ action, style, model, firmware });
  const confirm = (action: "apply" | "putback") =>
    ask({
      title: ramTitle(style, action),
      steps: RAM_STEPS[style][action].map((s) => ({ label: s.label, detail: s.detail, status: ramStepStatus(action, s) })),
      formats: null,
      typed: action === "apply",
      confirmLabel: action === "apply" ? "Apply to camera" : "Put back",
      onConfirm: () => run(action),
    });

  return (
    <Card className="mb-5">
      <CardHeader className="pb-3">
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <BatteryCharging className="size-4" />
            <CardTitle>{RAM_NAME[style]}</CardTitle>
            <StatusBadge status={RAM_STATUS[style]} />
          </div>
          <CardDescription className="mt-1">
            Skips the third-party battery warning and shows the charge in percent. {about}
          </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {!ramPatchFor(model, firmware) ? (
          <Note tone="info" title="For the FX3 on firmware 7.02 only">
            Pick the FX3 with firmware 7.02 as your camera to use this patch.
          </Note>
        ) : (
          <>
            <ol className="list-decimal space-y-1 pl-5 text-[13px] text-muted-foreground">
              <li>Put the third-party battery in, switch on in stills and confirm the warning once.</li>
              <li>With a start-up loader installed, wait one minute. Then connect the cable in Mass Storage (MSC).</li>
              <li>Apply, unplug the cable, and look at the battery display. Leave the battery in.</li>
            </ol>
            <p className="text-[12.5px] text-muted-foreground">
              Really sent to the camera, over USB; no memory card and no loader needed. It lasts until you put it back or until the next <Term id="cold-boot">cold boot</Term>. Put
              back removes the patch completely; in movie Sony itself then shows an empty battery frame without a number for a third-party battery. Only one of the two battery patches is on at a time: applying this one replaces the other.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button aria-label={`Apply ${RAM_NAME[style]} to camera`} disabled={!app} onClick={() => confirm("apply")}>
                <Zap /> Apply to camera
              </Button>
              <Button aria-label={`Check ${RAM_NAME[style]} only`} variant="outline" disabled={!app} onClick={() => run("check")}>
                <ScanSearch /> Check only
              </Button>
              <Button aria-label={`Put ${RAM_NAME[style]} back`} variant="outline" disabled={!app} onClick={() => confirm("putback")}>
                <Undo2 /> Put back
              </Button>
            </div>
            {!app && <p className="text-[12.5px] text-muted-foreground">Only in the desktop app: a browser has no USB.</p>}
          </>
        )}
      </CardContent>
    </Card>
  );
}
