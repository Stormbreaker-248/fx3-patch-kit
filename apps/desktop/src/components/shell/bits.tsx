// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Small shared pieces: status badges, page header, banners, section titles, notes.

import type * as React from "react";
import { isTauri } from "@tauri-apps/api/core";
import {
  CircleCheck,
  CircleDot,
  CircleExclamationPoint,
  CircleX,
  FlaskConical,
  Info,
  Undo2,
  type LucideIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/overlays";
import { GLOSSARY, type TermId } from "@/lib/glossary";
import { navigate, type PageId } from "@/lib/router";
import { cn } from "@/lib/utils";
import type { Status } from "@/stubs/types";
import { BUILD_ID } from "@/build";
import { useApp } from "@/store/app";
import { READINESS_LABEL, navItem } from "./nav";

const STATUS: Record<Exclude<Status, "none">, { label: string; tone: "works" | "test" | "emulated" | "putback" | "unknown" | "neutral"; icon: LucideIcon; tip: string }> = {
  works: { label: "Works", tone: "works", icon: CircleCheck, tip: "Ran on this camera and did what it should." },
  test: { label: "Test", tone: "test", icon: FlaskConical, tip: "Built and checked on a computer; not yet run on this camera." },
  emulated: { label: "Emulated", tone: "emulated", icon: CircleDot, tip: "Checked in an emulator only." },
  putback: { label: "Put back", tone: "putback", icon: Undo2, tip: "Returns the camera's own setting." },
  planned: { label: "Planned", tone: "neutral", icon: CircleDot, tip: "Designed; not built yet." },
  unknown: { label: "Unknown", tone: "unknown", icon: CircleExclamationPoint, tip: "Not in this catalogue." },
};

export function StatusBadge({ status, className }: { status: Status; className?: string }) {
  if (status === "none") return null;
  const s = STATUS[status];
  const Icon = s.icon;
  return (
    <Tooltip content={s.tip}>
      <Badge tone={s.tone} className={className}>
        <Icon />
        {s.label}
      </Badge>
    </Tooltip>
  );
}

export function StatusDot({ status }: { status: Status }) {
  if (status === "none") return <span className="text-muted-foreground/40">—</span>;
  const s = STATUS[status];
  const color = {
    works: "bg-works",
    test: "bg-test",
    emulated: "bg-emulated",
    putback: "bg-putback",
    neutral: "bg-muted-foreground/50",
    unknown: "bg-unknown",
  }[s.tone];
  return (
    <Tooltip content={`${s.label}: ${s.tip}`}>
      <span className="inline-flex items-center gap-1.5 text-[12px] text-foreground/85">
        <span className={cn("size-2 rounded-full ring-2 ring-background", color, status === "works" && "shadow-[0_0_8px_var(--works)]")} />
        {s.label}
      </span>
    </Tooltip>
  );
}

export function PageHeader({
  icon: Icon,
  title,
  description,
  actions,
  children,
}: {
  icon?: LucideIcon;
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="flex flex-col gap-4 pb-6">
      <div className="flex items-start justify-between gap-6">
        <div className="flex items-start gap-3.5">
          {Icon && (
            <div className="mt-0.5 flex size-10 items-center justify-center rounded-xl border bg-card text-primary shadow-[0_0_20px_-8px_var(--glow)]">
              <Icon className="size-5" />
            </div>
          )}
          <div>
            <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-balance">{title}</h1>
            {description && <p className="mt-1 max-w-[68ch] text-[13.5px] leading-relaxed text-muted-foreground">{description}</p>}
          </div>
        </div>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </div>
      {children}
    </header>
  );
}

export function SectionTitle({ children, aside, className }: { children: React.ReactNode; aside?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("mb-2.5 flex items-center justify-between gap-3", className)}>
      <h2 className="text-[11.5px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">{children}</h2>
      {aside}
    </div>
  );
}

/**
 * Says what is and isn't real on a screen, from the one readiness table (nav.ts). Neutral on purpose: it is not a
 * warning about the camera and must not look like the brand colour or a status.
 */
export function DemoBanner({ page, children }: { page: PageId; children?: React.ReactNode }) {
  const item = navItem(page);
  if (item.readiness === "real") return null;
  return (
    <div role="note" className="mb-5 flex items-start gap-2.5 rounded-lg border border-dashed border-foreground/20 bg-muted/50 px-3.5 py-2 text-[12.5px] leading-relaxed text-muted-foreground">
      <FlaskConical className="mt-0.5 size-4 shrink-0" />
      <span>
        <b className="font-semibold text-foreground/90">{READINESS_LABEL[item.readiness]}.</b> {children ?? item.state}
        {item.waitsFor && <> Waits for {item.waitsFor}.</>}{" "}
        <button
          type="button"
          onClick={() => navigate("setup")}
          className="font-medium text-foreground/90 underline decoration-muted-foreground/60 decoration-dotted underline-offset-[3px] outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50"
        >
          What runs on a camera today
        </button>
      </span>
    </div>
  );
}

/** A word explained where it appears: hover or focus shows what it means (src/lib/glossary.ts). */
export function Term({ id, children }: { id: TermId; children?: React.ReactNode }) {
  const g = GLOSSARY[id];
  return (
    <Tooltip content={g.text}>
      <button
        type="button"
        className="inline cursor-help rounded-sm text-left font-[inherit] text-inherit underline decoration-muted-foreground/60 decoration-dotted underline-offset-[3px] outline-none select-text focus-visible:ring-2 focus-visible:ring-ring/50"
      >
        {children ?? g.term}
      </button>
    </Tooltip>
  );
}

export function Note({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: "info" | "warn" | "danger" | "ok";
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}) {
  const map = {
    info: { cls: "border-emulated/30 bg-emulated/[0.07]", icon: Info, ic: "text-emulated" },
    warn: { cls: "border-warn/35 bg-warn/[0.08]", icon: CircleExclamationPoint, ic: "text-warn" },
    danger: { cls: "border-unknown/40 bg-unknown/[0.08]", icon: CircleX, ic: "text-unknown" },
    ok: { cls: "border-works/30 bg-works/[0.07]", icon: CircleCheck, ic: "text-works" },
  }[tone];
  const Icon = map.icon;
  return (
    <div className={cn("flex gap-2.5 rounded-lg border px-3.5 py-2.5 text-[13px] leading-relaxed", map.cls, className)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", map.ic)} />
      <div className="min-w-0">
        {title && <div className="font-medium text-foreground">{title}</div>}
        {children && <div className={cn("text-foreground/80", title && "mt-0.5")}>{children}</div>}
      </div>
    </div>
  );
}

/** Shown when the interface and the core come from different builds. */
export function BuildMismatchBanner() {
  const info = useApp((s) => s.appInfo);
  if (!info?.inTauri || info.buildId === BUILD_ID) return null;
  return (
    <div className="flex items-center gap-2 border-b border-unknown/40 bg-unknown/10 px-4 py-1.5 text-[12.5px]">
      <CircleExclamationPoint className="size-4 text-unknown" />
      The window and the core are from different builds (window {BUILD_ID.slice(0, 8)}, core {info.buildId.slice(0, 8)}). Reinstall the
      app before you apply anything.
    </div>
  );
}

/** Shown in a browser, where there is no core and no USB: every run is acted out. The first testers ran the preview,
 * took it for the app and reported its demo runs. */
export function PreviewBanner() {
  if (isTauri()) return null;
  return (
    <div role="note" className="flex items-center gap-2 border-b border-unknown/40 bg-unknown/10 px-4 py-1.5 text-[12.5px]">
      <FlaskConical className="size-4 shrink-0 text-unknown" />
      <span>
        <b className="font-semibold">Browser preview: nothing here reaches a camera.</b> Every run is a demo. The desktop app is the one that talks to a camera: an installer from the
        releases page, or <code className="font-mono text-[11.5px]">npm run tauri dev</code>.
      </span>
    </div>
  );
}

export function Kv({ k, v, mono }: { k: React.ReactNode; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1.5 text-[13px]">
      <span className="text-muted-foreground">{k}</span>
      <span className={cn("text-right text-foreground/90 selectable", mono && "font-mono text-[12px]")}>{v}</span>
    </div>
  );
}
