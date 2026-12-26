// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// "Why did the camera restart?": the sentences for what the core reads, the facts line of a report, and the saved file.
// The readings are what the core makes of the USB kits' sample logs (src-tauri/src/keptlog.rs, its tests).

import { beforeEach, describe, expect, it } from "vitest";
import { useReport } from "@/store/report";
import { restartForReport, useKeptlog } from "@/store/keptlog";
import { demoRestart } from "@/stubs/keptlog";
import { cleanLog, clearsLog, type Crash, logFile, restartAnswer, restartFacts, type RestartReading } from "./keptlog";
import type { ReportSource } from "./report";

const STOP: Crash = { task: "CAM_VD_SEQUENCE", cause: "data abort", pc: "0x00432342", lr: "0x00432335", ownStop: true, seconds: 100, frameRate: 59.9 };
const OTHER: Crash = { task: "OTHER_TASK", cause: "prefetch abort", pc: "0x00123456", lr: "0x00123400", ownStop: false, seconds: null, frameRate: null };
const AT = new Date(2026, 11, 25, 9, 5, 7);

const reading = (r: Partial<RestartReading> = {}): RestartReading => ({
  model: "ILCE-7RM5",
  firmware: "4.00",
  kept: true,
  restarts: 0,
  afterCrash: 0,
  newestAfterCrash: false,
  openCrash: false,
  crashes: [],
  overwritten: false,
  switchClearsLog: null,
  text: "Initialize kprint log @ 0x000E0000\n",
  ...r,
});
const said = (r: Partial<RestartReading>) => {
  const a = restartAnswer(reading(r));
  return { ...a, all: [a.title, ...a.lines].join(" ") };
};
/** After so many starts and crashes, with a start behind the newest crash. */
const crashed = (restarts: number, crashes: Crash[]) => ({ restarts, afterCrash: crashes.length, newestAfterCrash: true, crashes });

/** Every shape a reading can have, on a camera where the power switch clears the log and on one where nobody has looked. */
const SHAPES: Partial<RestartReading>[] = [
  { kept: false },
  {},
  { overwritten: true },
  crashed(1, [STOP]),
  crashed(2, [OTHER, STOP]),
  crashed(1, [OTHER]),
  crashed(1, [{ task: null, cause: null, pc: null, lr: null, ownStop: false, seconds: null, frameRate: null }]),
  { ...crashed(3, [STOP, STOP]) },
  { ...crashed(4, [STOP]), overwritten: true },
  { restarts: 1 },
  { restarts: 3 },
  { restarts: 1, overwritten: true },
  { restarts: 2, afterCrash: 1, crashes: [STOP] },
  { openCrash: true, crashes: [STOP] },
  { restarts: 1, openCrash: true, crashes: [OTHER] },
].flatMap((s) => [s, { ...s, switchClearsLog: true }]);

describe("the answer", () => {
  it("says that nothing restarted, and since when", () => {
    const a = said({});
    expect(a.tone).toBe("ok");
    expect(a.title).toBe("The camera has not restarted since its log was last cleared.");
    expect(a.lines).toEqual(["Taking the battery out clears this log, and switching the camera off can. A restart before that is not in it any more."]);
    expect(said({ switchClearsLog: true }).lines[0]).toMatch(/^Switching the camera off clears this log, and so does taking the battery out\./);
  });

  it("does not say so of a log whose oldest part is gone", () => {
    const a = said({ overwritten: true });
    expect(a.title).toBe("The log shows no restart.");
    expect(a.tone).toBe("info");
    expect(a.all).toMatch(/oldest part is gone/);
  });

  it("names the camera's own stop, what it means and when it came", () => {
    const a = said(crashed(1, [STOP]));
    expect(a.tone).toBe("warn");
    expect(a.title).toBe("The camera restarted by itself.");
    expect(a.lines[0]).toBe("That is the camera's own stop: 11 frames did not finish, so it restarts itself on purpose.");
    expect(a.lines[1]).toBe("It came 100 seconds after the image processor had started. Until then the picture ran at 59.9 frames a second on average.");
    expect(a.crash).toBe(STOP);
    // no time in the record: no word about one
    expect(said(crashed(1, [{ ...STOP, seconds: null, frameRate: null }])).all).not.toMatch(/seconds after|frames a second/);
  });

  it("names the task and the cause of any other crash, and claims no reason", () => {
    const a = said(crashed(1, [OTHER]));
    expect(a.lines[0]).toBe("It crashed in its task OTHER_TASK (prefetch abort).");
    expect(a.all).not.toMatch(/own stop|on purpose/);
    expect(said(crashed(1, [{ ...OTHER, task: null, cause: null }])).lines[0]).toBe("The record of the crash does not name the task.");
  });

  it("counts the restarts, and which of them came after a crash", () => {
    const all = said(crashed(2, [OTHER, STOP]));
    expect(all.title).toBe("The camera restarted by itself 2 times.");
    expect(all.crash, "the newest record").toBe(STOP);
    const some = said(crashed(3, [STOP, STOP]));
    expect(some.title).toBe("The camera restarted by itself.");
    expect(some.lines[0]).toBe("Its log shows 3 restarts since it was last cleared, 2 of them after a crash, the newest included.");
    expect(said({ ...crashed(2, [OTHER, STOP]), overwritten: true }).title).toBe("The camera restarted by itself at least 2 times.");
  });

  it("never says 'by itself' of a restart without a crash record", () => {
    for (const restarts of [1, 3]) {
      const a = said({ restarts });
      expect(a.tone).toBe("info");
      expect(a.all).not.toMatch(/by itself/);
      expect(a.lines[0]).toMatch(/^Either it was switched off and on, or it restarted without leaving a record of why/);
      // where the power switch clears the log, it was not the switch
      expect(said({ restarts, switchClearsLog: true }).lines[0]).toMatch(/clears the log, so that was not it/);
    }
    const newest = said({ restarts: 2, afterCrash: 1, crashes: [STOP] });
    expect(newest.title).toBe("The newest restart left no record of a crash.");
    expect(newest.all).toMatch(/2 restarts since it was last cleared, 1 of them after a crash\. The newest of those crashes: That is the camera's own stop/);
  });

  it("says when the log ends with a crash, which is no restart yet", () => {
    const a = said({ openCrash: true, crashes: [STOP] });
    expect(a.title).toBe("The log ends with a crash.");
    expect(a.all).toMatch(/has not started again since/);
    expect(a.all).not.toMatch(/restarted by itself|Its log shows/);
    expect(said({ restarts: 1, openCrash: true, crashes: [OTHER] }).all).toMatch(/Its log shows 1 restart since it was last cleared\./);
  });

  it("says what to do next time when there is no log to read", () => {
    const a = said({ kept: false });
    expect(a.tone).toBe("info");
    expect(a.title).toBe("There is no such log on the camera right now.");
    expect(a.all).toMatch(/read it before you switch the camera off and leave the battery in until you have/);
    expect(a.crash).toBeNull();
  });

  it("tells nobody to clear a log that has not been read, and is made of whole sentences", () => {
    for (const s of SHAPES) {
      const a = said(s);
      const where = JSON.stringify(s);
      expect(a.title, where).toMatch(/^[A-Z].*\.$/);
      for (const l of a.lines) expect(l, where).toMatch(/^[A-Z][^\n]*[.:]$/);
      expect(a.lines.at(-1), where).toMatch(/\.$/);
      expect(new Set(a.lines).size, where).toBe(a.lines.length);
      // The battery is taken out only for a fresh start, and only with the word that the log has been read.
      if (/take the battery out/i.test(a.all)) expect(a.all, where).toMatch(/battery out for 10 seconds[^.]*: this log has been read, so nothing is lost\./);
      if (s.kept === false) expect(a.all).not.toMatch(/10 seconds/);
      expect(a.all, where).not.toMatch(/undefined|null|NaN|cold boot/);
    }
    expect(clearsLog(null)).not.toBe(clearsLog(true));
  });
});

describe("the facts in a report", () => {
  const cam = { model: "ILCE-7RM5", name: "A7R V", firmware: "4.00", video: "ntsc", identity: "read" } as const;
  const source = (s: Partial<ReportSource> = {}): ReportSource => ({ kind: "problem", note: "It restarted.", camera: cam, demo: false, ...s });
  beforeEach(() => useKeptlog.setState({ last: null }));

  it("are the counts, the task, the cause and the addresses in one line, with the camera and the time", () => {
    expect(restartFacts(reading(crashed(2, [OTHER, STOP])), AT)).toBe(
      "The camera's own log (read 2026-12-25 09:05:07, ILCE-7RM5 4.00): 2 restarts since the log was last cleared, 2 of them after a crash; the newest came after a crash; newest crash: task CAM_VD_SEQUENCE, cause data abort, pc 0x00432342, lr 0x00432335, the camera's own stop (11 frames did not finish), 100 s after the image processor's start, 59.9 frames a second on average.",
    );
    expect(restartFacts(reading(), AT)).toMatch(/: no restart since the log was last cleared\.$/);
    expect(restartFacts(reading({ kept: false }), AT)).toMatch(/: no log is kept there\.$/);
    for (const s of SHAPES) {
      const line = restartFacts(reading(s), AT);
      expect(line).not.toMatch(/\n|kprint|undefined|null/);
      expect(line.length).toBeLessThan(500);
    }
  });

  it("go into a report made in this session, for the same camera only, whichever screen opens it", () => {
    expect(restartForReport(source())).toBeUndefined();
    useKeptlog.getState().keep(reading(crashed(1, [STOP])), false, AT);
    expect(restartForReport(source())).toBe(restartFacts(reading(crashed(1, [STOP])), AT));
    expect(restartForReport(source({ camera: undefined })), "the line names its camera itself").toMatch(/ILCE-7RM5 4\.00/);
    expect(restartForReport(source({ camera: { ...cam, model: "ILCE-1" } }))).toBeUndefined();
    expect(restartForReport(source({ camera: { ...cam, firmware: "3.00" } }))).toBeUndefined();
    expect(restartForReport(source({ demo: true }))).toBeUndefined();
    useReport.getState().open(source());
    expect(useReport.getState().source?.restart).toMatch(/task CAM_VD_SEQUENCE/);
    useReport.getState().close();
  });

  it("never come from a browser preview's made-up reading", () => {
    const demo = demoRestart("ILCE-7RM5", "4.00").restart;
    expect(demo).toBeTruthy();
    if (demo) useKeptlog.getState().keep(demo, true);
    expect(restartForReport(source())).toBeUndefined();
  });
});

describe("the saved log", () => {
  it("loses every serial number, whichever way it is written, and keys, addresses and folders", () => {
    const { text, removed } = cleanLog(
      [
        "Serial No.             = 01020304h",
        "Monitor Serial Number : AB CD 12",
        "serial: 3456789",
        "MAC 00:11:22:33:44:55",
        `block ${"0123456789abcdef".repeat(8)}`,
        "at C:\\Users\\jane\\x",
        "vsync 60000",
      ].join("\r\n"),
    );
    expect(text).not.toMatch(/01020304|AB CD 12|3456789|00:11:22|0123456789abcdef|jane|\r/);
    expect(text).toMatch(/Serial No\. {13}= \[serial removed\]\nMonitor Serial Number : \[serial removed\]\nserial: \[serial removed\]/);
    expect(text).toMatch(/vsync 60000$/);
    expect(removed).toEqual({ serials: 3, macs: 1, folders: 1, hex: 1, words: 0 });
    // once cleaned, nothing more comes out
    expect(cleanLog(text)).toEqual({ text, removed: cleanLog("").removed });
  });

  it("keeps a crash record whole, and turns what no text file should hold into dots", () => {
    const record =
      "[register dump]\nr0: 0x00000000  r1: 0x11111111  r2: 0x00000003  r3: 0x00000008\nip: 0x33333333  sp: 0x02000000  lr: 0x00432335  pc: 0x00432342\n\n[stack dump]\n0x02000000: 0x11111111 0x22222222 0x33333333 0x44444444\n\nRunning Task: CAM_VD_SEQUENCE (tid:0x00000001)\ncause: 4(data abort)\n";
    expect(cleanLog(record).text).toBe(record);
    expect(cleanLog("a\u0000b\u001b[31mc\u0085d\u00e9\te").text).toBe("a·b·[31mc·d\u00e9\te");
  });

  it("starts with whose log it is, what it says and what was taken out", () => {
    const file = logFile(reading({ ...crashed(1, [STOP]), text: "a line\nSerial No. = 01020304h\n" }), AT, "A7R V", false);
    expect(file.name).toBe("ArcaneLantern-camera-log-ILCE-7RM5-2026-12-25.txt");
    const [head, log] = file.text.split("---------------- the log, oldest first ----------------\n");
    expect(head).toMatch(/Camera: A7R V \(ILCE-7RM5\), firmware 4\.00\nRead: 2026-12-25 09:05:07\n/);
    expect(head).toMatch(/The camera restarted by itself\./);
    expect(head).toMatch(/1 serial number/);
    expect(head).toMatch(/sent nowhere/);
    expect(log).toBe("a line\nSerial No. = [serial removed]\n\n");
    expect(file.text).not.toMatch(/\r|DEMO/);
    // one saved from a browser preview can not pass for a camera's
    const demo = logFile(reading(crashed(1, [STOP])), AT, "A7R V", true);
    expect(demo.text).toMatch(/^DEMO: made up in a browser preview\. Nothing was read from a camera\.\n/);
    expect(demo.name).toMatch(/-demo-log-/);
  });
});
