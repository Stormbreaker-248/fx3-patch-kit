// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// "Why did the camera restart?": what the log that the camera's image processor keeps over a restart says, in plain
// sentences. The core reads the log and understands it (src-tauri/src/keptlog.rs); here its answer is put into words for
// the screen, for a report (the facts, never the log) and for the file the person saves.
//
// The words follow the USB kits' own ("WHAT THIS SAYS"). A sentence says only what the log shows: "by itself" needs a
// crash record right before the start, and a start without one may have been the power switch, unless that clears the log.

import { VERSION } from "@/build";
import { PRODUCT_NAME } from "@/lib/edition";
import { clean, type Removed, removedText } from "@/lib/report";

export const RESTART_TITLE = "Why did the camera restart?";

/**
 * The cameras (Sony's model names) on which this reading has run and a person's report shows it. The maintainers add one
 * here; until then the screen says that it has been checked in an emulator only.
 */
export const RAN_ON: readonly string[] = [];

/** One crash record of the log (src-tauri/src/keptlog.rs Crash). */
export interface Crash {
  task: string | null;
  cause: string | null;
  /** Where the image processor was, and where it had come from. */
  pc: string | null;
  lr: string | null;
  /** The camera's own stop: eleven frames did not finish, so it restarts itself on purpose. */
  ownStop: boolean;
  /** Its own stop, when the record holds it: seconds since the image processor had started, and the average frame rate. */
  seconds: number | null;
  frameRate: number | null;
}

/** What the log says (src-tauri/src/keptlog.rs Reading). */
export interface RestartReading {
  /** The camera it was read on, by its own version file. */
  model: string;
  firmware: string;
  /** The image processor keeps a log there. When false the rest says nothing. */
  kept: boolean;
  /** How often it has started again since the log was last cleared, and how many of these came right after a crash. */
  restarts: number;
  afterCrash: number;
  newestAfterCrash: boolean;
  /** The log ends with a crash: no start stands behind it. */
  openCrash: boolean;
  /** The crash records, oldest first. */
  crashes: Crash[];
  /** The log ran full: its oldest part is gone, so the numbers are the least there were. */
  overwritten: boolean;
  /** The power switch was seen to clear the log on this camera; null: nobody has looked. */
  switchClearsLog: boolean | null;
  /** The log itself, for the person's own "Save the log" only. */
  text: string;
}

export interface RestartAnswer {
  tone: "ok" | "warn" | "info";
  title: string;
  lines: string[];
  /** The newest crash record, for its details. */
  crash: Crash | null;
}

/** What clears the log, on a camera where that is known and on one where it is not. */
export const clearsLog = (switchClears: boolean | null) =>
  switchClears ? "Switching the camera off clears this log, and so does taking the battery out." : "Taking the battery out clears this log, and switching the camera off can.";

const restarts = (n: number, least: boolean) => `${least ? "at least " : ""}${n} restart${n === 1 ? "" : "s"}`;

const AFTERWARDS =
  "What was applied over USB before a restart may be gone, in whole or in part. Before you apply anything again, take the battery out for 10 seconds: this log has been read, so nothing is lost.";

/** A crash in plain words. */
function crashLines(c: Crash): string[] {
  if (!c.ownStop) return [c.task ? `It crashed in its task ${c.task}${c.cause ? ` (${c.cause})` : ""}.` : "The record of the crash does not name the task."];
  const own = "That is the camera's own stop: 11 frames did not finish, so it restarts itself on purpose.";
  if (c.seconds === null || c.frameRate === null) return [own];
  return [own, `It came ${c.seconds} seconds after the image processor had started. Until then the picture ran at ${c.frameRate} frames a second on average.`];
}

/** The answer to "Why did the camera restart?". */
export function restartAnswer(r: RestartReading): RestartAnswer {
  const clears = clearsLog(r.switchClearsLog);
  const crash = r.crashes.at(-1) ?? null;
  if (!r.kept)
    return {
      tone: "info",
      title: "There is no such log on the camera right now.",
      lines: [
        "Its image processor keeps one while the camera is on, but what stands in that place now is not one. So this cannot say whether the camera restarted.",
        `Next time, read it before you switch the camera off and leave the battery in until you have. ${clears}`,
      ],
      crash: null,
    };
  const cut = r.overwritten ? ["The log has run full, so its oldest part is gone."] : [];
  const counted = `Its log shows ${restarts(r.restarts, r.overwritten)} since it was last cleared`;
  if (r.openCrash && crash)
    return {
      tone: "warn",
      title: "The log ends with a crash.",
      lines: [
        ...crashLines(crash),
        "The image processor has not started again since. Take the battery out for 10 seconds to start it afresh: this log has been read, so nothing is lost.",
        ...(r.restarts ? [`${counted}.`] : []),
        ...cut,
      ],
      crash,
    };
  if (!r.restarts)
    return r.overwritten
      ? { tone: "info", title: "The log shows no restart.", lines: [`${cut[0]} A restart in that part is not in it any more.`, clears], crash }
      : { tone: "ok", title: "The camera has not restarted since its log was last cleared.", lines: [`${clears} A restart before that is not in it any more.`], crash };
  const all = r.afterCrash === r.restarts;
  const of = `${r.afterCrash} of them after a crash`;
  if (r.newestAfterCrash && crash)
    return {
      tone: "warn",
      title: all && r.restarts > 1 ? `The camera restarted by itself ${r.overwritten ? "at least " : ""}${r.restarts} times.` : "The camera restarted by itself.",
      lines: [...(all ? (r.restarts > 1 ? ["That is since its log was last cleared. The newest time:"] : []) : [`${counted}, ${of}, the newest included.`]), ...crashLines(crash), ...cut, AFTERWARDS],
      crash,
    };
  // Where the power switch clears the log, a start that found the log was no switching on.
  const why = r.switchClearsLog
    ? "Switching this camera off and on clears the log, so that was not it: it restarted without leaving a record of why."
    : "Either it was switched off and on, or it restarted without leaving a record of why. The log cannot tell the two apart.";
  if (!r.afterCrash)
    return { tone: "info", title: r.restarts === 1 && !r.overwritten ? "The camera started again, but its log holds no crash." : `The camera started again ${r.overwritten ? "at least " : ""}${r.restarts} times, but its log holds no crash.`, lines: [why, ...cut, AFTERWARDS], crash };
  return {
    tone: "info",
    title: "The newest restart left no record of a crash.",
    lines: [why, `${counted}, ${of}.${crash ? " The newest of those crashes:" : ""}`, ...(crash ? crashLines(crash) : []), ...cut, AFTERWARDS],
    crash,
  };
}

const two = (n: number) => String(n).padStart(2, "0");
/** A moment by the computer's clock, as the run's log writes its times. */
export const stamp = (at: Date) => `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())} ${two(at.getHours())}:${two(at.getMinutes())}:${two(at.getSeconds())}`;

/** The facts in one line, for a report and the run's log: counts, task, cause and addresses, never the log. */
export function restartFacts(r: RestartReading, at: Date): string {
  const parts: string[] = [];
  if (!r.kept) parts.push("no log is kept there");
  else {
    parts.push(
      r.restarts
        ? `${restarts(r.restarts, r.overwritten)} since the log was last cleared, ${r.afterCrash} of them after a crash; the newest ${r.newestAfterCrash ? "came after a crash" : "left no crash record"}`
        : r.overwritten
          ? "no restart in what is left of the log"
          : "no restart since the log was last cleared",
    );
    if (r.openCrash) parts.push("the log ends with a crash, with no start after it");
    const c = r.crashes.at(-1);
    if (c) {
      const time = c.seconds !== null && c.frameRate !== null ? `, ${c.seconds} s after the image processor's start, ${c.frameRate} frames a second on average` : "";
      parts.push(`newest crash: task ${c.task ?? "?"}, cause ${c.cause ?? "?"}, pc ${c.pc ?? "?"}, lr ${c.lr ?? "?"}${c.ownStop ? ", the camera's own stop (11 frames did not finish)" : ""}${time}`);
    }
    if (r.overwritten) parts.push("the log has run full: its oldest part is gone");
  }
  return `The camera's own log (read ${stamp(at)}, ${r.model} ${r.firmware}): ${parts.join("; ")}.`;
}

// The two lines in the camera's own program that print a serial number, a connected monitor's, write it in ways of their
// own ("Serial No.             = 01020304h"). The report's cleaning, which the catalogue's tool shares, does not know them.
const RE_SERIAL_LINE = /(serial[^\n:=]{0,24}[:=][ \t]*)(?!\[serial removed\])(\S[^\n]*)/gi;

/** The log as a plain text file can hold it, with what could name the person or a device taken out. */
export function cleanLog(text: string): { text: string; removed: Removed } {
  const plain = Array.from(text.replace(/\r\n?/g, "\n"), (c) => (c === "\n" || c === "\t" || (c >= " " && c <= "~") || c >= "\u00a0" ? c : "·")).join("");
  let serials = 0;
  const masked = plain.replace(RE_SERIAL_LINE, (_m, lead: string) => (serials++, `${lead}[serial removed]`));
  const out = clean(masked);
  return { text: out.text, removed: { ...out.removed, serials: out.removed.serials + serials } };
}

/** The file the person saves: whose log it is, what it says, what was taken out, then the log. A demo's says that it is one. */
export function logFile(r: RestartReading, at: Date, name: string, demo: boolean): { name: string; text: string } {
  const log = cleanLog(r.text);
  const a = restartAnswer(r);
  const text = [
    ...(demo ? ["DEMO: made up in a browser preview. Nothing was read from a camera.", ""] : []),
    `${PRODUCT_NAME} ${VERSION}: the log that the camera's image processor kept`,
    `Camera: ${name} (${r.model}), firmware ${r.firmware}`,
    `Read: ${stamp(at)}`,
    "",
    a.title,
    ...a.lines,
    restartFacts(r, at),
    "",
    `${removedText(log.removed)} This file was saved on this computer and sent nowhere. The log is the camera's own technical text: read it before you give it to anyone.`,
    "",
    "---------------- the log, oldest first ----------------",
    log.text,
    "",
  ].join("\n");
  return { name: `ArcaneLantern-${demo ? "demo" : "camera"}-log-${r.model}-${stamp(at).slice(0, 10)}.txt`, text };
}
