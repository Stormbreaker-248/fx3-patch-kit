// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The first-time path: your camera, what you want, get ready and apply. One page, no jargon, no typing when the choice
// is proven on this camera. It uses the same plan rules as the RAM patches screen, which stays the place for every
// option; "Adjust…" carries the choices over there.

import { useMemo, useRef, useState } from "react";
import { ToggleGroup as ToggleGroupPrimitive } from "radix-ui";
import { Camera, Check, ChevronRight, ExternalLink, FlaskConical, HardDrive, History, House, LoaderCircle, RefreshCw, SlidersHorizontal, Undo2, Zap } from "lucide-react";
import { DriverSetup } from "@/components/feature/DriverSetup";
import { ReadCamera } from "@/components/feature/ReadCamera";
import { Troubleshoot } from "@/components/feature/Troubleshoot";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/controls";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger, Segmented, Select } from "@/components/ui/navigation";
import { DemoBanner, Note, PageHeader, StatusDot, Term } from "@/components/shell/bits";
import { Checklist } from "@/components/feature/bits";
import { ConfirmApply, type ConfirmRequest } from "@/components/feature/ConfirmApply";
import { Step } from "@/components/feature/Step";
import { currentCamera, openExternal, startRun } from "@/lib/api";
import { lookForCamera } from "@/lib/usb";
import { itemsFor, SITES } from "@/lib/sites";
import { isProven } from "@/lib/confirm";
import { navigate } from "@/lib/router";
import { cn, sleep } from "@/lib/utils";
import { useApp } from "@/store/app";
import { reportFromRun, useReport } from "@/store/report";
import { type ActiveRun, useRun } from "@/store/run";
import { HOME_URL } from "@/build";
import { BODIES, bodyById, menusOf, planOf } from "@/lib/bodies";
import { firmwareOf, loaderOffer, useCatalogue } from "@/lib/catalogue";
import { cardFeatureNames, loaderStanding } from "@/lib/setup";
import { beforeARun, featuresOf, planFor, type PatchSelection } from "@/stubs/patches";
import { comingFor, groupPresets, presetById, presetsFor, selectionFor, type Preset } from "@/stubs/presets";

/** The id used on this screen for "what I applied last time" when it was the user's own set of choices. */
const LAST = "last";
/** The firmware list's last entry: the camera shows a version the app doesn't have. */
const OTHER_FW = "other";

/**
 * What a report about this choice names: each feature with the design and camera file the catalogue has for this camera.
 * A demo run sends nothing, so no camera has had its say: every item is "not-run".
 */
function demoItems(selection: PatchSelection) {
  const cam = currentCamera();
  return itemsFor(SITES, cam?.model ?? "", cam?.firmware ?? "", featuresOf(selection)).map((i) => ({ ...i, outcome: "not-run" as const }));
}

/** What to look for after applying, in plain words, from what the choice changes. */
function checksFor(selection: PatchSelection): string[] {
  const f = featuresOf(selection);
  const out: string[] = [];
  if (f.includes("open-gate")) out.push("In playback the picture is 3:2: taller than a normal 16:9 clip.");
  if (f.includes("ogmenu")) out.push("The Open Gate menu is there: pick a size in stills, then record.");
  if (f.includes("desqueeze")) out.push("The De-Squeeze menu is there and changes the preview.");
  if (f.includes("big6")) out.push("A movie custom key set to HOME opens the Big 6 Home Screen.");
  if (f.includes("nr")) out.push("The clip looks as you expect with noise reduction changed.");
  if (!out.length) out.push("The change does what it says.");
  return out;
}

function PresetCards({ list, value, onPick, label }: { list: Preset[]; value: string | null; onPick: (id: string) => void; label: string }) {
  return (
    <ToggleGroupPrimitive.Root
      type="single"
      aria-label={label}
      value={list.some((p) => p.id === value) ? (value as string) : ""}
      onValueChange={(v) => v && onPick(v)}
      className="grid grid-cols-1 gap-2.5 md:grid-cols-2"
    >
      {list.map((p) => (
        <ToggleGroupPrimitive.Item
          key={p.id}
          value={p.id}
          className="group flex flex-col items-start gap-1 rounded-xl border bg-card px-4 py-3.5 text-left outline-none transition-[background,box-shadow] hover:bg-accent/60 focus-visible:ring-2 focus-visible:ring-ring/60 data-[state=on]:bg-card data-[state=on]:lantern-glow"
        >
          <span className="flex w-full items-center justify-between gap-3">
            <span className="text-[14.5px] font-semibold tracking-[-0.01em]">{p.name}</span>
            <span className="flex size-[18px] shrink-0 items-center justify-center rounded-full border border-input text-primary-foreground group-data-[state=on]:border-primary group-data-[state=on]:bg-primary">
              <Check className="size-3 opacity-0 group-data-[state=on]:opacity-100" strokeWidth={3.5} />
            </span>
          </span>
          <span className="text-[13px] leading-relaxed text-foreground/80">{p.what}</span>
          {p.mind && <span className="text-[12px] leading-relaxed text-muted-foreground">{p.mind}</span>}
        </ToggleGroupPrimitive.Item>
      ))}
    </ToggleGroupPrimitive.Root>
  );
}

function ago(iso: string) {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
}

export function StartPage() {
  const { bodyId, firmware, connection, patches, lastApplied, cameraKnown, developerMode, lastFind, setBody, setCameraKnown, setConnection, setPatches, setLastApplied } = useApp();
  const body = bodyById(bodyId);
  const presets = useMemo(() => presetsFor(bodyId, firmware), [bodyId, firmware]);
  const last = lastApplied && lastApplied.bodyId === bodyId && lastApplied.firmware === firmware ? lastApplied : null;
  // Someone who has applied before has told the app their camera already.
  const known = cameraKnown || !!lastApplied;

  const [picked, setPicked] = useState<string | null>(() => (last ? (last.presetId ?? LAST) : null));
  const [check, setCheck] = useState<Record<string, boolean>>({});
  const [byHand, setByHand] = useState(false);
  const [otherFw, setOtherFw] = useState(false);
  // What runs on a camera for this body: the start-up loader, from the catalogue the app ships.
  const cat = useCatalogue();
  const offer = loaderOffer(cat, body.model, firmware);
  const loaderCarries = cardFeatureNames(cat, firmwareOf(cat, body.model, firmware));
  const [detecting, setDetecting] = useState(false);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [applied, setApplied] = useState<{ name: string; formats: string | null; selection: PatchSelection; run: ActiveRun | null } | null>(null);
  const applyRef = useRef<HTMLDivElement>(null);

  const video = patches.video;
  const groups = useMemo(() => groupPresets(presets, video), [presets, video]);

  // What is chosen: a preset, or last time's own set of choices from the RAM patches screen.
  const preset = picked && picked !== LAST ? presetById(picked) : undefined;
  const chosen: { name: string; selection: PatchSelection; presetId: string | null } | null = preset
    ? { name: preset.name, selection: selectionFor(preset, video), presetId: preset.id }
    : picked === LAST && last
      ? { name: last.label, selection: { ...last.selection, video }, presetId: null }
      : null;
  const plan = chosen ? planFor(chosen.selection) : null;
  const askVideo = !!plan && plan.pal === null;
  // The question stays on screen once answered, so a wrong answer can be put right. Hidden when the choice itself fixes it.
  const videoMatters = !!chosen && planFor({ ...chosen.selection, video: "ask" }).pal === null;
  const items = beforeARun(plan?.formats ?? null, firmware, menusOf(body));
  const allChecked = items.every((c) => check[c.id]);
  const proven = !!plan && isProven(plan.steps);
  const blocked = !plan || plan.problems.length > 0;
  const ready = !blocked && !askVideo && allChecked;

  const pick = (id: string) => {
    setPicked(id);
    setCheck({});
    setApplied(null);
  };

  // In the desktop app this really looks (read-only: the USB device list); in a browser it is acted out.
  const detect = async () => {
    setDetecting(true);
    const out = await lookForCamera();
    if (!out) {
      await sleep(900);
      setConnection("msc");
      setCameraKnown(true);
    }
    setDetecting(false);
  };

  const changeBody = (id: string, fw: string) => {
    setBody(id, fw);
    setOtherFw(false);
    setPicked(null);
    setCheck({});
    setApplied(null);
  };

  const run = (mode: "apply" | "dry-run") => {
    if (!chosen || !plan) return;
    const { name, selection, presetId } = chosen;
    const formats = plan.formats;
    startRun({
      title: mode === "apply" ? `Applying: ${name}` : `Trying without a camera: ${name}`,
      mode,
      steps: plan.steps.map((p, i) => ({ id: String(i), label: p.label, detail: p.detail })),
      waitFor: mode === "apply" ? "Waiting for the camera on USB… plug it in now." : undefined,
      about: { choice: name, items: demoItems(selection), route: "usb-kit" },
      onDone: (r) => {
        if (mode !== "apply" || !r.ok) return;
        setLastApplied({ bodyId, firmware, presetId, label: name, selection, at: new Date().toISOString() });
        // Kept for "Check it worked": the report then carries this run's steps and log.
        setApplied({ name, formats, selection, run: useRun.getState().run });
        setCheck({});
      },
    });
  };

  const apply = () => {
    if (!plan || !chosen) return;
    if (proven) run("apply");
    else
      setConfirm({
        title: `Apply: ${chosen.name}`,
        steps: plan.steps,
        formats: plan.formats,
        checklistDone: true,
        onConfirm: () => run("apply"),
      });
  };

  // After checking the clip: a report about this run (or, without one, about the choice), in the report window.
  const tell = (kind: "test" | "problem") => {
    if (!applied) return;
    const res = kind === "test" ? ("works" as const) : undefined;
    useReport
      .getState()
      .open(
        applied.run
          ? reportFromRun(applied.run, kind, res)
          : { kind, result: res, note: "", camera: currentCamera(), choice: applied.name, items: demoItems(applied.selection), route: "usb-kit", demo: true },
      );
  };
  const canTell = !!applied && (applied.run?.real || developerMode);

  const adjust = () => {
    if (chosen) setPatches(chosen.selection);
    navigate("patches");
  };

  const CONNECTION = {
    none: { text: "Not connected yet.", dot: "bg-muted-foreground/40" },
    msc: { text: "Found on USB.", dot: "bg-works" },
    service: { text: "Connected: a session is open.", dot: "bg-works" },
  }[connection];

  return (
    <div className="mx-auto max-w-[880px]">
      <PageHeader
        icon={House}
        title="Start"
        description={
          <>
            Three steps. Everything here is a <Term id="ram-patch">temporary change</Term>: a <Term id="cold-boot">cold boot</Term> returns the camera to exactly how Sony made it.
          </>
        }
      />
      <DemoBanner page="start" />

      {(!known || (!otherFw && offer !== "none")) && (
        <Card className="mb-8 flex flex-wrap items-center gap-4 border-works/40 bg-gradient-to-r from-works/[0.07] to-transparent px-5 py-4">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border bg-card text-works">
            <HardDrive className="size-5" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[12px] font-medium uppercase tracking-[0.1em] text-muted-foreground">Real in this version</div>
            <div className="text-[15.5px] font-semibold tracking-[-0.01em]">{known ? `The start-up loader for the ${body.name}` : "The start-up loader"}</div>
            <div className="text-[12.5px] text-muted-foreground">
              Three steps that reach the camera: your camera, a try in its memory that taking the battery out undoes, then the install.
              {known && <> {loaderStanding(planOf(body, "loader"))}</>}
              {known && loaderCarries.length > 0 && <> Its card can carry: {loaderCarries.join(", ")}.</>} The three steps below are a preview of applying over USB: this version acts
              them out and sends nothing.
            </div>
          </div>
          <Button size="lg" onClick={() => navigate("setup")}>
            Set up the loader <ChevronRight />
          </Button>
        </Card>
      )}

      {last && !applied && (
        <Card className="mb-8 flex flex-wrap items-center gap-4 border-primary/30 bg-gradient-to-r from-primary/[0.07] to-transparent px-5 py-4">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border bg-card text-primary">
            <History className="size-5" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[12px] font-medium uppercase tracking-[0.1em] text-muted-foreground">Same as last time</div>
            <div className="truncate text-[15.5px] font-semibold tracking-[-0.01em]">{last.label}</div>
            <div className="text-[12.5px] text-muted-foreground">
              Applied {ago(last.at)} on this {body.name}. The camera forgets it at every cold boot.
            </div>
          </div>
          <Button
            size="lg"
            onClick={() => {
              pick(last.presetId ?? LAST);
              requestAnimationFrame(() => applyRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
            }}
          >
            Use it again <ChevronRight />
          </Button>
        </Card>
      )}

      <Step n={1} title={known ? "Your camera" : "Which camera do you have?"} done={known && connection !== "none"}>
        <Card className="px-5 py-4">
          <div className="flex flex-wrap items-center gap-4">
            <span className="relative flex size-12 shrink-0 items-center justify-center rounded-2xl border bg-card">
              <Camera className="size-6 text-foreground/80" />
              <span className={cn("absolute -right-1 -bottom-1 size-3.5 rounded-full ring-4 ring-card", CONNECTION.dot)} />
            </span>
            <div className="min-w-0 flex-1">
              {known ? (
                <>
                  <div className="text-[16px] font-semibold tracking-[-0.01em]">{body.name}</div>
                  <div className="text-[12.5px] text-muted-foreground">
                    {otherFw ? "A firmware the app doesn't have" : `Firmware ${firmware}`} · {CONNECTION.text}
                  </div>
                </>
              ) : (
                <>
                  <div className="text-[16px] font-semibold tracking-[-0.01em]">Not chosen yet</div>
                  <div className="text-[12.5px] text-muted-foreground">Plug it in and find it, or pick it below. What you can apply depends on the camera and its firmware.</div>
                </>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant={known ? "secondary" : "default"} onClick={detect} disabled={detecting}>
                {detecting ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}
                {detecting ? "Looking…" : "Find my camera"}
              </Button>
              {known && (
                <Button variant="ghost" onClick={() => setByHand((v) => !v)} aria-expanded={byHand} aria-controls="by-hand">
                  Not this one?
                </Button>
              )}
            </div>
          </div>
          {lastFind && (
            <Note tone={lastFind.problem ? "warn" : "ok"} className="mt-4">
              {lastFind.text}
            </Note>
          )}
          <DriverSetup className="mt-3" />
          <ReadCamera className="mt-3" onRead={(out) => setOtherFw(out.problem === "firmware")} />
          {(byHand || !known) && (
            <div id="by-hand" className="mt-4 grid grid-cols-[1fr_130px] gap-2.5 border-t pt-4">
              <div className="space-y-1.5">
                <Label>Camera</Label>
                <Select
                  ariaLabel="Camera"
                  value={known ? bodyId : ""}
                  placeholder="Choose your camera"
                  onValueChange={(v) => changeBody(v, bodyById(v).firmware[0])}
                  options={BODIES.map((b) => ({ value: b.id, label: b.name, hint: b.stage }))}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Firmware</Label>
                <Select
                  ariaLabel="Firmware"
                  value={!known ? "" : otherFw ? OTHER_FW : firmware}
                  placeholder="—"
                  onValueChange={(v) => (v === OTHER_FW ? setOtherFw(true) : changeBody(bodyId, v))}
                  options={[...body.firmware.map((f) => ({ value: f, label: f })), { value: OTHER_FW, label: "Mine shows another version" }]}
                />
              </div>
              <p className="col-span-2 text-[12px] text-muted-foreground">The firmware is on the camera at {menusOf(body).version}. It has to match exactly.</p>
              {otherFw && known && (
                <Note tone="warn" title={`The app has the ${body.name} on ${body.firmware.join(" or ")} only`} className="col-span-2">
                  On another version every step is refused and nothing is written, so it is safe, but nothing will apply. If the camera is on an older version, Sony's
                  updater brings it to {body.firmware.at(-1)}. A newer version isn't supported yet: its kit says when it is.
                  {body.repo && (
                    <div className="mt-2">
                      <Button size="sm" variant="secondary" onClick={() => openExternal(`${HOME_URL}/${body.repo}`)}>
                        <ExternalLink /> Open its kit
                      </Button>
                    </div>
                  )}
                </Note>
              )}
            </div>
          )}
        </Card>
      </Step>

      {!known ? (
        <Step n={2} title="What do you want?" last>
          <p className="rounded-xl border border-dashed px-4 py-5 text-[13.5px] text-muted-foreground">
            Choose your camera in step 1 first. Then the changes that fit it appear here, the proven ones first.
          </p>
        </Step>
      ) : otherFw ? (
        <Step n={2} title="What do you want?" last>
          <p className="rounded-xl border border-dashed px-4 py-5 text-[13.5px] text-muted-foreground">
            Nothing can be applied on a firmware this app doesn't have. Pick the version your camera shows, or see the note in step 1.
          </p>
        </Step>
      ) : presets.length === 0 ? (
        <Step n={2} title="What do you want?" last>
          <Note tone="info" title={offer !== "none" ? `No USB preset for the ${body.name} in this app yet` : `The ${body.name} is not in the app yet`}>
            {offer !== "none"
              ? `Applying over USB is still a preview in this app, and it has no preset for the ${body.name}. Its start-up loader is here, and its steps are real: see the card at the top. `
              : ""}
            Its public kit is where it stands today: {body.stage.charAt(0).toLowerCase() + body.stage.slice(1)}.
            {offer === "none" && " The app will offer it once it is in the catalogue."}
            <div className="mt-3 flex flex-wrap gap-2">
              {offer !== "none" && (
                <Button size="sm" onClick={() => navigate("setup")}>
                  <HardDrive /> Set up the loader
                </Button>
              )}
              {body.repo && (
                <Button size="sm" variant="secondary" onClick={() => openExternal(`${HOME_URL}/${body.repo}`)}>
                  <ExternalLink /> Open its kit
                </Button>
              )}
              <Button size="sm" variant="ghost" onClick={() => navigate("support")}>
                What works on every camera <ChevronRight />
              </Button>
            </div>
          </Note>
        </Step>
      ) : (
        <>
          <Step n={2} title="What do you want?" done={!!chosen}>
            <div className="mb-2 text-[12.5px] font-medium text-muted-foreground">
              <Term id="proven" />
            </div>
            <PresetCards list={groups.proven} value={picked} onPick={pick} label="Proven on this camera" />

            {picked === LAST && last && (
              <div className="mt-2.5 flex items-center gap-3 rounded-xl border bg-card px-4 py-3 lantern-glow">
                <History className="size-4 shrink-0 text-primary" />
                <div className="min-w-0 flex-1 text-[13px]">
                  <span className="font-semibold">{last.label}</span> <span className="text-muted-foreground">· your own choices from last time</span>
                </div>
              </div>
            )}

            {groups.testing.length > 0 && (
              <Accordion type="single" collapsible defaultValue={groups.testing.some((p) => p.id === picked) ? "testing" : undefined} className="mt-3 rounded-xl border bg-card/50 px-4">
                <AccordionItem value="testing">
                  <AccordionTrigger>
                    <span className="flex items-center gap-2">
                      <FlaskConical className="size-4 text-test" /> Still being tested ({groups.testing.length})
                    </span>
                  </AccordionTrigger>
                  <AccordionContent>
                    <p className="mb-3 text-[12.5px]">
                      Built and checked on a computer, not yet run on this camera model. Each step still checks the camera first and writes nothing if anything differs. These ask you
                      to type YES.
                    </p>
                    <PresetCards list={groups.testing} value={picked} onPick={pick} label="Still being tested" />
                  </AccordionContent>
                </AccordionItem>
              </Accordion>
            )}

            {comingFor(bodyId, firmware).map((c) => (
              <div key={c.id} className="mt-3 flex items-start gap-3 rounded-xl border border-dashed px-4 py-3">
                <span className="mt-1.5 shrink-0">
                  <StatusDot status="works" />
                </span>
                <div className="min-w-0 text-[13px]">
                  <div className="flex flex-wrap items-center gap-2 font-semibold">
                    {c.name} <span className="rounded-full border px-2 py-px text-[11px] font-normal text-muted-foreground">Not in the public kit yet</span>
                  </div>
                  <p className="mt-0.5 text-muted-foreground">
                    {c.what} {c.why}
                  </p>
                </div>
              </div>
            ))}

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-muted-foreground">
              <span>
                New to this? <Term id="open-gate">What open gate is</Term>.
              </span>
              <Button variant="ghost" size="sm" onClick={adjust}>
                <SlidersHorizontal /> {chosen ? "Adjust these choices…" : "See every option…"}
              </Button>
            </div>
          </Step>

          <Step n={3} title="Get ready and apply" last done={!!applied}>
            <div ref={applyRef} className="scroll-mt-4">
              {applied ? (
                <Card className="border-works/35 bg-works/[0.06] px-5 py-4">
                  <div className="text-[15.5px] font-semibold tracking-[-0.01em]">{applied.name} is in place</div>
                  <ol className="mt-2 list-decimal space-y-1 pl-5 text-[13.5px] leading-relaxed text-foreground/85">
                    <li>Unplug the cable.</li>
                    <li>Turn the dial to movie.</li>
                    {applied.formats && (
                      <li>
                        Record in <span className="font-medium text-foreground">{applied.formats}</span>.
                      </li>
                    )}
                  </ol>
                  <div className="mt-4 rounded-lg border bg-card/70 px-4 py-3">
                    <div className="text-[13.5px] font-semibold">Check it worked</div>
                    <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-[13px] leading-relaxed text-foreground/85">
                      <li>Record about 10 seconds{applied.formats ? ` in ${applied.formats}` : ""}.</li>
                      {checksFor(applied.selection).map((c) => (
                        <li key={c}>{c}</li>
                      ))}
                      <li>Play the clip back once on the camera.</li>
                    </ol>
                    {canTell ? (
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <span className="mr-1 text-[12.5px] text-muted-foreground">Then tell us how it went{applied.run?.real ? "" : " (demo run)"}:</span>
                        <Button size="sm" variant="outline" onClick={() => tell("test")}>
                          Works on my camera
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => tell("problem")}>
                          Something's wrong
                        </Button>
                      </div>
                    ) : (
                      <p className="mt-2 text-[12px] text-muted-foreground">In this demo nothing was sent, so there is nothing on the camera to check yet.</p>
                    )}
                  </div>
                  <p className="mt-3 flex items-start gap-2 text-[13px] leading-relaxed text-muted-foreground">
                    <Undo2 className="mt-0.5 size-4 shrink-0" />
                    <span>
                      To undo everything: battery out for 10 seconds. The camera also forgets this at every <Term id="cold-boot">cold boot</Term>, so next time Start leads with “Same as
                      last time”.
                    </span>
                  </p>
                  <Button variant="secondary" size="sm" className="mt-3" onClick={() => setApplied(null)}>
                    Apply something else
                  </Button>
                </Card>
              ) : !chosen || !plan ? (
                <p className="rounded-xl border border-dashed px-4 py-5 text-[13.5px] text-muted-foreground">Pick what you want in step 2, and the steps to get ready appear here.</p>
              ) : (
                <div className="space-y-3">
                  {plan.problems.map((p) => (
                    <Note key={p} tone="danger">
                      {p}
                    </Note>
                  ))}

                  {videoMatters && (
                    <Card className={cn("px-5 py-4", askVideo && "border-primary/45")}>
                      <Label className="mb-2 block">
                        Is the camera set to <Term id="ntsc-pal">NTSC or PAL</Term>?
                      </Label>
                      <Segmented
                        size="lg"
                        value={video === "ask" ? "" : video}
                        onValueChange={(v) => setPatches({ video: v as "ntsc" | "pal" })}
                        options={[
                          { value: "ntsc", label: "NTSC", note: "24p / 30p / 60p" },
                          { value: "pal", label: "PAL", note: "25p / 50p" },
                        ]}
                      />
                      <p className="mt-2 text-[12px] text-muted-foreground">{askVideo ? "Asked once and remembered." : "Remembered from last time. Change it here if the camera is set the other way."}</p>
                    </Card>
                  )}

                  <Checklist items={items} value={check} onChange={setCheck} />

                  {plan.notes.map((n) => (
                    <Note key={n} tone="info">
                      {n}
                    </Note>
                  ))}

                  <Accordion type="single" collapsible className="rounded-xl border bg-card/50 px-4">
                    <AccordionItem value="steps">
                      <AccordionTrigger>
                        What gets changed ({plan.steps.length} {plan.steps.length === 1 ? "step" : "steps"})
                      </AccordionTrigger>
                      <AccordionContent>
                        <ol className="space-y-1">
                          {plan.steps.map((p, i) => (
                            <li key={i} className="flex items-center gap-2.5">
                              <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-muted text-[10.5px] font-semibold text-muted-foreground tabular">{i + 1}</span>
                              <span className="flex-1 text-foreground/85">{p.label}</span>
                              <StatusDot status={p.status} />
                            </li>
                          ))}
                        </ol>
                      </AccordionContent>
                    </AccordionItem>
                  </Accordion>

                  <div className="flex flex-wrap items-center gap-2.5 pt-1">
                    <Button size="lg" disabled={!ready} onClick={apply} className="min-w-52">
                      <Zap /> Apply to camera
                    </Button>
                    <Button size="lg" variant="secondary" disabled={blocked} onClick={() => run("dry-run")}>
                      <FlaskConical /> Try it without a camera
                    </Button>
                  </div>
                  <p className="text-[12.5px] text-muted-foreground" aria-live="polite">
                    {blocked
                      ? "This choice can't be applied as it stands."
                      : askVideo
                        ? "Answer NTSC or PAL above."
                        : !allChecked
                          ? `Tick the ${items.length} things above as you do them, then Apply lights up.`
                          : proven
                            ? "Ready. Nothing more to type: every step here has run on this camera model."
                            : "Ready. Apply will ask you to type the firmware and YES, because this is still being tested."}
                  </p>
                </div>
              )}
            </div>
          </Step>
        </>
      )}

      <Troubleshoot className="mt-10" />

      <ConfirmApply request={confirm} onClose={() => setConfirm(null)} />
    </div>
  );
}
