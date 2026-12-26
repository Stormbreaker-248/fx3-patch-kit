// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The last reading of the camera's own log in this session ("Why did the camera restart?", lib/keptlog.ts). It is kept in
// memory only: closing the app forgets it. A report made in this session carries its facts, never the log.

import { create } from "zustand";
import { restartFacts, type RestartReading } from "@/lib/keptlog";
import type { ReportSource } from "@/lib/report";

export interface KeptReading {
  reading: RestartReading;
  at: Date;
  /** Acted out in a browser preview: nothing was read from a camera. */
  demo: boolean;
}

interface KeptlogStore {
  last: KeptReading | null;
  keep: (reading: RestartReading, demo: boolean, at?: Date) => void;
}

export const useKeptlog = create<KeptlogStore>()((set) => ({
  last: null,
  keep: (reading, demo, at = new Date()) => set({ last: { reading, demo, at } }),
}));

/**
 * What a report says of this session's reading, or nothing when there is none for it: a demo is no fact about a camera,
 * and a reading of one camera is none about another.
 */
export function restartForReport(src: Pick<ReportSource, "camera" | "demo">): string | undefined {
  const last = useKeptlog.getState().last;
  if (!last || last.demo || src.demo) return undefined;
  if (src.camera && (src.camera.model !== last.reading.model || src.camera.firmware !== last.reading.firmware)) return undefined;
  return restartFacts(last.reading, last.at);
}
