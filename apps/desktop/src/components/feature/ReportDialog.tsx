// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The report window: the person says what they saw, reads the exact text, and sends it themself. "Open on GitHub" opens
// a filled-in issue form in their own browser, where they sign in and submit; the app sends nothing and holds no
// GitHub login. Shown once, by the app shell; any screen opens it through the report store.

import { useEffect, useMemo, useState } from "react";
import { Copy, Download, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/controls";
import { Segmented } from "@/components/ui/navigation";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/overlays";
import { Note } from "@/components/shell/bits";
import { baseName, openExternal, saveText } from "@/lib/api";
import { buildReport, type ReportKind, removedText, type TestResult } from "@/lib/report";
import { useApp } from "@/store/app";
import { useReport } from "@/store/report";

const KINDS = [
  { value: "test", label: "Test result" },
  { value: "problem", label: "Problem" },
  { value: "idea", label: "Idea" },
];
const RESULTS = [
  { value: "works", label: "Works" },
  { value: "partly", label: "Partly works" },
  { value: "fails", label: "Doesn't work" },
];
const ASK: Record<ReportKind, { label: string; hint: string }> = {
  test: { label: "What did you see?", hint: "For example: the menu item is there, a 4K clip recorded and plays back, the picture is clean." },
  problem: { label: "What went wrong?", hint: "What you did, what you expected, and what the camera or the app did instead." },
  idea: { label: "Your idea", hint: "What you would like the app or a camera to do." },
};

export function ReportHost() {
  const source = useReport((s) => s.source);
  const close = useReport((s) => s.close);
  const os = useApp((s) => s.appInfo?.os);
  const [kind, setKind] = useState<ReportKind>("test");
  const [result, setResult] = useState<TestResult>("works");
  const [note, setNote] = useState("");
  const [choice, setChoice] = useState("");

  useEffect(() => {
    if (!source) return;
    setKind(source.kind);
    setResult(source.result ?? "works");
    setNote(source.note);
    setChoice(source.choice ?? "");
  }, [source]);

  const report = useMemo(
    () =>
      source
        ? buildReport({ ...source, kind, result: kind === "test" ? result : undefined, note, choice: choice.trim() || undefined, os: source.os ?? os })
        : null,
    [source, kind, result, note, choice, os],
  );

  if (!source || !report) return <Dialog open={false} />;

  const demoTest = source.demo && kind === "test" && !!source.run;
  const noTest = kind === "test" && !source.camera;
  // Without a run behind it, a test result asks what was applied.
  const askChoice = kind === "test" && !source.run;
  const canOpen = note.trim().length > 0 && !demoTest && !noTest && !(askChoice && !choice.trim());

  // The words the app put in the box are a test's "what I saw". A problem or an idea is the person's own to say, so the
  // box is emptied when it still holds only the app's words, and they come back with a test.
  const switchKind = (k: ReportKind) => {
    if (source.kind === "test" && source.note) {
      if (k !== "test" && note === source.note) setNote("");
      if (k === "test" && !note.trim()) setNote(source.note);
    }
    setKind(k);
  };
  const demoProblem = source.demo && kind === "problem" && !!source.run;

  const copy = async (text: string, what: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast(what);
      return true;
    } catch {
      toast.error("Could not reach the clipboard", { description: "Use Save as file instead." });
      return false;
    }
  };

  const openOnGitHub = async () => {
    if (!report.complete && !(await copy(report.full, "The whole report is on your clipboard: paste it into the form's report box."))) return;
    await openExternal(report.url);
    close();
  };

  const save = async () => {
    const day = new Date().toISOString().slice(0, 10);
    try {
      const p = await saveText("Save the report", `ArcaneLantern-${kind}-${day}.md`, ["md", "txt"], report.text);
      if (p) toast("Report saved", { description: baseName(p) });
    } catch (e) {
      toast.error("Could not save the report", { description: String(e) });
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && close()}>
      <DialogContent className="w-[min(680px,calc(100vw-48px))] gap-4">
        <DialogHeader>
          <DialogTitle>Send a report</DialogTitle>
          <DialogDescription>
            You read it all before it goes anywhere. The app sends nothing itself: you submit it on GitHub in your own browser, or copy or save it.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center gap-3">
          <Segmented value={kind} onValueChange={(v) => v && switchKind(v as ReportKind)} options={KINDS} />
          {kind === "test" && <Segmented value={result} onValueChange={(v) => v && setResult(v as TestResult)} options={RESULTS} />}
        </div>

        {demoTest && (
          <Note tone="warn" title="This was a demo run">
            Nothing was sent to a camera, so it can't count as a test. You can still copy or save it, or report it as a problem with the app.
          </Note>
        )}
        {demoProblem && (
          <Note tone="warn" title="This was a demo run">
            Nothing was sent to a camera, so there is nothing of a camera to report. Send this only if the app itself went wrong, and say what you did and what you saw.
          </Note>
        )}
        {noTest && <Note tone="warn">Pick your camera on the Camera screen first: a test result needs the camera and its firmware.</Note>}

        {askChoice && (
          <div className="space-y-1.5">
            <Label htmlFor="report-choice">What did you apply?</Label>
            <Input id="report-choice" value={choice} onChange={(e) => setChoice(e.target.value)} placeholder="For example: 4K open gate with the De-Squeeze menu, from the A7 IV kit 2.2" />
          </div>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="report-note">{ASK[kind].label}</Label>
          <textarea
            id="report-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={ASK[kind].hint}
            rows={4}
            className="w-full min-w-0 resize-y rounded-md border border-input bg-background/60 px-3 py-2 text-sm outline-none transition-[border,box-shadow] placeholder:text-muted-foreground/70 focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/30"
          />
        </div>

        <div className="min-w-0 space-y-1.5">
          <div className="flex items-baseline justify-between gap-3 text-[12px] text-muted-foreground">
            <span className="font-medium text-foreground/90">What will be sent</span>
            <span>{removedText(report.removed)}</span>
          </div>
          <section aria-label="The report, exactly as it will be sent">
            <pre className="selectable max-h-56 overflow-auto rounded-lg border bg-background/70 px-3 py-2 font-mono text-[11.5px] leading-[1.55] whitespace-pre-wrap break-words text-foreground/85">
              {report.text}
            </pre>
          </section>
          {!report.complete && (
            <p className="text-[12px] text-muted-foreground">
              The log is too long for a link. Open on GitHub copies the whole report to your clipboard first, so you can paste it into the form.
            </p>
          )}
        </div>

        <DialogFooter className="flex-wrap gap-2 sm:justify-between">
          <span className="self-center text-[12px] text-muted-foreground">Nothing is sent by the app.</span>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => void copy(report.text, "Report copied")}>
              <Copy /> Copy
            </Button>
            <Button variant="outline" onClick={() => void save()}>
              <Download /> Save as file
            </Button>
            <Button
              disabled={!canOpen}
              title={
                canOpen
                  ? "Opens a filled-in GitHub issue form in your browser"
                  : demoTest
                    ? "A demo run can't count as a test"
                    : noTest
                      ? "Pick your camera first"
                      : askChoice && !choice.trim()
                        ? "Say what you applied first"
                        : "Write what you saw first"
              }
              onClick={() => void openOnGitHub()}
            >
              <ExternalLink /> Open on GitHub
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
