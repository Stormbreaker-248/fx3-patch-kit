// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { Status } from "@/stubs/types";
import { FlaskConical, Play, Puzzle, RotateCcw, ShieldCheck, Undo2, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox, Label, Separator } from "@/components/ui/controls";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger, Segmented } from "@/components/ui/navigation";
import { Tooltip } from "@/components/ui/overlays";
import { Badge } from "@/components/ui/badge";
import { DemoBanner, Note, PageHeader, SectionTitle, StatusBadge, StatusDot } from "@/components/shell/bits";
import { ToggleRow } from "@/components/feature/bits";
import { BatteryRam } from "@/components/feature/BatteryRam";
import { ConfirmApply, type ConfirmRequest } from "@/components/feature/ConfirmApply";
import { CATEGORY_ICON, ExtOptions, SlotUsePanel, TrustBadge, kib, sumUses, usesText } from "@/components/feature/extensions";
import { startRun } from "@/lib/api";
import { itemsFor, SITES } from "@/lib/sites";
import { confirmLevel } from "@/lib/confirm";
import { navigate, useRoute } from "@/lib/router";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { bodyById } from "@/lib/bodies";
import { DEMO_EXTENSIONS, TRY_CORE_API, slotsFrom, type Extension } from "@/stubs/extensions";
import {
  BEYOND_SIZES,
  CODECS,
  DSQ_CHOICES,
  GATES,
  NR_CHOICES,
  SINGLE_STEPS,
  VIDEO,
  featuresOf,
  planFor,
  type PlanResult,
  type PlanStep,
} from "@/stubs/patches";
import { comingFor, matchPreset, presetsFor } from "@/stubs/presets";
import type { RunStep } from "@/stubs/types";

function FeatureCard({ title, description, status, children }: { title: string; description?: string; status?: Status; children: ReactNode }) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <CardTitle>{title}</CardTitle>
            {status && <StatusBadge status={status} />}
          </div>
          {description && <CardDescription className="mt-1">{description}</CardDescription>}
        </div>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

const WAIT = "Waiting for the camera in Mass Storage… plug it in now.";

/** The demo's RAM patches are the A7 IV 6.02 set, so extensions are tried on that camera. */
const TRY_ON = { bodyId: "a7iv", firmware: "6.02" };
const forTryCamera = (e: Extension) => e.targets.find((t) => t.bodyId === TRY_ON.bodyId && t.firmware === TRY_ON.firmware);

export function PatchesPage() {
  const { patches: s, setPatches, resetPatches, bodyId, firmware, developerMode: dev, setLastApplied } = useApp();
  const kitPlan = useMemo(() => planFor(s), [s]);
  const body = bodyById(bodyId);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);

  // Extensions to try: the same records a card would hold, applied once, last, by the RAM-only loader.
  const { params } = useRoute();
  const wantedExt = params.get("ext");
  const [tryExt, setTryExt] = useState<Record<string, boolean>>(() => (wantedExt ? { [wantedExt]: true } : {}));
  const [tryValues, setTryValues] = useState<Record<string, Record<string, string | boolean>>>({});
  useEffect(() => {
    if (wantedExt) setTryExt((x) => ({ ...x, [wantedExt]: true }));
  }, [wantedExt]);
  const tryable = DEMO_EXTENSIONS.filter((e) => forTryCamera(e));
  const canTry = (e: Extension) => e.routes.includes("ram") && (dev || (e.cls !== "code" && e.trust !== "unsigned"));
  const trying = tryable.filter((e) => tryExt[e.id] && canTry(e));
  // A try-out needs the core that knows the try-out flag, so its blocks get what that core and every newer one lend.
  const trySizes = slotsFrom(TRY_ON.bodyId, TRY_ON.firmware, TRY_CORE_API) ?? { code: 0, data: 0 };
  const tryUse = sumUses(trying.map((e) => e.uses));
  const tryProblems = [
    ...trying.flatMap((a, i) =>
      trying
        .slice(i + 1)
        .filter((b) => a.touches && a.touches === b.touches)
        .map((b) => `${a.name} and ${b.name} both change ${a.touches}: try one at a time.`),
    ),
    ...(["code", "data"] as const)
      .filter((k) => tryUse[k] > trySizes[k])
      .map((k) => `The extensions to try need ${kib(tryUse[k])} of the ${k} slot's ${kib(trySizes[k])}: try fewer at once.`),
  ];
  const trySteps: PlanStep[] = trying.length
    ? [
        {
          label: `Try ${trying.length === 1 ? trying[0].name : `${trying.length} extensions`} in RAM`,
          detail: "Built like a card, marked as a try-out and signed with your card key; written to the card as ALANTERN.BIN (the card's own one is kept to put back), then the RAM-only loader (with your card key) checks it and applies it once",
          status: "test",
        },
      ]
    : [];
  const plan: PlanResult = {
    ...kitPlan,
    steps: [...kitPlan.steps, ...trySteps],
    problems: [...kitPlan.problems, ...tryProblems],
    notes: trying.length ? [...kitPlan.notes, "Extensions go last. Nothing is installed: a cold boot undoes them, as it does every RAM patch."] : kitPlan.notes,
  };

  const hasGate = s.gate !== "off";
  const gate = GATES.find((g) => g.value === s.gate)!;
  const runSteps: RunStep[] = plan.steps.map((p, i) => ({ id: String(i), label: p.label, detail: p.detail }));
  const blocked = plan.problems.length > 0 || plan.steps.length === 0;

  const nrFine = NR_CHOICES.find((n) => n.value === s.nr && n.fine);
  const level = confirmLevel({ steps: plan.steps });

  // A single step asks first, like every camera action: one click when it has run on this camera or puts stock back.
  const single = (label: string, status: Status, putBack: boolean) => {
    const title = putBack ? `Put back: ${label}` : `${label} (on its own)`;
    const stepLabel = putBack ? `Restore ${label.toLowerCase()}` : label;
    setConfirm({
      title,
      steps: [{ label: stepLabel, status: putBack ? "putback" : status }],
      confirmLabel: putBack ? "Put back" : "Apply to camera",
      onConfirm: () => startRun({ title, mode: "apply", steps: [{ id: "1", label: stepLabel }], waitFor: WAIT, about: { choice: title, route: "usb-kit" } }),
    });
  };

  const applyAll = () =>
    setConfirm({
      title: `Apply ${plan.steps.length} temporary ${plan.steps.length === 1 ? "change" : "changes"}`,
      steps: plan.steps,
      formats: plan.formats,
      askVideo: plan.pal === null,
      onConfirm: () =>
        startRun({
          title: "Applying to the camera",
          mode: "apply",
          steps: runSteps,
          waitFor: WAIT,
          about: {
            choice: matchPreset(s, bodyId, firmware)?.name ?? (hasGate ? `${gate.label} open gate, own options` : "Own options"),
            items: itemsFor(SITES, bodyById(bodyId).model, firmware, featuresOf(s)).map((i) => ({ ...i, outcome: "not-run" as const })),
            route: "usb-kit",
          },
          onDone: (r) => {
            // Remembered for "Same as last time" on Start: only what Start can repeat (a camera the app has rules for, no try-outs).
            if (!r.ok || trying.length > 0 || presetsFor(bodyId, firmware).length === 0) return;
            const preset = matchPreset(s, bodyId, firmware);
            const label = preset?.name ?? (hasGate ? `${gate.label} open gate, your own options` : "Your own options");
            setLastApplied({ bodyId, firmware, presetId: preset?.id ?? null, label, selection: s, at: new Date().toISOString() });
          },
        }),
    });

  return (
    <>
      <PageHeader
        icon={Zap}
        title="RAM patches"
        description="Temporary changes written to the camera's memory over USB. They stay until a cold boot (battery out for 10 seconds), then the camera is stock again."
        actions={
          <Button variant="ghost" onClick={resetPatches}>
            <RotateCcw /> Reset choices
          </Button>
        }
      />
      <BatteryRam ask={setConfirm} />
      <DemoBanner page="patches" />
      {bodyId !== "a7iv" && (
        <Note tone="warn" className="mb-5" title={`The demo catalogue has RAM patches for the Alpha 7 IV only`}>
          {body.name} is selected; the A7 IV set is shown so you can see the layout.
        </Note>
      )}

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_290px] xl:grid-cols-[minmax(0,1fr)_360px] xl:gap-6">
        <div className="flex min-w-0 flex-col gap-5">
          <FeatureCard title="Open gate" description={gate.detail} status={gate.status}>
            <Segmented
              size="lg"
              value={s.gate}
              onValueChange={(v) => setPatches(v !== "off" && s.ogmenu ? { gate: v as typeof s.gate, ogmenu: false } : { gate: v as typeof s.gate })}
              options={GATES.map((g) => ({ value: g.value, label: g.label, note: g.note }))}
            />
            {s.gate === "beyond" && (
              <div className="mt-4 animate-in fade-in-0 slide-in-from-top-1">
                <Label className="mb-2 block text-muted-foreground">Size (PAL, XAVC S 4K 25p)</Label>
                <Segmented
                  size="lg"
                  value={s.beyondSize}
                  onValueChange={(v) => setPatches({ beyondSize: v as typeof s.beyondSize })}
                  options={BEYOND_SIZES.map((b) => ({ value: b.value, label: b.label, note: b.note }))}
                />
              </div>
            )}
          </FeatureCard>

          <FeatureCard title="Menus on the camera" description="New items in the camera's own menus, so you change things on the camera instead of here.">
            <div className="divide-y">
              <ToggleRow
                id="ogmenu"
                label="Open Gate menu"
                status="works"
                checked={!!s.ogmenu}
                onCheckedChange={(v) => setPatches(v ? { ogmenu: true, gate: "off" } : { ogmenu: false })}
                description="MENU › Movie Settings › Open Gate: choose 4K 3:2, 5.7K 3:2 or off on the camera, in stills mode. Turning this on sets Open gate to Off here, because the camera chooses. Set File Format first; after changing it, cold boot and apply again."
              />
              <ToggleRow
                id="dsq"
                label="De-Squeeze Display menu"
                status="works"
                checked={s.dsq}
                onCheckedChange={(v) => setPatches({ dsq: v })}
                description={
                  <>
                    MENU › Display Option › De-Squeeze Display, in movie and on stills:
                    <span className="mt-1.5 flex flex-wrap gap-1">
                      {DSQ_CHOICES.map((c) => (
                        <Badge key={c} className="font-mono">
                          {c}
                        </Badge>
                      ))}
                    </span>
                  </>
                }
              />
              <ToggleRow id="big6" label="Big 6 Home Screen" status="works" checked={s.big6} onCheckedChange={(v) => setPatches({ big6: v })} description="Sony's HOME on a movie custom key: MENU › Setup › Custom Key (movie), any key other than C3 › HOME. A key set to HOME stays set after a cold boot and keeps opening the screen; the Custom Key menu may show it as blank. Set the key to another function to stop it." />
              {comingFor("a7iv", "6.02").map((c) => (
                <ToggleRow
                  key={c.id}
                  id={c.id}
                  label={
                    <>
                      {c.name} <span className="rounded-full border px-2 py-px text-[11px] font-normal text-muted-foreground">Not in the public kit yet</span>
                    </>
                  }
                  status="works"
                  disabled
                  checked={false}
                  onCheckedChange={() => {}}
                  description={`${c.what} ${c.why}`}
                />
              ))}
            </div>
          </FeatureCard>

          <FeatureCard title="Video system and recording format">
            <div className="space-y-4">
              <div>
                <Label className="mb-2 block text-muted-foreground">Video system</Label>
                <Segmented
                  value={s.gate === "beyond" || s.codec === "hevc25" ? "pal" : s.video}
                  onValueChange={(v) => setPatches({ video: v as typeof s.video })}
                  options={VIDEO.map((v) => ({
                    ...v,
                    disabled: (s.gate === "beyond" || s.codec === "hevc25") && v.value !== "pal",
                    title: (s.gate === "beyond" || s.codec === "hevc25") && v.value !== "pal" ? "PAL is implied by your choices" : undefined,
                  }))}
                  size="lg"
                />
              </div>
              <div>
                <Label className="mb-2 block text-muted-foreground">Recording format</Label>
                <Segmented
                  size="lg"
                  value={s.codec}
                  onValueChange={(v) => setPatches({ codec: v as typeof s.codec })}
                  options={CODECS.map((c) => {
                    const off =
                      c.value !== "file" &&
                      (!hasGate ||
                        ((c.value === "si" || c.value === "sihevc") && s.gate !== "4k" && s.gate !== "57k") ||
                        (c.value === "hevc25" && s.video === "ntsc"));
                    return { value: c.value, label: c.label, note: c.note, disabled: off, title: off ? "Not with the current open-gate or video choice" : undefined };
                  })}
                />
                <p className="mt-2 text-[12px] text-muted-foreground">
                  S-I at 5.7K 24p works; S-I at 3840×2560 and on PAL are Test. Set the File Format to match before you apply.
                </p>
              </div>
            </div>
          </FeatureCard>

          <FeatureCard title="Noise reduction" description="The camera smooths the picture to hide noise. Off keeps finer detail and shows more grain.">
            <Segmented
              size="lg"
              value={nrFine ? "fine" : s.nr}
              onValueChange={(v) => v !== "fine" && setPatches({ nr: v as typeof s.nr })}
              options={[
                ...NR_CHOICES.filter((n) => !n.fine).map((n) => ({ value: n.value as string, label: n.label, note: n.note, title: n.tech })),
                ...(nrFine ? [{ value: "fine", label: nrFine.label, note: "a finer choice, under Advanced", title: nrFine.tech }] : []),
              ]}
            />
            <p className="mt-2 text-[12px] text-muted-foreground">Finer choices (one kind only, or the high-ISO limit) are under Advanced.</p>
          </FeatureCard>

          <FeatureCard title="Open-gate pixel fix">
            <div className="divide-y">
              <ToggleRow id="ddx" label="Dead/hot-pixel fix for open gate" status="emulated" checked={s.ddx} onCheckedChange={(v) => setPatches({ ddx: v })} description="Maps the camera's pixel fixes onto the open-gate rows. Offline-emulated only." />
            </div>
          </FeatureCard>

          <FeatureCard
            title="Try extensions"
            description="From your library, for the Alpha 7 IV 6.02: the same records a card would hold, applied once at the end of this session by the RAM-only loader. Try here first, then build them into your card."
          >
            {tryable.length ? (
              <div className="divide-y rounded-lg border">
                {tryable.map((e) => {
                  const locked = !canTry(e);
                  const on = !!tryExt[e.id] && !locked;
                  const Icon = CATEGORY_ICON[e.category];
                  return (
                    <div key={e.id} className={cn("px-3.5 py-2.5", locked && "opacity-60")}>
                      <label className="flex cursor-default items-center gap-3">
                        <Checkbox checked={on} disabled={locked} onCheckedChange={(v) => setTryExt({ ...tryExt, [e.id]: v === true })} />
                        <Icon className="size-4 shrink-0 text-primary" />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium">
                            {e.name} <StatusBadge status={forTryCamera(e)!.status} /> <TrustBadge ext={e} />
                          </div>
                          <div className="mt-0.5 text-[11.5px] text-muted-foreground">
                            <span className="font-mono">
                              {e.id} {e.version}
                            </span>{" "}
                            · {usesText(e.uses)}
                            {locked && (e.routes.includes("ram") ? " · Developer mode only" : " · Card only")}
                          </div>
                          {!e.routes.includes("ram") && e.routeNote && <div className="mt-0.5 text-[11.5px] text-muted-foreground">{e.routeNote}</div>}
                        </div>
                        <Badge tone={e.cls === "code" ? "unknown" : "neutral"}>{e.cls}</Badge>
                      </label>
                      {on && e.options.length > 0 && (
                        <div className="mt-2.5 pl-[3.25rem] animate-in fade-in-0">
                          <ExtOptions
                            compact
                            options={e.options}
                            values={tryValues[e.id] ?? {}}
                            onChange={(id, v) => setTryValues({ ...tryValues, [e.id]: { ...tryValues[e.id], [id]: v } })}
                          />
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-[12.5px] text-muted-foreground">No extension in your library is for this camera and firmware.</p>
            )}
            {trying.length > 0 && (
              <div className="mt-4 animate-in fade-in-0">
                <SlotUsePanel sizes={trySizes} kit={{ code: 0, data: 0 }} ext={tryUse} />
              </div>
            )}
            <div className="mt-3 flex items-start justify-between gap-3">
              <p className="text-[12px] text-muted-foreground">
                A try is marked as a try-out: the installed start-up loader never applies one, so it can't come back at a later start. It needs the loader's core API 3, which has run only in an emulator so far.
              </p>
              <Button variant="ghost" size="sm" className="shrink-0" onClick={() => navigate("extensions")}>
                <Puzzle /> Extensions…
              </Button>
            </div>
          </FeatureCard>

          <Card>
            <Accordion type="single" collapsible className="px-5">
              <AccordionItem value="adv" className="border-b-0">
                <AccordionTrigger className="py-4 text-[15px] font-semibold">
                  <span className="flex items-center gap-2">
                    Advanced
                    {[s.noCycle, s.noLcd32, s.oldLcd, s.noMeta, s.rate100, s.replug, !!nrFine].some(Boolean) && <Badge tone="primary">changed</Badge>}
                  </span>
                </AccordionTrigger>
                <AccordionContent className="divide-y pb-1">
                  <div className="pt-1 pb-3">
                    <Label className="mb-2 block">Noise reduction, finer choices</Label>
                    <Segmented
                      size="lg"
                      value={nrFine ? s.nr : ""}
                      onValueChange={(v) => setPatches({ nr: v as typeof s.nr })}
                      options={NR_CHOICES.filter((n) => n.fine).map((n) => ({ value: n.value, label: n.label, note: n.note, title: n.tech }))}
                    />
                    <p className="mt-2 text-[12px]">The two with the high-ISO limit are checked in the emulator only. To go back, pick “Keep the camera's” or “Off” above.</p>
                  </div>
                  <ToggleRow kind="checkbox" id="noCycle" label="Leave out the C3 cycle" checked={s.noCycle} onCheckedChange={(v) => setPatches({ noCycle: v })} description="No preview cycling on C3." />
                  <ToggleRow kind="checkbox" id="noLcd32" label="Leave out the rear screen 3:2" checked={s.noLcd32} onCheckedChange={(v) => setPatches({ noLcd32: v })} description="Live view stays in a 16:9 letterbox." />
                  <ToggleRow kind="checkbox" id="oldLcd" label="Older rear-screen steps" checked={s.oldLcd} onCheckedChange={(v) => setPatches({ oldLcd: v })} description="The steps from before 21 Nov 2026, without focus frames." />
                  <ToggleRow kind="checkbox" id="noMeta" label="File headers say 3840×2160" checked={s.noMeta} onCheckedChange={(v) => setPatches({ noMeta: v })} description="For software that refuses the real size." />
                  <ToggleRow kind="checkbox" id="rate100" label="5.7K at the menu's bit rate" checked={s.rate100} onCheckedChange={(v) => setPatches({ rate100: v })} description="At most 100 Mbps instead of 300 Mbps." />
                  <ToggleRow kind="checkbox" id="replug" label="Replug between steps" checked={s.replug} onCheckedChange={(v) => setPatches({ replug: v })} description="One USB session per step: the old way, for a camera that won't take several in one session." />
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          </Card>

          <div>
            <SectionTitle>Single steps</SectionTitle>
            <Card>
              <div className="divide-y">
                {SINGLE_STEPS.map((st) => (
                  <div key={st.id} className="flex items-center gap-4 px-5 py-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 text-[13.5px] font-medium">
                        {st.label} <StatusBadge status={st.status} />
                      </div>
                      <div className="mt-0.5 text-[12.5px] text-muted-foreground" title={st.tech}>
                        {st.detail}
                      </div>
                    </div>
                    <Button size="sm" variant="secondary" onClick={() => single(st.label, st.status, false)}>
                      <Play /> Apply alone
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => single(st.label, st.status, true)}>
                      <Undo2 /> Put back
                    </Button>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </div>

        {/* Plan */}
        <div className="lg:sticky lg:top-0">
          <Card className="overflow-hidden">
            <div className="border-b bg-gradient-to-b from-primary/[0.06] to-transparent px-5 pt-4 pb-3">
              <div className="flex items-center justify-between">
                <CardTitle>Plan</CardTitle>
                <Badge tone={blocked ? "unknown" : "works"}>{blocked ? "Can't apply yet" : `${plan.steps.length} steps`}</Badge>
              </div>
              <p className="mt-1 text-[12.5px] text-muted-foreground">
                {body.name} · {firmware} · {s.replug ? "one session per step" : "one USB session"}
              </p>
            </div>
            <div className="px-5 py-3">
              {plan.steps.length === 0 ? (
                <p className="py-3 text-[13px] text-muted-foreground">Nothing chosen yet.</p>
              ) : (
                <ol className="space-y-0.5">
                  {plan.steps.map((p, i) => (
                    <li key={i} title={p.tech} className="flex items-start gap-2.5 py-1">
                      <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-muted text-[10.5px] font-semibold text-muted-foreground tabular">{i + 1}</span>
                      <div className="min-w-0 flex-1">
                        <div className="text-[13px] leading-snug">{p.label}</div>
                        {p.detail && <div className="text-[11.5px] text-muted-foreground">{p.detail}</div>}
                      </div>
                      <StatusDot status={p.status} />
                    </li>
                  ))}
                </ol>
              )}
            </div>
            {(plan.formats || plan.problems.length > 0 || plan.notes.length > 0) && (
              <div className="space-y-2 px-5 pb-4">
                {plan.problems.map((p) => (
                  <Note key={p} tone="danger">
                    {p}
                  </Note>
                ))}
                {plan.formats && (
                  <Note tone="info" title="Record in">
                    {plan.formats}
                  </Note>
                )}
                {plan.notes.map((n) => (
                  <Note key={n} tone="warn">
                    {n}
                  </Note>
                ))}
              </div>
            )}
            <Separator />
            <div className="flex flex-col gap-2 p-4">
              <Tooltip
                content={
                  blocked
                    ? (plan.problems[0] ?? "Choose something to apply first.")
                    : level === "check"
                      ? "Every step here has run on this camera: tick the checklist, then one click."
                      : "A step here has not run on this camera yet: it asks the firmware and YES first."
                }
              >
                <span>
                  <Button size="lg" className="w-full" disabled={blocked} onClick={applyAll}>
                    <Zap /> Apply to camera
                  </Button>
                </span>
              </Tooltip>
              <div className="grid grid-cols-2 gap-2">
                <Button variant="secondary" disabled={blocked} onClick={() => startRun({ title: "Dry run", mode: "dry-run", steps: runSteps })}>
                  <FlaskConical /> Dry run
                </Button>
                <Button variant="secondary" disabled={blocked} onClick={() => startRun({ title: "Self-test", mode: "self-test", steps: runSteps })}>
                  <ShieldCheck /> Self-test
                </Button>
              </div>
              <p className="text-center text-[11.5px] text-muted-foreground">Dry run and self-test need no camera.</p>
            </div>
          </Card>
        </div>
      </div>

      <ConfirmApply request={confirm} onClose={() => setConfirm(null)} />
    </>
  );
}
