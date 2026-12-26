// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: src/loader.rs's one session
// and the FX3 kit's battery patch (design battpct_fx3_v1 by Maximapple, fx3-open-gate-test pull request 34).

//! A RAM patch sent straight over USB, with no card and no start-up loader: the third-party battery patch of the
//! ILME-FX3 7.02 (percentage shown, the caution 0x3c3 taken as confirmed).
//!
//! The three libraries in `ram/ILME-FX3/7.02/` are the FX3 kit's own, unchanged and pinned by SHA-256: j36 checks and
//! writes nothing, j37 applies, j38 puts back. An apply is j36 then j37 in one session, and nothing is written unless j36
//! says READY or APPLIED. Each library compares seven guards and all six places with the firmware's bytes first, and puts
//! back what it touched when a write fails. Nothing goes to the camera's storage: a cold boot undoes it all.
//!
//! There are two patches, and the person picks one by its look. Both skip the warning and show the percentage in stills, movie,
//! playback and the menus:
//! - Battery Warning Patch - OEM Style: Sony's own battery icon with the number beside it. Three designs: battpct_fx3_v1 and this
//!   repository's battpct_gallery_fx3_v1 (libraries g36 to g38, the same three levels), which covers playback and the menus'
//!   headers, and battpct_beside_fx3_v1 (o36 to o38) for the look: in movie, playback and menus Sony's small icon.
//! - Battery Warning Patch - Custom Style: a smaller number inside Sony's battery frame, while charging too. The first two
//!   designs and battpct_inside_fx3_v3 (libraries i36 to i38) for the look.
//!
//! No two designs share a place, and every action goes over all four, so neither patch needs the other: an apply ends with
//! the picked one whichever was there before, and a put back of either leaves only the firmware's own bytes. How the designs
//! are made and tested: ram/README.md.
//!
//! This is no RAM-only try of the loader: it is never kept as one and opens no install (src/trial.rs).

use crate::catalogue::{self, Catalogue};
use crate::loader::{
    self, line_starting, names_of, open_service, refusal, LoaderEvent, LoaderOutcome, Refusal,
};
use alpk_engine::guard::Library;
use alpk_engine::plan::{PlanItem, Verdict};
use alpk_engine::step::{result_complete, Known, StepReport};
use serde::Deserialize;

const MODEL: &str = "ILME-FX3";
const FIRMWARE: &str = "7.02";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Action {
    /// Read the places only. Writes nothing.
    Check,
    Apply,
    PutBack,
}

/// Which of the two patches.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Style {
    Oem,
    Custom,
}

struct Lib {
    name: &'static str,
    /// The helper's level: 36 checks, 37 applies, 38 puts back.
    level: u32,
    design: &'static str,
    file: &'static str,
    sha256: &'static str,
    bytes: &'static [u8],
}

/// The warning and the shooting screens.
const V1: &str = "battpct_fx3_v1";
/// Playback and the menus' headers.
const GALLERY: &str = "battpct_gallery_fx3_v1";
/// The OEM Style's look in movie, playback and menus.
const OEM: &str = "battpct_beside_fx3_v1";
/// The Custom Style's look.
const CUSTOM: &str = "battpct_inside_fx3_v3";

const CHECK: Lib = Lib {
    name: "check",
    level: 36,
    design: V1,
    file: "libJit_fx3_j36.so",
    sha256: "0d6e8b9c4afc708a6c6276f08a5deaa7e6faf473bb9e555373a285a4a13bb5bc",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_j36.so"),
};
const APPLY: Lib = Lib {
    name: "apply",
    level: 37,
    design: V1,
    file: "libJit_fx3_j37.so",
    sha256: "a8a3f9828a53d88d71574967b9c3970892b3158df9f3c665e89d73bfd274f0a0",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_j37.so"),
};
const PUT_BACK: Lib = Lib {
    name: "put back",
    level: 38,
    design: V1,
    file: "libJit_fx3_j38.so",
    sha256: "a2a6e03c0b78574d2b04e82091881d028f9c3ebe860823e115d7691fd0449499",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_j38.so"),
};
const CHECK_GALLERY: Lib = Lib {
    name: "check playback",
    level: 36,
    design: GALLERY,
    file: "libJit_fx3_g36.so",
    sha256: "92c7345c9a789c1b63becaa0c1c5f96915853265e8c55dac4a2309d631e56e3f",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_g36.so"),
};
const APPLY_GALLERY: Lib = Lib {
    name: "apply playback",
    level: 37,
    design: GALLERY,
    file: "libJit_fx3_g37.so",
    sha256: "3465f5ee3035542ab32c899bab8ec0b9a00901d2dc29d5fdd7ccfcd45e704ea9",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_g37.so"),
};
const PUT_BACK_GALLERY: Lib = Lib {
    name: "put back playback",
    level: 38,
    design: GALLERY,
    file: "libJit_fx3_g38.so",
    sha256: "cec1e3ea6bceba9a9baedeeff1b07b935ebdd513967a1cda0ff91d570f80dd87",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_g38.so"),
};
const CHECK_OEM: Lib = Lib {
    name: "check oem",
    level: 36,
    design: OEM,
    file: "libJit_fx3_o36.so",
    sha256: "c4f33391538ac8f121c40bfea5c8d31e2255933309cace2f8ef53c69a5bf0248",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_o36.so"),
};
const APPLY_OEM: Lib = Lib {
    name: "apply oem",
    level: 37,
    design: OEM,
    file: "libJit_fx3_o37.so",
    sha256: "2980b998fbc5955054cc5b5b15cfc6af9142f5259f67e129bbe80812baf0a323",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_o37.so"),
};
const PUT_BACK_OEM: Lib = Lib {
    name: "put back oem",
    level: 38,
    design: OEM,
    file: "libJit_fx3_o38.so",
    sha256: "bac629baa884dd49c41e1dcf1a79f3fd611d87a455019dfe7ff1ee8eb2bc897f",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_o38.so"),
};
const CHECK_CUSTOM: Lib = Lib {
    name: "check custom",
    level: 36,
    design: CUSTOM,
    file: "libJit_fx3_i36.so",
    sha256: "3c3bf2a0e1704e2005787b2c9577309a2c95de1db5428433420c7869fd4bba56",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_i36.so"),
};
const APPLY_CUSTOM: Lib = Lib {
    name: "apply custom",
    level: 37,
    design: CUSTOM,
    file: "libJit_fx3_i37.so",
    sha256: "91778e3b8b0d565ce8fed75b33010965724456d6e27b3ee2db7231ca8b5365f0",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_i37.so"),
};
const PUT_BACK_CUSTOM: Lib = Lib {
    name: "put back custom",
    level: 38,
    design: CUSTOM,
    file: "libJit_fx3_i38.so",
    sha256: "b95dfffee5212fbafe8d521dd5b9f831b71fb1082575a7785f479807c8c9316a",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_i38.so"),
};
const ALL: [&Lib; 12] = [
    &CHECK,
    &APPLY,
    &PUT_BACK,
    &CHECK_GALLERY,
    &APPLY_GALLERY,
    &PUT_BACK_GALLERY,
    &CHECK_OEM,
    &APPLY_OEM,
    &PUT_BACK_OEM,
    &CHECK_CUSTOM,
    &APPLY_CUSTOM,
    &PUT_BACK_CUSTOM,
];

impl Action {
    /// All four designs are checked before the first write, so that nothing is written when one place is not as it must be.
    fn libs(self, style: Style) -> &'static [Lib] {
        match (self, style) {
            (Action::Check, _) => &[CHECK, CHECK_GALLERY, CHECK_OEM, CHECK_CUSTOM],
            // The other patch's look goes first; where it is not on, that step finds nothing to do.
            (Action::Apply, Style::Oem) => &[
                CHECK,
                CHECK_GALLERY,
                CHECK_OEM,
                CHECK_CUSTOM,
                PUT_BACK_CUSTOM,
                APPLY,
                APPLY_GALLERY,
                APPLY_OEM,
            ],
            (Action::Apply, Style::Custom) => &[
                CHECK,
                CHECK_GALLERY,
                CHECK_OEM,
                CHECK_CUSTOM,
                PUT_BACK_OEM,
                APPLY,
                APPLY_GALLERY,
                APPLY_CUSTOM,
            ],
            // Either patch goes completely, in the reverse order.
            (Action::PutBack, _) => &[PUT_BACK_CUSTOM, PUT_BACK_OEM, PUT_BACK_GALLERY, PUT_BACK],
        }
    }

    fn done_message(self, style: Style) -> &'static str {
        match (self, style) {
            (Action::Check, _) => "The battery patches' places were read. Nothing was written.",
            (Action::Apply, Style::Oem) => "Battery Warning Patch - OEM Style is in the camera's memory. Unplug the cable and look at the battery display. Put back removes it.",
            (Action::Apply, Style::Custom) => "Battery Warning Patch - Custom Style is in the camera's memory. Unplug the cable and look at the battery display. Put back removes it.",
            (Action::PutBack, _) => "The battery patch is removed completely: every place it changes holds the firmware's own bytes again. In movie an empty battery frame without a number is then Sony's own display for a third-party battery. The third-party battery warning can come again.",
        }
    }
}

/// What a check that went through found, in plain words: which patch is on, if any.
fn what_is_on(o: &LoaderOutcome) -> Option<&'static str> {
    let on = |lib: &Lib| {
        let report = o
            .steps
            .iter()
            .find(|s| s.name == lib.name)?
            .report
            .as_deref()?;
        let part = own_part(report.as_bytes(), lib.level)?;
        Some(line_starting(part, "== level 36 verdict: APPLIED").is_some())
    };
    Some(match (on(&CHECK)?, on(&CHECK_GALLERY)?, on(&CHECK_OEM)?, on(&CHECK_CUSTOM)?) {
        (false, false, false, false) => "No battery patch is in the camera's memory: every place holds the firmware's own bytes. Nothing was written.",
        (true, true, true, false) => "Battery Warning Patch - OEM Style is in the camera's memory. Nothing was written.",
        (true, true, false, true) => "Battery Warning Patch - Custom Style is in the camera's memory. Nothing was written.",
        _ => "Only a part of a battery patch is in the camera's memory. Put back removes it, and applying either patch completes it. Nothing was written.",
    })
}

/// The libraries of one action, pinned, and the answer the camera's DeviceInfo.xml must give.
fn prepare(
    action: Action,
    style: Style,
    model: &str,
    firmware: &str,
    cat: &Catalogue,
) -> Result<(Vec<PlanItem>, Known), String> {
    if (model, firmware) != (MODEL, FIRMWARE) {
        return Err(format!(
            "The battery patch over USB is for the {MODEL} on firmware {FIRMWARE} only, not for {model} {firmware}. Nothing was sent."
        ));
    }
    // Never without the known answer: it is what ties the session to this body and firmware before a library is sent.
    let info = cat
        .firmware(model, firmware)?
        .deviceinfo
        .as_ref()
        .ok_or("the catalogue has no DeviceInfo.xml for this camera. Nothing was sent.")?;
    let plan = action
        .libs(style)
        .iter()
        .map(|l| {
            Library::pinned(l.file, l.bytes.to_vec(), l.sha256)
                .map(|lib| PlanItem::new(l.name, lib))
                .map_err(|e| e.text().to_string())
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok((plan, Known::Sha256(info.sha256.clone())))
}

/// The part of a report that is the battery patch's own: from its last line "== level N: " on. Before it every library of
/// the kit lists the camera's system files, and there a "!! read failed -21" is only a folder that is no file (as the
/// FX3 reported on 2026-12-23, with READY at the end).
fn own_part(data: &[u8], level: u32) -> Option<&[u8]> {
    let head = format!("== level {level}: ");
    let mut at = None;
    let mut start = 0;
    for l in data.split_inclusive(|b| *b == b'\n') {
        if l.starts_with(head.as_bytes()) {
            at = Some(start);
        }
        start += l.len();
    }
    at.map(|n| &data[n..])
}

/// What a library's report says, by its own lines (the FX3 kit's readcheck.c, levels 36 to 38).
fn judge(step: &str, r: &StepReport) -> Verdict {
    let Some(data) = r.result.as_deref() else {
        return Verdict::Stop("no report came back".into());
    };
    if line_starting(data, "UNDO INCOMPLETE").is_some() {
        return Verdict::Stop("A write failed and could not be put back fully. Take the camera's battery out for 10 seconds before anything else.".into());
    }
    if !result_complete(data) {
        return Verdict::Stop("Its report is not whole. Take the camera's battery out for 10 seconds before you try again.".into());
    }
    let Some(lib) = ALL.iter().find(|l| l.name == step) else {
        return Verdict::Stop("this step is not one of the battery patch's".into());
    };
    let Some(data) = own_part(data, lib.level).filter(|d| {
        // The part's first line names the design: another design's answer is no answer.
        let first = d.split(|b| *b == b'\n').next().unwrap_or_default();
        String::from_utf8_lossy(first).contains(&format!(" of {} in ", lib.design))
    }) else {
        return Verdict::Stop("its report has no part on the battery patch".into());
    };
    // A line "!! " is the library's own word that something is not as it must be.
    if let Some(l) = line_starting(data, "NOT DONE: ").or_else(|| line_starting(data, "!! ")) {
        return Verdict::Stop(l);
    }
    let done: &[&str] = if lib.level == 36 {
        &["== level 36 verdict: READY", "== level 36 verdict: APPLIED"]
    } else {
        &[
            "DONE: every site holds the target bytes",
            "NOTHING TO DO: every site already holds the target bytes",
        ]
    };
    if let Some(l) = done.iter().find_map(|lead| line_starting(data, lead)) {
        return Verdict::Done(l);
    }
    Verdict::Stop(
        line_starting(data, "== level 36 verdict: ")
            .unwrap_or_else(|| "its report names no outcome".into()),
    )
}

/// The screen's words for a refused step say that it wrote nothing and hide the reason. A write that failed may have
/// touched memory, so this patch's own message is shown instead, as for any run that was stopped.
fn with_its_reason(mut o: LoaderOutcome) -> LoaderOutcome {
    if o.code == "STEP_REFUSED" {
        o.code = "STOPPED";
    }
    o
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RamRequest {
    pub action: Action,
    pub style: Style,
    pub model: String,
    pub firmware: String,
}

fn on_camera(
    app: &tauri::AppHandle,
    request: &RamRequest,
    emit: &dyn Fn(LoaderEvent),
) -> Result<LoaderOutcome, Refusal> {
    use tauri::Manager;
    let refuse = |m: String| refusal("STEP_REFUSED", m);
    let cat = catalogue::built_in().map_err(refuse)?;
    let (plan, known) = prepare(
        request.action,
        request.style,
        &request.model,
        &request.firmware,
        cat,
    )
    .map_err(refuse)?;
    let root = app
        .path()
        .resource_dir()
        .map_err(|e| refuse(format!("the app's resources could not be found: {e}")))?;
    let keys = loader::login_keys(&root).map_err(refuse)?;
    // The camera's model must be known for a check too: it is this one patch for this one body.
    let names = names_of(cat, &request.model, &request.firmware);
    let mut t = open_service(&request.model, names, true, None, emit)?;
    let mut o = loader::run_plan(
        t.as_mut(),
        &keys,
        &plan,
        &known,
        &judge,
        request.action.done_message(request.style),
        None,
        emit,
    );
    if o.ok && request.action == Action::Check {
        if let Some(words) = what_is_on(&o) {
            o.message = words.into();
        }
    }
    Ok(with_its_reason(o))
}

/// The battery patch on the connected camera. The interface asks the person first for an apply and a put back.
#[tauri::command]
pub async fn ram_run(
    app: tauri::AppHandle,
    request: RamRequest,
    on_event: tauri::ipc::Channel<LoaderEvent>,
) -> Result<LoaderOutcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let emit = |e: LoaderEvent| {
            let _ = on_event.send(e);
        };
        on_camera(&app, &request, &emit).unwrap_or_else(Into::into)
    })
    .await
    .map_err(|e| format!("The RAM patch stopped: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use alpk_engine::guard::sha256_hex;
    use alpk_engine::sim::{HashKind, SimCamera, TestKeys};

    fn report(level: u32, lines: &str) -> Vec<u8> {
        report_of(V1, level, lines)
    }

    fn report_of(design: &str, level: u32, lines: &str) -> Vec<u8> {
        let lead = "== done, bytes written before this line: ";
        let body = format!(
            "readcheck 1 level {level}\neuid 0\n== file /proc/driver/pcie/0\n\n!! read failed -21\n\n== end 0 bytes\n== level {level}: the sites of {design} in appFw.so\n{lines}"
        );
        format!("{body}{lead}{}\n", body.len() + lead.len()).into_bytes()
    }

    /// Runs an action on the simulated camera, whose libraries answer with these reports.
    fn run(action: Action, reports: &[Vec<u8>]) -> (LoaderOutcome, usize) {
        run_style(action, Style::Oem, reports)
    }

    fn run_style(action: Action, style: Style, reports: &[Vec<u8>]) -> (LoaderOutcome, usize) {
        let cat = catalogue::built_in().unwrap();
        let (plan, real) = prepare(action, style, MODEL, FIRMWARE, cat).unwrap();
        assert!(matches!(real, Known::Sha256(_)));
        let mut c = SimCamera::new(0x0336, HashKind::Sha256);
        for (item, r) in plan.iter().zip(reports) {
            c.results
                .insert(item.library.sha256().to_string(), r.clone());
        }
        let known = Known::Sha256(sha256_hex(b"<DeviceInfo>simulated</DeviceInfo>"));
        let o = loader::run_plan(
            &mut c,
            &TestKeys::made_up(),
            &plan,
            &known,
            &judge,
            action.done_message(style),
            None,
            &|_| {},
        );
        (o, c.loads as usize)
    }

    const READY: &str =
        "== level 36 verdict: READY: every guard is as in the file and every site holds the stock bytes\n";
    const APPLIED: &str = "== level 36 verdict: APPLIED: every site holds the design's bytes\n";

    /// The four designs' reports of one level, in the order they are checked.
    fn four(level: u32, lines: [&str; 4]) -> Vec<Vec<u8>> {
        [V1, GALLERY, OEM, CUSTOM]
            .iter()
            .zip(lines)
            .map(|(d, l)| report_of(d, level, l))
            .collect()
    }

    const DONE: &str = "DONE: every site holds the target bytes (apply)\n";
    const NOTHING: &str = "NOTHING TO DO: every site already holds the target bytes (apply)\n";
    const NOT_READY: &str = "== level 36 verdict: NOT READY: see the lines above\n";

    #[test]
    fn an_apply_checks_all_four_designs_before_it_writes() {
        for style in [Style::Oem, Style::Custom] {
            for (found, said) in [(READY, DONE), (APPLIED, NOTHING)] {
                let mut all = four(36, [found; 4]);
                let (own, other) = match style {
                    Style::Oem => (OEM, CUSTOM),
                    Style::Custom => (CUSTOM, OEM),
                };
                all.push(report_of(other, 38, said));
                all.extend([V1, GALLERY, own].map(|d| report_of(d, 37, said)));
                let (o, loads) = run_style(Action::Apply, style, &all);
                assert!(o.ok && (o.done, loads) == (8, 8), "{o:?}");
            }
            for bad in 0..4 {
                let mut lines = [READY; 4];
                lines[bad] = NOT_READY;
                let (o, loads) = run_style(Action::Apply, style, &four(36, lines));
                assert_eq!((o.ok, loads, o.failed_at), (false, bad + 1, Some(bad)));
                assert!(with_its_reason(o).message.contains("NOT READY"));
            }
        }
    }

    #[test]
    fn each_patch_takes_the_others_look_out_and_adds_its_own() {
        let names = |a: Action, s| a.libs(s).iter().map(|l| l.name).collect::<Vec<_>>();
        assert_eq!(
            names(Action::Apply, Style::Oem)[4..],
            ["put back custom", "apply", "apply playback", "apply oem"]
        );
        assert_eq!(
            names(Action::Apply, Style::Custom)[4..],
            ["put back oem", "apply", "apply playback", "apply custom"]
        );
    }

    #[test]
    fn nothing_is_written_unless_the_check_says_ready() {
        for bad in [
            "== level 36 verdict: NOT READY: see the lines above\n",
            "== level 36 verdict: PARTLY APPLIED: some sites hold the stock bytes, some the design's\n",
            "!! appFw.so is not mapped\n",
            "no verdict\n",
        ] {
            let (o, loads) = run(Action::Apply, &[report(36, bad), Vec::new()]);
            assert_eq!((o.ok, o.code, loads), (false, "STEP_REFUSED", 1), "{bad}");
        }
        // A report cut short is no answer.
        let mut cut = report(36, READY);
        cut.truncate(cut.len() - 5);
        assert_eq!(run(Action::Apply, &[cut, Vec::new()]).1, 1);
    }

    #[test]
    fn a_failed_write_is_never_taken_as_done() {
        for (said, words) in [
            (
                "NOT DONE: a step failed; every site this run touched was put back\n",
                "NOT DONE",
            ),
            (
                "!! refused: a guard or a site is not as it must be; nothing is written\n",
                "refused",
            ),
            (
                "UNDO INCOMPLETE: main-processor memory may be partly changed\n",
                "battery out",
            ),
        ] {
            let mut reports = four(36, [READY; 4]);
            reports.push(report_of(OEM, 38, NOTHING));
            reports.push(report(37, said));
            let (o, _) = run_style(Action::Apply, Style::Custom, &reports);
            assert!(!o.ok && o.message.contains(words), "{}", o.message);
            let shown = with_its_reason(o);
            assert!(shown.code == "STOPPED" && shown.message.contains(words));
        }
    }

    /// A whole report of a real camera, when ALPK_FX3_J36 names the file (not in the repository: it is the camera's own).
    #[test]
    fn a_real_cameras_check_reads_as_ready() {
        let Ok(path) = std::env::var("ALPK_FX3_J36") else {
            return;
        };
        // Straight to the judge: the simulated camera gives no file this large.
        let r = StepReport {
            result: Some(std::fs::read(path).unwrap()),
            ..Default::default()
        };
        assert!(matches!(judge("check", &r), Verdict::Done(l) if l.contains("READY")));
    }

    #[test]
    fn a_report_without_the_patchs_own_part_is_no_answer() {
        let lead = "== done, bytes written before this line: ";
        let body = format!("readcheck 1 level 36\n{READY}");
        let r = format!("{body}{lead}{}\n", body.len() + lead.len()).into_bytes();
        assert!(!run(Action::Check, &[r]).0.ok);
    }

    #[test]
    fn a_check_says_which_patch_is_on() {
        for (lines, words) in [
            ([READY, READY, READY, READY], "No battery patch"),
            ([APPLIED, APPLIED, APPLIED, READY], "OEM Style"),
            ([APPLIED, APPLIED, READY, APPLIED], "Custom Style"),
            ([APPLIED, READY, READY, READY], "Only a part"),
            // OEM Style as 0.3.1-9 applied it, without its look.
            ([APPLIED, APPLIED, READY, READY], "Only a part"),
        ] {
            for style in [Style::Oem, Style::Custom] {
                let (o, loads) = run_style(Action::Check, style, &four(36, lines));
                assert!(o.ok && loads == 4, "{o:?}");
                assert!(
                    what_is_on(&o).unwrap().starts_with(words)
                        || what_is_on(&o).unwrap().contains(words)
                );
            }
        }
    }

    #[test]
    fn a_put_back_of_either_patch_removes_all_of_it() {
        let done = "DONE: every site holds the target bytes (put back)\n";
        let mut all = four(38, [done; 4]);
        all.reverse();
        for style in [Style::Oem, Style::Custom] {
            let (o, loads) = run_style(Action::PutBack, style, &all);
            assert!(o.ok && loads == 4 && o.message.contains("removed completely"));
        }
    }

    #[test]
    fn another_designs_answer_is_no_answer() {
        let mixed = [report(36, READY), report(36, READY)];
        assert_eq!(run(Action::Apply, &mixed).0.failed_at, Some(1));
    }

    #[test]
    fn a_request_names_one_of_the_two_patches() {
        let ask = |s: &str| {
            serde_json::from_value::<RamRequest>(serde_json::json!({
                "action": "apply", "style": s, "model": MODEL, "firmware": FIRMWARE
            }))
        };
        assert_eq!(ask("oem").unwrap().style, Style::Oem);
        assert_eq!(ask("custom").unwrap().style, Style::Custom);
        assert!(ask("other").is_err());
    }

    #[test]
    fn no_other_body_or_firmware_is_taken() {
        let cat = catalogue::built_in().unwrap();
        for (m, f) in [
            ("ILME-FX3", "7.01"),
            ("ILME-FX3A", "2.02"),
            ("ILME-FX30", "7.02"),
            ("ILCE-7M4", "6.02"),
        ] {
            for style in [Style::Oem, Style::Custom] {
                assert!(prepare(Action::Apply, style, m, f, cat).is_err(), "{m} {f}");
            }
        }
    }
}
