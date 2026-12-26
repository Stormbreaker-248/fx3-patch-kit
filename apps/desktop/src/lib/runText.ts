// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Plain words for how a run ended: what happened, and the one thing to do next. The technical log stays one click away.

import type { RunMode } from "@/stubs/runs";
import type { RunCode } from "@/stubs/types";

export interface RunOutcomeText {
  tone: "ok" | "neutral" | "problem";
  title: string;
  what: string;
  /** The one thing to do next; absent when there is nothing to do. */
  next?: string;
}

/** What to do about a camera between its USB modes; the run window, the Camera screen and Troubleshooting all say it. */
export const BETWEEN_WAIT =
  "Wait: it usually comes back to Mass Storage by itself within 3 minutes. If it hasn't, unplug the USB cable and plug it in again";

/** "Why did the camera restart?": what it reads must still be there at the next try. */
const KEEP_THE_LOG = "Try again. Until the log has been read, do not switch the camera off, and leave the battery in: both can clear it.";

const onCamera = (mode: RunMode) => mode === "apply" || mode === "try" || mode === "install" || mode === "remove" || mode === "verify" || mode === "read-log";

export function runOutcomeText({
  code,
  mode,
  message,
  done = 0,
  failedAt,
  total,
}: {
  code: RunCode;
  mode: RunMode;
  message: string;
  done?: number;
  failedAt?: number;
  total: number;
}): RunOutcomeText {
  // Reading the image processor's log changes nothing, and the cold boot advised below would clear that log.
  if (mode === "read-log" && (code === "STEP_REFUSED" || (code === "STOPPED" && message && message !== "Stopped")))
    return { tone: "problem", title: "The log was not read", what: message ? message.charAt(0).toUpperCase() + message.slice(1) : "Nothing was changed.", next: KEEP_THE_LOG };
  switch (code) {
    case "OK":
      return {
        tone: "ok",
        title: "Finished",
        what: message,
        next:
          mode === "apply"
            ? "Unplug the cable, then turn the dial to movie. To undo everything: battery out for 10 seconds."
            : mode === "try"
              ? "Leave the camera on. In a minute, read the try's report back; then see whether the card's changes are there."
              : mode === "read-log"
                ? "Close this window: the whole answer is on the screen behind it."
                : undefined,
      };
    case "STOPPED":
      // A reason in the message: the app or the camera stopped it (a check before or during the session), not the person.
      if (message && message !== "Stopped")
        return {
          tone: "problem",
          title: "Stopped before the end",
          what: message.charAt(0).toUpperCase() + message.slice(1),
        };
      // The loader's try and install put the gate on the RAM disk first; a stop there leaves it lying unused.
      if (done > 0 && (mode === "try" || mode === "install"))
        return {
          tone: "neutral",
          title: "Stopped",
          what: `You stopped it after ${done} of ${total} steps, so ${mode === "try" ? "the try did not start" : "nothing was installed"}. What was sent lies unused on the camera's RAM disk.`,
          next: "Start it again when you like. To clear what was sent, take the battery out for 10 seconds.",
        };
      return {
        tone: "neutral",
        title: "Stopped",
        what:
          done > 0 && mode === "apply"
            ? `You stopped it after ${done} of ${total} steps. Those ${done} are in the camera's memory; nothing more was sent.`
            : "You stopped it. Nothing more was sent.",
        next: done > 0 && mode === "apply" ? "Cold boot the camera (battery out for 10 seconds) before you try again, so it starts clean." : undefined,
      };
    case "NO_CAMERA":
      return {
        tone: "problem",
        title: mode === "flash" ? "No board found" : "No camera found",
        what: "Nothing answered on USB, so nothing was sent.",
        next:
          mode === "flash"
            ? "Hold BOOTSEL while you plug the board in, then try again."
            : mode === "read-log"
              ? `Check that the cable carries data, and USB Connection Mode is Mass Storage. ${KEEP_THE_LOG}`
              : "Check that the camera is on, the cable carries data, and USB Connection Mode is Mass Storage. Then try again.",
      };
    case "CAMERA_BETWEEN":
      return {
        tone: "problem",
        title: "The camera is between USB modes",
        what: "After a run the camera shows on USB as another device for a while, so nothing was sent.",
        next: `${BETWEEN_WAIT}, then try again.`,
      };
    case "STEP_REFUSED": {
      // Refused before any step (a check of the app's or the core's): its message is the reason and says what to do.
      if (failedAt === undefined && message) return { tone: "problem", title: "Refused before it began", what: message };
      const n = (failedAt ?? done) + 1;
      return {
        tone: "problem",
        title: `Step ${n} was refused`,
        what:
          `The ${onCamera(mode) ? "camera" : "device"} did not hold what step ${n} expects, so that step wrote nothing. ` +
          (done > 0 ? `The ${done} step${done === 1 ? "" : "s"} before it ${done === 1 ? "is" : "are"} in place until a cold boot.` : "Nothing was changed."),
        next: "Cold boot the camera (battery out for 10 seconds), then try again. If it is refused again, the firmware may not be the one this set is for.",
      };
    }
  }
}
