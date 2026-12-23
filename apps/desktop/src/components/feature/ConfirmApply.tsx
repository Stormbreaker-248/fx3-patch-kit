// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The one confirmation before anything is sent to a camera. How much it asks follows the risk (src/lib/confirm.ts):
// the checklist and one click when every step has run on this camera; the firmware and YES typed when one has not, or when
// the caller asks for it (local change, 2026-12-23: the battery warning patches).

import { useEffect, useState } from "react";
import { Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/controls";
import { Segmented } from "@/components/ui/navigation";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/overlays";
import { Note, Term } from "@/components/shell/bits";
import { confirmLevel } from "@/lib/confirm";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { bodyById, menusOf } from "@/lib/bodies";
import { beforeARun, type PlanStep } from "@/stubs/patches";
import { Checklist } from "./bits";

export interface ConfirmRequest {
  title: string;
  steps: PlanStep[];
  /** The recording format to set, when the plan has one. */
  formats?: string | null;
  /** Ask NTSC or PAL here, because the plan could not tell. */
  askVideo?: boolean;
  /** The caller already had every checklist item ticked (the Start screen). */
  checklistDone?: boolean;
  /** Ask the firmware and YES even when every step has run on this camera. */
  typed?: boolean;
  confirmLabel?: string;
  onConfirm: () => void;
}

export function ConfirmApply({ request, onClose }: { request: ConfirmRequest | null; onClose: () => void }) {
  const { bodyId, firmware, patches, setPatches } = useApp();
  const menus = menusOf(bodyById(bodyId));
  const [fw, setFw] = useState("");
  const [yes, setYes] = useState("");
  const [check, setCheck] = useState<Record<string, boolean>>({});
  // Latched when the dialog opens: answering the question must not hide it.
  const [askVideo, setAskVideo] = useState(false);
  const open = !!request;

  useEffect(() => {
    if (!request) return;
    setAskVideo(!!request.askVideo);
    setFw("");
    setYes("");
    setCheck({});
  }, [request]);

  if (!request) return <Dialog open={false} />;

  const level = confirmLevel({ steps: request.steps });
  const typed = request.typed || level !== "check";
  const unproven = request.steps.filter((s) => s.status !== "works" && s.status !== "putback").length;
  // With one click the firmware is a checklist line; when typing is asked for, it is typed instead.
  const items = request.checklistDone ? [] : beforeARun(request.formats ?? null, typed ? undefined : firmware, menus);
  const allChecked = items.every((c) => check[c.id]);
  const fwOk = fw.trim() === firmware;
  const ok = allChecked && !(askVideo && patches.video === "ask") && (!typed || (fwOk && yes.trim() === "YES"));
  const n = request.steps.length;

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="w-[min(620px,calc(100vw-48px))]">
        <DialogHeader>
          <DialogTitle>{request.title}</DialogTitle>
          <DialogDescription>
            {patches.replug && n > 1 ? "One USB session per step: you'll be asked to unplug and plug in between steps." : n > 1 ? "All steps in one USB session." : "One USB session."}{" "}
            {n === 1 ? "It stays" : "They stay"} until a <Term id="cold-boot">cold boot</Term> (battery out for 10 seconds).
          </DialogDescription>
        </DialogHeader>

        {typed && unproven === 0 && (
          <Note tone="info" title="This patch has run on this camera">
            Each step still checks the camera's memory first and writes nothing if it differs. Type the firmware and YES to go ahead.
          </Note>
        )}

        {unproven > 0 && (
          <Note tone="warn" title={unproven === n ? "This has not run on this camera yet" : `${unproven} of ${n} steps have not run on this camera yet`}>
            They are built and checked on a computer. Each step still checks the camera's memory first and writes nothing if it differs. Because of that
            you are asked to type the firmware and YES.
          </Note>
        )}

        {askVideo && (
          <div className="space-y-2">
            <Label>
              Is the camera set to <Term id="ntsc-pal">NTSC or PAL</Term>?
            </Label>
            <Segmented
              value={patches.video}
              onValueChange={(v) => setPatches({ video: v as "ntsc" | "pal" })}
              options={[
                { value: "ntsc", label: "NTSC", note: "24p / 30p / 60p" },
                { value: "pal", label: "PAL", note: "25p / 50p" },
              ]}
              size="lg"
            />
          </div>
        )}

        {request.formats && (
          <Note tone="info" title="Record in">
            {request.formats}
          </Note>
        )}

        {items.length > 0 && <Checklist items={items} value={check} onChange={setCheck} />}

        {typed && (
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="fw">Firmware the camera shows</Label>
              <Input id="fw" value={fw} onChange={(e) => setFw(e.target.value)} placeholder={firmware} className="font-mono" autoComplete="off" />
              <p className={cn("text-[11.5px]", fwOk ? "text-works" : "text-muted-foreground")}>
                {fwOk ? `Matches this set (${firmware}).` : `This set is for firmware ${firmware} only. ${menus.version}.`}
              </p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="yes">Type YES to go ahead</Label>
              <Input id="yes" value={yes} onChange={(e) => setYes(e.target.value)} placeholder="YES" className="font-mono" autoComplete="off" />
            </div>
          </div>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={!ok}
            onClick={() => {
              const go = request.onConfirm;
              onClose();
              go();
            }}
          >
            <Zap /> {request.confirmLabel ?? "Apply to camera"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
