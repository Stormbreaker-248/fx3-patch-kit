// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 jeromykovatana (contributor; see NOTICE)

//! "Why did the camera restart?": the log that the camera's image processor keeps over a restart, read and understood.
//!
//! The image processor (the camera core) writes a text log into 128 KB of its own memory. It keeps the log when it starts
//! again without a loss of power, and a crash writes a record into it first: the registers, the stack, the running task
//! and the cause. So the log says how often the camera has restarted since it was last cleared, and why.
//!
//! One service session, one library: `libJit_alkeptlog.so` (apps/desktop/camera, no part of the start-up loader), packed
//! with the app and sent only when it is the file `camera/pin.json` names. It copies the log to its own result file on the
//! RAM disk and writes nothing else. It refuses a camera whose /version.txt is not one it was checked for; that text also
//! says which body this was read on (`camera/bodies.json`).
//!
//! The advice the engine gives when a result file is there already (cold boot the camera) would clear the very log this
//! reads. So the session looks for one first: its own from an earlier reading is deleted and read again; any other is
//! left where it is, and the person is told to read that report first.
//!
//! The whole log goes to the interface for the person's own "Save the log" and nowhere else: not into the run's log, its
//! journal or a report.
//!
//! The camera's own stop (the task CAM_VD_SEQUENCE counts frames that did not finish, and stops the image processor on
//! purpose at eleven) was worked out by jeromykovatana on the ZV-E10 II (zve10ii-open-gate-test, issues 3, 4 and 6).

use crate::catalogue;
use crate::loader::{
    login_keys, names_of, open_service, refusal, CancelFlag, LoaderEvent, LoaderOutcome, Refusal,
    StepOutcome,
};
use alpk_engine::guard::{self, sha256_hex, Guard, Library};
use alpk_engine::plan::{result_facts, run_plan, PlanItem, Verdict};
use alpk_engine::service::Service;
use alpk_engine::step::{result_complete, Known, StepOptions};
use alpk_engine::{
    auth::{self, KeySource},
    Error, Transport,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::OnceLock;

// ---------------------------------------------------------------- what the app knows of each camera

#[derive(Debug, Deserialize)]
struct Table {
    log: Place,
    bodies: Vec<Body>,
}

#[derive(Debug, Deserialize)]
struct Place {
    bytes: usize,
}

/// One camera and firmware this can be read on (camera/recipe.py makes the list from the cameras' own files).
#[derive(Debug, Deserialize)]
struct Body {
    model: String,
    firmware: String,
    version_txt: String,
    /// Where a crash record of the camera's own stop comes from. None: this firmware has no such stop.
    own_stop: Option<OwnStop>,
    /// The power switch was seen to clear the log there. None: nobody has looked.
    switch_clears_log: Option<bool>,
}

#[derive(Debug, Deserialize)]
struct OwnStop {
    pc: String,
    lr: String,
    /// The return address at sp + 0x14 when the stop came from the function that runs at every frame.
    from: String,
    /// The register that then holds the number of frames.
    frames: String,
    stamp: Stamp,
}

/// Where the last frame's time stamp is then (2 MHz): a register, or a word of the stack.
#[derive(Debug, Deserialize)]
#[serde(untagged)]
enum Stamp {
    Register(String),
    Stack(u32),
}

/// `camera/pin.json`: the one library, as built.
#[derive(Debug, Deserialize)]
struct Pin {
    version: String,
    build_id: String,
    file: PinFile,
}

#[derive(Debug, Deserialize)]
struct PinFile {
    name: String,
    size: usize,
    sha256: String,
}

/// Both files are part of this build, and a test reads them: they are sound, or the app was never built.
fn table() -> &'static Table {
    static T: OnceLock<Table> = OnceLock::new();
    T.get_or_init(|| {
        serde_json::from_str(include_str!("../../camera/bodies.json")).expect("camera/bodies.json")
    })
}

fn pin() -> &'static Pin {
    static P: OnceLock<Pin> = OnceLock::new();
    P.get_or_init(|| {
        serde_json::from_str(include_str!("../../camera/pin.json")).expect("camera/pin.json")
    })
}

fn body(model: &str, firmware: &str) -> Option<&'static Body> {
    table()
        .bodies
        .iter()
        .find(|b| b.model == model && b.firmware == firmware)
}

fn word(hex: &str) -> Option<u32> {
    let digits = hex.strip_prefix("0x")?;
    if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    u32::from_str_radix(digits, 16).ok()
}

// ---------------------------------------------------------------- reading the log

/// One crash record of the log.
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Crash {
    pub task: Option<String>,
    pub cause: Option<String>,
    /// Where the image processor was, and where it had come from.
    pub pc: Option<String>,
    pub lr: Option<String>,
    /// The camera's own stop: eleven frames did not finish, so it restarts itself.
    pub own_stop: bool,
    /// Its own stop only, when the record holds it: the last frame's time since the image processor had started, and the
    /// average frame rate until then.
    pub seconds: Option<f64>,
    pub frame_rate: Option<f64>,
}

/// What the log says, for the interface (src/lib/keptlog.ts puts it into sentences).
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Reading {
    /// The camera this was read on, by its own /version.txt.
    pub model: String,
    pub firmware: String,
    /// The image processor keeps a log there. When false the rest says nothing.
    pub kept: bool,
    /// How often it has started again with its log kept, since the log was last cleared.
    pub restarts: usize,
    /// How many of these came right after a crash record.
    pub after_crash: usize,
    /// The newest of them did.
    pub newest_after_crash: bool,
    /// A crash record stands behind the newest start: it has not started again since.
    pub open_crash: bool,
    /// The crash records, oldest first.
    pub crashes: Vec<Crash>,
    /// The log ran full and goes round: its oldest part is gone, so the numbers are the least there were.
    pub overwritten: bool,
    pub switch_clears_log: Option<bool>,
    /// The log itself, for the person's own "Save the log".
    pub text: String,
}

const HEADER: usize = 16;
/// Every start writes one line: "Initialize kprint log @ …" on an empty log, "Detect & keep kprint log @ …" on a kept one.
const START: &str = "kprint log @";
const KEPT: &str = "Detect & keep ";
const RECORD: &str = "[register dump]";

/// The log's text, oldest first, and whether its oldest part has been written over. The camera core keeps the log at a
/// start only when it begins with GOLK, its write position is inside the room and its flag is 0 or 1; anything else is no
/// log of its own (None). The text begins behind the 16 bytes; once it has gone round (flag 1), the oldest part follows
/// the write position.
fn log_text(raw: &[u8]) -> Option<(String, bool)> {
    let at = |o: usize| {
        raw.get(o..o + 4)
            .map(|w| u32::from_le_bytes([w[0], w[1], w[2], w[3]]) as usize)
    };
    if raw.len() != table().log.bytes || !raw.starts_with(b"GOLK") {
        return None;
    }
    let (written, round) = (at(4)?, at(8)?);
    if written > raw.len() - HEADER || round > 1 {
        return None;
    }
    let (new, old) = raw[HEADER..].split_at(written);
    let bytes = if round == 1 {
        [old, new].concat()
    } else {
        new.to_vec()
    };
    Some((bytes.iter().map(|b| *b as char).collect(), round == 1))
}

/// Every `name: 0x12345678` of a register dump, the last one of each name.
fn registers(dump: &str) -> BTreeMap<&str, u32> {
    let mut out = BTreeMap::new();
    for (at, _) in dump.match_indices(": 0x") {
        let name = dump[..at]
            .rsplit(|c: char| !(c.is_ascii_alphanumeric() || c == '_'))
            .next()
            .unwrap_or_default();
        if let Some(value) = dump.get(at + 2..at + 12).and_then(word) {
            out.insert(name, value);
        }
    }
    out
}

/// The words of a stack dump, by address: lines of `0x02000000: 0x… 0x… 0x… 0x…`.
fn stack_words(record: &str) -> BTreeMap<u32, u32> {
    let mut out = BTreeMap::new();
    for line in record.lines() {
        let Some((at, rest)) = line.split_once(": ") else {
            continue;
        };
        let Some(at) = (at.len() == 10).then(|| word(at)).flatten() else {
            continue;
        };
        let words = rest
            .split(' ')
            .map_while(|w| (w.len() == 10).then(|| word(w)).flatten());
        for (k, w) in (0u32..).zip(words) {
            out.insert(at.wrapping_add(4 * k), w);
        }
    }
    out
}

/// A short name out of the log, for the screen and a report: printable characters only.
fn name(text: &str) -> Option<String> {
    let t: String = text
        .chars()
        .filter(|c| (' '..='~').contains(c))
        .take(48)
        .collect();
    (!t.trim().is_empty()).then(|| t.trim().to_string())
}

/// `cause: 4(data abort)`: the words in the brackets.
fn cause(record: &str) -> Option<String> {
    record.split("cause: ").skip(1).find_map(|rest| {
        let after = rest.trim_start_matches(|c: char| c.is_ascii_digit());
        if after.len() == rest.len() {
            return None;
        }
        name(after.strip_prefix('(')?.split_once(')')?.0)
    })
}

/// One crash record; `record` is the text behind its "[register dump]" up to the next record.
fn crash(record: &str, stop: Option<&OwnStop>) -> Crash {
    let record = record.split(START).next().unwrap_or(record); // up to the next start's line
    let reg = registers(record.split("[stack dump]").next().unwrap_or(record));
    let mut c = Crash {
        task: record
            .split_once("Running Task: ")
            .and_then(|(_, t)| name(t.split_whitespace().next()?)),
        cause: cause(record),
        pc: reg.get("pc").map(|v| format!("0x{v:08x}")),
        lr: reg.get("lr").map(|v| format!("0x{v:08x}")),
        ..Default::default()
    };
    let Some(stop) = stop else { return c };
    let is = |r: &str, want: &str| reg.get(r).is_some_and(|v| Some(*v) == word(want));
    c.own_stop = is("pc", &stop.pc) && is("lr", &stop.lr);
    if !c.own_stop {
        return c;
    }
    // Its time, only when the record shows that it came from the function that runs at every frame.
    let stack = stack_words(record);
    let on_stack = |o: u32| {
        let sp = reg.get("sp")?;
        stack.get(&sp.wrapping_add(o)).copied()
    };
    if on_stack(0x14).is_none() || on_stack(0x14) != word(&stop.from) {
        return c;
    }
    let stamp = match &stop.stamp {
        Stamp::Register(r) => reg.get(r.as_str()).copied(),
        Stamp::Stack(o) => on_stack(*o),
    };
    if let (Some(frames), Some(stamp)) = (reg.get(stop.frames.as_str()), stamp) {
        if let Some((seconds, rate)) = time_of(stamp, *frames) {
            let tenth = |v: f64| (v * 10.0).round() / 10.0;
            (c.seconds, c.frame_rate) = (Some(tenth(seconds)), Some(tenth(rate)));
        }
    }
    c
}

/// The seconds since the start and the average frame rate, from the last frame's time stamp and the number of frames. The
/// stamp counts 2,000,000 a second in 32 bits, so it begins again every 36 minutes: at 24 frames a second a stop after 50
/// minutes would pass for one after 14. So the time is given only when the stamp fits the frames as it stands, and does not
/// fit them with one more round of the clock.
fn time_of(stamp: u32, frames: u32) -> Option<(f64, f64)> {
    const TICKS: f64 = 2e6;
    const ROUND: f64 = 4_294_967_296.0 / TICKS;
    let seconds = f64::from(stamp) / TICKS;
    let rate = |seconds: f64| f64::from(frames) / seconds;
    let fits = (20.0..=130.0).contains(&rate(seconds)) && rate(seconds + ROUND) < 20.0;
    fits.then(|| (seconds, rate(seconds)))
}

/// What the log says of this body.
fn understand(raw: &[u8], body: &Body) -> Reading {
    let mut r = Reading {
        model: body.model.clone(),
        firmware: body.firmware.clone(),
        switch_clears_log: body.switch_clears_log,
        ..Default::default()
    };
    let Some((text, overwritten)) = log_text(raw) else {
        return r;
    };
    r.kept = true;
    r.overwritten = overwritten;
    r.crashes = text
        .split(RECORD)
        .skip(1)
        .map(|record| crash(record, body.own_stop.as_ref()))
        .collect();
    // What stands between two start lines belongs to the earlier start: the record of a crash that ended it, if any.
    let mut parts = text.split(START).peekable();
    while let Some(part) = parts.next() {
        let crashed = part.contains(RECORD);
        if parts.peek().is_none() {
            r.open_crash = crashed;
        } else if part.ends_with(KEPT) {
            r.restarts += 1;
            r.after_crash += usize::from(crashed);
            r.newest_after_crash = crashed;
        }
    }
    r.text = text;
    r
}

// ---------------------------------------------------------------- the library's result

const LOG_BEGINS: &[u8] = b"== camera core log 131072 bytes follow\n";
const LOG_ENDS: &[u8] = b"\n== camera core log end\nDONE: ";

/// How a library's result begins, whatever it found: the two lines every library writes, then its own name.
fn is_by(library: &str, data: &[u8]) -> bool {
    result_facts(data).header_ok
        && data
            .splitn(4, |b| *b == b'\n')
            .nth(2)
            .is_some_and(|l| l.starts_with(library.as_bytes()))
}

/// This very build's result, the only one that is read.
fn is_ours(data: &[u8]) -> bool {
    let p = pin();
    is_by(
        &format!("alkeptlog {} build {}: ", p.version, p.build_id),
        data,
    )
}

/// A reading of any build of this library, such as the one of the app before an update. It is only a copy of a log that is
/// still in the camera, so it may be deleted and read again.
fn is_a_reading(data: &[u8]) -> bool {
    is_by("alkeptlog ", data)
}

fn take_line<'a>(rest: &mut &'a [u8]) -> Option<&'a [u8]> {
    let at = rest.iter().position(|b| *b == b'\n')?;
    let (line, after) = rest.split_at(at);
    *rest = &after[1..];
    Some(line)
}

/// The result, understood. The log is taken by its place and its length, never searched for, because it may hold any text.
/// Err: why it could not be read, in one line without a full stop.
fn understand_result(data: &[u8]) -> Result<Reading, String> {
    if !result_complete(data) {
        return Err("the library's report is not whole (it has no done line)".into());
    }
    if !is_ours(data) {
        return Err("the report on the camera is not this library's".into());
    }
    let mut rest = data;
    for _ in 0..3 {
        take_line(&mut rest);
    }
    let line = |l: Option<&[u8]>| String::from_utf8_lossy(l.unwrap_or_default()).into_owned();
    let version = line(take_line(&mut rest));
    let begins = rest;
    let next = line(take_line(&mut rest));
    if let Some(why) = next.strip_prefix("NOT DONE: ") {
        return Err(why.trim_end_matches('.').chars().take(200).collect());
    }
    let version = version.strip_prefix("/version.txt: ").unwrap_or_default();
    let body = table()
        .bodies
        .iter()
        .find(|b| b.version_txt == version)
        .ok_or("the library's report names no camera this knows")?;
    if next.starts_with("NO LOG: ") {
        return Ok(understand(&[], body));
    }
    let bytes = table().log.bytes;
    let raw = begins
        .strip_prefix(LOG_BEGINS)
        .filter(|r| r.len() > bytes && r[bytes..].starts_with(LOG_ENDS))
        .ok_or("the library's report does not hold the whole log")?;
    Ok(understand(&raw[..bytes], body))
}

/// The library's report for the run's log and a problem report: its own lines, without the log.
fn without_the_log(data: &[u8]) -> String {
    let at = data
        .windows(LOG_BEGINS.len())
        .position(|w| w == LOG_BEGINS)
        .map(|i| i + LOG_BEGINS.len());
    let Some(at) = at else {
        return String::from_utf8_lossy(&data[..data.len().min(4000)]).into_owned();
    };
    let after = data
        .get(at + table().log.bytes + 1..)
        .filter(|a| a.starts_with(&LOG_ENDS[1..]))
        .unwrap_or_default();
    format!(
        "{}(the log itself is not written here)\n{}",
        String::from_utf8_lossy(&data[..at]),
        String::from_utf8_lossy(after)
    )
}

// ---------------------------------------------------------------- the session

const STEP: &str = "read the log";
const LOG_READ: &str = "The image processor's log was read. Nothing was changed on the camera.";

/// Another step's report is on the camera, so this library would do nothing. The engine's advice for that, a cold boot,
/// would clear the log this is about.
const OTHER_REPORT: &str = "the camera still holds the report of an earlier step. If that was a try in RAM, press \"Read the try's report\" first: that takes it off the camera";

/// The library's word for a camera whose /version.txt it does not know.
const NOT_CHECKED: &str = "this library was not checked for this camera's software";

/// Why a reading failed, for the person. `why`: one line without a full stop. What to do next, and that the log must not be
/// cleared until then, is said by the run window (src/lib/runText.ts).
fn not_read(why: &str) -> String {
    if why.starts_with(NOT_CHECKED) {
        "The software on this camera is not the one chosen in the app. Look up the firmware version in the camera's menu and choose it here. A version the app does not list has not been checked, so its log is not read.".into()
    } else {
        format!("The log could not be read: {why}.")
    }
}

/// The engine's words without its advice for the command-line tool: a cold boot would clear the log.
fn plain(text: &str) -> &str {
    let cut = [" Cold boot", "; to delete it, run again with"]
        .iter()
        .filter_map(|advice| text.find(advice))
        .min();
    &text[..cut.unwrap_or(text.len())]
}

/// Why the engine stopped, for the person.
fn plain_reason(e: &Error) -> String {
    let text = e.text();
    if text.starts_with("a result file is already on the RAM disk") {
        OTHER_REPORT.into()
    } else if text.starts_with("a libJit.so is already on the service partition") {
        "a file of another session that was cut off is still on the camera, and this does not touch it".into()
    } else {
        plain(text).trim_end_matches('.').into()
    }
}

/// A result file that is there already: Some(its SHA-256) when it is an earlier reading's own, which may be deleted. The
/// known-answer read comes first, as in every session.
fn earlier_result(s: &mut Service, known: &Known) -> Result<Option<String>, Error> {
    let info = s
        .read_file_mounting(guard::KNOWN_PATH)?
        .ok_or_else(|| Error::Stopped("the camera returned no DeviceInfo.xml".into()))?;
    if let Some(why) = known.mismatch(&info) {
        return Err(Error::Stopped(why));
    }
    match s.read_file(guard::RESULT_PATH)? {
        None => Ok(None),
        Some(data) if is_a_reading(&data) => Ok(Some(sha256_hex(&data))),
        Some(_) => Err(Error::Refused(OTHER_REPORT.into())),
    }
}

/// Why nothing could be read: the run screen's code, and the reason in one line without a full stop.
type NotRead = (&'static str, String);

/// The reading, in an open service session. `found`: the library's result, when one came back.
fn in_session(
    s: &mut Service,
    library: Library,
    known: &Known,
    o: &mut LoaderOutcome,
    found: &mut Option<Vec<u8>>,
) -> Result<Reading, NotRead> {
    let earlier = match earlier_result(s, known) {
        Ok(earlier) => earlier,
        Err(e) => {
            let _ = s.release();
            let refused = matches!(e, Error::Refused(_));
            let code = if refused { "STEP_REFUSED" } else { "STOPPED" };
            return Err((code, plain_reason(&e)));
        }
    };
    let opts = StepOptions {
        expect_deviceinfo: known.clone(),
        // This very library, left behind by a reading that was cut off. No other file is ever deleted.
        remove_leftover: Some(library.sha256().to_string()),
        clear_result: earlier,
        keep_result: false,
    };
    let plan = [PlanItem::new(STEP, library)];
    let r = run_plan(s, &plan, &opts, &mut |_, _, _| {
        Verdict::Done("its result is here".into())
    });
    o.log.extend(r.log.iter().map(|l| plain(l).to_string()));
    let Some(step) = r.steps.into_iter().next() else {
        return Err(("STOPPED", "nothing was sent".into()));
    };
    let step = step.report;
    o.deviceinfo_sha256 = step.deviceinfo.as_deref().map(sha256_hex);
    // A session that broke off after the result was read has the answer all the same; the next reading tidies up.
    let read = step.result.as_deref().map(understand_result);
    *found = step.result;
    match (read, step.stopped) {
        (Some(Ok(reading)), _) => Ok(reading),
        (_, Some(e)) => Err(("STOPPED", plain_reason(&e))),
        (Some(Err(why)), None) => Err(("STEP_REFUSED", why)),
        (None, None) => Err(("STOPPED", "the camera gave no result".into())),
    }
}

/// The reading, in one session on a camera already in service mode.
fn read(
    t: &mut dyn Transport,
    keys: &dyn KeySource,
    library: Library,
    known: &Known,
    emit: &dyn Fn(LoaderEvent),
) -> LoaderOutcome {
    let step = |state, text: &str| {
        emit(LoaderEvent::Step {
            index: 0,
            state,
            text: text.into(),
        })
    };
    step("running", STEP);
    let sha = library.sha256().to_string();
    let mut o = LoaderOutcome::default();
    let mut found = None;
    auth::start(t);
    let went = match auth::authenticate(t, keys) {
        Ok(()) => {
            o.log.push("Logged in to service mode".into());
            let mut s = Service::new(t, Guard::new(library.clone()));
            in_session(&mut s, library, known, &mut o, &mut found)
        }
        Err(e) => Err(("STOPPED", format!("the login failed ({})", e.text()))),
    };
    auth::stop(t);
    for line in &o.log {
        emit(LoaderEvent::Log { line: line.clone() });
    }
    match went {
        Ok(reading) => {
            o.ok = true;
            o.code = "OK";
            o.done = 1;
            o.message = LOG_READ.into();
            o.restart = Some(reading);
        }
        Err((code, why)) => {
            o.code = code;
            o.failed_at = Some(0);
            o.message = not_read(&why);
        }
    }
    step(if o.ok { "done" } else { "failed" }, &o.message);
    o.steps = found
        .map(|data| StepOutcome {
            name: STEP.into(),
            library: sha.clone(),
            sha256: sha,
            ok: o.ok,
            text: o.message.clone(),
            report: Some(without_the_log(&data)),
        })
        .into_iter()
        .collect();
    o
}

// ---------------------------------------------------------------- the command

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct KeptlogRequest {
    pub model: String,
    pub firmware: String,
}

/// The packed library, when it is the one the app was built with.
fn packed(root: &Path) -> Result<Library, String> {
    let want = &pin().file;
    let bytes = std::fs::read(root.join("camera").join(&want.name)).map_err(|_| {
        "this app was built without its camera library (`npm run camera` makes it). Nothing was sent."
            .to_string()
    })?;
    if bytes.len() != want.size || sha256_hex(&bytes) != want.sha256 {
        return Err(format!(
            "{} in this app is not the one built (size or SHA-256): install the app again. Nothing was sent.",
            want.name
        ));
    }
    Library::pinned(&want.name, bytes, &want.sha256).map_err(|e| e.text().to_string())
}

fn read_on_camera(
    app: &tauri::AppHandle,
    request: &KeptlogRequest,
    cancel: &AtomicBool,
    emit: &dyn Fn(LoaderEvent),
) -> Result<LoaderOutcome, Refusal> {
    use tauri::Manager;
    let refuse = |m: String| refusal("STEP_REFUSED", m);
    let (model, firmware) = (request.model.as_str(), request.firmware.as_str());
    if body(model, firmware).is_none() {
        return Err(refuse(format!(
            "This has not been checked for {model} on firmware {firmware}, so it is not read there. Nothing was sent."
        )));
    }
    let root = app
        .path()
        .resource_dir()
        .map_err(|e| refuse(format!("the app's resources could not be found: {e}")))?;
    let library = packed(&root).map_err(refuse)?;
    let cat = catalogue::built_in().map_err(refuse)?;
    let known = cat
        .firmware(model, firmware)
        .map_err(refuse)?
        .deviceinfo
        .as_ref()
        .map_or(Known::Any, |d| Known::Sha256(d.sha256.clone()));
    let keys = login_keys(&root).map_err(refuse)?;
    emit(LoaderEvent::Log {
        line: format!(
            "Read-only library alkeptlog {} build {} for {model} {firmware}",
            pin().version,
            pin().build_id
        ),
    });
    let mut t = open_service(
        model,
        names_of(cat, model, firmware),
        false,
        Some(cancel),
        emit,
    )?;
    Ok(read(t.as_mut(), &keys, library, &known, emit))
}

/// Reads the log the camera's image processor keeps over a restart. Writes nothing to the camera but the library's own
/// result on the RAM disk, which is deleted again.
#[tauri::command]
pub async fn keptlog_read(
    app: tauri::AppHandle,
    cancel: tauri::State<'_, CancelFlag>,
    request: KeptlogRequest,
    on_event: tauri::ipc::Channel<LoaderEvent>,
) -> Result<LoaderOutcome, String> {
    let flag = cancel.0.clone();
    flag.store(false, Ordering::SeqCst);
    tauri::async_runtime::spawn_blocking(move || {
        let emit = |e: LoaderEvent| {
            let _ = on_event.send(e);
        };
        read_on_camera(&app, &request, &flag, &emit).unwrap_or_else(Into::into)
    })
    .await
    .map_err(|e| format!("Reading the log stopped: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use alpk_engine::sim::{HashKind, SimCamera, TestKeys};
    use std::cell::RefCell;

    const COLD: &str = "\n\n\n\n\nInitialize kprint log @ 0x000E0000\nFirmVer: made up\n";
    const AGAIN: &str = "\n\nDetect & keep kprint log @ 0x000E0000\nFirmVer: made up\n";
    /// Words with no meaning, where a record holds something this does not read.
    const FILL: [u32; 4] = [0x1111_1111, 0x2222_2222, 0x3333_3333, 0x4444_4444];

    /// A log as the image processor leaves it, not yet gone round.
    fn log(parts: &[&str]) -> Vec<u8> {
        let text = parts.concat();
        let mut raw = b"GOLK".to_vec();
        raw.extend((text.len() as u32).to_le_bytes());
        raw.extend(0u32.to_le_bytes());
        raw.extend(b"\n\n\n\n");
        raw.extend(text.bytes());
        raw.resize(table().log.bytes, 0xff);
        raw
    }

    struct Record {
        ticks: u32,
        frames: u32,
        pc: u32,
        back: u32,
        task: &'static str,
    }

    /// A crash record as the image processor writes one, with made-up values where this reads none.
    fn record(b: &Body, r: Record) -> String {
        let stop = b.own_stop.as_ref().unwrap();
        let mut reg = BTreeMap::from([
            ("r1", FILL[0]),
            ("r8", FILL[1]),
            ("r9", 0),
            ("r10", 0),
            ("fp", 0),
        ]);
        let mut saved = FILL[1];
        reg.insert(stop.frames.as_str(), r.frames);
        match &stop.stamp {
            Stamp::Register(n) => {
                reg.insert(n.as_str(), r.ticks);
            }
            Stamp::Stack(_) => saved = r.ticks,
        }
        format!(
            "Snapshot Debug Image Saved\n\n{line}\n[register dump]\nr0: 0x00000000  r1: {r1:#010x}  r2: 0x00000003  r3: 0x00000008\nr8: {r8:#010x}  r9: {r9:#010x} r10: {r10:#010x}  fp: {fp:#010x}\nip: {ip:#010x}  sp: 0x02000000  lr: {lr:#010x}  pc: {pc:#010x}\n\n[stack dump]\n0x02000000: {f0:#010x} {saved:#010x} {ip:#010x} {f3:#010x}\n0x02000010: 0x02000020 {back:#010x} 0x00000000 0x00000000\n\n[current task]\ncpu: 0, Task Context,\nRunning Task: {task} (tid:0x00000001)\n\n[Exception Syndrome]\ncause: 4(data abort)\n",
            line = "=".repeat(78),
            r1 = reg["r1"], r8 = reg["r8"], r9 = reg["r9"], r10 = reg["r10"], fp = reg["fp"],
            ip = FILL[2], f0 = FILL[0], f3 = FILL[3],
            lr = word(&stop.lr).unwrap(),
            pc = r.pc, back = r.back, task = r.task,
        )
    }

    /// The camera's own stop, after so many ticks of the clock and frames.
    fn own_stop(b: &Body, ticks: u32, frames: u32) -> String {
        let stop = b.own_stop.as_ref().unwrap();
        record(
            b,
            Record {
                ticks,
                frames,
                pc: word(&stop.pc).unwrap(),
                back: word(&stop.from).unwrap(),
                task: "CAM_VD_SEQUENCE",
            },
        )
    }

    fn a7iv() -> &'static Body {
        body("ILCE-7M4", "6.02").unwrap()
    }

    fn with_a_stop() -> impl Iterator<Item = &'static Body> {
        table().bodies.iter().filter(|b| b.own_stop.is_some())
    }

    #[test]
    fn the_two_files_of_this_build_are_sound() {
        let format =
            |text: &str| serde_json::from_str::<serde_json::Value>(text).unwrap()["format"].clone();
        assert_eq!(
            format(include_str!("../../camera/bodies.json")),
            "alkeptlog/1"
        );
        assert_eq!(
            format(include_str!("../../camera/pin.json")),
            "alkeptlog-pin/1"
        );
        assert_eq!(table().log.bytes, 0x20000);
        assert_eq!(table().bodies.len(), 16);
        assert_eq!(with_a_stop().count(), 15);
        for b in &table().bodies {
            let Some(s) = &b.own_stop else { continue };
            for a in [&s.pc, &s.lr, &s.from] {
                assert!(word(a).is_some(), "{} {a}", b.model);
            }
        }
        // Every body whose loader the catalogue has, and no other: a new body needs its facts here too.
        let cat = catalogue::built_in().unwrap();
        let mut loaders: Vec<_> = cat
            .cameras
            .iter()
            .flat_map(|c| c.firmware.iter().map(move |f| (c, f)))
            .filter(|(_, f)| f.loader.is_some())
            .map(|(c, f)| (c.model.clone(), f.firmware.clone()))
            .collect();
        let mut here: Vec<_> = table()
            .bodies
            .iter()
            .map(|b| (b.model.clone(), b.firmware.clone()))
            .collect();
        loaders.sort();
        here.sort();
        assert_eq!(here, loaders);
        let p = pin();
        assert!(p.file.size > 0 && p.file.size <= guard::LIB_MAX && p.file.sha256.len() == 64);
        assert_eq!(p.build_id.len(), 32);
    }

    // The kits' own samples (what_it_says.py, its self-test), on every body.

    #[test]
    fn a_cold_start_holds_no_restart_and_no_record() {
        let r = understand(&log(&[COLD]), a7iv());
        assert!(r.kept && !r.overwritten && !r.newest_after_crash && !r.open_crash);
        assert_eq!((r.restarts, r.after_crash, r.crashes.len()), (0, 0, 0));
        assert_eq!(
            (r.model.as_str(), r.firmware.as_str()),
            ("ILCE-7M4", "6.02")
        );
        assert_eq!(r.text, COLD);
    }

    #[test]
    fn two_stops_of_the_cameras_own_with_their_time_and_frame_rate() {
        for b in with_a_stop() {
            let r = understand(
                &log(&[
                    COLD,
                    &own_stop(b, 200_000_000, 5994),
                    AGAIN,
                    &own_stop(b, 400_000_000, 9590),
                    AGAIN,
                ]),
                b,
            );
            assert_eq!(
                (r.restarts, r.after_crash, r.crashes.len()),
                (2, 2, 2),
                "{}",
                b.model
            );
            assert!(r.newest_after_crash && !r.open_crash);
            for (c, (seconds, rate)) in r.crashes.iter().zip([(100.0, 59.9), (200.0, 48.0)]) {
                assert!(c.own_stop, "{}", b.model);
                assert_eq!(c.task.as_deref(), Some("CAM_VD_SEQUENCE"));
                assert_eq!(c.cause.as_deref(), Some("data abort"));
                assert_eq!(
                    (c.seconds, c.frame_rate),
                    (Some(seconds), Some(rate)),
                    "{}",
                    b.model
                );
            }
            let stop = b.own_stop.as_ref().unwrap();
            assert_eq!(r.crashes[0].pc.as_deref().and_then(word), word(&stop.pc));
            assert_eq!(r.crashes[0].lr.as_deref().and_then(word), word(&stop.lr));
        }
    }

    #[test]
    fn no_time_when_the_record_does_not_show_it_and_no_own_stop_for_another_crash() {
        for b in with_a_stop() {
            let stop = b.own_stop.as_ref().unwrap();
            let (pc, from) = (word(&stop.pc).unwrap(), word(&stop.from).unwrap());
            let task = "CAM_VD_SEQUENCE";
            let r = understand(
                &log(&[
                    COLD,
                    // a time stamp that does not fit the frames, another way to the stop, another crash
                    &record(
                        b,
                        Record {
                            ticks: 2_000_000,
                            frames: 90_000,
                            pc,
                            back: from,
                            task,
                        },
                    ),
                    AGAIN,
                    &record(
                        b,
                        Record {
                            ticks: 200_000_000,
                            frames: 5994,
                            pc,
                            back: FILL[3],
                            task,
                        },
                    ),
                    AGAIN,
                    &record(
                        b,
                        Record {
                            ticks: 200_000_000,
                            frames: 5994,
                            pc: 0x0012_3456,
                            back: from,
                            task: "OTHER_TASK",
                        },
                    ),
                    AGAIN,
                ]),
                b,
            );
            let own: Vec<_> = r.crashes.iter().map(|c| c.own_stop).collect();
            assert_eq!(own, [true, true, false], "{}", b.model);
            assert!(r
                .crashes
                .iter()
                .all(|c| c.seconds.is_none() && c.frame_rate.is_none()));
            assert_eq!(r.crashes[2].task.as_deref(), Some("OTHER_TASK"));
            assert_eq!(r.crashes[2].pc.as_deref(), Some("0x00123456"));
        }
    }

    #[test]
    fn a_time_is_given_only_when_no_other_round_of_the_clock_fits() {
        let (mut given, mut held_back) = (0, 0);
        for rate in [23.976, 25.0, 29.97, 50.0, 59.94, 100.0, 119.88] {
            for minute in 1..240 {
                let true_seconds = f64::from(minute) * 60.0;
                // the clock as the camera keeps it: the lowest 32 bits of the count
                let stamp = (true_seconds * 2e6) as u64 as u32;
                match time_of(stamp, (true_seconds * rate) as u32) {
                    Some((seconds, shown)) => {
                        assert!((seconds - true_seconds).abs() < 0.1, "{rate} {minute}");
                        assert!((shown - rate).abs() < 0.1, "{rate} {minute}");
                        given += 1;
                    }
                    None => held_back += 1,
                }
            }
        }
        // A stop in the first minutes always has its time, whatever the rate.
        assert!(given > 100 && held_back > 1000, "{given} {held_back}");
        for rate in [23.976, 59.94, 119.88] {
            assert!(time_of(7 * 60 * 2_000_000, (420.0 * rate) as u32).is_some());
        }
        assert_eq!(time_of(0, 100), None);
        assert_eq!(time_of(0, 0), None);
    }

    #[test]
    fn a_firmware_without_the_stop_gives_the_record_as_it_is() {
        let b = body("ILME-FX6", "6.02").unwrap();
        assert!(b.own_stop.is_none());
        let r = understand(
            &log(&[COLD, &own_stop(a7iv(), 200_000_000, 5994), AGAIN]),
            b,
        );
        assert_eq!((r.restarts, r.crashes.len()), (1, 1));
        assert!(!r.crashes[0].own_stop && r.crashes[0].seconds.is_none());
        assert_eq!(r.crashes[0].pc.as_deref(), Some("0x00432342"));
    }

    #[test]
    fn which_start_came_after_a_crash() {
        let stop = own_stop(a7iv(), 200_000_000, 5994);
        // (restarts, after a crash, crash records, the newest came after one, a record with no start behind it)
        let of = |parts: &[&str]| {
            let r = understand(&log(parts), a7iv());
            (
                r.restarts,
                r.after_crash,
                r.crashes.len(),
                r.newest_after_crash,
                r.open_crash,
            )
        };
        assert_eq!(of(&[COLD, AGAIN]), (1, 0, 0, false, false));
        assert_eq!(of(&[COLD, &stop, AGAIN]), (1, 1, 1, true, false));
        assert_eq!(of(&[COLD, &stop, AGAIN, AGAIN]), (2, 1, 1, false, false));
        assert_eq!(of(&[COLD, AGAIN, &stop, AGAIN]), (2, 1, 1, true, false));
        // Two totals alone (one restart, one record) would call this a restart by itself. It is not one.
        assert_eq!(of(&[COLD, AGAIN, &stop]), (1, 0, 1, false, true));
        assert_eq!(of(&[COLD, &stop]), (0, 0, 1, false, true));
        assert_eq!(of(&[COLD, &stop, &stop, AGAIN]), (1, 1, 2, true, false));
    }

    #[test]
    fn a_log_that_has_gone_round_is_put_in_order_and_said_to_be_cut() {
        let room = table().log.bytes - HEADER;
        let stop = own_stop(a7iv(), 200_000_000, 5994);
        // The newest text stands at the start of the room, the oldest that is left behind it.
        let tail = [&stop, AGAIN].concat();
        let mut raw = b"GOLK".to_vec();
        raw.extend((tail.len() as u32).to_le_bytes());
        raw.extend(1u32.to_le_bytes());
        raw.extend(b"\n\n\n\n");
        raw.extend(tail.bytes());
        let old = [" of an older start\n", AGAIN, "x\n"].concat();
        raw.extend(vec![b'.'; room - tail.len() - old.len()]);
        raw.extend(old.bytes());
        let r = understand(&raw, a7iv());
        assert!(r.kept && r.overwritten && r.newest_after_crash && !r.open_crash);
        assert_eq!((r.restarts, r.after_crash, r.crashes.len()), (2, 1, 1));
        assert!(r.text.ends_with(AGAIN) && r.text.starts_with("..."));
        assert_eq!(r.text.len(), room);
        // the same bytes with the flag at 0: only what lies before the write position is text
        raw[8] = 0;
        let r = understand(&raw, a7iv());
        assert_eq!((r.restarts, r.crashes.len(), r.overwritten), (1, 1, false));
    }

    #[test]
    fn no_log_there_or_one_the_camera_would_not_keep() {
        let good = log(&[COLD, AGAIN]);
        for (at, value) in [(0, 0xffu8), (6, 2), (8, 2), (11, 1)] {
            let mut raw = good.clone();
            raw[at] = value;
            let r = understand(&raw, a7iv());
            assert!(!r.kept && r.restarts == 0 && r.text.is_empty(), "byte {at}");
        }
        assert!(!understand(&vec![0xff; 0x20000], a7iv()).kept);
        assert!(!understand(&good[..0x1ffff], a7iv()).kept);
        // the last write position there is
        let mut full = log(&[&"x".repeat(0x1fff0)]);
        assert!(understand(&full, a7iv()).kept);
        full[4] += 1;
        assert!(!understand(&full, a7iv()).kept);
    }

    #[test]
    fn odd_text_in_the_log_breaks_nothing() {
        let odd = "[register dump]\npc: 0x+1234567 lr: 0x12\u{e9}4567  sp: 0x\n0x0200000: 0x1\n\u{e9}: 0x00000001\nRunning Task: \u{1}\u{2}\ncause: (none)\ncause: 7\ncause: 12(a)b\n[stack dump]\n0xffffffff: 0x00000001 0x00000002 zz\n";
        let r = understand(&log(&[COLD, odd, "[register dump]"]), a7iv());
        assert_eq!(r.crashes.len(), 2);
        let c = &r.crashes[0];
        assert_eq!(
            (c.pc.as_deref(), c.lr.as_deref(), c.task.as_deref()),
            (None, None, None)
        );
        assert_eq!(c.cause.as_deref(), Some("a"));
        assert_eq!(r.crashes[1], Crash::default());
        assert_eq!(stack_words(odd).get(&0xffff_ffff), Some(&1));
        assert_eq!(stack_words(odd).get(&3), Some(&2));
    }

    // The library's result, and the session.

    fn head() -> String {
        format!(
            "readcheck 1 level 1\neuid 0\nalkeptlog {} build {}: READ-ONLY copy\n",
            pin().version,
            pin().build_id
        )
    }

    /// The done line every library ends with.
    fn finished(mut data: Vec<u8>) -> Vec<u8> {
        data.extend(b"== done, bytes written before this line: ");
        let n = data.len();
        data.extend(format!("{n}\n").bytes());
        data
    }

    fn result(version: &str, raw: &[u8]) -> Vec<u8> {
        let mut data = format!("{}/version.txt: {version}\n", head()).into_bytes();
        data.extend(LOG_BEGINS);
        data.extend(raw);
        data.extend(LOG_ENDS);
        data.extend(b"the camera core's log was read; nothing was written but this file\n");
        finished(data)
    }

    fn short_result(version: &str, line: &str) -> Vec<u8> {
        finished(format!("{}/version.txt: {version}\n{line}\n", head()).into_bytes())
    }

    #[test]
    fn the_log_is_taken_by_its_place_whatever_it_holds() {
        // A log that holds the library's own lines, and lines that look like an end.
        let inner = "NOT DONE: no\n== camera core log end\nDONE: x\n== done, bytes written before this line: 5\n";
        let raw = log(&[COLD, inner, &own_stop(a7iv(), 200_000_000, 5994), AGAIN]);
        let r = understand_result(&result("30181_18.2026041801", &raw)).unwrap();
        assert_eq!(
            (r.model.as_str(), r.restarts, r.crashes.len()),
            ("ILCE-7M4", 1, 1)
        );
        // The camera itself says which body it is, not the person's choice.
        let r = understand_result(&result("32014_05.2025101101", &raw)).unwrap();
        assert_eq!(
            (r.model.as_str(), r.firmware.as_str()),
            ("ILCE-7CM2", "2.01")
        );
        let shown = without_the_log(&result("30181_18.2026041801", &raw));
        assert!(
            !shown.contains("Detect & keep") && !shown.contains("0x00432342"),
            "{shown}"
        );
        assert!(
            shown.contains("/version.txt: 30181_18.2026041801")
                && shown.contains("DONE: the camera core's log"),
            "{shown}"
        );
    }

    #[test]
    fn a_result_that_is_not_right_is_not_believed() {
        let good = result("30181_18.2026041801", &log(&[COLD]));
        assert!(understand_result(&good).is_ok());
        let mut cut = good.clone();
        cut.truncate(100_000);
        assert!(understand_result(&cut).unwrap_err().contains("not whole"));
        assert!(
            !without_the_log(&cut).contains("Initialize"),
            "a cut result shows nothing of the log"
        );
        // one byte of the log missing, the done line right all the same
        let mut short = good[..good.len() - 60].to_vec();
        short.remove(head().len() + 200);
        assert!(understand_result(&finished(short)).is_err());
        assert!(
            understand_result(&result("30181_18.2026041802", &log(&[COLD])))
                .unwrap_err()
                .contains("no camera")
        );
        let other = finished(b"readcheck 1 level 1\neuid 0\nalgate 1.9\nDONE: x\n".to_vec());
        assert!(understand_result(&other)
            .unwrap_err()
            .contains("not this library's"));
        // whole and sound, but written by another build of this library
        let mut older = good.clone();
        let id = pin().build_id.as_bytes();
        let at = older.windows(id.len()).position(|w| w == id).unwrap();
        older[at..at + id.len()].fill(b'7');
        assert!(is_a_reading(&older) && result_complete(&older));
        assert!(understand_result(&older)
            .unwrap_err()
            .contains("not this library's"));
        assert!(understand_result(b"").is_err());
        let why = understand_result(&short_result(
            "30181_18.2026041801",
            "NOT DONE: the camera gave no buffer; nothing was read",
        ))
        .unwrap_err();
        assert_eq!(why, "the camera gave no buffer; nothing was read");
        let none = understand_result(&short_result(
            "30181_18.2026041801",
            "NO LOG: the camera core keeps no log there (it starts with ff)",
        ))
        .unwrap();
        assert!(!none.kept);
    }

    const LIB: &[u8] = b"a made-up library";

    fn camera(leaves: Vec<u8>) -> SimCamera {
        let mut c = SimCamera::new(0x0a6b, HashKind::Sha256);
        c.results.insert(sha256_hex(LIB), leaves);
        c
    }

    /// The simulated camera hands out an answer as one transfer, whatever its size. Over USB a long one is taken in as many
    /// reads as it needs, and a read that would cut a packet in two is an error: so here.
    struct InPieces<'a> {
        camera: &'a mut SimCamera,
        left: Vec<u8>,
    }

    impl Transport for InPieces<'_> {
        fn write(&mut self, data: &[u8]) -> Result<(), Error> {
            assert!(self.left.is_empty(), "sent before the answer was read");
            self.camera.write(data)
        }
        fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
            if self.left.is_empty() {
                self.left = self.camera.read(usize::MAX)?;
            }
            if self.left.len() > max_len && max_len % 512 != 0 {
                return Err(Error::Transport("a read that cuts a packet in two".into()));
            }
            let rest = self.left.split_off(max_len.min(self.left.len()));
            Ok(std::mem::replace(&mut self.left, rest))
        }
        fn vendor_out(&mut self, request: u8, value: u16, index: u16) -> Result<(), Error> {
            self.camera.vendor_out(request, value, index)
        }
        fn product_id(&self) -> u16 {
            self.camera.product_id()
        }
    }

    fn run(c: &mut SimCamera) -> (LoaderOutcome, Vec<LoaderEvent>) {
        let events = RefCell::new(Vec::new());
        let lib = Library::pinned("made up", LIB.to_vec(), &sha256_hex(LIB)).unwrap();
        let known = Known::Bytes(b"<DeviceInfo>simulated</DeviceInfo>".to_vec());
        let mut usb = InPieces {
            camera: c,
            left: Vec::new(),
        };
        let o = read(&mut usb, &TestKeys::made_up(), lib, &known, &|e| {
            events.borrow_mut().push(e)
        });
        (o, events.into_inner())
    }

    /// Neither the message nor the technical log may tell the person to do what clears the log.
    fn never_tells_to_clear(o: &LoaderOutcome) {
        let told = format!("{} {:?} {:?}", o.message, o.log, o.steps).to_lowercase();
        for advice in [
            "cold boot",
            "10 seconds",
            "--clear",
            "--remove",
            "off and on",
        ] {
            assert!(!told.contains(advice), "{advice}: {told}");
        }
    }

    #[test]
    fn one_session_reads_the_log_and_leaves_nothing_behind() {
        let raw = log(&[COLD, &own_stop(a7iv(), 200_000_000, 5994), AGAIN]);
        let mut c = camera(result("30181_18.2026041801", &raw));
        let (o, events) = run(&mut c);
        assert!(o.ok && o.code == "OK", "{}", o.message);
        let r = o.restart.as_ref().unwrap();
        assert_eq!(
            (r.restarts, r.crashes.len(), r.crashes[0].own_stop),
            (1, 1, true)
        );
        assert!(r.text.contains("Detect & keep"));
        assert_eq!(c.loads, 1);
        assert!(
            !c.files.contains_key(guard::LIB_PATH) && !c.files.contains_key(guard::RESULT_PATH)
        );
        assert_eq!(
            c.received.iter().filter(|n| **n == "JIRITSU_MOUNT").count(),
            2,
            "one mount and its unmount"
        );
        // Nothing of the log in what the run's log, its journal and a report are made from.
        let told = format!("{:?} {:?} {:?} {}", o.steps, o.log, events, o.message);
        assert!(
            !told.contains("Detect & keep") && !told.contains("CAM_VD_SEQUENCE"),
            "{told}"
        );
        assert_eq!(
            events.first(),
            Some(&LoaderEvent::Step {
                index: 0,
                state: "running",
                text: STEP.into()
            })
        );
        assert!(matches!(
            events.last(),
            Some(LoaderEvent::Step { state: "done", .. })
        ));
    }

    #[test]
    fn the_report_of_a_try_is_left_alone_and_the_advice_does_not_clear_the_log() {
        let mut c = camera(result("30181_18.2026041801", &log(&[COLD])));
        c.files.insert(
            guard::RESULT_PATH.to_vec(),
            b"readcheck 1 level 1\neuid 0\nalgate 1.9\n".to_vec(),
        );
        let (o, _) = run(&mut c);
        assert!(!o.ok && o.code == "STEP_REFUSED" && o.restart.is_none());
        assert!(o.message.contains("Read the try's report"), "{}", o.message);
        never_tells_to_clear(&o);
        assert_eq!(c.loads, 0);
        assert!(
            c.files.contains_key(guard::RESULT_PATH),
            "the other report stays"
        );
        assert!(!c.received.contains(&"SET_FILE2") && !c.received.contains(&"FILE_DELETE2"));
        assert!(!c.mounted || c.received.last() == Some(&"JIRITSU_MOUNT"));
    }

    #[test]
    fn what_an_earlier_reading_left_is_taken_off_and_read_again() {
        let whole = result("30181_18.2026041801", &log(&[COLD]));
        // the same from the app before an update: another build of this library
        let another_build = head().replace(&pin().build_id, &"7".repeat(32));
        assert!(!is_ours(another_build.as_bytes()) && is_a_reading(another_build.as_bytes()));
        for left in [whole, head().into_bytes(), another_build.into_bytes()] {
            let mut c = camera(result("30181_18.2026041801", &log(&[COLD, AGAIN])));
            c.files.insert(guard::RESULT_PATH.to_vec(), left);
            c.files.insert(guard::LIB_PATH.to_vec(), LIB.to_vec());
            let (o, _) = run(&mut c);
            assert!(o.ok, "{}", o.message);
            assert_eq!(
                o.restart.unwrap().restarts,
                1,
                "the new reading, not the old one"
            );
            assert!(
                !c.files.contains_key(guard::LIB_PATH) && !c.files.contains_key(guard::RESULT_PATH)
            );
        }
    }

    #[test]
    fn a_reading_that_fails_says_why_and_what_to_do() {
        let mut c = camera(short_result("30181_18.2026041801", "NOT DONE: the camera's copy function failed (-1) at part 5 of 32; the log was not read"));
        let (o, events) = run(&mut c);
        assert_eq!(
            (o.ok, o.code, o.failed_at),
            (false, "STEP_REFUSED", Some(0))
        );
        assert_eq!(o.message, "The log could not be read: the camera's copy function failed (-1) at part 5 of 32; the log was not read.");
        assert!(o.steps[0].report.as_deref().unwrap().contains("NOT DONE"));
        never_tells_to_clear(&o);
        assert!(matches!(
            events.last(),
            Some(LoaderEvent::Step {
                state: "failed",
                ..
            })
        ));

        // a camera whose software the library does not know: another firmware than the one chosen
        let mut c = camera(short_result(
            "30181_18.2026041802",
            "NOT DONE: this library was not checked for this camera's software; nothing was read",
        ));
        let (o, _) = run(&mut c);
        assert_eq!((o.ok, o.code), (false, "STEP_REFUSED"));
        assert!(
            o.message.contains("Look up the firmware version"),
            "{}",
            o.message
        );

        // the camera does not load it; another file is in the way; the service mode is not the known one
        let mut c = camera(Vec::new());
        c.load_fails = true;
        let (o, _) = run(&mut c);
        assert!(o.message.contains("no result file"), "{}", o.message);
        never_tells_to_clear(&o);
        let mut c = camera(Vec::new());
        c.files
            .insert(guard::LIB_PATH.to_vec(), b"another library".to_vec());
        let (o, _) = run(&mut c);
        assert!(o.message.contains("cut off"), "{}", o.message);
        never_tells_to_clear(&o);
        assert!(c.files.contains_key(guard::LIB_PATH) && c.loads == 0);
        let mut c = camera(result("30181_18.2026041801", &log(&[COLD])));
        c.files
            .insert(guard::KNOWN_PATH.to_vec(), b"something else".to_vec());
        let (o, _) = run(&mut c);
        assert!(
            !o.ok && c.loads == 0 && o.message.contains("known answer"),
            "{}",
            o.message
        );
    }

    #[test]
    fn a_cable_pulled_at_any_moment_loses_nothing_that_was_read() {
        let (mut answered, mut lost, mut cut_after_reading) = (0, 0, 0);
        for n in 0..40 {
            let mut c = camera(result("30181_18.2026041801", &log(&[COLD, AGAIN])));
            c.die_after = Some(n);
            let (o, _) = run(&mut c);
            never_tells_to_clear(&o);
            assert_eq!(o.ok, o.restart.is_some(), "{n}");
            // The engine says so the moment the whole result is over the cable: from there on there is an answer.
            let says = |what: &str| o.log.iter().any(|l| l.contains(what));
            let was_read = says("Result: ") && says(", complete");
            assert_eq!(o.ok, was_read, "{n}: {:?}", o.log);
            cut_after_reading += usize::from(was_read && says("Stopped: "));
            if o.ok {
                assert_eq!(o.restart.unwrap().restarts, 1, "{n}");
                answered += 1;
            } else {
                assert_eq!(o.code, "STOPPED", "{n}: {}", o.message);
                assert_eq!(
                    answered, 0,
                    "{n}: once the log was read, a later break changes nothing"
                );
                lost += 1;
            }
        }
        assert!(lost > 5 && answered > 5, "{lost} {answered}");
        assert!(
            cut_after_reading > 0,
            "no break fell between the reading and the tidying up"
        );
    }

    #[test]
    fn no_log_there_is_an_answer_too() {
        let mut c = camera(short_result(
            "30181_18.2026041801",
            "NO LOG: the camera core keeps no log there (it starts with 00)",
        ));
        let (o, _) = run(&mut c);
        assert!(o.ok);
        assert!(!o.restart.unwrap().kept);
    }

    #[test]
    fn the_engines_own_words_are_the_ones_replaced() {
        // The engine's texts are known by their beginnings: this runs the engine, so a changed text fails here.
        let lib = Library::pinned("made up", LIB.to_vec(), &sha256_hex(LIB)).unwrap();
        for (path, said) in [
            (guard::RESULT_PATH, "Read the try's report"),
            (guard::LIB_PATH, "cut off"),
        ] {
            let mut c = camera(Vec::new());
            c.files.insert(path.to_vec(), b"x".to_vec());
            let r = alpk_engine::step::run_session(
                &mut c,
                &TestKeys::made_up(),
                lib.clone(),
                &StepOptions::default(),
            );
            let e = r.stopped.unwrap();
            assert_ne!(
                plain(e.text()),
                e.text(),
                "the engine's advice is there, and is cut"
            );
            assert!(plain_reason(&e).contains(said), "{}", plain_reason(&e));
        }
    }

    #[test]
    fn a_library_that_is_not_the_pinned_one_is_never_sent() {
        let want = &pin().file;
        let root = std::env::temp_dir().join(format!("alkeptlog-test-{}", std::process::id()));
        std::fs::create_dir_all(root.join("camera")).unwrap();
        let file = root.join("camera").join(&want.name);
        // the right size with other bytes, one byte more, nothing at all
        for bytes in [vec![0; want.size], vec![0; want.size + 1], Vec::new()] {
            std::fs::write(&file, bytes).unwrap();
            let e = packed(&root).unwrap_err();
            assert!(e.contains("not the one built"), "{e}");
        }
        std::fs::remove_dir_all(&root).unwrap();
        // not packed at all
        let e = packed(&root).unwrap_err();
        assert!(e.contains("built without its camera library"), "{e}");
    }

    #[test]
    fn the_packed_library_is_the_pinned_one_when_it_was_made() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        if !root.join("camera").join(&pin().file.name).is_file() {
            return; // `npm run camera` has not made it in this tree
        }
        let lib = packed(root).unwrap();
        assert_eq!(lib.sha256(), pin().file.sha256);
        for b in &table().bodies {
            assert!(
                lib.bytes()
                    .windows(b.version_txt.len())
                    .any(|w| w == b.version_txt.as_bytes()),
                "{}",
                b.model
            );
        }
        assert!(packed(Path::new("/nowhere")).is_err());
    }
}
