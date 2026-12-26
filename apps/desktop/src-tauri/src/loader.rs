// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

//! The start-up loader's steps on a camera, through the engine (crates/engine): read its status, run the probe, a RAM-only
//! try (the two put steps and the starter, in one service session), read the try's report back afterwards, install and
//! remove. Each is one service session of the loader's own libraries, packed with the app (`loader/`, made by
//! `npm run loader`) and listed with their size and SHA-256 in `loader/loaders.json`.
//!
//! Before anything is sent:
//! - the body and firmware are in the built-in catalogue (src/catalogue.rs) with a start-up loader, and this app has that
//!   loader's build; an install also needs the catalogue and the build both to say it can be installed there;
//! - every library is the one built (size and SHA-256); the person's public card key is then written into the key field of
//!   those that take it (the starter and the install library need one; the status library compares with one when given);
//! - Sony-PMCA-RE's constants.py, which holds the login keys, is the pinned one;
//! - the camera, in Mass Storage, says it is that model: in its answer to the model query, or, when it answers that query
//!   only busy (`usb::modelinfo::BUSY_FOR`; an A7 IV does while it shows "Check the connected device"), in the product
//!   name of its USB descriptor, which it sends itself when it is plugged in. A job that writes to the camera is refused
//!   when neither names the model, and when the camera is already in service mode, where neither can be read. A job that
//!   only reads goes on then, switching the camera as the kits do, which never ask the model.
//!
//! The firmware is the loader's own check: its libraries end unless /version.txt is the one they were built for. The
//! known-answer read of DeviceInfo.xml at the start of each session shows the service mode answers as the kits expect.
//! Each step's report is judged by the line the library ends with; a NOT DONE line stops the session there.

use crate::catalogue::{self, Catalogue};
use alpk_engine::guard::{sha256_hex, Library};
use alpk_engine::plan::{
    fetch_session, result_has_line_starting, run_plan_session, PlanItem, PlanReport, Verdict,
};
use alpk_engine::step::{result_complete, Known, StepOptions, StepReport};
use alpk_engine::{auth::KeySource, Error, Transport};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

/// One of the loader's jobs.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Job {
    /// The status library: what is installed, what ran, what the card holds. Writes nothing.
    Status,
    /// The probe: the camera's own facts for the body's platform file. Writes nothing.
    Probe,
    /// The RAM-only try: part 1 and part 2 of the gate to the RAM disk, then the starter. Nothing goes to flash.
    Try,
    /// Install: part 1 and part 2, then the install library writes the loader to flash.
    Install,
    /// Remove: the load line and /etc/alboot go; the next start is a stock one.
    Remove,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum KeyUse {
    None,
    Optional,
    Needed,
}

struct StepDef {
    name: &'static str,
    file: &'static str,
    key: KeyUse,
    /// The line the library ends with when it did its work (a line that begins so).
    done: &'static [&'static str],
}

const PART1_RAM: StepDef = StepDef {
    name: "part 1",
    file: "libJit_alput1_ram.so",
    key: KeyUse::None,
    done: &["DONE: part 1 of 2 is on the RAM disk"],
};
const PART2_RAM: StepDef = StepDef {
    name: "part 2",
    file: "libJit_alput2_ram.so",
    key: KeyUse::None,
    done: &["DONE: the gate is on the RAM disk"],
};
const PART1: StepDef = StepDef {
    name: "part 1",
    file: "libJit_alput1.so",
    key: KeyUse::None,
    done: &["DONE: part 1 of 2 is on the RAM disk"],
};
const PART2: StepDef = StepDef {
    name: "part 2",
    file: "libJit_alput2.so",
    key: KeyUse::None,
    done: &["DONE: the gate is on the RAM disk"],
};
/// The starter of a RAM-only try; also the library a fetch of the try's report names (it is never sent then).
const STARTER: StepDef = StepDef {
    name: "start",
    file: "libJit_alstart.so",
    key: KeyUse::Needed,
    done: &["start SPAWNED"],
};

fn steps(job: Job) -> Vec<StepDef> {
    match job {
        Job::Status => vec![StepDef {
            name: "status",
            file: "libJit_alstat.so",
            key: KeyUse::Optional,
            done: &["DONE: status read; nothing is written"],
        }],
        Job::Probe => vec![StepDef {
            name: "probe",
            file: "libJit_alprobe.so",
            key: KeyUse::None,
            done: &["END: probe done"],
        }],
        Job::Try => vec![PART1_RAM, PART2_RAM, STARTER],
        Job::Install => vec![
            PART1,
            PART2,
            StepDef {
                name: "install",
                file: "libJit_alinst.so",
                key: KeyUse::Needed,
                done: &["DONE: ArcaneLantern Boot "],
            },
        ],
        Job::Remove => vec![StepDef {
            name: "remove",
            file: "libJit_aluninst.so",
            key: KeyUse::None,
            done: &[
                "DONE: the load line and /etc/alboot are gone",
                "NOTHING TO DO: no load line",
            ],
        }],
    }
}

impl Job {
    /// It writes to the camera (the RAM disk or flash), beyond the session's own library and result.
    pub fn writes(self) -> bool {
        matches!(self, Job::Try | Job::Install | Job::Remove)
    }

    fn done_message(self) -> &'static str {
        match self {
            Job::Status => "The loader's status was read. Nothing was written.",
            Job::Probe => "The probe ran. Nothing was written.",
            Job::Try => "The RAM-only try started on the camera. Its report is ready after a minute or so: read it back with \"Read the try's report\". Taking the battery out undoes the try.",
            Job::Install => "ArcaneLantern Boot is installed. From the next battery pull on it starts by itself.",
            Job::Remove => "The loader is not installed (any more): the next start is a stock one.",
        }
    }
}

// ---------------------------------------------------------------- the packed loader build

/// `loader/loaders.json` (format alloaders/1): every body's loader files, with their size and SHA-256, as built.
#[derive(Debug, Deserialize)]
pub struct Index {
    pub format: String,
    pub version: String,
    pub build_id: String,
    pub bodies: Vec<IndexBody>,
}

#[derive(Debug, Deserialize)]
pub struct IndexBody {
    pub model: String,
    pub firmware: String,
    pub installable: bool,
    pub files: BTreeMap<String, Pin>,
}

#[derive(Debug, Deserialize)]
pub struct Pin {
    pub size: u64,
    pub sha256: String,
}

pub fn parse_index(bytes: &[u8]) -> Result<Index, String> {
    let i: Index =
        serde_json::from_slice(bytes).map_err(|e| format!("loaders.json is not sound: {e}"))?;
    if i.format != "alloaders/1" {
        return Err(format!("loaders.json is {}, not alloaders/1", i.format));
    }
    Ok(i)
}

/// Where a body's loader files are read from.
pub trait LibSource {
    fn read(&self, model: &str, firmware: &str, file: &str) -> Result<Vec<u8>, String>;
}

/// The app's resources: `loader/<MODEL>/<FIRMWARE>/<file>`.
pub struct Resources(pub PathBuf);

impl LibSource for Resources {
    fn read(&self, model: &str, firmware: &str, file: &str) -> Result<Vec<u8>, String> {
        let p = self.0.join("loader").join(model).join(firmware).join(file);
        std::fs::read(&p).map_err(|e| format!("{file} of the loader is not in this app ({e})"))
    }
}

/// Everything one job sends, checked.
pub struct Prepared {
    pub job: Job,
    pub model: String,
    pub firmware: String,
    pub plan: Vec<PlanItem>,
    pub known: Known,
}

/// The library that writes the loader to flash: it alone carries the process-id field (loader 1.9).
const INSTALL_LIB: &str = "libJit_alinst.so";

fn library(
    def: &StepDef,
    body: &IndexBody,
    src: &dyn LibSource,
    card_key: Option<&[u8; 32]>,
    app_pid: Option<u32>,
) -> Result<Library, String> {
    let pin = body.files.get(def.file).ok_or_else(|| {
        format!(
            "the loader build for {} {} has no {}",
            body.model, body.firmware, def.file
        )
    })?;
    let bytes = src.read(&body.model, &body.firmware, def.file)?;
    if bytes.len() as u64 != pin.size || sha256_hex(&bytes) != pin.sha256 {
        return Err(format!(
            "{} in this app is not the one built (size or SHA-256): install the app again. Nothing was sent.",
            def.file
        ));
    }
    let bytes = match (def.key, card_key) {
        (KeyUse::None, _) | (KeyUse::Optional, None) => bytes,
        (KeyUse::Needed, None) => {
            return Err(format!(
                "{} needs your card key: make one in the Card step first. Nothing was sent.",
                def.name
            ))
        }
        (_, Some(k)) => {
            alpk_bundle::key::set_key(&bytes, k).map_err(|e| format!("{}: {e}", def.file))?
        }
    };
    // The install library takes the camera application's process id of this camera's own try (its report named it); on
    // the camera it checks that this process is the camera application again, and writes it in the camera's facts.
    let bytes = if def.file == INSTALL_LIB {
        let pid = app_pid.ok_or_else(|| {
            format!(
                "{} needs the camera application's process id from this camera's own RAM-only try that worked. Nothing was sent.",
                def.name
            )
        })?;
        alpk_bundle::key::set_pid(&bytes, pid).map_err(|e| format!("{}: {e}", def.file))?
    } else {
        bytes
    };
    let sha = sha256_hex(&bytes);
    Library::pinned(def.file, bytes, &sha).map_err(|e| e.text().to_string())
}

fn body<'a>(
    cat: &Catalogue,
    index: &'a Index,
    model: &str,
    firmware: &str,
) -> Result<(&'a IndexBody, Known, bool), String> {
    let fw = cat.firmware(model, firmware)?;
    let loader = fw.loader.as_ref().ok_or_else(|| {
        format!("the catalogue has no start-up loader for {model} {firmware} yet")
    })?;
    let body = index
        .bodies
        .iter()
        .find(|b| b.model == model && b.firmware == firmware)
        .ok_or_else(|| format!("this app has no loader build for {model} {firmware}"))?;
    let known = fw
        .deviceinfo
        .as_ref()
        .map_or(Known::Any, |d| Known::Sha256(d.sha256.clone()));
    Ok((body, known, loader.installable && body.installable))
}

/// The libraries of one job for one body and firmware, checked, with the card key written into those that take it and, for
/// an install, the camera application's process id into the install library.
#[allow(clippy::too_many_arguments)]
pub fn prepare(
    job: Job,
    model: &str,
    firmware: &str,
    card_key: Option<[u8; 32]>,
    app_pid: Option<u32>,
    cat: &Catalogue,
    index: &Index,
    src: &dyn LibSource,
) -> Result<Prepared, String> {
    let (body, known, installable) = body(cat, index, model, firmware)?;
    if job == Job::Install && !installable {
        return Err(format!(
            "{model} {firmware} has the RAM-only try only: installing is not open for it yet. Nothing was sent."
        ));
    }
    let defs = steps(job);
    // A body with the RAM-only route only: its build has the probe and the try, nothing that reads or removes an install.
    if !installable && defs.iter().any(|d| !body.files.contains_key(d.file)) {
        let what = match job {
            Job::Status => "no status to read",
            Job::Remove => "nothing to remove",
            _ => "no library for this step",
        };
        return Err(format!(
            "{model} {firmware} has the RAM-only try only: a RAM try installs nothing, so there is {what}. Nothing was sent."
        ));
    }
    let plan = defs
        .iter()
        .map(|d| {
            library(d, body, src, card_key.as_ref(), app_pid).map(|l| PlanItem::new(d.name, l))
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok(Prepared {
        job,
        model: model.into(),
        firmware: firmware.into(),
        plan,
        known,
    })
}

/// The starter a RAM-only try was started with, as a fetch of its report names it (never sent then), and the known answer.
pub fn prepare_fetch(
    model: &str,
    firmware: &str,
    card_key: Option<[u8; 32]>,
    cat: &Catalogue,
    index: &Index,
    src: &dyn LibSource,
) -> Result<(Library, Known), String> {
    let (body, known, _) = body(cat, index, model, firmware)?;
    // The starter is named with the key it was sent with, so a copy a cut-off session left behind is known by its SHA-256.
    let def = StepDef {
        key: if card_key.is_some() {
            KeyUse::Needed
        } else {
            KeyUse::None
        },
        ..STARTER
    };
    Ok((library(&def, body, src, card_key.as_ref(), None)?, known))
}

// ---------------------------------------------------------------- judging a step's report

pub fn line_starting(data: &[u8], lead: &str) -> Option<String> {
    data.split(|b| *b == b'\n')
        .find(|l| l.starts_with(lead.as_bytes()))
        .map(|l| String::from_utf8_lossy(l).chars().take(200).collect())
}

/// What one step's report says, by the line its library ends with.
pub fn judge(job: Job, step: &str, r: &StepReport) -> Verdict {
    let Some(data) = r.result.as_deref() else {
        return Verdict::Stop("no report came back".into());
    };
    if let Some(l) = line_starting(data, "NOT DONE: ") {
        return Verdict::Stop(l);
    }
    if !result_complete(data) {
        return Verdict::Stop("its report is not whole (it has no done line)".into());
    }
    let Some(def) = steps(job).into_iter().find(|d| d.name == step) else {
        return Verdict::Stop(format!("{step} is no step of this job"));
    };
    if let Some(l) = def.done.iter().find_map(|lead| line_starting(data, lead)) {
        return Verdict::Done(l);
    }
    // The starter's own verdict when it started nothing (REFUSED_..., NO_KEY, BAD_IMAGE, ...).
    if let Some(l) = line_starting(data, "start ") {
        return Verdict::Stop(l);
    }
    Verdict::Stop(format!("its report does not end with \"{}\"", def.done[0]))
}

/// The RAM-only gate's final report: whole, and from the gate (its header line). Earlier flushes have no done line.
pub fn gate_report_is_final(data: &[u8]) -> bool {
    result_complete(data) && result_has_line_starting(data, b"algate ")
}

// ---------------------------------------------------------------- what a job tells the interface

/// A job as it goes, for the interface's run screen.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "kind", rename_all = "camelCase")]
pub enum LoaderEvent {
    Log {
        line: String,
    },
    /// `index` counts from 0; `state` is "running", "done" or "failed".
    Step {
        index: usize,
        state: &'static str,
        text: String,
    },
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct StepOutcome {
    pub name: String,
    pub library: String,
    pub sha256: String,
    pub ok: bool,
    pub text: String,
    /// The library's report, as the camera left it.
    pub report: Option<String>,
}

#[derive(Debug, Clone, Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LoaderOutcome {
    pub ok: bool,
    /// "OK", "NO_CAMERA", "CAMERA_BETWEEN" (no camera in a mode a job can use, but one between its USB modes: the
    /// interface says to wait or replug), "STEP_REFUSED" (a check before sending, or a step's own report, said no) or
    /// "STOPPED".
    pub code: &'static str,
    pub message: String,
    pub done: usize,
    /// The step, counted from 0, the job stopped at.
    pub failed_at: Option<usize>,
    pub steps: Vec<StepOutcome>,
    pub log: Vec<String>,
    pub deviceinfo_sha256: Option<String>,
    /// A fetch: the gate's report, final or not.
    pub report: Option<String>,
    /// A fetch: the report is the gate's final one (and was deleted from the camera).
    pub final_report: bool,
    /// A fetch of the final report: what it says of the try (src/trial.rs).
    pub verdict: Option<crate::trial::TryVerdict>,
    /// "Why did the camera restart?": what the image processor's log says (src/keptlog.rs).
    pub restart: Option<crate::keptlog::Reading>,
}

impl LoaderOutcome {
    pub fn refused(code: &'static str, message: impl Into<String>) -> Self {
        LoaderOutcome {
            code,
            message: message.into(),
            ..Default::default()
        }
    }
}

fn text(b: &[u8]) -> String {
    String::from_utf8_lossy(b).into_owned()
}

fn outcome(done_message: &str, plan: &[PlanItem], r: PlanReport) -> LoaderOutcome {
    let ok = r.finished() && r.done == plan.len();
    let judged = r
        .stopped_at
        .and_then(|n| r.steps.get(n - 1))
        .is_some_and(|s| s.report.stopped.is_none());
    LoaderOutcome {
        ok,
        code: if ok {
            "OK"
        } else if judged {
            "STEP_REFUSED"
        } else {
            "STOPPED"
        },
        message: if ok {
            done_message.into()
        } else {
            r.stopped
                .as_ref()
                .map_or_else(|| "the job did not finish".into(), |e| e.text().to_string())
        },
        done: r.done,
        failed_at: r.stopped_at.map(|n| n - 1),
        deviceinfo_sha256: r
            .steps
            .first()
            .and_then(|s| s.report.deviceinfo.as_deref())
            .map(sha256_hex),
        steps: r
            .steps
            .iter()
            .zip(plan)
            .map(|(s, p)| StepOutcome {
                name: s.name.clone(),
                library: p.library.sha256().to_string(),
                sha256: s.sha256.clone(),
                ok: s.ok,
                text: s.text.clone(),
                report: s.report.result.as_deref().map(text),
            })
            .collect(),
        log: r.log,
        report: None,
        final_report: false,
        verdict: None,
        restart: None,
    }
}

/// One prepared job in a session on a camera already in service mode.
#[cfg(test)]
pub fn run_prepared(
    t: &mut dyn Transport,
    keys: &dyn KeySource,
    p: &Prepared,
    emit: &dyn Fn(LoaderEvent),
) -> LoaderOutcome {
    run_prepared_with_cancel(t, keys, p, None, emit)
}

/// The message of a job the person stopped: the interface (src/lib/runText.ts) takes this one word as their own stop, and
/// any other text as a reason of the app's or the camera's.
const STOPPED_BY_PERSON: &str = "Stopped";

fn stop_asked(cancel: Option<&AtomicBool>) -> bool {
    cancel.is_some_and(|c| c.load(Ordering::SeqCst))
}

/// [`run_prepared`], ended by the person's Stop: before the session nothing is sent at all; in it, the step in hand ends
/// first and nothing after it is sent. The only steps with one after them are the two that put the gate on the camera's
/// RAM disk, so a stopped job has written nothing to flash and started nothing.
fn run_prepared_with_cancel(
    t: &mut dyn Transport,
    keys: &dyn KeySource,
    p: &Prepared,
    cancel: Option<&AtomicBool>,
    emit: &dyn Fn(LoaderEvent),
) -> LoaderOutcome {
    run_plan(
        t,
        keys,
        &p.plan,
        &p.known,
        &|name, r| judge(p.job, name, r),
        p.job.done_message(),
        cancel,
        emit,
    )
}

/// A plan of pinned libraries in one session, each step's report judged by `judged_as` (the loader's jobs above; the RAM
/// patch of src/ram.rs, which gives no `cancel`: it is never ended between two of its steps).
#[allow(clippy::too_many_arguments)]
pub fn run_plan(
    t: &mut dyn Transport,
    keys: &dyn KeySource,
    plan: &[PlanItem],
    known: &Known,
    judged_as: &dyn Fn(&str, &StepReport) -> Verdict,
    done_message: &str,
    cancel: Option<&AtomicBool>,
    emit: &dyn Fn(LoaderEvent),
) -> LoaderOutcome {
    if stop_asked(cancel) {
        return LoaderOutcome::refused("STOPPED", STOPPED_BY_PERSON);
    }
    let opts = StepOptions {
        expect_deviceinfo: known.clone(),
        ..Default::default()
    };
    let count = plan.len();
    emit(LoaderEvent::Step {
        index: 0,
        state: "running",
        text: plan[0].name.clone(),
    });
    let mut judged = 0;
    let mut stopped_after = None;
    let mut judge_step = |n: usize, item: &PlanItem, r: &StepReport| {
        judged = n;
        let v = judged_as(&item.name, r);
        let (state, said) = match &v {
            Verdict::Done(t) => ("done", t.clone()),
            Verdict::Soft(t) | Verdict::Stop(t) => ("failed", t.clone()),
        };
        emit(LoaderEvent::Step {
            index: n - 1,
            state,
            text: said,
        });
        if matches!(v, Verdict::Done(_)) && n < count {
            if stop_asked(cancel) {
                stopped_after = Some(n);
                return Verdict::Stop("done, and stopped there, as asked".into());
            }
            emit(LoaderEvent::Step {
                index: n,
                state: "running",
                text: plan[n].name.clone(),
            });
        }
        v
    };
    let r = run_plan_session(t, keys, plan, &opts, &mut judge_step);
    // A step that stopped in its session was never judged.
    if let Some(n) = r.stopped_at.filter(|n| *n > judged) {
        emit(LoaderEvent::Step {
            index: n - 1,
            state: "failed",
            text: r
                .stopped
                .as_ref()
                .map(|e| e.text().to_string())
                .unwrap_or_default(),
        });
    }
    for line in &r.log {
        emit(LoaderEvent::Log { line: line.clone() });
    }
    let mut o = outcome(done_message, plan, r);
    if let Some(n) = stopped_after {
        // The person's own stop, not a refusal: step n was done, and nothing after it was sent.
        o.code = "STOPPED";
        o.message = STOPPED_BY_PERSON.into();
        o.done = n;
        o.failed_at = None;
        if let Some(s) = o.steps.last_mut() {
            s.ok = true;
        }
    }
    o
}

/// The RAM-only try's report, read back in a session on a camera already in service mode. No library is sent.
pub fn fetch_prepared(
    t: &mut dyn Transport,
    keys: &dyn KeySource,
    starter: Library,
    known: &Known,
    emit: &dyn Fn(LoaderEvent),
) -> LoaderOutcome {
    emit(LoaderEvent::Step {
        index: 0,
        state: "running",
        text: "read the report".into(),
    });
    let r = fetch_session(t, keys, starter, known, &gate_report_is_final);
    for line in &r.log {
        emit(LoaderEvent::Log { line: line.clone() });
    }
    let (ok, code, message) = match (&r.stopped, &r.result, r.is_final, r.result_cleared) {
        (Some(e), _, _, _) => (false, "STOPPED", e.text().to_string()),
        (None, None, _, _) => (false, "STEP_REFUSED", "There is no report on the camera: it was switched off fully (battery out) since the try, or the report was read and deleted already.".to_string()),
        (None, Some(_), false, _) => (false, "STEP_REFUSED", "The try's report is not finished yet: the gate is still at work. Try again in a minute; it stays on the camera.".to_string()),
        (None, Some(_), true, Some(true)) => (true, "OK", "The try's report was read and deleted from the camera.".to_string()),
        (None, Some(_), true, Some(false)) => (true, "OK", "The try's report was read and saved here, but could not be deleted from the camera: cold boot the camera (battery out for 10 seconds) before the next try.".to_string()),
        (None, Some(_), true, None) => (true, "OK", "The try's report was read and saved here, but deletion from the camera was not confirmed: cold boot before the next try.".to_string()),
    };
    emit(LoaderEvent::Step {
        index: 0,
        state: if ok { "done" } else { "failed" },
        text: message.clone(),
    });
    LoaderOutcome {
        ok,
        code,
        message,
        done: usize::from(ok),
        failed_at: (!ok).then_some(0),
        deviceinfo_sha256: r.deviceinfo.as_deref().map(sha256_hex),
        report: r.result.as_deref().map(text),
        final_report: r.is_final,
        log: r.log,
        steps: Vec::new(),
        verdict: None,
        restart: None,
    }
}

// ---------------------------------------------------------------- the real camera, keys and resources

/// The person's public card key: 64 hex digits, not all zero.
pub fn parse_card_key(hex: &str) -> Result<[u8; 32], String> {
    let hex = hex.trim().to_ascii_lowercase();
    let mut out = [0u8; 32];
    if hex.len() != 64 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("a card key's public half is 64 hex digits".into());
    }
    for (i, b) in out.iter_mut().enumerate() {
        *b = u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).map_err(|e| e.to_string())?;
    }
    if out.iter().all(|b| *b == 0) {
        return Err("a card key is not all zero".into());
    }
    Ok(out)
}

/// Sony-PMCA-RE's login keys, from the constants.py packed with the app, checked against its pin first.
pub fn login_keys(root: &Path) -> Result<alpk_engine::keys::PmcaKeys, String> {
    let dir = root.join("third_party").join("sony-pmca-re");
    let missing = "this app was built without Sony-PMCA-RE's login keys (the release build packs them: scripts/fetch-login-keys.mjs)";
    let pin: serde_json::Value = std::fs::read(dir.join("pin.json"))
        .ok()
        .and_then(|b| serde_json::from_slice(&b).ok())
        .ok_or(missing)?;
    let want = pin["files"]["pmca/usb/constants.py"]["sha256"]
        .as_str()
        .ok_or(missing)?;
    let bytes =
        std::fs::read(dir.join("pmca").join("usb").join("constants.py")).map_err(|_| missing)?;
    if sha256_hex(&bytes) != want {
        return Err("the packed constants.py is not the pinned one (SHA-256): install the app again. Nothing was sent.".into());
    }
    alpk_engine::keys::PmcaKeys::from_text(&String::from_utf8_lossy(&bytes))
        .map_err(|e| e.text().to_string())
}

/// Why a job ended before its session, as the interface's run screen takes it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refusal {
    pub code: &'static str,
    pub message: String,
}

pub fn refusal(code: &'static str, message: impl Into<String>) -> Refusal {
    Refusal {
        code,
        message: message.into(),
    }
}

impl From<Refusal> for LoaderOutcome {
    fn from(r: Refusal) -> Self {
        LoaderOutcome::refused(r.code, r.message)
    }
}

/// Whom the camera says it is, in Mass Storage: its answer to the model query (`queried`), or, when it answered only busy
/// (None), the product name of its USB descriptor. Ok: the line to log before it is switched to service mode. A job that
/// writes needs one of the two to name `model`; one that only reads goes on without either, as the kits do.
/// `names`: every name this firmware's own files give the body (the catalogue's `names`; empty when they give only the
/// model). The FX6's update serves the ILME-FX6, the ILME-FX6V and the ILME-FX6T, and a camera says the one it was sold as
/// (issue 18: an FX6 that names itself ILME-FX6V). No other name is taken for the model.
fn model_check(
    queried: Option<&str>,
    descriptor: Option<&str>,
    model: &str,
    names: &[String],
    writes: bool,
) -> Result<String, Refusal> {
    use alpk_engine::usb::modelinfo::busy_text;
    let descriptor = descriptor.map(str::trim).filter(|d| !d.is_empty());
    let is = |n: &str| n == model || names.iter().any(|x| x == n);
    let said = |n: &str| {
        if n == model {
            n.to_string()
        } else {
            format!("{n} (a name this firmware's own files give the {model})")
        }
    };
    match (queried, descriptor) {
        (Some(m), _) if !is(m) => Err(refusal(
            "STEP_REFUSED",
            format!("The camera says it is a {m}, not the {model} this was set up for. Nothing was sent."),
        )),
        (Some(m), _) => Ok(format!("The camera says it is a {}; switching it to service mode", said(m))),
        (None, Some(d)) if is(d) => Ok(format!(
            "The camera did not answer the model query (busy); its USB descriptor names it a {}: switching it to service mode",
            said(d)
        )),
        (None, _) if !writes => Ok(
            "The camera did not give its model (busy); this job writes nothing, so it goes on as the kits do, without it: switching it to service mode"
                .into(),
        ),
        (None, Some(d)) => Err(refusal(
            "STEP_REFUSED",
            format!("The camera's USB descriptor names it a {d}, not the {model} this was set up for, and {}.", busy_text()),
        )),
        (None, None) => Err(refusal(
            "STEP_REFUSED",
            format!(
                "This job writes to the camera, so it needs the camera's model: its USB descriptor gives no name, and {}.",
                busy_text()
            ),
        )),
    }
}

/// Every name the catalogue's firmware files give this body and firmware (empty: only its model).
pub fn names_of<'a>(cat: &'a Catalogue, model: &str, firmware: &str) -> &'a [String] {
    cat.firmware(model, firmware)
        .map(|f| f.names.as_slice())
        .unwrap_or(&[])
}

/// No camera in a mode a job can use: "CAMERA_BETWEEN" when one is between its USB modes (after a service session it
/// shows as another device for a while), else "NO_CAMERA".
fn none_found(between: &[alpk_engine::usb::Between]) -> Refusal {
    let e = alpk_engine::usb::none_found(between, "Mass Storage or service mode");
    refusal(
        if between.is_empty() {
            "NO_CAMERA"
        } else {
            "CAMERA_BETWEEN"
        },
        e.text(),
    )
}

/// The one camera, switched to service mode and opened. In Mass Storage its model is asked first and must be `model`, or
/// one of `names` ([`model_check`]: a camera that answers only busy is named by its USB descriptor). A Stop asked by then
/// leaves the camera in Mass Storage.
pub fn open_service(
    model: &str,
    names: &[String],
    writes: bool,
    cancel: Option<&AtomicBool>,
    emit: &dyn Fn(LoaderEvent),
) -> Result<Box<dyn Transport>, Refusal> {
    use alpk_engine::usb::{self, Access, Mode};
    use std::time::Duration;
    let stopped = |e: Error| refusal("STOPPED", e.text());
    let cameras = usb::find_cameras().map_err(|e| refusal("NO_CAMERA", e.text()))?;
    if cameras.is_empty() {
        return Err(none_found(&usb::find_between().unwrap_or_default()));
    }
    let found = usb::one_camera(cameras).map_err(|e| refusal("NO_CAMERA", e.text()))?;
    let needs_driver = |f: &usb::Found| {
        match &f.access {
        Access::NeedsDriver { driver } => Err(refusal(
            "STEP_REFUSED",
            format!("The camera has Windows' {driver} driver: set up the camera driver first (Find my camera). Nothing was sent."),
        )),
        _ => Ok(()),
    }
    };
    needs_driver(&found)?;
    emit(LoaderEvent::Log {
        line: format!("Camera: {}", found.describe()),
    });
    let service = if found.mode == Mode::MassStorage {
        use usb::modelinfo::{ask_model_logged, ModelAnswer, BUSY_FOR};
        let mut t = usb::open(&found).map_err(stopped)?;
        let answer = ask_model_logged(t.as_mut(), BUSY_FOR, &mut |line| {
            emit(LoaderEvent::Log { line })
        })
        .map_err(stopped)?;
        let queried = match &answer {
            ModelAnswer::Model(m) => Some(m.model.as_str()),
            ModelAnswer::Busy => None,
        };
        let line = model_check(queried, found.product.as_deref(), model, names, writes)?;
        if stop_asked(cancel) {
            return Err(refusal("STOPPED", STOPPED_BY_PERSON));
        }
        emit(LoaderEvent::Log { line });
        usb::switch_to_service(t.as_mut()).map_err(stopped)?;
        drop(t);
        usb::wait_for_service(Duration::from_secs(10)).map_err(stopped)?
    } else if writes {
        return Err(refusal(
            "STEP_REFUSED",
            "The camera is already in service mode, where its model cannot be read. Switch it off and on with USB Connection set to Mass Storage, then try again. Nothing was sent.",
        ));
    } else {
        emit(LoaderEvent::Log {
            line: "The camera is already in service mode: its model was not read (this job writes nothing)".into(),
        });
        found
    };
    needs_driver(&service)?;
    usb::open(&service).map_err(stopped)
}

// ---------------------------------------------------------------- the commands

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LoaderRequest {
    pub job: Job,
    pub model: String,
    pub firmware: String,
    /// A public card key typed in (developer mode), 64 hex digits; else this computer's own (src/card.rs).
    pub card_key: Option<String>,
    /// Install: the link of the report the person sent of this camera's RAM-only try (src/trial.rs).
    #[serde(default)]
    pub report_link: Option<String>,
    /// Install with a typed card key (developer mode): the camera application's process id the try's report names. With
    /// this computer's own key the core takes it from the kept try instead.
    #[serde(default)]
    pub app_pid: Option<u32>,
}

/// The person's Stop, set by `loader_cancel` and read before the camera is switched and between a job's steps.
#[derive(Clone, Default)]
pub struct CancelFlag(pub std::sync::Arc<AtomicBool>);

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct FetchRequest {
    pub model: String,
    pub firmware: String,
    pub card_key: Option<String>,
}

/// What every job needs before it touches the camera: the app's resources, the loader build's index, the person's card
/// key, the built-in catalogue and the login keys.
struct Ready {
    root: PathBuf,
    index: Index,
    key: Option<[u8; 32]>,
    /// The key was typed in (the maintainers' route), not this computer's own.
    typed: bool,
    /// This computer's card key folder.
    store: crate::card::KeyStore,
    cat: &'static Catalogue,
    keys: alpk_engine::keys::PmcaKeys,
}

fn ready(app: &tauri::AppHandle, card_key: Option<&str>) -> Result<Ready, Refusal> {
    use tauri::Manager;
    let refuse = |m: String| refusal("STEP_REFUSED", m);
    let root = app
        .path()
        .resource_dir()
        .map_err(|e| refuse(format!("the app's resources could not be found: {e}")))?;
    let index = std::fs::read(root.join("loader").join("loaders.json"))
        .map_err(|_| refuse("this app was built without the start-up loader's files (`npm run loader` makes them)".into()))
        .and_then(|b| parse_index(&b).map_err(refuse))?;
    // A key typed in (developer mode) wins; else this computer's own card key, when one has been made.
    let store = crate::card::KeyStore::of_app(app).map_err(refuse)?;
    let typed = card_key.is_some_and(|k| !k.trim().is_empty());
    let key = match card_key.filter(|k| !k.trim().is_empty()) {
        Some(k) => Some(parse_card_key(k).map_err(refuse)?),
        None => store.public().map_err(refuse)?,
    };
    let cat = catalogue::built_in().map_err(refuse)?;
    let keys = login_keys(&root).map_err(refuse)?;
    Ok(Ready {
        root,
        index,
        key,
        typed,
        store,
        cat,
        keys,
    })
}

fn job_on_camera(
    app: &tauri::AppHandle,
    request: &LoaderRequest,
    cancel: &AtomicBool,
    emit: &dyn Fn(LoaderEvent),
) -> Result<LoaderOutcome, Refusal> {
    let r = ready(app, request.card_key.as_deref())?;
    // The owner's rule for installing with the app, with this computer's own key (src/trial.rs): its answer is the camera
    // application's process id the kept try names. A typed key (developer mode) brings its own.
    let mut app_pid = None;
    if request.job == Job::Install && !r.typed {
        let key = r
            .key
            .ok_or_else(|| refusal("STEP_REFUSED", "Install needs this computer's card key: make one in the Card step first. Nothing was sent."))?;
        let id = crate::card::info_of(&key).key_id;
        app_pid = Some(
            crate::trial::install_allowed(
                &crate::trial::Tries::new(r.store.dir()),
                &request.model,
                &request.firmware,
                &id,
                request.report_link.as_deref(),
            )
            .map_err(|m| refusal("STEP_REFUSED", m))?,
        );
    } else if request.job == Job::Install {
        app_pid = request.app_pid;
    }
    let p = prepare(
        request.job,
        &request.model,
        &request.firmware,
        r.key,
        app_pid,
        r.cat,
        &r.index,
        &Resources(r.root.clone()),
    )
    .map_err(|m| refusal("STEP_REFUSED", m))?;
    emit(LoaderEvent::Log {
        line: format!(
            "Loader {} build {} for {} {}",
            r.index.version, r.index.build_id, p.model, p.firmware
        ),
    });
    let mut t = open_service(
        &p.model,
        names_of(r.cat, &p.model, &p.firmware),
        p.job.writes(),
        Some(cancel),
        emit,
    )?;
    Ok(run_prepared_with_cancel(
        t.as_mut(),
        &r.keys,
        &p,
        Some(cancel),
        emit,
    ))
}

fn fetch_on_camera(
    app: &tauri::AppHandle,
    request: &FetchRequest,
    emit: &dyn Fn(LoaderEvent),
) -> Result<LoaderOutcome, Refusal> {
    let r = ready(app, request.card_key.as_deref())?;
    let (starter, known) = prepare_fetch(
        &request.model,
        &request.firmware,
        r.key,
        r.cat,
        &r.index,
        &Resources(r.root.clone()),
    )
    .map_err(|m| refusal("STEP_REFUSED", m))?;
    let mut t = open_service(
        &request.model,
        names_of(r.cat, &request.model, &request.firmware),
        false,
        None,
        emit,
    )?;
    let mut o = fetch_prepared(t.as_mut(), &r.keys, starter, &known, emit);
    // The final report: what it says of the try, and a try that worked with this computer's own key is kept.
    if let (true, Some(report), Some(key)) = (o.final_report, o.report.as_deref(), r.key) {
        let id = crate::card::info_of(&key).key_id;
        let v = crate::trial::judge(report, &id);
        emit(LoaderEvent::Log {
            line: format!(
                "The try {}: {}",
                if v.worked {
                    "worked"
                } else {
                    "did not count as worked"
                },
                v.why
            ),
        });
        if v.worked && !r.typed {
            let rec = crate::trial::TryRecord {
                model: request.model.clone(),
                firmware: request.firmware.clone(),
                key_id: id,
                when_utc: std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .map(|d| d.as_secs())
                    .unwrap_or(0),
                report_sha256: sha256_hex(report.as_bytes()),
                applied: v.applied + v.already,
                of: v.of,
                app_pid: v.app_pid,
            };
            if let Err(e) = crate::trial::Tries::new(r.store.dir()).keep(rec) {
                o.message = format!(
                    "{} But the try could not be kept on this computer: {e}",
                    o.message
                );
            }
        }
        o.verdict = Some(v);
    }
    Ok(o)
}

/// Ask the running loader job to stop: the step talking to the camera ends first. With no job running it does nothing, as
/// the next `loader_run` clears it.
#[tauri::command]
pub fn loader_cancel(cancel: tauri::State<'_, CancelFlag>) {
    cancel.0.store(true, Ordering::SeqCst);
}

/// One of the loader's jobs on the connected camera. The interface asks the person first for every job that writes.
#[tauri::command]
pub async fn loader_run(
    app: tauri::AppHandle,
    cancel: tauri::State<'_, CancelFlag>,
    request: LoaderRequest,
    on_event: tauri::ipc::Channel<LoaderEvent>,
) -> Result<LoaderOutcome, String> {
    let flag = cancel.0.clone();
    flag.store(false, Ordering::SeqCst);
    tauri::async_runtime::spawn_blocking(move || {
        let emit = |e: LoaderEvent| {
            let _ = on_event.send(e);
        };
        job_on_camera(&app, &request, &flag, &emit).unwrap_or_else(Into::into)
    })
    .await
    .map_err(|e| format!("The loader step stopped: {e}"))
}

/// Read the RAM-only try's report back from the connected camera. Writes nothing; the report is deleted from the camera
/// only when it is the gate's final one.
#[tauri::command]
pub async fn loader_fetch(
    app: tauri::AppHandle,
    request: FetchRequest,
    on_event: tauri::ipc::Channel<LoaderEvent>,
) -> Result<LoaderOutcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let emit = |e: LoaderEvent| {
            let _ = on_event.send(e);
        };
        fetch_on_camera(&app, &request, &emit).unwrap_or_else(Into::into)
    })
    .await
    .map_err(|e| format!("Reading the report stopped: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use alpk_bundle::key::KEY_FIELD_MARK;
    use alpk_engine::sim::{HashKind, SimCamera, TestKeys};
    use alpk_engine::{auth, guard};
    use std::cell::RefCell;

    const MODEL: &str = "ILCE-7M4";
    const FW: &str = "6.02";
    const KEY: [u8; 32] = [7; 32];
    const INFO: &[u8] = b"<DeviceInfo>simulated</DeviceInfo>";

    #[test]
    fn a_camera_between_usb_modes_has_its_own_code() {
        let r = none_found(&[]);
        assert_eq!(r.code, "NO_CAMERA");
        let r = none_found(&[alpk_engine::usb::Between {
            vid: 0x054c,
            pid: 0x096f,
            product: None,
        }]);
        assert_eq!(r.code, "CAMERA_BETWEEN");
        assert!(r.message.contains("054c:096f"), "{}", r.message);
    }

    #[test]
    fn the_model_comes_from_the_query_or_when_busy_from_the_usb_descriptor() {
        // Answered: it must be the model, whatever the job and the descriptor.
        assert!(model_check(Some(MODEL), None, MODEL, &[], true).is_ok());
        let wrong = model_check(Some("ILCE-7SM3"), Some(MODEL), MODEL, &[], false).unwrap_err();
        assert_eq!(wrong.code, "STEP_REFUSED");
        assert!(wrong.message.contains("ILCE-7SM3"));
        // Busy: the descriptor names it, so a job that writes goes on, and the log says where the model came from.
        let line = model_check(None, Some(" ILCE-7M4 "), MODEL, &[], true).unwrap();
        assert!(
            line.contains("USB descriptor names it a ILCE-7M4"),
            "{line}"
        );
        // Busy and the descriptor names another body, or none: a job that writes is refused, one that reads goes on.
        for d in [Some("ILCE-1"), None, Some("  ")] {
            let r = model_check(None, d, MODEL, &[], true).unwrap_err();
            assert_eq!(r.code, "STEP_REFUSED");
            assert!(r.message.contains("busy"), "{}", r.message);
            assert!(model_check(None, d, MODEL, &[], false)
                .unwrap()
                .contains("writes nothing"));
        }
    }

    #[test]
    fn a_name_the_firmwares_own_files_give_the_body_counts_as_the_model_and_no_other_does() {
        // Issue 18: an FX6 names itself ILME-FX6V in its USB descriptor while it answers busy to the model query.
        let fx6 = "ILME-FX6";
        let names: Vec<String> = ["ILME-FX6", "ILME-FX6T", "ILME-FX6V"]
            .map(String::from)
            .to_vec();
        let line = model_check(None, Some("ILME-FX6V"), fx6, &names, true).unwrap();
        assert!(
            line.contains(
                "names it a ILME-FX6V (a name this firmware's own files give the ILME-FX6)"
            ),
            "{line}"
        );
        let line = model_check(Some("ILME-FX6T"), None, fx6, &names, true).unwrap();
        assert!(line.contains("says it is a ILME-FX6T (a name"), "{line}");
        // The model itself reads as before.
        let line = model_check(Some(fx6), None, fx6, &names, true).unwrap();
        assert_eq!(
            line,
            "The camera says it is a ILME-FX6; switching it to service mode"
        );
        // A name that is not in the list is refused as before: a longer name, a shorter one, another body, another case.
        for other in [
            "ILME-FX6VK",
            "ILME-FX",
            "ILME-FX3",
            "ILME-FX30",
            "ilme-fx6v",
            "ILCE-7M4",
        ] {
            let r = model_check(None, Some(other), fx6, &names, true).unwrap_err();
            assert_eq!(r.code, "STEP_REFUSED", "{other}");
            let r = model_check(Some(other), Some("ILME-FX6V"), fx6, &names, false).unwrap_err();
            assert!(r.message.contains(other), "{}", r.message);
        }
        // The list is this body's and firmware's only: without it the same camera is refused, and the list of another body
        // does not make an FX6V an FX3.
        assert!(model_check(None, Some("ILME-FX6V"), fx6, &[], true).is_err());
        assert!(model_check(
            None,
            Some("ILME-FX6V"),
            "ILME-FX3",
            &["ILME-FX3".to_string()],
            true
        )
        .is_err());
    }

    #[test]
    fn the_catalogue_built_into_the_app_gives_the_fx6_its_names_and_no_other_body_any() {
        let cat = crate::catalogue::built_in().expect("the catalogue");
        assert_eq!(
            names_of(cat, "ILME-FX6", "6.02"),
            ["ILME-FX6", "ILME-FX6T", "ILME-FX6V"]
        );
        for cam in &cat.cameras {
            for f in &cam.firmware {
                if cam.model != "ILME-FX6" {
                    assert!(f.names.is_empty(), "{} {}", cam.model, f.firmware);
                }
            }
        }
        assert!(names_of(cat, "NO-SUCH", "1.00").is_empty());
    }

    /// Made-up libraries, one per file name; the starter, status and install libraries carry a key field.
    fn made_up(file: &str) -> Vec<u8> {
        let mut b: Vec<u8> = file.bytes().cycle().take(400).collect();
        if ["libJit_alstart.so", "libJit_alstat.so", "libJit_alinst.so"].contains(&file) {
            b.extend_from_slice(&KEY_FIELD_MARK);
            b.extend_from_slice(&[0; 32]);
        }
        if file == INSTALL_LIB {
            b.extend_from_slice(&alpk_bundle::key::PID_FIELD_MARK);
            b.extend_from_slice(&[0; 16]);
        }
        b
    }

    const FILES: [&str; 9] = [
        "libJit_alstat.so",
        "libJit_alprobe.so",
        "libJit_alput1_ram.so",
        "libJit_alput2_ram.so",
        "libJit_alstart.so",
        "libJit_alput1.so",
        "libJit_alput2.so",
        "libJit_alinst.so",
        "libJit_aluninst.so",
    ];

    struct Made;
    impl LibSource for Made {
        fn read(&self, _: &str, _: &str, file: &str) -> Result<Vec<u8>, String> {
            Ok(made_up(file))
        }
    }

    fn index(installable: bool) -> Index {
        let files = FILES
            .iter()
            .map(|f| {
                let b = made_up(f);
                (
                    f.to_string(),
                    Pin {
                        size: b.len() as u64,
                        sha256: sha256_hex(&b),
                    },
                )
            })
            .collect();
        Index {
            format: "alloaders/1".into(),
            version: "1.8".into(),
            build_id: "test".into(),
            bodies: vec![IndexBody {
                model: MODEL.into(),
                firmware: FW.into(),
                installable,
                files,
            }],
        }
    }

    fn cat(loader: &str) -> Catalogue {
        let text = format!(
            r#"{{"format":"alcatalogue/1","content":"x","features":[],"cameras":[{{"model":"{MODEL}","name":"Alpha 7 IV",
            "firmware":[{{"firmware":"{FW}","version_txt":"v","deviceinfo":{{"size":{},"sha256":"{}"}},"loader":{loader}}}]}}]}}"#,
            INFO.len(),
            sha256_hex(INFO)
        );
        catalogue::parse(text.as_bytes()).unwrap()
    }

    fn installable() -> Catalogue {
        cat(r#"{"installable":true,"recipe":"r"}"#)
    }

    /// A library's report as the loader writes it: its number counts the bytes before the line and the line's own words
    /// up to the number, as `put` had them buffered.
    fn report(lines: &str) -> Vec<u8> {
        let lead = "== done, bytes written before this line: ";
        let body = format!("readcheck 1 level 1\neuid 0\n{lines}");
        let out = format!("{body}{lead}{}\n", body.len() + lead.len()).into_bytes();
        assert!(result_complete(&out));
        out
    }

    fn camera(p: &Prepared, reports: &[&str]) -> SimCamera {
        let mut c = SimCamera::new(0x0336, HashKind::Sha256);
        for (item, lines) in p.plan.iter().zip(reports) {
            c.results
                .insert(item.library.sha256().to_string(), report(lines));
        }
        c
    }

    fn run(p: &Prepared, c: &mut SimCamera) -> (LoaderOutcome, Vec<LoaderEvent>) {
        let events = RefCell::new(Vec::new());
        let o = run_prepared(c, &TestKeys::made_up(), p, &|e| events.borrow_mut().push(e));
        (o, events.into_inner())
    }

    fn steps_of(events: &[LoaderEvent]) -> Vec<(usize, &'static str)> {
        events
            .iter()
            .filter_map(|e| match e {
                LoaderEvent::Step { index, state, .. } => Some((*index, *state)),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn a_try_sends_the_two_parts_and_the_keyed_starter_in_one_session() {
        let p = prepare(
            Job::Try,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        assert_eq!(
            p.plan.iter().map(|i| i.name.as_str()).collect::<Vec<_>>(),
            ["part 1", "part 2", "start"]
        );
        assert_eq!(
            alpk_bundle::key::get_key(p.plan[2].library.bytes()).unwrap(),
            Some(KEY)
        );
        assert_eq!(p.known, Known::Sha256(sha256_hex(INFO)));
        let mut c = camera(
            &p,
            &[
                "DONE: part 1 of 2 is on the RAM disk (1 bytes, read back); send part 2 next\n",
                "DONE: the gate is on the RAM disk (2 bytes, read back, its SHA-256 this build's)\n",
                "card key: set (32 bytes, from the key field)\nstart SPAWNED\n",
            ],
        );
        let (o, events) = run(&p, &mut c);
        assert!(o.ok, "{o:?}");
        assert_eq!((o.code, o.done, o.failed_at), ("OK", 3, None));
        assert_eq!(c.loads, 3);
        assert_eq!(
            steps_of(&events),
            [
                (0, "running"),
                (0, "done"),
                (1, "running"),
                (1, "done"),
                (2, "running"),
                (2, "done")
            ]
        );
        assert_eq!(o.steps[2].text, "start SPAWNED");
        assert!(o.steps[2]
            .report
            .as_deref()
            .unwrap()
            .contains("start SPAWNED"));
        assert_eq!(
            o.deviceinfo_sha256.as_deref(),
            Some(sha256_hex(INFO).as_str())
        );
    }

    #[test]
    fn a_starter_that_refuses_stops_the_try_with_its_own_words() {
        let p = prepare(
            Job::Try,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        let mut c = camera(
            &p,
            &[
                "DONE: part 1 of 2 is on the RAM disk (1 bytes)\n",
                "DONE: the gate is on the RAM disk (2 bytes)\n",
                "start REFUSED_TRIED (a RAM try already ran in this battery session: take the battery out for 10 s, then try again)\n",
            ],
        );
        let (o, events) = run(&p, &mut c);
        assert_eq!(
            (o.ok, o.code, o.failed_at),
            (false, "STEP_REFUSED", Some(2))
        );
        assert!(o.message.contains("REFUSED_TRIED"), "{}", o.message);
        assert_eq!(steps_of(&events).last(), Some(&(2, "failed")));
    }

    #[test]
    fn a_not_done_line_stops_the_session_and_nothing_after_it_is_sent() {
        let p = prepare(
            Job::Install,
            MODEL,
            FW,
            Some(KEY),
            Some(514),
            &installable(),
            &index(true),
            &Made,
        )
        .unwrap();
        let mut c = camera(
            &p,
            &[
                "NOT DONE: /version.txt is not 6.02's; nothing is written\n",
                "x\n",
                "x\n",
            ],
        );
        let (o, events) = run(&p, &mut c);
        assert_eq!(
            (o.ok, o.code, o.failed_at, c.loads),
            (false, "STEP_REFUSED", Some(0), 1)
        );
        assert!(o.message.contains("NOT DONE: /version.txt"));
        assert_eq!(steps_of(&events), [(0, "running"), (0, "failed")]);
    }

    #[test]
    fn install_is_judged_by_its_installed_line() {
        let p = prepare(
            Job::Install,
            MODEL,
            FW,
            Some(KEY),
            Some(514),
            &installable(),
            &index(true),
            &Made,
        )
        .unwrap();
        assert_eq!(
            alpk_bundle::key::get_key(p.plan[2].library.bytes()).unwrap(),
            Some(KEY)
        );
        // The install library carries the camera application's process id of the camera's own try; no other library does.
        assert_eq!(
            alpk_bundle::key::get_pid(p.plan[2].library.bytes()).unwrap(),
            Some(514)
        );
        assert!(p.plan[..2]
            .iter()
            .all(|i| alpk_bundle::key::pid_field(i.library.bytes()).is_err()));
        let none = prepare(
            Job::Install,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &index(true),
            &Made,
        );
        assert!(none
            .err()
            .is_some_and(|m| m.contains("process id") && m.contains("Nothing was sent")));
        let mut c = camera(
            &p,
            &[
                "DONE: part 1 of 2 is on the RAM disk (1 bytes)\n",
                "DONE: the gate is on the RAM disk (2 bytes)\n",
                "DONE: ArcaneLantern Boot 1.8 (it applies ALANTERN.BIN) is installed; the load line was written last and reads back.\n",
            ],
        );
        let (o, _) = run(&p, &mut c);
        assert!(o.ok, "{o:?}");
        assert!(o.message.contains("installed"));
    }

    #[test]
    fn remove_takes_nothing_to_do_as_done() {
        for line in [
            "NOTHING TO DO: no load line, no /etc/alboot\n",
            "DONE: the load line and /etc/alboot are gone; the next start is a stock one\n",
        ] {
            let p = prepare(
                Job::Remove,
                MODEL,
                FW,
                None,
                None,
                &installable(),
                &index(true),
                &Made,
            )
            .unwrap();
            let mut c = camera(&p, &[line]);
            let (o, _) = run(&p, &mut c);
            assert!(o.ok, "{line}: {o:?}");
        }
    }

    #[test]
    fn status_and_probe_need_no_key_and_status_takes_one_when_given() {
        let p = prepare(
            Job::Status,
            MODEL,
            FW,
            None,
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        assert_eq!(
            alpk_bundle::key::get_key(p.plan[0].library.bytes()).unwrap(),
            None
        );
        let mut c = camera(
            &p,
            &["loader: none\nDONE: status read; nothing is written\n"],
        );
        let (o, _) = run(&p, &mut c);
        assert!(o.ok, "{o:?}");
        let keyed = prepare(
            Job::Status,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        assert_eq!(
            alpk_bundle::key::get_key(keyed.plan[0].library.bytes()).unwrap(),
            Some(KEY)
        );
        let p = prepare(
            Job::Probe,
            MODEL,
            FW,
            None,
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        let mut c = camera(&p, &["END: probe done\n"]);
        assert!(run(&p, &mut c).0.ok);
    }

    #[test]
    fn a_report_without_its_done_line_or_its_outcome_is_not_done() {
        let p = prepare(
            Job::Status,
            MODEL,
            FW,
            None,
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        let mut c = camera(&p, &["something else\n"]);
        let (o, _) = run(&p, &mut c);
        assert_eq!((o.ok, o.code), (false, "STEP_REFUSED"));
        let mut c = SimCamera::new(0x0336, HashKind::Sha256);
        c.results.insert(
            p.plan[0].library.sha256().to_string(),
            b"readcheck 1 level 1\neuid 0\nDONE: status read; nothing is written\n".to_vec(),
        );
        let (o, _) = run(&p, &mut c);
        assert!(!o.ok);
        assert!(o.steps[0].text.contains("not whole"), "{:?}", o.steps[0]);
    }

    #[test]
    fn a_wrong_known_answer_stops_before_any_library_is_sent() {
        let p = prepare(
            Job::Try,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &index(false),
            &Made,
        )
        .unwrap();
        let mut c = camera(&p, &["x\n", "x\n", "x\n"]);
        c.files.insert(
            guard::KNOWN_PATH.to_vec(),
            b"<DeviceInfo>another</DeviceInfo>".to_vec(),
        );
        let (o, events) = run(&p, &mut c);
        assert_eq!(
            (o.ok, o.code, o.failed_at, c.loads),
            (false, "STOPPED", Some(0), 0)
        );
        assert!(o.message.contains("not the expected one"));
        assert_eq!(steps_of(&events).last(), Some(&(0, "failed")));
    }

    #[test]
    fn what_is_refused_before_anything_is_sent() {
        let no_loader = cat("null");
        let e = |r: Result<Prepared, String>| r.err().unwrap_or_default();
        assert!(e(prepare(
            Job::Status,
            MODEL,
            FW,
            None,
            None,
            &no_loader,
            &index(true),
            &Made
        ))
        .contains("no start-up loader"));
        assert!(e(prepare(
            Job::Status,
            MODEL,
            "9.99",
            None,
            None,
            &installable(),
            &index(true),
            &Made
        ))
        .contains("firmware 9.99"));
        assert!(e(prepare(
            Job::Try,
            MODEL,
            FW,
            None,
            None,
            &installable(),
            &index(true),
            &Made
        ))
        .contains("card key"));
        assert!(e(prepare(
            Job::Install,
            MODEL,
            FW,
            Some(KEY),
            Some(514),
            &installable(),
            &index(false),
            &Made
        ))
        .contains("RAM-only try only"));
        let ram_only = cat(r#"{"installable":false,"recipe":"r"}"#);
        assert!(e(prepare(
            Job::Install,
            MODEL,
            FW,
            Some(KEY),
            Some(514),
            &ram_only,
            &index(true),
            &Made
        ))
        .contains("RAM-only try only"));
        // A RAM-only build (only the route's files): status and remove say why, and the try is prepared.
        let mut ram_build = index(false);
        ram_build.bodies[0].files.retain(|f, _| {
            [
                PART1_RAM.file,
                PART2_RAM.file,
                STARTER.file,
                "libJit_alprobe.so",
            ]
            .contains(&f.as_str())
        });
        for (job, why) in [
            (Job::Status, "no status to read"),
            (Job::Remove, "nothing to remove"),
        ] {
            let m = e(prepare(
                job, MODEL, FW, None, None, &ram_only, &ram_build, &Made,
            ));
            assert!(m.contains("RAM-only try only") && m.contains(why), "{m}");
        }
        assert!(prepare(
            Job::Try,
            MODEL,
            FW,
            Some(KEY),
            None,
            &ram_only,
            &ram_build,
            &Made
        )
        .is_ok());
        assert!(prepare(
            Job::Probe,
            MODEL,
            FW,
            None,
            None,
            &ram_only,
            &ram_build,
            &Made
        )
        .is_ok());
        let mut other = index(true);
        other.bodies[0].model = "ILCE-7CM2".into();
        assert!(e(prepare(
            Job::Status,
            MODEL,
            FW,
            None,
            None,
            &installable(),
            &other,
            &Made
        ))
        .contains("no loader build"));
        // A packed library that is not the one built.
        let mut changed = index(true);
        changed.bodies[0]
            .files
            .get_mut("libJit_alput1_ram.so")
            .unwrap()
            .sha256 = "00".repeat(32);
        assert!(e(prepare(
            Job::Try,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &changed,
            &Made
        ))
        .contains("not the one built"));
        // A library that should take the key but has no key field.
        struct NoField;
        impl LibSource for NoField {
            fn read(&self, _: &str, _: &str, file: &str) -> Result<Vec<u8>, String> {
                Ok(made_up(file)[..400].to_vec())
            }
        }
        let mut short = index(true);
        for (f, pin) in short.bodies[0].files.iter_mut() {
            let b = NoField.read(MODEL, FW, f).unwrap();
            *pin = Pin {
                size: b.len() as u64,
                sha256: sha256_hex(&b),
            };
        }
        assert!(e(prepare(
            Job::Try,
            MODEL,
            FW,
            Some(KEY),
            None,
            &installable(),
            &short,
            &NoField
        ))
        .contains("key field"));
    }

    #[test]
    fn a_fetch_takes_only_the_gates_final_report() {
        let (starter, known) =
            prepare_fetch(MODEL, FW, Some(KEY), &installable(), &index(false), &Made).unwrap();
        let fetch = |result: Option<Vec<u8>>| {
            let mut c = SimCamera::new(0x0336, HashKind::Sha256);
            if let Some(r) = result {
                c.files.insert(guard::RESULT_PATH.to_vec(), r);
            }
            let o = fetch_prepared(
                &mut c,
                &TestKeys::made_up(),
                starter.clone(),
                &known,
                &|_| {},
            );
            (o, c)
        };
        let gate =
            "algate 1.8 build x: the gate of ArcaneLantern Boot 1.8, RAM-ONLY\napplied 9 of 10\n";
        let (o, c) = fetch(Some(report(gate)));
        assert_eq!((o.ok, o.final_report, c.loads), (true, true, 0));
        assert!(!c.files.contains_key(guard::RESULT_PATH));
        assert!(o.report.unwrap().contains("applied 9 of 10"));
        let (o, c) = fetch(Some(
            b"readcheck 1 level 1\neuid 0\nalgate 1.8 build x\nworking\n".to_vec(),
        ));
        assert_eq!(
            (o.ok, o.code, o.final_report),
            (false, "STEP_REFUSED", false)
        );
        assert!(o.message.contains("not finished"));
        assert!(c.files.contains_key(guard::RESULT_PATH));
        let (o, _) = fetch(None);
        assert_eq!((o.ok, o.code), (false, "STEP_REFUSED"));
        assert!(o.message.contains("no report"));
        // The starter's own report is whole but is not the gate's.
        assert!(!gate_report_is_final(&report("start SPAWNED\n")));
    }

    #[test]
    fn fetch_reports_honestly_when_result_deletion_fails() {
        let (starter, known) =
            prepare_fetch(MODEL, FW, Some(KEY), &installable(), &index(false), &Made).unwrap();
        struct NoDeleteResult(SimCamera);
        impl Transport for NoDeleteResult {
            fn vendor_out(&mut self, req: u8, val: u16, idx: u16) -> Result<(), Error> {
                self.0.vendor_out(req, val, idx)
            }
            fn product_id(&self) -> u16 {
                self.0.product_id()
            }
            fn write(&mut self, data: &[u8]) -> Result<(), Error> {
                // Keep result file intact across delete so fetch_session observes result_cleared == Some(false).
                let saved = self.0.files.get(guard::RESULT_PATH).cloned();
                let res = self.0.write(data);
                if let Some(s) = saved {
                    self.0.files.insert(guard::RESULT_PATH.to_vec(), s);
                }
                res
            }
            fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
                self.0.read(max_len)
            }
        }
        let mut inner = SimCamera::new(0x0336, HashKind::Sha256);
        let gate =
            "algate 1.9 build x: the gate of ArcaneLantern Boot 1.9, RAM-ONLY\napplied 9 of 10\n";
        inner
            .files
            .insert(guard::RESULT_PATH.to_vec(), report(gate));
        let mut t = NoDeleteResult(inner);
        let o = fetch_prepared(&mut t, &TestKeys::made_up(), starter, &known, &|_| {});
        assert!(o.ok && o.final_report);
        assert!(
            !o.message.contains("and deleted from the camera"),
            "must not falsely claim deletion: {}",
            o.message
        );
        assert!(
            o.message.contains("could not be deleted"),
            "must warn deletion failed: {}",
            o.message
        );
    }

    /// The two jobs of more than one step, with what their steps end with.
    fn long_jobs() -> [(Prepared, [&'static str; 3]); 2] {
        let put = [
            "DONE: part 1 of 2 is on the RAM disk (1 bytes)\n",
            "DONE: the gate is on the RAM disk (2 bytes)\n",
        ];
        [
            (Job::Try, false, None, "start SPAWNED\n"),
            (
                Job::Install,
                true,
                Some(514),
                "DONE: ArcaneLantern Boot 1.9 is installed\n",
            ),
        ]
        .map(|(job, installs, pid, last)| {
            let p = prepare(
                job,
                MODEL,
                FW,
                Some(KEY),
                pid,
                &installable(),
                &index(installs),
                &Made,
            )
            .unwrap();
            (p, [put[0], put[1], last])
        })
    }

    /// The job run on `c`, with Stop pressed while step `at` (from 0) runs.
    fn run_stopped_at(
        p: &Prepared,
        c: &mut SimCamera,
        at: usize,
    ) -> (LoaderOutcome, Vec<LoaderEvent>) {
        let cancel = AtomicBool::new(false);
        let events = RefCell::new(Vec::new());
        let emit = |e: LoaderEvent| {
            if matches!(&e, LoaderEvent::Step { index, state: "running", .. } if *index == at) {
                cancel.store(true, Ordering::SeqCst);
            }
            events.borrow_mut().push(e);
        };
        let o = run_prepared_with_cancel(c, &TestKeys::made_up(), p, Some(&cancel), &emit);
        (o, events.into_inner())
    }

    #[test]
    fn a_stop_between_two_steps_keeps_what_was_done_and_sends_no_more() {
        for (p, reports) in long_jobs() {
            for at in 0..2 {
                let mut c = camera(&p, &reports);
                let (o, events) = run_stopped_at(&p, &mut c, at);
                assert_eq!(
                    (o.ok, o.code, o.message.as_str(), o.done, o.failed_at),
                    (false, "STOPPED", "Stopped", at + 1, None),
                    "{:?}",
                    p.job
                );
                assert_eq!(c.loads as usize, at + 1);
                assert!(
                    o.steps.len() == at + 1 && o.steps.iter().all(|s| s.ok && s.report.is_some())
                );
                // The step in hand is shown as done, and the next one never starts.
                assert_eq!(steps_of(&events).last(), Some(&(at, "done")));
                // The session ended as every other does: library and result deleted, unmounted, logged out.
                assert!(
                    !c.files.contains_key(guard::LIB_PATH)
                        && !c.files.contains_key(guard::RESULT_PATH)
                );
                assert!(!c.mounted);
                assert_eq!(c.vendor, vec![auth::START, auth::STOP]);
                assert!(events.iter().any(|e| matches!(e, LoaderEvent::Log { line } if line.contains("stopped there, as asked"))));
            }
        }
    }

    #[test]
    fn a_stop_before_the_session_sends_nothing() {
        for (p, reports) in long_jobs() {
            let mut c = camera(&p, &reports);
            let cancel = AtomicBool::new(true);
            let o =
                run_prepared_with_cancel(&mut c, &TestKeys::made_up(), &p, Some(&cancel), &|e| {
                    panic!("nothing runs: {e:?}")
                });
            assert_eq!(
                (o.ok, o.code, o.message.as_str(), o.done, o.failed_at),
                (false, "STOPPED", "Stopped", 0, None)
            );
            assert!(o.steps.is_empty() && c.vendor.is_empty() && c.received.is_empty());
        }
    }

    #[test]
    fn a_stop_during_the_last_step_or_a_refused_one_changes_nothing() {
        for (p, reports) in long_jobs() {
            let mut c = camera(&p, &reports);
            let (o, _) = run_stopped_at(&p, &mut c, 2);
            assert_eq!((o.ok, o.code, o.done), (true, "OK", 3), "{o:?}");
            let mut c = camera(&p, &["NOT DONE: no room\n", reports[1], reports[2]]);
            let (o, _) = run_stopped_at(&p, &mut c, 0);
            assert_eq!(
                (o.ok, o.code, o.failed_at, c.loads),
                (false, "STEP_REFUSED", Some(0), 1)
            );
            assert!(o.message.contains("NOT DONE: no room"), "{}", o.message);
        }
    }

    #[test]
    fn card_keys_are_64_hex_digits_not_all_zero() {
        assert_eq!(parse_card_key(&"07".repeat(32)).unwrap(), KEY);
        assert_eq!(
            parse_card_key(&format!(" {} ", "AB".repeat(32))).unwrap(),
            [0xab; 32]
        );
        assert!(parse_card_key(&"0".repeat(64)).is_err());
        assert!(parse_card_key("abc").is_err());
        assert!(parse_card_key(&"zz".repeat(32)).is_err());
    }

    #[test]
    fn the_packed_build_matches_its_index_when_it_was_made() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let Ok(bytes) = std::fs::read(root.join("loader").join("loaders.json")) else {
            return; // `npm run loader` has not made it in this tree
        };
        let index = parse_index(&bytes).unwrap();
        for b in &index.bodies {
            for (file, pin) in &b.files {
                let data = Resources(root.to_path_buf())
                    .read(&b.model, &b.firmware, file)
                    .unwrap();
                assert_eq!(
                    (data.len() as u64, sha256_hex(&data)),
                    (pin.size, pin.sha256.clone()),
                    "{file}"
                );
            }
            // A RAM-only build has the probe and the try only (prepare says so for the other jobs).
            let jobs: &[Job] = if b.installable {
                &[Job::Status, Job::Probe, Job::Try, Job::Install, Job::Remove]
            } else {
                &[Job::Probe, Job::Try]
            };
            for &job in jobs {
                for def in steps(job) {
                    assert!(
                        b.files.contains_key(def.file),
                        "{} {} has no {}",
                        b.model,
                        b.firmware,
                        def.file
                    );
                }
            }
            // The libraries that take the key have exactly one key field, empty as built.
            for file in ["libJit_alstart.so", "libJit_alstat.so", "libJit_alinst.so"] {
                if !b.installable && file != STARTER.file {
                    assert!(
                        !b.files.contains_key(file),
                        "{} {}: {file}",
                        b.model,
                        b.firmware
                    );
                    continue;
                }
                let data = Resources(root.to_path_buf())
                    .read(&b.model, &b.firmware, file)
                    .unwrap();
                assert_eq!(alpk_bundle::key::get_key(&data).unwrap(), None, "{file}");
            }
            // Loader 1.9: the install library carries one EMPTY process-id field; no other packed file has one.
            for file in b.files.keys() {
                let data = Resources(root.to_path_buf())
                    .read(&b.model, &b.firmware, file)
                    .unwrap();
                match alpk_bundle::key::pid_field(&data) {
                    Ok(_) => {
                        assert_eq!(file.as_str(), INSTALL_LIB, "{} {}", b.model, b.firmware);
                        assert_eq!(alpk_bundle::key::get_pid(&data).unwrap(), None, "{file}");
                    }
                    Err(_) => assert_ne!(file.as_str(), INSTALL_LIB, "{} {}", b.model, b.firmware),
                }
            }
        }
    }
}
