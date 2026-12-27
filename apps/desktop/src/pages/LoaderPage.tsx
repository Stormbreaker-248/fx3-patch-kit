// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useState } from "react";
import { CircleX, FileText, FlaskConical, HardDrive, ScanSearch, ShieldCheck, ShieldExclamationPoint, Trash, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/controls";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger, Segmented } from "@/components/ui/navigation";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/overlays";
import { DemoBanner, Note, PageHeader, SectionTitle } from "@/components/shell/bits";
import { RestartCard } from "@/components/feature/RestartCard";
import { inTauri, startLoaderJob } from "@/lib/api";
import { loaderOffer, useCatalogue } from "@/lib/catalogue";
import { isAppPid, isCardKey, type LoaderJob, type LoaderOutcome, outcomeReport, statusFacts } from "@/lib/loader";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { bodyById } from "@/lib/bodies";
import { LOADER_FILES, LOADER_RULES, type LoaderState } from "@/stubs/library";

type Asked = "try" | "install" | "remove";

const ASK: Record<Asked, { title: (name: string) => string; text: string; word: string }> = {
  try: {
    title: (name) => `Try the loader in RAM on this ${name}?`,
    text: "The gate goes to the camera's RAM disk in two parts and starts with your card key; it applies ALANTERN.BIN from the card once. Nothing goes to the camera's own storage, and taking the battery out undoes it. One try per battery session.",
    word: "TRY",
  },
  install: {
    title: (name) => `Install the loader on this ${name}?`,
    text: "This writes to the camera's own storage and stays after a cold boot. Keep the camera on until it finishes. Remove the loader before any firmware update, settings reset or service command.",
    word: "INSTALL",
  },
  remove: {
    title: () => "Remove the loader?",
    text: "The load line goes first, so the next start is stock even if this is interrupted. No key is needed.",
    word: "REMOVE",
  },
};

export function LoaderPage() {
  const dev = useApp((s) => s.developerMode);
  const body = bodyById(useApp((s) => s.bodyId));
  const firmware = useApp((s) => s.firmware);
  const cat = useCatalogue();
  const offer = loaderOffer(cat, body.model, firmware);
  const app = inTauri();
  const [demoState, setDemoState] = useState<LoaderState>("absent");
  const [read, setRead] = useState<LoaderState | null>(null);
  const [cardKey, setCardKey] = useState("");
  const [appPid, setAppPid] = useState("");
  const [confirm, setConfirm] = useState<Asked | null>(null);
  const [typed, setTyped] = useState("");
  const [last, setLast] = useState<{ job: LoaderJob; outcome: LoaderOutcome } | null>(null);
  const [tried, setTried] = useState(false);
  const state = read ?? demoState;
  const keyOk = isCardKey(cardKey);
  const pidOk = isAppPid(appPid);
  // On a camera: the body needs a loader in the catalogue; the jobs that write run only in developer mode, with a key where
  // the job takes one. In a browser preview every button acts out its run.
  const onCamera = app && offer !== "none";
  // A body with the RAM-only try only: this app installs nothing on it, so there is no status library and nothing to read or remove.
  const ramOnly = offer === "ram-only";
  // In the desktop app the screen says nothing about the camera until a status read: install and remove wait for one.
  const unread = app && read === null && !ramOnly;
  const canRead = !ramOnly && (!app || onCamera);
  const canProbe = !app || onCamera;
  const canTry = dev && (!app || (onCamera && keyOk));
  const canInstall = dev && !unread && !ramOnly && (!app || (offer === "install" && keyOk && pidOk));
  const canRemove = dev && !unread && (!app || onCamera);

  const run = (job: LoaderJob, title: string) =>
    startLoaderJob(
      { job, model: body.model, firmware, cardKey: keyOk ? cardKey : undefined, appPid: pidOk ? Number(appPid.trim()) : undefined },
      {
        title,
        onOutcome: (outcome) => {
          setLast({ job, outcome });
          const report = outcomeReport(outcome);
          const facts = job === "status" && report ? statusFacts(report) : null;
          if (facts) setRead(facts.loader === "other" ? "differs" : facts.loader);
        },
        onDone: (r) => {
          if (!r.ok) return;
          if (job === "try") setTried(true);
          // The screen changes only when the run ended well: a stopped or refused run leaves it as it was.
          if (job === "install") (app ? setRead : setDemoState)("installed");
          if (job === "remove") (app ? setRead : setDemoState)("absent");
        },
      },
    );

  const hero = {
    absent: { icon: HardDrive, tone: "text-muted-foreground", ring: "ring-border", title: "Not installed", text: "The camera starts stock. RAM patches work without the loader." },
    installed: { icon: ShieldCheck, tone: "text-works", ring: "ring-works/40", title: "ArcaneLantern Boot is installed", text: "The load line and the loader's folder are this loader's. It applies ALANTERN.BIN at each start." },
    differs: {
      icon: ShieldExclamationPoint,
      tone: "text-unknown",
      ring: "ring-unknown/40",
      title: "Something else is there",
      text: "The load line or the loader's folder is not this loader's. Remove it, or report what the status read says.",
    },
  }[state];
  const shown = unread
    ? { icon: ScanSearch, tone: "text-muted-foreground", ring: "ring-border", title: "Not read yet", text: "Read status asks the camera whether the loader is there. It writes nothing." }
    : hero;
  const HeroIcon = shown.icon;
  const offerText = {
    install: "The catalogue has the start-up loader for this camera and firmware: the RAM-only try and install.",
    "ram-only":
      "The catalogue has the start-up loader's RAM-only try for this camera and firmware, its build emulated on this body's own files. A RAM try installs nothing, so there is no status to read. This version of the app has no installed build for it.",
    none: "The catalogue has no start-up loader for this camera and firmware yet. It is being brought to every body, one at a time.",
  }[offer];

  return (
    <>
      <PageHeader
        icon={HardDrive}
        title="SD loader"
        description="ArcaneLantern Boot: a small start-up loader on the camera's own storage that applies your signed card bundle at each start. Unlike RAM patches it stays after a cold boot, until you remove it."
        actions={
          <>
            <Button variant="outline" disabled={!canRead} onClick={() => run("status", "Reading the loader's status")}>
              <ShieldCheck /> Read status
            </Button>
            <Button variant="outline" disabled={!canTry} onClick={() => setConfirm("try")}>
              <FlaskConical /> Try in RAM…
            </Button>
            {state === "absent" || unread ? (
              <Button disabled={!canInstall} onClick={() => setConfirm("install")}>
                <Zap /> Install…
              </Button>
            ) : (
              <Button variant="destructive" disabled={!canRemove} onClick={() => setConfirm("remove")}>
                <Trash /> Remove…
              </Button>
            )}
          </>
        }
      />
      <DemoBanner page="loader" />

      <Card className="mb-6 overflow-hidden">
        <div className="flex flex-wrap items-center gap-5 px-6 py-5">
          <div className={cn("flex size-14 items-center justify-center rounded-2xl border bg-card ring-4", shown.ring)}>
            <HeroIcon className={cn("size-6", shown.tone)} />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-[12px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
              {body.name} · {firmware} · loader{read ? " · read from the camera" : ""}
            </div>
            <div className="mt-0.5 text-[19px] font-semibold tracking-[-0.01em]">{shown.title}</div>
            <div className="mt-0.5 text-[13px] text-muted-foreground">{shown.text}</div>
            {cat !== undefined && <div className="mt-2 text-[12.5px] text-muted-foreground">{cat ? offerText : "The catalogue file is not made in this build (npm run catalogue)."}</div>}
          </div>
          {dev && !app && !read && !ramOnly && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Demo state</div>
              <Segmented
                value={demoState}
                onValueChange={(v) => setDemoState(v as LoaderState)}
                options={[
                  { value: "absent", label: "None" },
                  { value: "installed", label: "Installed" },
                  { value: "differs", label: "Differs" },
                ]}
              />
            </div>
          )}
        </div>
        {state === "differs" && !app && !read && (
          <div className="border-t px-6 py-3">
            <div className="flex items-center gap-2 text-[12.5px]">
              <CircleX className="size-4 text-unknown" /> Load line · expected this loader's, found another
            </div>
          </div>
        )}
        {(tried || last || dev) && (
          <div className="flex flex-wrap items-center gap-3 border-t px-6 py-3">
            {tried && (
              <Button size="sm" variant="outline" onClick={() => run("fetch", "Reading the try's report")}>
                <FileText /> Read the try's report
              </Button>
            )}
            {dev && (
              <Button size="sm" variant="ghost" disabled={!canProbe} onClick={() => run("probe", "Reading the camera's facts")}>
                <ScanSearch /> Run the probe
              </Button>
            )}
            {last && (
              <span className="text-[12.5px] text-muted-foreground">
                Last: {last.outcome.ok ? "done" : "not done"}. {last.outcome.message}
              </span>
            )}
          </div>
        )}
      </Card>

      {last && outcomeReport(last.outcome) && (
        <Card className="mb-6">
          <CardHeader>
            <div>
              <CardTitle>The camera's report</CardTitle>
              <CardDescription>
                What the loader's {last.job === "fetch" ? "gate" : "library"} wrote on the camera{last.job === "fetch" && !last.outcome.finalReport ? ", so far: it is still at work" : ""}. It stays
                in the run's log for a report.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <pre className="max-h-80 overflow-auto rounded-lg border bg-background/60 p-3 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap">{outcomeReport(last.outcome)}</pre>
          </CardContent>
        </Card>
      )}

      {(!app || cat !== undefined) && <RestartCard className="mb-6" body={body} firmware={firmware} can={!app || onCamera} />}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.2fr_1fr]">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Try, then install</CardTitle>
              <CardDescription>
                Over USB, one session each. The RAM-only try starts the loader from the camera's RAM disk once; install writes it to the camera's storage, the load line last.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="rounded-lg border">
              <div className="border-b px-3.5 py-2 text-[11.5px] font-medium uppercase tracking-wider text-muted-foreground">Written to the camera</div>
              <div className="divide-y">
                {LOADER_FILES.map((f) => (
                  <div key={f.name} className="flex items-baseline gap-3 px-3.5 py-2">
                    <span className="w-[130px] shrink-0 text-[12.5px] font-medium text-foreground/90">{f.name}</span>
                    <span className="text-[12.5px] text-muted-foreground">{f.what}</span>
                  </div>
                ))}
              </div>
            </div>
            <Note tone="warn" title="Install opens after your own try">
              Install opens for a camera once its RAM-only try worked, you marked it working and you sent the report: that is on the Set up the loader screen. Here, the try, install and
              remove run only in developer mode, with a typed card key and, to install, the camera application's process id the try's report names.
            </Note>
            {dev && (
              <div className="space-y-1.5 rounded-lg border border-unknown/40 px-3.5 py-3">
                <Label htmlFor="cardkey">Your card key, its public half (64 hex digits)</Label>
                <Input
                  id="cardkey"
                  value={cardKey}
                  onChange={(e) => setCardKey(e.target.value)}
                  className="font-mono text-[12px]"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="the key your card bundle is signed with"
                />
                <p className="text-[12px] text-muted-foreground">
                  Developer mode. The starter and the install library carry it; the loader applies only card files signed with its secret half. Your own card key is made and
                  kept on the Set up the loader screen.
                </p>
                <Label htmlFor="apppid" className="pt-2">The camera application's process id, to install</Label>
                <Input
                  id="apppid"
                  value={appPid}
                  onChange={(e) => setAppPid(e.target.value)}
                  className="w-32 font-mono text-[12px]"
                  autoComplete="off"
                  spellCheck={false}
                  inputMode="numeric"
                  placeholder="514"
                />
                <p className="text-[12px] text-muted-foreground">
                  The number in the try's report line &ldquo;camera application: process N, im.elf, parent 1&rdquo;. The install library checks on the camera that this process is the camera
                  application again and writes it, with the card driver's nodes, as the camera's facts the installed loader reads.
                </p>
              </div>
            )}
          </CardContent>
        </Card>

        <div className="flex flex-col gap-5">
          <div>
            <SectionTitle>How it keeps the camera safe</SectionTitle>
            <Card>
              <Accordion type="single" collapsible defaultValue="r0" className="px-5">
                {LOADER_RULES.map((r, i) => (
                  <AccordionItem key={i} value={`r${i}`}>
                    <AccordionTrigger>{r.title}</AccordionTrigger>
                    <AccordionContent>{r.text}</AccordionContent>
                  </AccordionItem>
                ))}
              </Accordion>
            </Card>
          </div>
          <Card className="p-4">
            <div className="mb-2 text-[13.5px] font-medium">RAM patches or the loader?</div>
            <div className="grid grid-cols-2 gap-3 text-[12.5px]">
              <div className="rounded-lg border bg-background/40 p-3">
                <Badge tone="works" className="mb-1.5">RAM patches</Badge>
                <p className="text-muted-foreground">Sent over USB each time. Gone after a cold boot. Nothing stays on the camera.</p>
              </div>
              <div className="rounded-lg border bg-background/40 p-3">
                <Badge tone="primary" className="mb-1.5">SD loader</Badge>
                <p className="text-muted-foreground">Installed once. Applies your card at every start, no computer needed. Removable.</p>
              </div>
            </div>
          </Card>
        </div>
      </div>

      <Dialog open={!!confirm} onOpenChange={(v) => !v && (setConfirm(null), setTyped(""))}>
        <DialogContent>
          {confirm && (
            <>
              <DialogHeader>
                <DialogTitle>{ASK[confirm].title(body.name)}</DialogTitle>
                <DialogDescription>{ASK[confirm].text}</DialogDescription>
              </DialogHeader>
              <div className="space-y-1.5">
                <Label htmlFor="typed">Type {ASK[confirm].word} to continue</Label>
                <Input id="typed" value={typed} onChange={(e) => setTyped(e.target.value)} className="font-mono" autoComplete="off" />
              </div>
              <DialogFooter>
                <Button variant="ghost" onClick={() => setConfirm(null)}>
                  Cancel
                </Button>
                <Button
                  variant={confirm === "remove" ? "destructive" : "default"}
                  disabled={typed !== ASK[confirm].word}
                  onClick={() => {
                    const c = confirm;
                    setConfirm(null);
                    setTyped("");
                    run(c, { try: "Trying the loader in RAM", install: "Installing the loader", remove: "Removing the loader" }[c]);
                  }}
                >
                  {{ try: "Try in RAM", install: "Install", remove: "Remove" }[confirm]}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
