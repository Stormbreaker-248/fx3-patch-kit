// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// "Why did the camera restart?": reads the log the camera's image processor keeps over a restart (read-only, over USB) and
// says in plain sentences whether the camera restarted by itself, and why (lib/keptlog.ts). The log itself goes nowhere but
// into a file the person saves.

import { Download, History, MessageSquareText } from "lucide-react";
import { toast } from "sonner";
import { Kv, Note, StatusBadge, Term } from "@/components/shell/bits";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { baseName, inTauri, saveText, startLoaderJob } from "@/lib/api";
import { BODIES } from "@/lib/bodies";
import { clearsLog, logFile, RAN_ON, restartAnswer, RESTART_TITLE } from "@/lib/keptlog";
import { type KeptReading, useKeptlog } from "@/store/keptlog";
import { openFeedback } from "@/store/report";
import { demoRestart } from "@/stubs/keptlog";
import type { Body } from "@/stubs/types";

const nameOf = (model: string) => BODIES.find((b) => b.model === model)?.name ?? model;

/** The card's id on its screen, for a line further up that leads to it. */
export const RESTART_CARD = "why-restart";

/**
 * `can`: this camera and firmware is one it was checked for (the bodies with a start-up loader). `cannot`: what stands in
 * the way when it is something else, such as no camera chosen yet.
 */
export function RestartCard({ body, firmware, can, cannot, className }: { body: Body; firmware: string; can: boolean; cannot?: string; className?: string }) {
  const app = inTauri();
  const last = useKeptlog((s) => s.last);
  const keep = useKeptlog((s) => s.keep);
  // The answer stays on screen when another camera is chosen, and then says whose it is.
  const other = !!last && (last.reading.model !== body.model || last.reading.firmware !== firmware);

  const read = () =>
    startLoaderJob(
      { job: "restart", model: body.model, firmware },
      { title: RESTART_TITLE, demo: demoRestart(body.model, firmware), onOutcome: (o) => o.restart && keep(o.restart, !app) },
    );

  return (
    <Card id={RESTART_CARD} className={className}>
      <CardHeader className="flex-wrap justify-between">
        <div className="min-w-0 flex-1 basis-80 space-y-1">
          <CardTitle className="flex flex-wrap items-center gap-2">
            {RESTART_TITLE} {can && <StatusBadge status={RAN_ON.includes(body.model) ? "works" : "emulated"} />}
          </CardTitle>
          <CardDescription>
            The camera's <Term id="image-processor">image processor</Term> keeps a log that outlives a restart. This reads it over USB and says whether the camera restarted by itself, and
            why. It changes nothing on the camera.
          </CardDescription>
        </div>
        <Button variant="outline" disabled={!can} onClick={read}>
          <History /> {last && !other ? "Read the log again" : "Read the log"}
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {!can ? (
          <p className="text-[12.5px] text-muted-foreground">
            {cannot ?? `This has not been checked for the ${body.name} on firmware ${firmware}, so the app does not read it there.`}
          </p>
        ) : (
          (!last || other) && (
            <Note title="Read it first">
              After a restart, read the log before you switch the camera off, and leave the battery in until you have. {clearsLog(null)}
            </Note>
          )
        )}
        {last && <Answer last={last} other={other} />}
      </CardContent>
    </Card>
  );
}

/** What the last reading of this session says. `other`: it was read from another camera than the one chosen now. */
function Answer({ last, other }: { last: KeptReading; other: boolean }) {
  const { reading, at, demo } = last;
  const a = restartAnswer(reading);
  const name = nameOf(reading.model);

  const save = async () => {
    const file = logFile(reading, at, name, demo);
    try {
      const p = await saveText("Save the log", file.name, ["txt"], file.text);
      if (p) toast("Log saved", { description: `${baseName(p)}. Read it before you give it to anyone.` });
    } catch (e) {
      toast.error("Could not save the log", { description: String(e) });
    }
  };

  return (
    <div className="space-y-3" role="status">
      <Note tone={a.tone} title={a.title}>
        {a.lines.map((l) => (
          <p key={l} className="mt-1 first:mt-0">
            {l}
          </p>
        ))}
      </Note>
      {a.crash && (
        <div className="divide-y rounded-lg border px-3.5">
          <Kv k="Newest crash, in the task" v={a.crash.task ?? "not named"} mono />
          <Kv k="Cause" v={a.crash.cause ?? "not named"} mono />
          <Kv k="It stopped at (pc)" v={a.crash.pc ?? "not in the record"} mono />
          <Kv k="It came from (lr)" v={a.crash.lr ?? "not in the record"} mono />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {reading.text && (
          <Button size="sm" variant="outline" onClick={() => void save()}>
            <Download /> Save the log…
          </Button>
        )}
        {!demo && reading.restarts > 0 && (
          <Button size="sm" variant="outline" onClick={() => openFeedback("problem")}>
            <MessageSquareText /> Report it
          </Button>
        )}
        <p className="min-w-0 flex-1 basis-72 text-[12px] text-muted-foreground">
          {demo ? "A demo: nothing was read from a camera. " : `Read from the ${name}, firmware ${reading.firmware}, at ${at.toTimeString().slice(0, 5)}. `}
          {other && "That is not the camera chosen now. "}
          {!demo && "A report you make now carries these facts, never the log. "}
          The log is saved only when you save it, with serial numbers taken out.
        </p>
      </div>
    </div>
  );
}
