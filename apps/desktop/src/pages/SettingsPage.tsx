// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useEffect, useState } from "react";
import { Coffee, Compass, ExternalLink, FolderOpen, Settings } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label, Separator } from "@/components/ui/controls";
import { Segmented } from "@/components/ui/navigation";
import { Kv, Note, PageHeader, SectionTitle } from "@/components/shell/bits";
import { HexId, ToggleRow } from "@/components/feature/bits";
import { ConfirmDialog } from "@/components/feature/ConfirmDialog";
import { LanternMark } from "@/components/shell/Logo";
import { openExternal } from "@/lib/api";
import { navigate, setHome, useRoute } from "@/lib/router";
import { useApp, type OpenOn, type Theme } from "@/store/app";
import type { DemoOutcome } from "@/stubs/runs";
import { BUILD_ID, COPYRIGHT, HOME_URL, PRODUCT, REPO_URL, SUPPORT_URL, VERSION } from "@/build";

const THIRD_PARTY = [
  ["Sony-PMCA-RE by ma1co (the camera's USB service protocol and login; its login constants are packed with the app)", "MIT"],
  ["libwdi by Pete Batard (the Windows driver install follows it)", "LGPL-3.0"],
  ["TweetNaCl (the start-up loader's signature check follows it)", "public domain"],
  ["Tauri", "MIT or Apache-2.0"],
  ["React", "MIT"],
  ["Radix UI", "MIT"],
  ["shadcn/ui (component patterns)", "MIT"],
  ["Tailwind CSS", "MIT"],
  ["lucide icons", "ISC"],
  ["cmdk, sonner, zustand, clsx, tailwind-merge", "MIT"],
  ["class-variance-authority", "Apache-2.0"],
  ["Inter, JetBrains Mono", "SIL Open Font License 1.1"],
];

export function SettingsPage() {
  const { theme, setTheme, developerMode, setDeveloperMode, autoCheck, setAutoCheck, appInfo, openOn, setOpenOn, demoOutcome, setDemoOutcome, setWelcomed } = useApp();
  const { params } = useRoute();
  const [askDev, setAskDev] = useState(false);
  // The command palette sends "turn developer mode on" here, so it is asked in one place.
  const wantsDev = params.get("dev") === "1";
  useEffect(() => {
    if (wantsDev && !useApp.getState().developerMode) setAskDev(true);
  }, [wantsDev]);
  const closeAskDev = (open: boolean) => {
    setAskDev(open);
    if (!open && wantsDev) navigate("settings");
  };

  return (
    <>
      <PageHeader icon={Settings} title="Settings" />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_1fr]">
        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Appearance</CardTitle>
              </div>
            </CardHeader>
            <CardContent>
              <Segmented
                size="lg"
                value={theme}
                onValueChange={(v) => setTheme(v as Theme)}
                options={[
                  { value: "system", label: "System", note: "follow the OS" },
                  { value: "dark", label: "Dark", note: "lantern" },
                  { value: "light", label: "Light", note: "paper" },
                ]}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Open on</CardTitle>
                <CardDescription>The screen the app starts on. Every screen stays one click away in the sidebar.</CardDescription>
              </div>
            </CardHeader>
            <CardContent>
              <Segmented
                size="lg"
                value={openOn}
                onValueChange={(v) => {
                  setOpenOn(v as OpenOn);
                  setHome(v as OpenOn);
                }}
                options={[
                  { value: "start", label: "Start", note: "the guided path" },
                  { value: "camera", label: "Camera", note: "connection and bodies" },
                  { value: "patches", label: "RAM patches", note: "every option" },
                ]}
              />
              <div className="mt-4 flex items-center justify-between gap-3 border-t pt-3">
                <p className="text-[12.5px] leading-relaxed text-muted-foreground">The first-start welcome, with its choice of "Guide me" or "Show me everything".</p>
                <Button type="button" variant="secondary" size="sm" className="shrink-0" onClick={() => setWelcomed(false)}>
                  <Compass /> Show the welcome again
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="divide-y pt-2">
              <ToggleRow
                id="dev"
                label="Developer mode"
                description="Your own card modules, custom Pico firmware, cores that aren't release-signed, and demo state switches. Every one of these says plainly that the app can't vouch for it."
                checked={developerMode}
                onCheckedChange={(v) => (v ? setAskDev(true) : setDeveloperMode(false))}
              />
              {developerMode && (
                <div className="py-3">
                  <Label className="mb-1 block">Demo run outcome</Label>
                  <p className="mb-2 text-[12.5px] leading-relaxed text-muted-foreground">How the acted-out runs end, so the failure screens can be seen. Nothing is sent either way.</p>
                  <Segmented
                    value={demoOutcome}
                    onValueChange={(v) => setDemoOutcome(v as DemoOutcome)}
                    options={[
                      { value: "ok", label: "Finishes" },
                      { value: "refuse", label: "A step is refused" },
                      { value: "no-camera", label: "No camera found" },
                    ]}
                  />
                </div>
              )}
              <ToggleRow
                id="auto"
                label="Check for catalogue updates at start"
                description="Not yet: nothing is downloaded by this version. Your choice is kept for when it is."
                checked={autoCheck}
                onCheckedChange={setAutoCheck}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex-1">
                <CardTitle>Data folder</CardTitle>
                <CardDescription>Sessions, logs, the catalogue and key files.</CardDescription>
              </div>
              <Button variant="secondary" size="sm" onClick={() => toast("Not yet", { description: "A run on a camera keeps its journal in the app's data folder (sessions). Opening that folder from here is not there yet." })}>
                <FolderOpen /> Open
              </Button>
            </CardHeader>
            <CardContent>
              <div className="selectable rounded-md border bg-background/50 px-3 py-2 font-mono text-[12px] text-muted-foreground">
                {appInfo?.os === "macos" ? "~/Library/Application Support/io.github.arcanelantern.patchkit" : appInfo?.os === "linux" ? "~/.local/share/io.github.arcanelantern.patchkit" : "%APPDATA%\\io.github.arcanelantern.patchkit"}
              </div>
            </CardContent>
          </Card>
        </div>

        <div className="flex flex-col gap-5">
          <Card className="overflow-hidden">
            <div className="flex items-center gap-4 border-b bg-gradient-to-br from-primary/[0.09] to-transparent px-6 py-5">
              <LanternMark className="h-14 w-10" />
              <div>
                <div className="text-[17px] font-semibold tracking-[-0.01em]">{PRODUCT}</div>
                <div className="text-[12.5px] text-muted-foreground">
                  Version {VERSION} · {appInfo?.inTauri ? `${appInfo.os} ${appInfo.arch}` : "browser preview"}
                </div>
              </div>
            </div>
            <CardContent className="pt-3">
              <Kv k="Build" v={<HexId value={BUILD_ID} glyph={false} />} />
              {appInfo?.inTauri && appInfo.buildId !== BUILD_ID && <Kv k="Core build" v={<HexId value={appInfo.buildId} glyph={false} />} />}
              <Separator className="my-3" />
              <div className="space-y-2 text-[12.5px] leading-relaxed text-muted-foreground selectable">
                <p className="text-foreground/90">
                  {PRODUCT} · {COPYRIGHT} · <span className="text-primary">github.com/ArcaneLantern</span>
                </p>
                {/* Local change: this test build's statement of origin (NOTICE terms 1 and 4). */}
                <p>
                  A modified test build, based on Arcane Lantern's work (Patch Kit 0.3.2, https://github.com/ArcaneLantern); not made, approved or supported by Arcane Lantern.
                  Changed here: the feature "Battery display, Custom Style" (its first design battpct_fx3_v1 by Maximapple, fx3-open-gate-test pull request #34), the
                  install steps on the Set up the loader screen, and the card folder asked for every time.
                </p>
                <p>
                  This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License, version 3 only
                  (GPL-3.0-only), with the additional terms in NOTICE under section 7: keep the Arcane Lantern credit and link, don't present this work or a
                  modified version as your own original work, and the licence grants no rights to the Arcane Lantern name or logo.
                </p>
                <p>This program comes with ABSOLUTELY NO WARRANTY.</p>
                <p>It is free and stays free. If it helps you, you can support Arcane Lantern's work on Ko-fi.</p>
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => openExternal(REPO_URL)}>
                  <ExternalLink /> Source code
                </Button>
                <Button size="sm" variant="secondary" onClick={() => openExternal("https://www.gnu.org/licenses/gpl-3.0.html")}>
                  <ExternalLink /> GPL-3.0
                </Button>
                <Button size="sm" variant="ghost" onClick={() => openExternal(HOME_URL)}>
                  <ExternalLink /> Arcane Lantern
                </Button>
                <Button size="sm" variant="ghost" onClick={() => openExternal(SUPPORT_URL)}>
                  <Coffee /> Support on Ko-fi
                </Button>
              </div>
            </CardContent>
          </Card>

          <div>
            <SectionTitle>Third-party software</SectionTitle>
            <Card>
              <div className="divide-y">
                {THIRD_PARTY.map(([n, l]) => (
                  <div key={n} className="flex items-center justify-between px-4 py-2 text-[12.5px]">
                    <span>{n}</span>
                    <span className="text-muted-foreground">{l}</span>
                  </div>
                ))}
              </div>
            </Card>
            <p className="mt-2 text-[12px] leading-relaxed text-muted-foreground selectable">
              The main ones. Every Rust crate and npm package in this program, with its licence and the licence texts, is listed in
              THIRD_PARTY_LICENSES.txt, installed with the program and in the source code.
            </p>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={askDev}
        onOpenChange={closeAskDev}
        title="Turn developer mode on?"
        description="For people who build their own modules and extensions. You can turn it off again here at any time."
        confirmLabel="Turn it on"
        onConfirm={() => setDeveloperMode(true)}
      >
        <div className="text-[13px] leading-relaxed">
          <div className="mb-1.5 font-medium">It unlocks:</div>
          <ul className="list-disc space-y-1 pl-5 text-foreground/85">
            <li>extensions that are unsigned, and extensions that add code to the camera;</li>
            <li>your own card modules and custom Pico firmware;</li>
            <li>the start-up loader's RAM try, install and remove on your camera, before the app's install rule is built;</li>
            <li>demo switches, such as how an acted-out run ends.</li>
          </ul>
        </div>
        <Note tone="warn">The app can't vouch for any of these. Each one says so where it appears.</Note>
      </ConfirmDialog>
    </>
  );
}
