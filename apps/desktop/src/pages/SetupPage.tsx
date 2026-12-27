// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

// The start-up loader in three steps: your camera, try it in RAM, install. It is the whole of the Setup edition and a
// screen of the full app. The rule for Install is the owner's (loader/RULES.md section 5, lib/setup.ts): it opens on a
// camera once this camera's own RAM-only try worked, the person marked it working and gave the link of the report they
// sent, and the body's installed build is published. Read status, Remove and Report stay on screen the whole time, and so
// does "Why did the camera restart?" after the last step: a restart can come during a try, after it, or weeks later.

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { CircleCheck, CircleDashed, FileText, FlaskConical, HardDrive, KeyRound, LoaderCircle, MessageSquareWarning, RefreshCw, ShieldCheck, Trash, Zap } from "lucide-react";
import { ConfirmDialog } from "@/components/feature/ConfirmDialog";
import { DriverSetup } from "@/components/feature/DriverSetup";
import { ReadCamera } from "@/components/feature/ReadCamera";
import { RESTART_CARD, RestartCard } from "@/components/feature/RestartCard";
import { Step } from "@/components/feature/Step";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox, Input, Label } from "@/components/ui/controls";
import { Select } from "@/components/ui/navigation";
import { Note, PageHeader } from "@/components/shell/bits";
import { cardKeyInfo, cardKeyMake, cardMake, cardRead, currentCamera, inTauri, pickFolder, startLoaderJob } from "@/lib/api";
import { BODIES, bodyById, menusOf } from "@/lib/bodies";
import { firmwareOf, loaderOffer, useCatalogue, type CatalogueFirmware, type CatalogueStatus } from "@/lib/catalogue";
import { RESTART_TITLE } from "@/lib/keptlog";
import { outcomeReport, statusFacts, type LoaderOutcome } from "@/lib/loader";
import type { ReportSource } from "@/lib/report";
import {
  cameraKey,
  type CardFound,
  type CardKeyInfo,
  cardRefusal,
  currentStep,
  defaultFeatures,
  demoVerdict,
  installGate,
  isReportLink,
  ISSUES,
  outcomeWords,
  readWait,
  type SetupRecord,
  tryItems,
  tryLoader,
  tryNote,
  trySeen,
  howToUse,
  type WrittenCard,
} from "@/lib/setup";
import { lookForCamera } from "@/lib/usb";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { madeWith, openFeedback, reportFromRun, useReport } from "@/store/report";
import { type ActiveRun, today, useRun } from "@/store/run";
import { useSetup } from "@/store/setup";

type Installed = "installed" | "absent" | "differs";

const STATUS_TONE: Record<CatalogueStatus, "works" | "test" | "emulated"> = { works: "works", test: "test", emulated: "emulated" };
const STATUS_WORD: Record<CatalogueStatus, string> = { works: "works", test: "being tested", emulated: "emulated only" };

/** The module names a browser preview shows for a card: the feature's design, as the loader would name it. */
const demoModules = (fw: CatalogueFirmware | null, features: string[]) =>
  features.map((f) => ({ name: (fw?.features[f]?.design ?? f).replace(/_/g, "-"), feature: f }));

function Done({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-2 text-[13px]">
      {ok ? <CircleCheck className="mt-0.5 size-4 shrink-0 text-works" /> : <CircleDashed className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
      <span className={ok ? "text-foreground" : "text-muted-foreground"}>{children}</span>
    </li>
  );
}

export function SetupPage() {
  const { bodyId, firmware, cameraKnown, lastFind, setBody } = useApp();
  const body = bodyById(bodyId);
  const cat = useCatalogue();
  const fw = firmwareOf(cat, body.model, firmware);
  const offer = loaderOffer(cat, body.model, firmware);
  const app = inTauri();

  const [key, setKey] = useState<CardKeyInfo | null | undefined>(undefined);
  const [keyProblem, setKeyProblem] = useState<string | null>(null);
  useEffect(() => {
    void cardKeyInfo().then((k) => {
      if (k && "error" in k) setKeyProblem(k.error);
      else setKey(k);
    });
  }, []);

  const ck = key ? cameraKey(body.model, firmware, key.keyId) : null;
  const rec: SetupRecord | undefined = useSetup((s) => (ck ? s.records[ck] : undefined));
  const update = useSetup((s) => s.update);
  const bodyFw = `${body.model}/${firmware}`;
  const stored = useSetup((s) => s.picked[bodyFw]);
  const setPicked = useSetup((s) => s.setPicked);
  const cardDir = useSetup((s) => s.cardDir);
  const setCardDir = useSetup((s) => s.setCardDir);
  const features = Object.keys(fw?.features ?? {});
  const picked = (stored ?? defaultFeatures(fw)).filter((f) => features.includes(f) && !cardRefusal(fw, f));

  const [installed, setInstalled] = useState<Installed | null>(null);
  /** How the app knows: a status read, or the install's or the remove's own read-back. */
  const [installedBy, setInstalledBy] = useState<"status" | "install" | "remove">("status");
  const knowFrom = (state: Installed, by: "status" | "install" | "remove") => (setInstalled(state), setInstalledBy(by));
  const [lastRun, setLastRun] = useState<ActiveRun | null>(null);
  const [fetched, setFetched] = useState<LoaderOutcome | null>(null);
  const [ask, setAsk] = useState<null | "try" | "install" | "remove">(null);
  const [replace, setReplace] = useState<{ dir: string; tryOut: boolean; found: CardFound } | null>(null);
  const [writing, setWriting] = useState(false);
  const [looking, setLooking] = useState(false);
  /** When this window's last try on a camera ended. The camera then checks for a minute that it stays up, and only then
   * is its report whole, so Read waits for it (lib/setup.ts readWait). */
  const [triedAt, setTriedAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const wait = readWait(triedAt, now);
  useEffect(() => {
    if (triedAt === null) return;
    const t = setInterval(() => {
      const n = Date.now();
      setNow(n);
      if (readWait(triedAt, n) === 0) clearInterval(t);
    }, 1000);
    return () => clearInterval(t);
  }, [triedAt]);

  // A new body or firmware: nothing read from the camera holds any more.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the camera changes, which it does not read
  useEffect(() => {
    setInstalled(null);
    setFetched(null);
    setTriedAt(null);
    setLastRun(null);
    setAsk(null);
    setReplace(null);
  }, [bodyFw]);

  const cameraReady = cameraKnown && offer !== "none";
  const gate = installGate(offer, rec);
  const step = currentStep(cameraReady, rec, installed === "installed");
  const verdict = rec?.verdict ?? null;
  const tryCard = rec?.tryCard ?? null;
  const notes = howToUse(cat, tryCard, verdict);

  const keep = (run: ActiveRun | null) => run && setLastRun(run);
  const afterRun = () => keep(useRun.getState().run);

  // ---- step 1
  const find = async () => {
    setLooking(true);
    await lookForCamera();
    setLooking(false);
  };

  // ---- step 2
  const makeKey = async () => {
    const k = await cardKeyMake();
    if ("error" in k) setKeyProblem(k.error);
    else {
      setKey(k);
      setKeyProblem(null);
    }
  };

  const toggle = (f: string, on: boolean) => setPicked(bodyFw, on ? features.filter((x) => x === f || picked.includes(x)) : picked.filter((x) => x !== f));

  const write = async (tryOut: boolean, dirGiven?: string, replacing = false) => {
    if (!ck) return;
    const list = tryOut ? picked : (tryCard?.features ?? picked);
    const dir = dirGiven ?? (await pickFolder("Your card's top folder", cardDir ?? (navigator.userAgent.includes("Windows") ? "E:\\" : "/Volumes/CARD")));
    if (!dir) return;
    if (!replacing) {
      const there = await cardRead(dir);
      if (there && !("error" in there)) {
        setReplace({ dir, tryOut, found: there });
        return;
      }
    }
    setWriting(true);
    const r = await cardMake({ model: body.model, firmware, features: list, dir, tryOut, replace: replacing }, demoModules(fw, list));
    setWriting(false);
    if ("error" in r) {
      toast.error("The card was not written", { description: r.error });
      return;
    }
    setCardDir(dir);
    const card: WrittenCard = { features: list, modules: r.modules, tryOut, sequence: r.sequence, path: r.path, date: today() };
    // A new try card is a new try: its verdict, mark and report are the next try's.
    update(ck, tryOut ? { tryCard: card, verdict: null, triedOn: null, marked: false, reportLink: "" } : { everyday: card });
    toast.success(tryOut ? "The try card is written" : "The card for every start is written", {
      description: `${r.path}: ${r.modules.length} module(s)${app ? "" : " (demo: nothing was written)"}${r.topFolder ? "" : ". That folder is not a drive's top folder: the camera reads ALANTERN.BIN from the card's top folder only."}`,
    });
  };

  const tryAbout = () => ({ route: "ram" as const, items: tryCard ? tryItems(fw, tryCard, null) : undefined, loader: tryLoader(fw), start: "stills" as const });

  const runTry = () =>
    startLoaderJob(
      { job: "try", model: body.model, firmware },
      {
        title: "Trying the loader in RAM",
        allowed: true,
        about: tryAbout(),
        onDone: (r) => {
          afterRun();
          // On a camera the gate's minute starts now. A demo has no camera to wait for.
          if (app && r.ok) {
            setNow(Date.now());
            setTriedAt(Date.now());
          }
        },
      },
    );

  const readBack = () =>
    startLoaderJob(
      { job: "fetch", model: body.model, firmware },
      {
        title: "Reading the try's report",
        about: tryAbout(),
        demo: tryCard ? { ok: true, code: "OK", message: "demo", done: 1, failedAt: null, steps: [], log: [], deviceinfoSha256: null, report: null, finalReport: true, verdict: demoVerdict(tryCard) } : undefined,
        onOutcome: (o) => {
          setFetched(o);
          if (o.verdict) setTriedAt(null);
          if (ck && o.verdict) update(ck, { verdict: o.verdict, triedOn: today(), marked: false });
        },
        onDone: afterRun,
      },
    );

  /** The report of the try: the read-back run's facts, each module of the card and what the camera did with it. */
  const tryReport = (kind: ReportSource["kind"], result?: ReportSource["result"]): ReportSource => {
    // In the browser preview the verdict is acted out: no camera did anything, so no item says a camera did.
    const items = tryCard ? tryItems(fw, tryCard, app ? verdict : null) : undefined;
    const base: ReportSource = lastRun
      ? reportFromRun(lastRun, kind, result)
      : { kind, result, note: "", camera: currentCamera(), date: rec?.triedOn ?? undefined, demo: !app, ...madeWith() };
    return { ...base, choice: "The start-up loader's RAM-only try", items, route: "ram", start: "stills", loader: tryLoader(fw), note: tryNote(kind, verdict), seen: trySeen(verdict) };
  };

  const markWorking = () => {
    if (!ck) return;
    update(ck, { marked: true });
    useReport.getState().open(tryReport("test", "works"));
  };

  // ---- step 3 and the bar
  const runInstall = () =>
    startLoaderJob(
      { job: "install", model: body.model, firmware, reportLink: rec?.reportLink },
      { title: "Installing the loader", allowed: true, onDone: (r) => (afterRun(), r.ok && knowFrom("installed", "install")) },
    );

  const readStatus = () =>
    startLoaderJob(
      { job: "status", model: body.model, firmware },
      {
        title: "Reading the loader's status",
        onOutcome: (o) => {
          const report = outcomeReport(o);
          const facts = report ? statusFacts(report) : null;
          if (facts) knowFrom(facts.loader === "other" ? "differs" : facts.loader, "status");
        },
        onDone: (r) => (afterRun(), !app && r.ok && knowFrom(installed ?? "absent", "status")),
      },
    );

  const runRemove = () =>
    startLoaderJob(
      { job: "remove", model: body.model, firmware },
      { title: "Removing the loader", allowed: true, onDone: (r) => (afterRun(), r.ok && knowFrom("absent", "remove")) },
    );

  const report = () => (lastRun ? useReport.getState().open(reportFromRun(lastRun, lastRun.result?.ok ? "test" : "problem")) : openFeedback("test"));

  // Before the person has found or chosen a camera, the store's first body is no camera of theirs.
  const installable = cameraKnown && offer === "install";
  const offerText = {
    install: "The app has the start-up loader for this camera: try it in RAM, then install it.",
    "ram-only": "The app has the start-up loader's RAM-only try for this camera. Its installed loader is not in this version of the app.",
    none: "The app has no start-up loader for this camera and firmware yet.",
  }[offer];

  return (
    <>
      <PageHeader
        icon={HardDrive}
        title="Set up the start-up loader"
        description="Three steps: your camera, a try in the camera's memory that a battery pull undoes, then the install that applies your card at every start. Read status, Remove and Report are always here."
        actions={
          <>
            <Button variant="outline" disabled={!installable} title={installable ? undefined : cameraKnown ? "This camera has the RAM-only try only: nothing is installed, so there is no status to read" : "Choose your camera first"} onClick={readStatus}>
              <ShieldCheck /> Read status
            </Button>
            <Button variant="outline" disabled={!installable} title={installable ? undefined : cameraKnown ? "Nothing is ever installed on this camera by the app, so there is nothing to remove" : "Choose your camera first"} onClick={() => setAsk("remove")}>
              <Trash /> Remove…
            </Button>
            <Button variant="outline" onClick={report}>
              <MessageSquareWarning /> Report
            </Button>
          </>
        }
      />

      {installed && (
        <Note tone={installed === "installed" ? "ok" : installed === "differs" ? "danger" : "info"} className="mb-6" title={{ installed: "The loader is installed on this camera", absent: "The loader is not installed on this camera", differs: "Something else is installed on this camera" }[installed]}>
          {installed === "differs"
            ? "The load line or the loader's folder is not this loader's. Remove it, or send a report with what the status read says."
            : { status: "Read from the camera just now.", install: "The install read every file back from the camera, and each matched.", remove: "Removed just now: the load line went first, so the next start is stock." }[installedBy]}
        </Note>
      )}

      <div className="max-w-[860px]">
        <Step n={1} title="Your camera" done={step > 1}>
          <Card className="p-5">
            <div className="flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <div className="text-[15px] font-medium">{cameraKnown ? `${body.name} · firmware ${firmware}` : "No camera chosen yet"}</div>
                <div className="mt-0.5 text-[12.5px] text-muted-foreground">{cameraKnown ? (cat === undefined ? "Reading the catalogue…" : offerText) : "Find it, or choose it below."}</div>
              </div>
              <Button variant={cameraKnown ? "secondary" : "default"} onClick={find} disabled={looking}>
                {looking ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}
                {looking ? "Looking…" : "Find my camera"}
              </Button>
            </div>
            {lastFind && (
              <Note tone={lastFind.problem ? "warn" : "ok"} className="mt-4">
                {lastFind.text}
              </Note>
            )}
            <DriverSetup className="mt-3" />
            <ReadCamera className="mt-3" />
            <div className="mt-4 grid grid-cols-[1fr_130px] gap-2.5 border-t pt-4">
              <div className="space-y-1.5">
                <Label>Camera</Label>
                <Select ariaLabel="Camera" value={cameraKnown ? bodyId : ""} placeholder="Choose your camera" onValueChange={(v) => setBody(v, bodyById(v).firmware.at(-1) ?? "")} options={BODIES.map((b) => ({ value: b.id, label: b.name }))} />
              </div>
              <div className="space-y-1.5">
                <Label>Firmware</Label>
                <Select ariaLabel="Firmware" value={cameraKnown ? firmware : ""} placeholder="—" onValueChange={(v) => setBody(bodyId, v)} options={body.firmware.map((f) => ({ value: f, label: f }))} />
              </div>
              <p className="col-span-2 text-[12px] text-muted-foreground">The firmware is on the camera at {menusOf(body).version}. It has to match exactly.</p>
            </div>
          </Card>
        </Step>

        <Step n={2} title="Try it in RAM" done={step > 2}>
          {!cameraReady ? (
            <p className="rounded-xl border border-dashed px-4 py-5 text-[13.5px] text-muted-foreground">Choose a camera the app has the start-up loader for in step 1 first.</p>
          ) : (
            <Card className="space-y-5 p-5">
              <section>
                <div className="mb-1.5 flex items-center gap-2 text-[13.5px] font-medium">
                  <KeyRound className="size-4 text-primary" /> Your card key
                </div>
                {key ? (
                  <p className="text-[12.5px] text-muted-foreground">
                    Key <span className="font-mono text-foreground/90">{key.keyId}</span>, kept on this computer. The camera applies only cards signed with it, so keep this computer's app data safe: a lost key means installing again with a new one.
                  </p>
                ) : (
                  <div className="flex flex-wrap items-center gap-3">
                    <p className="flex-1 text-[12.5px] text-muted-foreground">The app signs your card with a key of your own, made once and kept on this computer. The camera then applies only cards you made.</p>
                    <Button onClick={makeKey} disabled={key === undefined && !keyProblem}>
                      <KeyRound /> Make my card key
                    </Button>
                  </div>
                )}
                {keyProblem && (
                  <Note tone="danger" className="mt-2">
                    {keyProblem}
                  </Note>
                )}
              </section>

              <section>
                <div className="mb-1.5 text-[13.5px] font-medium">What goes on the card</div>
                <div className="divide-y rounded-lg border">
                  {features.map((f) => {
                    const on = fw?.features[f];
                    const meta = cat?.features.find((x) => x.id === f);
                    if (!on) return null;
                    const refused = cardRefusal(fw, f);
                    return (
                      <label key={f} className={cn("flex items-start gap-3 px-3.5 py-2.5", refused ? "opacity-60" : "cursor-pointer")}>
                        <Checkbox className="mt-0.5" checked={picked.includes(f)} disabled={!!refused} onCheckedChange={(v) => toggle(f, v === true)} />
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center gap-2 text-[13px] font-medium">
                            {meta?.name ?? f}
                            {refused ? <Badge tone="neutral">not on a card here yet</Badge> : <Badge tone={STATUS_TONE[on.status]}>{STATUS_WORD[on.status]}</Badge>}
                          </span>
                          <span className="block text-[12px] text-muted-foreground">{refused ? `Not on this camera's card yet: ${refused}.` : meta?.summary}</span>
                        </span>
                      </label>
                    );
                  })}
                  {features.length === 0 && <div className="px-3.5 py-3 text-[12.5px] text-muted-foreground">The catalogue has no card feature for this camera yet.</div>}
                </div>
                <p className="mt-1.5 text-[12px] text-muted-foreground">Ticked first: what works on this camera. The others ran in the emulation or are being tested: a RAM try is the safe place to see them, since a battery pull undoes it.</p>
              </section>

              <section className="flex flex-wrap items-center gap-3">
                <Button variant={tryCard ? "secondary" : "default"} disabled={!key || picked.length === 0 || writing} onClick={() => write(true)}>
                  {writing ? <LoaderCircle className="animate-spin" /> : <FileText />} {tryCard ? "Write the try card again…" : "Write the try card…"}
                </Button>
                <span className="text-[12.5px] text-muted-foreground">
                  {tryCard ? `Written ${tryCard.date}: ${tryCard.modules.length} module(s), card number ${tryCard.sequence}.` : "Pick your card's top folder (in a card reader, or the camera's card in Mass Storage). The app writes ALANTERN.BIN there. A card freshly formatted in the camera is best."}
                </span>
              </section>

              <section className="rounded-lg border bg-background/40 p-3.5">
                <div className="mb-2 text-[13px] font-medium">Then, on the camera</div>
                <ol className="list-decimal space-y-1 pl-5 text-[12.5px] text-muted-foreground">
                  <li>Put the card in the camera. Take the battery out for 10 seconds and put it back (a cold start).</li>
                  <li>Switch on with the dial on stills, and connect the camera by USB in Mass Storage mode.</li>
                  <li>Press Try in RAM. The camera then checks for a minute that it stays up, and only then is its report whole: the app counts down, then press Read the try's report.</li>
                </ol>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button disabled={!tryCard} onClick={() => setAsk("try")}>
                    <FlaskConical /> Try in RAM…
                  </Button>
                  <Button variant="outline" disabled={!tryCard || wait > 0} onClick={readBack}>
                    <FileText /> Read the try's report{wait > 0 ? ` (in ${wait} s)` : ""}
                  </Button>
                  {wait > 0 && (
                    <Button variant="ghost" onClick={readBack}>
                      Read now anyway
                    </Button>
                  )}
                </div>
                {wait > 0 && (
                  <p className="mt-2 text-[12px] text-muted-foreground" role="status">
                    The camera is checking that it stays up. Its report is whole in about {wait} seconds; read before that, the app can only say it is not finished. Leave the
                    battery in and the cable connected.
                  </p>
                )}
                <p className="mt-3 text-[12.5px] text-muted-foreground">
                  If the camera restarts by itself, leave it on and the battery in, and read why first:{" "}
                  <Button variant="link" className="inline h-auto whitespace-normal p-0 text-left text-[12.5px]" onClick={() => document.getElementById(RESTART_CARD)?.scrollIntoView({ behavior: "smooth", block: "start" })}>
                    {RESTART_TITLE}
                  </Button>
                </p>
              </section>

              {(verdict || (fetched && !fetched.verdict)) && (
                <section>
                  {verdict ? (
                    <Note tone={verdict.worked ? "ok" : "danger"} title={verdict.worked ? "The try worked" : "The try did not count as worked"}>
                      {verdict.why}.
                      {verdict.modules.length > 0 && (
                        <ul className="mt-2 space-y-0.5 font-mono text-[11.5px]">
                          {verdict.modules.map((m) => (
                            <li key={m.name}>
                              {m.name}: {outcomeWords(m.outcome)}
                            </li>
                          ))}
                        </ul>
                      )}
                    </Note>
                  ) : (
                    <Note tone="warn" title="No verdict yet">
                      {fetched?.message}
                    </Note>
                  )}
                </section>
              )}

              {notes.length > 0 && (
                <section className="rounded-lg border bg-background/40 p-3.5">
                  <div className="mb-2 text-[13px] font-medium">What to do now</div>
                  <ul className="space-y-2 text-[12.5px] text-muted-foreground">
                    {notes.map((n) => (
                      <li key={n.id}>
                        <span className="font-medium text-foreground/90">{n.name}.</span> {n.use}
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 text-[12px] text-muted-foreground">
                    A try shows that the loader put these in place and the camera stayed up. What each one does on your camera is yours to see. Taking the battery out undoes all of it.
                  </p>
                </section>
              )}

              {verdict && (
                <section className="space-y-3">
                  <div className="flex flex-wrap gap-2">
                    <Button disabled={!verdict.worked} variant={rec?.marked ? "secondary" : "default"} onClick={markWorking}>
                      <CircleCheck /> {rec?.marked ? "Marked working: report again" : "It works: report it"}
                    </Button>
                    <Button variant="outline" onClick={() => useReport.getState().open(tryReport("problem"))}>
                      <MessageSquareWarning /> Something's wrong
                    </Button>
                  </div>
                  {rec?.marked && ck && (
                    <div className="space-y-1.5">
                      <Label htmlFor="report-link">The link of the report you sent</Label>
                      <Input id="report-link" value={rec.reportLink} onChange={(e) => update(ck, { reportLink: e.target.value })} placeholder={`${ISSUES}…`} autoComplete="off" spellCheck={false} className="font-mono text-[12px]" />
                      <p className={cn("text-[12px]", rec.reportLink && !isReportLink(rec.reportLink) ? "text-unknown" : "text-muted-foreground")}>
                        {rec.reportLink && !isReportLink(rec.reportLink)
                          ? `That is not a report of this app's repository: its address begins with ${ISSUES} and ends with the report's number.`
                          : "The app sends nothing itself: the report opens on GitHub, you send it, then paste its address here. It is how the catalogue learns that this camera works."}
                      </p>
                    </div>
                  )}
                </section>
              )}
            </Card>
          )}
        </Step>

        <Step n={3} title="Install" done={step > 3} last>
          {!cameraReady ? (
            <p className="rounded-xl border border-dashed px-4 py-5 text-[13.5px] text-muted-foreground">Install opens here once your camera's own try in RAM has worked.</p>
          ) : (
            <Card className="space-y-4 p-5">
              <ul className="space-y-1.5">
                {gate.items.map((i) => (
                  <Done key={i.id} ok={i.done}>
                    {i.text}
                  </Done>
                ))}
              </ul>
              {installable && (
                <div className="flex flex-wrap items-center gap-3 border-t pt-4">
                  <Button variant={rec?.everyday ? "secondary" : "outline"} disabled={!gate.open || writing} onClick={() => write(false) /* local change: always ask for the card's folder (the last one preselected), a reader's drive letter can change */}>
                    <FileText /> {rec?.everyday ? "Write the card for every start again" : "Write the card for every start"}
                  </Button>
                  <Button
                    disabled={!gate.open || !rec?.everyday}
                    title={gate.open && !rec?.everyday ? "Write the card for every start first: an installed loader never applies a try card" : undefined}
                    onClick={() => setAsk("install")}
                  >
                    <Zap /> Install…
                  </Button>
                  <span className="text-[12.5px] text-muted-foreground">
                    {rec?.everyday ? `Card for every start written ${rec.everyday.date}.` : "An installed loader never applies a try card: write the card for every start first, with the features you tried."}
                  </span>
                </div>
              )}
              {/* Local change (not in Arcane Lantern's original): the steps on the camera for the install, as step 2 has them for the try. */}
              {installable && (
                <section className="rounded-lg border bg-background/40 p-3.5">
                  <div className="mb-2 text-[13px] font-medium">Then, on the camera</div>
                  <ol className="list-decimal space-y-1 pl-5 text-[12.5px] text-muted-foreground">
                    <li>If the card is in a card reader, take it out and put it back in the camera.</li>
                    <li>Take the battery out for 10 seconds and put it back (a cold start).</li>
                    <li>Switch on with the dial on stills, and connect the camera by USB in Mass Storage mode.</li>
                    <li>Press Install and type the word. Keep the camera on until it finishes.</li>
                    <li>Then take the battery out for 10 seconds once more: from that start on, the loader applies the card for every start by itself.</li>
                  </ol>
                  <p className="mt-2 text-[12px] text-muted-foreground">If the camera shows as "between USB modes" after a run, unplug the USB cable and plug it in again; don't take the battery out while a try's report is still to be read.</p>
                </section>
              )}
            </Card>
          )}
        </Step>

        {cat !== undefined && (
          <RestartCard className="ml-[54px]" body={body} firmware={firmware} can={cameraReady} cannot={cameraKnown ? undefined : "Choose your camera in step 1 first."} />
        )}
      </div>

      <ConfirmDialog
        open={ask === "try"}
        onOpenChange={(v) => !v && setAsk(null)}
        title={`Try the loader in RAM on this ${body.name}?`}
        description="The loader goes to the camera's RAM disk and starts once with your card key; it applies the try card once. Nothing goes to the camera's own storage, and taking the battery out undoes it. One try per battery session."
        word="TRY"
        confirmLabel="Try in RAM"
        onConfirm={() => (setAsk(null), runTry())}
      />
      <ConfirmDialog
        open={ask === "install"}
        onOpenChange={(v) => !v && setAsk(null)}
        title={`Install the loader on this ${body.name}?`}
        description="This writes to the camera's own storage and stays after a cold start: at every start the loader applies the card for every start. Keep the camera on until it finishes. Remove the loader before any firmware update, settings reset or service command."
        word="INSTALL"
        confirmLabel="Install"
        onConfirm={() => (setAsk(null), runInstall())}
      />
      <ConfirmDialog
        open={ask === "remove"}
        onOpenChange={(v) => !v && setAsk(null)}
        title="Remove the loader?"
        description="The load line goes first, so the next start is stock even if this is interrupted. No key is needed."
        word="REMOVE"
        confirmLabel="Remove"
        destructive
        onConfirm={() => (setAsk(null), runRemove())}
      />
      <ConfirmDialog
        open={!!replace}
        onOpenChange={(v) => !v && setReplace(null)}
        title="Replace the ALANTERN.BIN on this card?"
        description={
          replace
            ? `It holds a ${replace.found.tryOut ? "try " : ""}card, number ${replace.found.sequence}, for ${replace.found.targets.map((t) => `${t.model} (${t.modules.length} module(s))`).join(", ")}, signed with ${replace.found.ours ? "this computer's key" : `another key (${replace.found.keyId})`}.`
            : undefined
        }
        confirmLabel="Replace it"
        onConfirm={() => {
          const r = replace;
          setReplace(null);
          if (r) void write(r.tryOut, r.dir, true);
        }}
      />
    </>
  );
}
