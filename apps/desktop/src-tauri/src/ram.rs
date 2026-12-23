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
//! Version 2 is a second design on top of the first, battpct_inside_fx3_v1 (libraries i36, i37 and i38, the same three
//! levels): the percentage smaller and inside Sony's own battery frame, while charging too. Its places are its own, so an
//! apply is version 1's two steps and then its own two, and its put back leaves version 1 in place. How it is made and
//! tested: ram/README.md.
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

/// Which of the two looks: 1 is the number beside the icon, 2 the number inside it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(try_from = "u8")]
pub enum Look {
    Beside,
    Inside,
}

impl TryFrom<u8> for Look {
    type Error = String;
    fn try_from(n: u8) -> Result<Self, String> {
        match n {
            1 => Ok(Look::Beside),
            2 => Ok(Look::Inside),
            _ => Err(format!("the battery patch has no version {n}")),
        }
    }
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

const V1: &str = "battpct_fx3_v1";
const V2: &str = "battpct_inside_fx3_v1";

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
const CHECK_INSIDE: Lib = Lib {
    name: "check 2",
    level: 36,
    design: V2,
    file: "libJit_fx3_i36.so",
    sha256: "b9dda5fcd810abcbf9302ea24c0d5e400d3c5e895257f97081962a49d7bb6121",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_i36.so"),
};
const APPLY_INSIDE: Lib = Lib {
    name: "apply 2",
    level: 37,
    design: V2,
    file: "libJit_fx3_i37.so",
    sha256: "ae7df5ba1f8ce64c4c75e0aa972176c88051e82b8efac3954ecf9048ac8b40a4",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_i37.so"),
};
const PUT_BACK_INSIDE: Lib = Lib {
    name: "put back 2",
    level: 38,
    design: V2,
    file: "libJit_fx3_i38.so",
    sha256: "7179bdc461645f0fd4599d2b1c9728ab424aace6c03f84778c339eb00107d70c",
    bytes: include_bytes!("../ram/ILME-FX3/7.02/libJit_fx3_i38.so"),
};
const ALL: [&Lib; 6] = [
    &CHECK,
    &APPLY,
    &PUT_BACK,
    &CHECK_INSIDE,
    &APPLY_INSIDE,
    &PUT_BACK_INSIDE,
];

impl Action {
    fn libs(self, look: Look) -> &'static [Lib] {
        match (self, look) {
            (Action::Check, Look::Beside) => &[CHECK],
            (Action::Apply, Look::Beside) => &[CHECK, APPLY],
            (Action::PutBack, Look::Beside) => &[PUT_BACK],
            (Action::Check, Look::Inside) => &[CHECK_INSIDE],
            (Action::Apply, Look::Inside) => &[CHECK, APPLY, CHECK_INSIDE, APPLY_INSIDE],
            (Action::PutBack, Look::Inside) => &[PUT_BACK_INSIDE],
        }
    }

    fn done_message(self, look: Look) -> &'static str {
        match self {
            Action::PutBack if look == Look::Inside => "Version 2 is out of the camera's memory. Version 1 stays: the percentage stands beside the battery icon again.",
            Action::Check => "The battery patch's places were read. Nothing was written.",
            Action::Apply => "The battery patch is in the camera's memory. Unplug the cable and look at the battery display. Taking the battery out for 10 seconds undoes it; it is gone for certain once the third-party battery warning has shown again.",
            Action::PutBack => "The battery patch is out of the camera's memory: it shows third-party batteries as stock again.",
        }
    }
}

/// The libraries of one action, pinned, and the answer the camera's DeviceInfo.xml must give.
fn prepare(
    action: Action,
    look: Look,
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
        .libs(look)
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
        // The part's first line names the design: the other version's answer is no answer.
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
    /// 1 or 2.
    pub version: Look,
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
        request.version,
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
    let mut t = open_service(&request.model, names, true, emit)?;
    Ok(with_its_reason(loader::run_plan(
        t.as_mut(),
        &keys,
        &plan,
        &known,
        &judge,
        request.action.done_message(request.version),
        emit,
    )))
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
        run_look(action, Look::Beside, reports)
    }

    fn run_look(action: Action, look: Look, reports: &[Vec<u8>]) -> (LoaderOutcome, usize) {
        let cat = catalogue::built_in().unwrap();
        let (plan, real) = prepare(action, look, MODEL, FIRMWARE, cat).unwrap();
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
            action.done_message(look),
            &|_| {},
        );
        (o, c.loads as usize)
    }

    const READY: &str =
        "== level 36 verdict: READY: every guard is as in the file and every site holds the stock bytes\n";
    const APPLIED: &str = "== level 36 verdict: APPLIED: every site holds the design's bytes\n";

    #[test]
    fn an_apply_checks_first_and_then_writes() {
        let done = "DONE: every site holds the target bytes (apply)\n";
        let (o, loads) = run(Action::Apply, &[report(36, READY), report(37, done)]);
        assert!(o.ok, "{o:?}");
        assert_eq!((o.done, loads), (2, 2));
        // On there already (a card's module, or an apply before): nothing to do is well done.
        let nothing = "NOTHING TO DO: every site already holds the target bytes (apply)\n";
        assert!(
            run(Action::Apply, &[report(36, APPLIED), report(37, nothing)])
                .0
                .ok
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
            let (o, _) = run(Action::Apply, &[report(36, READY), report(37, said)]);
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
    fn check_and_put_back_send_one_library_each() {
        let (o, loads) = run(Action::Check, &[report(36, READY)]);
        assert!(o.ok && loads == 1 && o.message.contains("Nothing was written"));
        let done = "DONE: every site holds the target bytes (put back)\n";
        let (o, loads) = run(Action::PutBack, &[report(38, done)]);
        assert!(o.ok && loads == 1);
    }

    #[test]
    fn version_2_goes_on_top_of_version_1() {
        let done = "DONE: every site holds the target bytes (apply)\n";
        let all = [
            report(36, READY),
            report(37, done),
            report_of(V2, 36, READY),
            report_of(V2, 37, done),
        ];
        let (o, loads) = run_look(Action::Apply, Look::Inside, &all);
        assert!(o.ok && (o.done, loads) == (4, 4), "{o:?}");
        // Its own check refuses: version 1 is on, version 2 is never sent.
        let bad = "== level 36 verdict: NOT READY: see the lines above\n";
        let mut refused = all.clone();
        refused[2] = report_of(V2, 36, bad);
        let (o, loads) = run_look(Action::Apply, Look::Inside, &refused);
        assert!(!o.ok && loads == 3 && with_its_reason(o).message.contains("NOT READY"));
        // The other version's answer is no answer.
        let mut mixed = all;
        mixed[2] = report(36, READY);
        assert_eq!(
            run_look(Action::Apply, Look::Inside, &mixed).0.failed_at,
            Some(2)
        );
    }

    #[test]
    fn version_2_is_checked_and_put_back_alone() {
        let (o, loads) = run_look(Action::Check, Look::Inside, &[report_of(V2, 36, APPLIED)]);
        assert!(o.ok && loads == 1);
        let done = "DONE: every site holds the target bytes (put back)\n";
        let (o, loads) = run_look(Action::PutBack, Look::Inside, &[report_of(V2, 38, done)]);
        assert!(o.ok && loads == 1 && o.message.contains("Version 1 stays"));
    }

    #[test]
    fn a_request_names_one_of_the_two_versions() {
        let ask = |v: u8| {
            serde_json::from_value::<RamRequest>(serde_json::json!({
                "action": "apply", "version": v, "model": MODEL, "firmware": FIRMWARE
            }))
        };
        assert_eq!(ask(1).unwrap().version, Look::Beside);
        assert_eq!(ask(2).unwrap().version, Look::Inside);
        assert!(ask(3).is_err());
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
            for look in [Look::Beside, Look::Inside] {
                assert!(prepare(Action::Apply, look, m, f, cat).is_err(), "{m} {f}");
            }
        }
    }
}
