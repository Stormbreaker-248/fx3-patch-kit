// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The common problems a first-time user meets, each with the one thing to do. The run window's next steps come from
// runText.ts; the same sentences are used here, so the two can't drift apart.

import { RESTART_TITLE } from "@/lib/keptlog";
import { runOutcomeText } from "@/lib/runText";
import { menusOf } from "@/lib/bodies";
import type { Body } from "@/stubs/types";

export interface TroubleCase {
  id: string;
  title: string;
  text: string;
}

const say = (code: "NO_CAMERA" | "CAMERA_BETWEEN" | "STEP_REFUSED") => runOutcomeText({ code, mode: "apply", message: "", total: 1 }).next ?? "";

/** `readsLog`: the app can read this camera's own log of its restarts, which a cold boot clears: so that comes first. */
export function troubleCases(body: Body, firmware: string, readsLog = false): TroubleCase[] {
  const menus = menusOf(body);
  return [
    {
      id: "not-found",
      title: "The camera isn't found",
      text: `${say("NO_CAMERA")} A cable that only charges is the most common cause: use the one that came with the camera, plugged straight into the computer, not into a hub.`,
    },
    {
      id: "between",
      title: "After a run, the camera is between USB modes",
      text: `After a run the camera shows on USB as another device for a while, and the app says it is between USB modes. ${say("CAMERA_BETWEEN")}`,
    },
    {
      id: "driver",
      title: "Windows asks for a driver",
      text: "The first time, press “Set up the camera driver” (on Start or the Camera screen), and Windows asks your permission once. While it is set up, the camera's card doesn't show as a drive in Mass Storage; “Put Windows' drivers back” on the Camera screen undoes it. If you used Zadig for an Arcane Lantern kit before, that driver works as it is.",
    },
    {
      id: "refused",
      title: "A step is refused",
      text: `${say("STEP_REFUSED")} The ${body.name} must show firmware ${firmware} at ${menus.version}.`,
    },
    {
      id: "restart",
      title: "The camera restarts, freezes or shows an error",
      text: `${
        readsLog
          ? `If it restarted by itself and is on again, read why first: More tools, SD loader, “${RESTART_TITLE}”. Until then do not switch it off, and leave the battery in: both can clear the log that says why. Then take`
          : "Take"
      } the battery out for 10 seconds. Every change here is in the camera's memory only, so this cold boot returns it to exactly how Sony made it. Then report what happened, so it can be fixed.`,
    },
    {
      id: "recording",
      title: "Recording stops, or the camera says it is recovering data",
      text: "Let it finish recovering, then cold boot it. Record in the format the plan names, on a fast card (V90 for XAVC S-I). If it happens again, report it with the format and card you used.",
    },
    {
      id: "looks-wrong",
      title: "The picture or a menu looks wrong",
      text: "A cold boot puts everything back. Report it, with a photo of the screen if you can.",
    },
  ];
}
