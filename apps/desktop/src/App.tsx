// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useEffect, useRef, type JSX } from "react";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/overlays";
import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import { CommandPalette } from "@/components/shell/CommandPalette";
import { BuildMismatchBanner, PreviewBanner } from "@/components/shell/bits";
import { ErrorBoundary } from "@/components/shell/ErrorBoundary";
import { Welcome } from "@/components/shell/Welcome";
import { ReportHost } from "@/components/feature/ReportDialog";
import { RunHost } from "@/components/feature/RunDialog";
import { useResolvedTheme } from "@/components/shell/theme";
import { useStartUp } from "@/components/shell/useStartUp";
import { useRoute, type PageId } from "@/lib/router";
import { StartPage } from "@/pages/StartPage";
import { CameraPage } from "@/pages/CameraPage";
import { PatchesPage } from "@/pages/PatchesPage";
import { BundlePage } from "@/pages/BundlePage";
import { ExtensionsPage } from "@/pages/ExtensionsPage";
import { KeysPage } from "@/pages/KeysPage";
import { LoaderPage } from "@/pages/LoaderPage";
import { PicoPage } from "@/pages/PicoPage";
import { SupportPage } from "@/pages/SupportPage";
import { UpdatesPage } from "@/pages/UpdatesPage";
import { SessionsPage } from "@/pages/SessionsPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { SetupPage } from "@/pages/SetupPage";

const PAGES: Record<PageId, () => JSX.Element> = {
  start: StartPage,
  camera: CameraPage,
  patches: PatchesPage,
  bundle: BundlePage,
  extensions: ExtensionsPage,
  keys: KeysPage,
  loader: LoaderPage,
  setup: SetupPage,
  pico: PicoPage,
  support: SupportPage,
  updates: UpdatesPage,
  sessions: SessionsPage,
  settings: SettingsPage,
};

export function App() {
  const { page } = useRoute();
  const dark = useResolvedTheme();
  const main = useRef<HTMLElement>(null);

  useStartUp();

  // A new page starts at its top.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the page changes, which it does not read
  useEffect(() => {
    main.current?.scrollTo({ top: 0 });
  }, [page]);

  const Page = PAGES[page];
  return (
    <TooltipProvider>
      <div className="flex h-full">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          <BuildMismatchBanner />
          <PreviewBanner />
          <main ref={main} className="bg-grain flex-1 overflow-y-auto">
            <div key={page} className="mx-auto w-full max-w-[1200px] px-8 pt-7 pb-16 animate-in fade-in-0 slide-in-from-bottom-1 duration-200">
              <ErrorBoundary where={`page: ${page}`}>
                <Page />
              </ErrorBoundary>
            </div>
          </main>
        </div>
      </div>
      <CommandPalette />
      <RunHost />
      <ReportHost />
      <Welcome />
      <Toaster theme={dark ? "dark" : "light"} position="bottom-right" toastOptions={{ className: "!rounded-lg !border-border !bg-popover !text-popover-foreground" }} />
    </TooltipProvider>
  );
}
