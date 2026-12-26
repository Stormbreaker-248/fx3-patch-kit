// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// One place for the words a first-time user may not know. Screens show them through <Term id="…">, which explains the
// word where it appears. Kept as plain data so a translation can replace it whole.

export const GLOSSARY = {
  "open-gate": {
    term: "Open gate",
    text: "Recording the whole 3:2 sensor area instead of a 16:9 slice of it. You get more picture above and below, to reframe later for tall or wide video.",
  },
  "de-squeeze": {
    term: "De-squeeze",
    text: "An anamorphic lens squeezes the picture sideways. De-squeeze stretches the view on the rear screen back to its real shape; the recorded file is not changed.",
  },
  "cold-boot": {
    term: "Cold boot",
    text: "Take the battery out, wait 10 seconds, put it back and switch on. This clears the camera's memory, so every temporary change is gone. The power switch alone does not do it.",
  },
  "ram-patch": {
    term: "Temporary change",
    text: "A change written to the camera's working memory only. Nothing is stored in the camera: after a cold boot it is exactly as Sony made it.",
  },
  "ntsc-pal": {
    term: "NTSC or PAL",
    text: "The camera's video system. NTSC gives 24, 30 and 60 frames a second; PAL gives 25 and 50. See MENU › Setup › Area/Date › NTSC/PAL Selector.",
  },
  "mass-storage": {
    term: "Mass Storage",
    text: "The USB mode in which the camera shows up as a drive. Set it at MENU › Setup › USB › USB Connection Mode.",
  },
  "image-processor": {
    term: "Image processor",
    text: "The part of the camera that takes the picture from the sensor, frame by frame. When it stops, the whole camera restarts. It writes a log of its own, which outlives such a restart.",
  },
  proven: {
    term: "Proven on this camera",
    text: "Every step of this choice has run on this camera model and firmware and did what it should.",
  },
  testing: {
    term: "Still being tested",
    text: "At least one step of this choice is built and checked on a computer, but has not yet run on this camera model. It asks you to type YES before it applies.",
  },
} as const;

export type TermId = keyof typeof GLOSSARY;
