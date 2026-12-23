// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work.

// The battery patch, sent to the camera's memory over USB: the one part of the RAM patches screen that is real.

import { BatteryCharging, ScanSearch, Undo2, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Note, StatusBadge, Term } from "@/components/shell/bits";
import type { ConfirmRequest } from "@/components/feature/ConfirmApply";
import { inTauri, startRamPatch } from "@/lib/api";
import { bodyById } from "@/lib/bodies";
import { RAM_STATUS, RAM_STEPS, RAM_TITLE, type RamAction, type RamVersion, ramPatchFor, ramStepStatus } from "@/lib/ram";
import { useApp } from "@/store/app";

const VERSIONS: { version: RamVersion; name: string; about: string }[] = [
  { version: 1, name: "Version 1: number beside the battery", about: "Sony's battery icon as it is, with the percentage next to it." },
  {
    version: 2,
    name: "Version 2: number inside the battery",
    about: "A smaller percentage inside Sony's wide battery frame. While charging the number stays and Sony's plug picture shows. Includes version 1; Put back returns to version 1.",
  },
];

export function BatteryRam({ ask }: { ask: (r: ConfirmRequest) => void }) {
  const { bodyId, firmware } = useApp();
  const { model } = bodyById(bodyId);
  const fits = ramPatchFor(model, firmware);
  const app = inTauri();
  const run = (version: RamVersion, action: RamAction) => startRamPatch({ action, version, model, firmware });
  const confirm = (version: RamVersion, action: "apply" | "putback") =>
    ask({
      title: RAM_TITLE[version][action],
      steps: RAM_STEPS[version][action].map((s) => ({ label: s.label, detail: s.detail, status: ramStepStatus(action, s) })),
      formats: null,
      confirmLabel: action === "apply" ? "Apply to camera" : "Put back",
      onConfirm: () => run(version, action),
    });

  return (
    <Card className="mb-5">
      <CardHeader className="pb-3">
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <BatteryCharging className="size-4" />
            <CardTitle>Third-party battery</CardTitle>
          </div>
          <CardDescription className="mt-1">
            Really sent to the camera, over USB. No memory card and no loader needed. Shows the charge in percent and skips the third-party battery warning
            until the next <Term id="cold-boot">cold boot</Term>.
          </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {!fits ? (
          <Note tone="info" title="For the FX3 on firmware 7.02 only">
            Pick the FX3 with firmware 7.02 as your camera to use this patch.
          </Note>
        ) : (
          <>
            <ol className="list-decimal space-y-1 pl-5 text-[13px] text-muted-foreground">
              <li>Put the third-party battery in, switch on in stills and confirm the warning once.</li>
              <li>With a start-up loader installed, wait one minute. Then connect the cable in Mass Storage (MSC).</li>
              <li>Apply, unplug the cable, and look at the battery display.</li>
              <li>Switch the camera off and on with its power switch: the warning should stay away. Leave the battery in.</li>
            </ol>
            {VERSIONS.map(({ version, name, about }) => (
              <div key={version} className="space-y-2 rounded-lg border p-3">
                <div className="flex items-center gap-2">
                  <p className="text-[13.5px] font-medium">{name}</p>
                  <StatusBadge status={RAM_STATUS[version]} />
                </div>
                <p className="text-[12.5px] text-muted-foreground">{about}</p>
                <div className="flex flex-wrap gap-2">
                  <Button aria-label={`Apply version ${version} to camera`} disabled={!app} onClick={() => confirm(version, "apply")}>
                    <Zap /> Apply to camera
                  </Button>
                  <Button aria-label={`Check version ${version} only`} variant="outline" disabled={!app} onClick={() => run(version, "check")}>
                    <ScanSearch /> Check only
                  </Button>
                  <Button aria-label={`Put version ${version} back`} variant="outline" disabled={!app} onClick={() => confirm(version, "putback")}>
                    <Undo2 /> Put back
                  </Button>
                </div>
              </div>
            ))}
            {!app && <p className="text-[12.5px] text-muted-foreground">Only in the desktop app: a browser has no USB.</p>}
          </>
        )}
      </CardContent>
    </Card>
  );
}
