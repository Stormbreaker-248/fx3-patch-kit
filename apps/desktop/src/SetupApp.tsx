// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The Setup edition's whole window: the start-up loader's three steps (pages/SetupPage.tsx) under a plain bar with the
// product, its version and the theme. No sidebar, no other screen: the full app keeps every screen.

import { useEffect } from "react";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/overlays";
import { BuildMismatchBanner, PreviewBanner } from "@/components/shell/bits";
import { ErrorBoundary } from "@/components/shell/ErrorBoundary";
import { Wordmark } from "@/components/shell/Logo";
import { ThemeMenu } from "@/components/shell/TopBar";
import { useResolvedTheme } from "@/components/shell/theme";
import { useStartUp } from "@/components/shell/useStartUp";
import { ReportHost } from "@/components/feature/ReportDialog";
import { RunHost } from "@/components/feature/RunDialog";
import { VERSION } from "@/build";
import { TITLE } from "@/lib/edition";
import { SetupPage } from "@/pages/SetupPage";

export function SetupApp() {
  const dark = useResolvedTheme();
  useStartUp();
  useEffect(() => {
    document.title = TITLE;
  }, []);

  return (
    <TooltipProvider>
      <div className="flex h-full flex-col">
        <div data-tauri-drag-region className="mac-traffic-pad flex h-[60px] shrink-0 items-center gap-3 border-b bg-background/70 px-5 backdrop-blur">
          <Wordmark sub="Setup" />
          <span className="font-mono text-[11.5px] text-muted-foreground">{VERSION}</span>
          <div data-tauri-drag-region className="h-full flex-1" />
          <ThemeMenu />
        </div>
        <BuildMismatchBanner />
        <PreviewBanner />
        <main className="bg-grain flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[980px] px-8 pt-7 pb-16">
            <ErrorBoundary where="page: setup">
              <SetupPage />
            </ErrorBoundary>
          </div>
        </main>
      </div>
      <RunHost />
      <ReportHost />
      <Toaster theme={dark ? "dark" : "light"} position="bottom-right" toastOptions={{ className: "!rounded-lg !border-border !bg-popover !text-popover-foreground" }} />
    </TooltipProvider>
  );
}
