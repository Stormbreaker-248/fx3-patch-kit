// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

import { useEffect, useState } from "react";
import {
  BadgeCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleX,
  FileCode,
  FileUp,
  HardDrive,
  KeyRound,
  LoaderCircle,
  Package,
  Plus,
  Puzzle,
  Save,
  ShieldCheck,
  Stamp,
  Wand,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox, Input, Label, Separator, Switch } from "@/components/ui/controls";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger, Segmented, Select, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/navigation";
import { DemoBanner, Kv, Note, PageHeader, SectionTitle, StatusBadge } from "@/components/shell/bits";
import { DropZone, HexId } from "@/components/feature/bits";
import { CATEGORY_ICON, ExtOptions, SlotUsePanel, TrustBadge, kib, sumUses, usesText } from "@/components/feature/extensions";
import { baseName, pickFile, pickSavePath } from "@/lib/api";
import { navigate, useRoute } from "@/lib/router";
import { cn, sleep } from "@/lib/utils";
import { useApp } from "@/store/app";
import { BODIES, bodyById } from "@/lib/bodies";
import { CARD_MODULES, DEMO_BUNDLE, FORMAT_LIMITS, NO_FILE_REASONS } from "@/stubs/bundle";
import { DEMO_KEYS } from "@/stubs/library";
import { DEMO_EXTENSIONS, TRY_CORE_API, coreForUse, slotsFor, slotsFrom, type ExtTarget, type Extension } from "@/stubs/extensions";

const STEPS = [
  { id: "cameras", label: "Cameras", hint: "Bodies and firmware" },
  { id: "modules", label: "Modules", hint: "What the card applies" },
  { id: "sign", label: "Sign", hint: "Your key and sequence" },
  { id: "write", label: "Write", hint: "File or SD card" },
] as const;

interface Target {
  bodyId: string;
  firmware: string;
}

const STATUS_RANK: Record<ExtTarget["status"], number> = { test: 0, emulated: 1, works: 2 };

/** The extension's targets that match a camera on this card (body and firmware). */
const fitsCard = (e: Extension, targets: Target[]) => e.targets.filter((t) => targets.some((x) => x.bodyId === t.bodyId && x.firmware === t.firmware));

/** Code and unsigned extensions go on a card in Developer mode only. */
const devOnly = (e: Extension) => e.cls === "code" || e.trust === "unsigned";

function BuildTab({ prefilled, preExt }: { prefilled: boolean; preExt?: string }) {
  const dev = useApp((s) => s.developerMode);
  const pre = DEMO_EXTENSIONS.find((e) => e.id === preExt);
  const [step, setStep] = useState(pre ? 1 : 0);
  const [targets, setTargets] = useState<Target[]>(() => {
    const base = prefilled ? [{ bodyId: "a7iv", firmware: "6.02" }, { bodyId: "a7cii", firmware: "2.01" }] : [{ bodyId: "a7iv", firmware: "6.02" }];
    const t = pre?.targets.find((x) => bodyById(x.bodyId).firmware.includes(x.firmware));
    return t && !base.some((b) => b.bodyId === t.bodyId) ? [...base, { bodyId: t.bodyId, firmware: t.firmware }] : base;
  });
  const [addBody, setAddBody] = useState("a7cii");
  const [modules, setModules] = useState<Record<string, boolean>>(prefilled ? { og4k: true, lcd32: true, dsq: true } : { og4k: true, lcd32: true });
  const [exts, setExts] = useState<Record<string, boolean>>(pre ? { [pre.id]: true } : {});
  const [extValues, setExtValues] = useState<Record<string, Record<string, string | boolean>>>({});
  const [keyId, setKeyId] = useState(DEMO_KEYS[0].id);
  const [sequence, setSequence] = useState(8);
  const [disabled, setDisabled] = useState(false);
  const [dest, setDest] = useState<"file" | "card">("card");
  const [building, setBuilding] = useState(false);
  const [built, setBuilt] = useState<string | null>(null);

  const targetBodies = targets.map((t) => t.bodyId);
  const available = CARD_MODULES.filter((m) => m.bodies.some((b) => targetBodies.includes(b)));
  const chosen = available.filter((m) => modules[m.id]);
  const availableExt = DEMO_EXTENSIONS.filter((e) => fitsCard(e, targets).length > 0);
  const chosenExt = availableExt.filter((e) => exts[e.id] && (dev || !devOnly(e)));
  // The builder refuses two extensions that change the same place (alext: E_CONFLICT).
  const clashes = chosenExt.flatMap((a, i) => chosenExt.slice(i + 1).filter((b) => a.touches && a.touches === b.touches).map((b) => [a, b] as const));
  // The loader's slots per camera, shared by the kit's modules (first) and the extensions (alext: E_SLOT when they don't fit
  // the newest core's). The card asks for the oldest core whose slots hold them, and the panel shows what that core and every
  // newer one lend at the least.
  const room = targets.map((t) => {
    const kit = sumUses(chosen.map((m) => m.uses?.[t.bodyId] ?? { code: 0, data: 0 }));
    const onIt = chosenExt.filter((e) => e.targets.some((x) => x.bodyId === t.bodyId && x.firmware === t.firmware));
    const ext = sumUses(onIt.map((e) => e.uses));
    const needs = onIt.filter((e) => e.uses.code + e.uses.data > 0);
    const core = coreForUse(t.bodyId, t.firmware, sumUses([kit, ext]));
    const sizes = core === null ? slotsFor(t.bodyId, t.firmware) : slotsFrom(t.bodyId, t.firmware, core);
    return { t, sizes, kit, ext, needs, core };
  });
  const roomProblems = room.flatMap(({ t, sizes, kit, ext, needs }) => {
    const name = `${bodyById(t.bodyId).name} ${t.firmware}`;
    if (!sizes)
      return needs.length
        ? [`${name} has no loader yet, so its slot sizes are unknown and ${needs.map((e) => e.name).join(", ")} can't go in its part. Leave ${needs.length > 1 ? "them" : "it"} out, or take this camera off the card.`]
        : [];
    return (["code", "data"] as const)
      .filter((k) => kit[k] + ext[k] > sizes[k])
      .map((k) => `${name}: the ${k} slot would need ${kib(kit[k] + ext[k])} of its ${kib(sizes[k])}. Leave something out.`);
  });
  const key = DEMO_KEYS.find((k) => k.id === keyId)!;
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const contents = plural(chosen.length, "module") + (chosenExt.length ? ` · ${plural(chosenExt.length, "extension")}` : "");

  const build = async () => {
    const where = dest === "file" ? await pickSavePath("Save the bundle", "ALANTERN.BIN", ["BIN", "bin"]) : "E:\\ALANTERN.BIN";
    if (!where) return;
    setBuilding(true);
    await sleep(1100);
    setBuilding(false);
    setBuilt(where);
    toast.success("Bundle built (demo)", { description: `${baseName(where)} · sequence ${sequence} · ${contents}` });
  };

  const clashNotes = [
    ...clashes.map(([a, b]) => (
      <Note key={a.id + b.id} tone="danger">
        {a.name} and {b.name} both change {a.touches}: choose one. A card can't hold both.
      </Note>
    )),
    ...roomProblems.map((p) => (
      <Note key={p} tone="danger">
        {p}
      </Note>
    )),
  ];

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[220px_1fr]">
      <nav className="flex flex-row gap-1 lg:flex-col">
        {STEPS.map((st, i) => (
          <button type="button"
            key={st.id}
            onClick={() => setStep(i)}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2.5 text-left outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring/50",
              i === step ? "bg-card shadow-sm lantern-glow" : "hover:bg-accent/60",
            )}
          >
            <span
              className={cn(
                "flex size-6 shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold tabular",
                i < step ? "border-works/50 bg-works/15 text-works" : i === step ? "border-primary text-primary" : "text-muted-foreground",
              )}
            >
              {i < step ? <Check className="size-3.5" strokeWidth={3} /> : i + 1}
            </span>
            <span className="hidden flex-col sm:flex">
              <span className="text-[13px] font-medium">{st.label}</span>
              <span className="text-[11.5px] text-muted-foreground">{st.hint}</span>
            </span>
          </button>
        ))}
      </nav>

      <Card className="min-h-[420px]">
        {step === 0 && (
          <>
            <CardHeader>
              <div>
                <CardTitle>Which cameras is this card for?</CardTitle>
                <CardDescription>Up to 16 bodies in one file. Each camera uses only its own part and ignores the rest.</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {targets.map((t, i) => {
                const b = bodyById(t.bodyId);
                return (
                  <div key={i} className="flex items-center gap-3 rounded-lg border bg-background/40 px-3.5 py-2.5">
                    <div className="min-w-0 flex-1">
                      <div className="text-[13.5px] font-medium">{b.name}</div>
                      <div className="font-mono text-[11.5px] text-muted-foreground">
                        {b.model} · {t.firmware}
                      </div>
                    </div>
                    <Button variant="ghost" size="icon-sm" onClick={() => setTargets(targets.filter((_, j) => j !== i))} disabled={targets.length === 1} aria-label="Remove">
                      <X />
                    </Button>
                  </div>
                );
              })}
              <div className="flex gap-2 pt-1">
                <Select value={addBody} onValueChange={setAddBody} options={BODIES.map((b) => ({ value: b.id, label: `${b.name} · ${b.firmware[0]}` }))} />
                <Button
                  variant="secondary"
                  disabled={targets.length >= 16 || targets.some((t) => t.bodyId === addBody)}
                  onClick={() => setTargets([...targets, { bodyId: addBody, firmware: bodyById(addBody).firmware[0] }])}
                >
                  <Plus /> Add
                </Button>
              </div>
            </CardContent>
          </>
        )}

        {step === 1 && (
          <>
            <CardHeader>
              <div className="flex-1">
                <CardTitle>Modules</CardTitle>
                <CardDescription>
                  Applied in this order at each start. “Data” modules may only change data; “code” modules are trusted, not confined. One card works on NTSC and on PAL: a
                  module that differs between them checks the camera's setting and applies its own version, so a card never asks.
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent>
              <div className="divide-y rounded-lg border">
                {available.map((m) => (
                  <label key={m.id} className="flex cursor-default items-center gap-3 px-3.5 py-2.5">
                    <Checkbox checked={!!modules[m.id]} onCheckedChange={(v) => setModules({ ...modules, [m.id]: v === true })} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium">
                        {m.label} <StatusBadge status={m.status} />
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11.5px] text-muted-foreground">
                        <span className="font-mono">
                          {m.name} v{m.version}
                        </span>
                        <span>· {m.when === "session" ? "each start" : "each start and wake"}</span>
                        <span>· {m.bodies.filter((b) => targetBodies.includes(b)).map((b) => bodyById(b).name).join(", ")}</span>
                      </div>
                    </div>
                    <Badge tone={m.cls === "code" ? "unknown" : "neutral"}>{m.cls}</Badge>
                  </label>
                ))}
              </div>
              {dev ? (
                <Button variant="outline" className="mt-3" onClick={() => pickFile("Developer module", ["almod"], "my_module.almod").then((f) => f && toast(`Added ${baseName(f)} (demo)`))}>
                  <FileCode /> Add a developer module (.almod)…
                </Button>
              ) : (
                <p className="mt-3 text-[12px] text-muted-foreground">Developer mode adds your own modules (.almod).</p>
              )}

              <SectionTitle
                className="mt-7"
                aside={
                  <Button variant="ghost" size="sm" onClick={() => navigate("extensions")}>
                    <Puzzle /> Extensions…
                  </Button>
                }
              >
                Extensions
              </SectionTitle>
              {availableExt.length ? (
                <div className="divide-y rounded-lg border">
                  {availableExt.map((e) => {
                    const locked = devOnly(e) && !dev;
                    const on = !!exts[e.id] && !locked;
                    const fits = fitsCard(e, targets);
                    const weakest = fits.reduce((w, t) => (STATUS_RANK[t.status] < STATUS_RANK[w.status] ? t : w));
                    const skipped = targets.filter((x) => !fits.some((t) => t.bodyId === x.bodyId));
                    const Icon = CATEGORY_ICON[e.category];
                    return (
                      <div key={e.id} className={cn("px-3.5 py-2.5", locked && "opacity-60")}>
                        <label className="flex cursor-default items-center gap-3">
                          <Checkbox checked={on} disabled={locked} onCheckedChange={(v) => setExts({ ...exts, [e.id]: v === true })} />
                          <Icon className="size-4 shrink-0 text-primary" />
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium">
                              {e.name} <StatusBadge status={weakest.status} /> <TrustBadge ext={e} />
                            </div>
                            <div className="mt-0.5 text-[11.5px] text-muted-foreground">
                              <span className="font-mono">
                                {e.id} {e.version}
                              </span>{" "}
                              · by {e.authors.map((a) => a.name).join(", ")} · {fits.map((t) => bodyById(t.bodyId).name).join(", ")}
                              {e.uses.code + e.uses.data > 0 && ` · ${usesText(e.uses)}`}
                              {skipped.length > 0 && ` · ${skipped.map((t) => bodyById(t.bodyId).name).join(", ")} skips it`}
                              {locked && " · Developer mode only"}
                            </div>
                          </div>
                          <Badge tone={e.cls === "code" ? "unknown" : "neutral"}>{e.cls}</Badge>
                        </label>
                        {on && e.options.length > 0 && (
                          <div className="mt-2.5 pl-[3.25rem] animate-in fade-in-0">
                            <ExtOptions
                              compact
                              options={e.options}
                              values={extValues[e.id] ?? {}}
                              onChange={(id, v) => setExtValues({ ...extValues, [e.id]: { ...extValues[e.id], [id]: v } })}
                            />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-[12.5px] text-muted-foreground">No extension in your library is for these cameras and firmware.</p>
              )}
              {clashNotes.length > 0 && <div className="mt-3 space-y-2">{clashNotes}</div>}
              <p className="mt-3 text-[12px] text-muted-foreground">
                Extensions are built into the same file, per camera, after the kit's modules. The camera checks their stock bytes like everything else on the card.
              </p>

              <SectionTitle className="mt-7">Room in the loader's slots</SectionTitle>
              <div className="space-y-2.5">
                {room.map(({ t, sizes, kit, ext, needs, core }) => (
                  <div key={t.bodyId} className="rounded-lg border bg-background/40 px-3.5 py-3">
                    <div className="mb-2.5 text-[13px] font-medium">
                      {bodyById(t.bodyId).name} · {t.firmware}
                    </div>
                    {sizes ? (
                      <>
                        <SlotUsePanel sizes={sizes} kit={kit} ext={ext} />
                        {core !== null && core >= TRY_CORE_API && (
                          <p className="mt-2 text-[12px] text-muted-foreground">
                            Needs the start-up loader's core API {core} or newer on this camera: together they take more than the {kib(slotsFor(t.bodyId, t.firmware, core - 1)?.data ?? 0)} data slot of older cores. An older loader applies nothing from this card.
                          </p>
                        )}
                      </>
                    ) : (
                      <p className="text-[12px] text-muted-foreground">
                        No loader for this body yet, so its slot sizes are unknown.{needs.length === 0 && " Nothing chosen for it needs them."}
                      </p>
                    )}
                  </div>
                ))}
              </div>
              <p className="mt-2 text-[12px] text-muted-foreground">
                The loader lends each camera two small blocks of memory, made when it starts: one for code, one for data. Everything on the card shares them, the kit's modules first.
              </p>
            </CardContent>
          </>
        )}

        {step === 2 && (
          <>
            <CardHeader>
              <div>
                <CardTitle>Sign it</CardTitle>
                <CardDescription>A camera applies a card only if it is signed by the key its loader was installed with.</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="space-y-1.5">
                <Label>Signing key</Label>
                <div className="flex gap-2">
                  <Select value={keyId} onValueChange={setKeyId} options={DEMO_KEYS.map((k) => ({ value: k.id, label: k.name, hint: k.keyId }))} />
                  <Button variant="outline" onClick={() => navigate("keys", { new: "1" })}>
                    <KeyRound /> New key
                  </Button>
                </div>
                <div className="pt-1">
                  <HexId value={key.keyId} />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label htmlFor="seq">Sequence</Label>
                  <Input id="seq" type="number" value={sequence} onChange={(e) => setSequence(Number(e.target.value) || 0)} className="font-mono" />
                  <p className="text-[11.5px] text-muted-foreground">One more than your last bundle, so an older card is recognised.</p>
                </div>
                <div className="space-y-1.5">
                  <Label>Switched off</Label>
                  <div className="flex h-9 items-center gap-3">
                    <Switch checked={disabled} onCheckedChange={setDisabled} />
                    <span className="text-[12.5px] text-muted-foreground">{disabled ? "Valid, applies nothing" : "Applies at each start"}</span>
                  </div>
                </div>
              </div>
            </CardContent>
          </>
        )}

        {step === 3 && (
          <>
            <CardHeader>
              <div>
                <CardTitle>Write it</CardTitle>
                <CardDescription>
                  {targets.length} camera{targets.length > 1 ? "s" : ""} · {contents} · signed by {key.name} · sequence {sequence}
                  {disabled ? " · switched off" : ""}
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <Segmented
                size="lg"
                value={dest}
                onValueChange={(v) => setDest(v as "file" | "card")}
                options={[
                  { value: "card", label: "To an SD card", note: "E:\\ · SONY 64 GB (demo)" },
                  { value: "file", label: "Save a file", note: "ALANTERN.BIN anywhere" },
                ]}
              />
              {dest === "card" && (
                <div className="space-y-2">
                  <Note tone="info">Writes ALANTERN.TMP, reads it back, then renames it to ALANTERN.BIN, so a pulled card never holds half a file.</Note>
                  <Note tone="warn">Formatting the card in the camera erases ALANTERN.BIN. Tip: keep a small card with just this file in slot 2.</Note>
                </div>
              )}
              {clashNotes}
              <Button size="lg" onClick={build} disabled={building || chosen.length + chosenExt.length === 0 || clashNotes.length > 0}>
                {building ? <LoaderCircle className="animate-spin" /> : dest === "card" ? <HardDrive /> : <Save />}
                {building ? "Building…" : dest === "card" ? "Build and write to the card" : "Build and save…"}
              </Button>
              {built && (
                <div className="rounded-lg border border-works/35 bg-works/[0.07] p-4 animate-in fade-in-0">
                  <div className="mb-2 flex items-center gap-2 text-[13.5px] font-medium">
                    <BadgeCheck className="size-4 text-works" /> {built}
                  </div>
                  <Kv k="Key id" v={<HexId value={key.keyId} />} />
                  <Kv k="Sequence" v={sequence} mono />
                  <Kv k="Size" v="0.9 MB · 224 blocks" />
                </div>
              )}
            </CardContent>
          </>
        )}

        <Separator />
        <div className="flex items-center justify-between px-5 py-3">
          <Button variant="ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>
            <ChevronLeft /> Back
          </Button>
          {step < STEPS.length - 1 && (
            <Button variant="secondary" onClick={() => setStep(step + 1)}>
              Next <ChevronRight />
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}

function OpenTab({ onRemake }: { onRemake: () => void }) {
  const [opened, setOpened] = useState(false);
  const [loading, setLoading] = useState(false);
  const [keySource, setKeySource] = useState("with-file");
  const b = DEMO_BUNDLE;

  const open = async (dropped?: string) => {
    const f = dropped ?? (await pickFile("Open a bundle", ["BIN", "bin"], "ALANTERN.BIN"));
    if (!f) return;
    setLoading(true);
    await sleep(700);
    setLoading(false);
    setOpened(true);
  };

  if (!opened)
    return (
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.4fr_1fr]">
        <DropZone icon={loading ? LoaderCircle : FileUp} title={loading ? "Reading…" : "Open ALANTERN.BIN"} hint="Drop a bundle here or click to choose. Anyone's bundle works, with its public key." onPick={open} />
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Public key</CardTitle>
              <CardDescription>Needed to check the signature.</CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <Select
              value={keySource}
              onValueChange={setKeySource}
              options={[
                { value: "with-file", label: "A .pub file next to the bundle", hint: "e.g. ALANTERN.pub" },
                { value: "trusted", label: "From my trusted keys", hint: "matched by key id" },
                { value: "embedded", label: "Inside the bundle", hint: "not in the format yet", disabled: true },
              ]}
            />
            <p className="mt-3 text-[12px] leading-relaxed text-muted-foreground">
              Bundles carry only the key id today. A later format version will carry its public key inside the file.
            </p>
          </CardContent>
        </Card>
      </div>
    );

  return (
    <div className="space-y-5 animate-in fade-in-0">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-4 border-b bg-gradient-to-r from-works/[0.08] to-transparent px-5 py-4">
          <div className="flex size-11 items-center justify-center rounded-xl border bg-card">
            <Package className="size-5 text-primary" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[16px] font-semibold">{b.file}</span>
              <Badge tone="works">
                <ShieldCheck /> Signature valid
              </Badge>
              <Badge tone="test">Untrusted key</Badge>
            </div>
            <div className="mt-0.5 text-[12.5px] text-muted-foreground">{b.size}</div>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => toast("Key added to trusted keys (demo)")}>
              <KeyRound /> Trust this key…
            </Button>
            <Button onClick={onRemake}>
              <Wand /> Remake as my own
            </Button>
          </div>
        </div>
        <div className="grid grid-cols-1 gap-x-8 px-5 py-3 md:grid-cols-2">
          <div>
            <Kv k="Bundle id" v={<HexId value={b.bundleId} glyph={false} />} />
            <Kv k="Sequence" v={b.sequence} mono />
            <Kv k="Made" v={b.made} />
          </div>
          <div>
            <Kv k="Key id" v={<HexId value={b.keyId} />} />
            <Kv k="Key from" v={b.keySource} />
            <Kv k="Write-set rows" v={b.writeSetRows} mono />
          </div>
        </div>
      </Card>

      <div>
        <SectionTitle>Warnings</SectionTitle>
        <div className="space-y-2">
          {b.warnings.map((w) => (
            <Note key={w.text} tone={w.level}>
              {w.text}
            </Note>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div>
          <SectionTitle>Cameras</SectionTitle>
          <Card>
            <div className="divide-y">
              {b.targets.map((t) => (
                <div key={t.build} className="flex items-center gap-3 px-4 py-2.5">
                  <div className="min-w-0 flex-1">
                    <div className="text-[13.5px] font-medium">
                      {t.model} · {t.firmware}
                    </div>
                    <div className="font-mono text-[11.5px] text-muted-foreground">{t.build}</div>
                  </div>
                  {t.known ? <Badge tone="works">In catalogue</Badge> : <Badge tone="unknown">Unknown firmware</Badge>}
                </div>
              ))}
            </div>
          </Card>
        </div>
        <div>
          <SectionTitle>Modules</SectionTitle>
          <Card>
            <div className="divide-y">
              {b.modules.map((m) => (
                <div key={m.name} className="flex items-center gap-3 px-4 py-2.5">
                  <div className="min-w-0 flex-1">
                    <div className="font-mono text-[13px]">
                      {m.name} <span className="text-muted-foreground">v{m.version}</span>
                    </div>
                    <div className="text-[11.5px] text-muted-foreground">
                      {m.kind} · {m.when === "session" ? "each start" : "each start and wake"} · {m.ops}
                    </div>
                  </div>
                  <Badge tone={m.cls === "code" ? "unknown" : "neutral"}>{m.cls}</Badge>
                  {!m.known && <Badge tone="unknown">Unknown</Badge>}
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>

      <Button variant="ghost" onClick={() => setOpened(false)}>
        <ChevronLeft /> Open another bundle
      </Button>
    </div>
  );
}

function CheckTab() {
  const [bodyId, setBodyId] = useState("a7iv");
  const [keyId, setKeyId] = useState(DEMO_KEYS[0].id);
  const [state, setState] = useState<"idle" | "running" | "done">("idle");
  const run = async () => {
    setState("running");
    await sleep(900);
    setState("done");
  };
  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_1fr]">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>What will the camera do with this card?</CardTitle>
            <CardDescription>Runs the loader's own check on this computer, exactly as the camera would at power-on.</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <Select ariaLabel="Camera" value={bodyId} onValueChange={setBodyId} options={BODIES.map((b) => ({ value: b.id, label: `${b.name} · ${b.firmware[0]}` }))} />
            <Select ariaLabel="Loader key" value={keyId} onValueChange={setKeyId} options={DEMO_KEYS.map((k) => ({ value: k.id, label: `Loader key: ${k.name}` }))} />
          </div>
          <Button onClick={run} disabled={state === "running"}>
            {state === "running" ? <LoaderCircle className="animate-spin" /> : <Stamp />}
            Check ALANTERN.BIN
          </Button>
          {state === "done" && (
            <div className="space-y-2 animate-in fade-in-0">
              <div className="flex items-center gap-3 rounded-lg border border-unknown/40 bg-unknown/[0.08] px-4 py-3">
                <CircleX className="size-5 text-unknown" />
                <div>
                  <div className="text-[13.5px] font-medium">“No file”: nothing applied, nothing removed</div>
                  <div className="text-[12.5px] text-muted-foreground">
                    <span className="font-mono">KEY</span> · Signed with a key this camera doesn't trust
                  </div>
                </div>
              </div>
              <p className="text-[12px] text-muted-foreground">Demo result. Sign with the key your loader was installed with, or install the loader with this key.</p>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <Accordion type="single" collapsible defaultValue="reasons" className="px-5">
          <AccordionItem value="reasons">
            <AccordionTrigger>Every reason a camera ignores a card ({NO_FILE_REASONS.length})</AccordionTrigger>
            <AccordionContent>
              <div className="grid max-h-72 grid-cols-1 gap-x-4 overflow-y-auto pr-1 sm:grid-cols-2">
                {NO_FILE_REASONS.map((r) => (
                  <div key={r.code} className="flex items-baseline gap-2 py-1">
                    <span className="w-[104px] shrink-0 font-mono text-[11px] text-foreground/70">{r.code}</span>
                    <span className="text-[12.5px]">{r.text}</span>
                  </div>
                ))}
              </div>
            </AccordionContent>
          </AccordionItem>
          <AccordionItem value="limits">
            <AccordionTrigger>Format limits</AccordionTrigger>
            <AccordionContent>
              {FORMAT_LIMITS.map(([k, v]) => (
                <Kv key={k} k={k} v={v} />
              ))}
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </Card>
    </div>
  );
}

export function BundlePage() {
  const { params } = useRoute();
  const wanted = params.get("tab");
  const [tab, setTab] = useState(wanted ?? "build");
  // A jump from the command palette lands on its tab even when this screen is already open.
  useEffect(() => {
    if (wanted) setTab(wanted);
  }, [wanted]);
  const [prefilled, setPrefilled] = useState(false);
  const preExt = params.get("ext") ?? undefined;

  return (
    <>
      <PageHeader
        icon={Package}
        title="Card bundle"
        description={
          <>
            Build <span className="font-mono text-[12.5px]">ALANTERN.BIN</span>, the signed file the start-up loader reads at each start. Open anyone's bundle to see what it does, check it like a camera would, or remake it as your own.
          </>
        }
      />
      <DemoBanner page="bundle" />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="mb-5">
          <TabsTrigger value="build">
            <Package /> Build
          </TabsTrigger>
          <TabsTrigger value="open">
            <FileUp /> Open a bundle
          </TabsTrigger>
          <TabsTrigger value="check">
            <Stamp /> Check like the camera
          </TabsTrigger>
        </TabsList>
        <TabsContent value="build">
          <BuildTab key={`${prefilled ? "remade" : "new"}:${preExt ?? ""}`} prefilled={prefilled} preExt={preExt} />
        </TabsContent>
        <TabsContent value="open">
          <OpenTab
            onRemake={() => {
              setPrefilled(true);
              setTab("build");
              toast("Loaded into Build", { description: "Known modules kept; lut_preview and firmware 7.00 dropped. Sign with your key." });
            }}
          />
        </TabsContent>
        <TabsContent value="check">
          <CheckTab />
        </TabsContent>
      </Tabs>
    </>
  );
}
