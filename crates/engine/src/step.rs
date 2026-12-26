// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

//! One step: a helper library, pinned by its SHA-256, written to the camera and run once, in the kits' order.
//!
//! 1. A known-answer read of DeviceInfo.xml (mounting the service partition if the camera asks for it). With an
//!    expected answer ([`Known`]), anything else stops the step. The file is the same on every body and firmware read
//!    so far, so this shows that the service mode answers as the kits expect; it does not tell bodies apart (the start-up
//!    loader's libraries check /version.txt themselves before they write anything to flash or apply anything).
//! 2. Checks before anything is written: no library already on the service partition, no result on the RAM disk, and
//!    no busy flag. A leftover library or result is deleted only when its SHA-256 is the one the caller names.
//! 3. The write: the camera loads `/tmp/jiritsu/libJit.so` right after writing it, and its constructor runs once.
//! 4. The library is always deleted again, and its absence confirmed.
//! 5. The result (`/tmp_wbshd/readcheck_result.txt`) is read, and, unless the caller keeps it, deleted once.
//!
//! Every packet goes through the guard ([`crate::guard`]): nothing else can be sent, and the library only once.

use crate::guard::{self, sha256_hex, status_text, Guard, Library};
use crate::service::Service;
use crate::{auth, Error, Transport};

/// What the known-answer read of DeviceInfo.xml must give. The file is byte for byte the same on every body and firmware
/// read so far (the A7 IV on 1.05 and 6.02, A7C II, A7CR, A7R V, A7S III, FX3, FX6, A1 and ZV-E1), so it shows that the
/// camera's service mode answers as the kits expect. It does not tell bodies or firmware apart.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub enum Known {
    /// Whatever the camera gives (it is still read, logged and handed back).
    #[default]
    Any,
    /// Exactly these bytes.
    Bytes(Vec<u8>),
    /// Bytes with this SHA-256 (64 hex digits), as the catalogue records it.
    Sha256(String),
}

impl Known {
    /// None when `info` is the expected answer; otherwise why not.
    pub fn mismatch(&self, info: &[u8]) -> Option<String> {
        let ok = match self {
            Known::Any => return None,
            Known::Bytes(want) => info == want.as_slice(),
            Known::Sha256(want) => sha256_hex(info) == want.to_ascii_lowercase(),
        };
        (!ok).then(|| "DeviceInfo.xml is not the expected one: the camera's service mode did not give the known answer".into())
    }
}

/// The known-answer read's verdict, logged; a wrong answer stops with `then` (what was not done).
pub(crate) fn known_answer(
    known: &Known,
    info: &[u8],
    then: &str,
    log: &mut Vec<String>,
) -> Result<(), Error> {
    if let Some(why) = known.mismatch(info) {
        return Err(Error::Stopped(format!("{why}. {then}")));
    }
    if *known != Known::Any {
        log.push("Known-answer read: DeviceInfo.xml is the expected one".into());
    }
    Ok(())
}

#[derive(Debug, Clone, Default)]
pub struct StepOptions {
    /// The known answer DeviceInfo.xml must give ([`Known`]). Anything else stops the step before any write.
    pub expect_deviceinfo: Known,
    /// Delete a library left on the service partition by an earlier session, only if it has this SHA-256.
    pub remove_leftover: Option<String>,
    /// Delete a result left on the RAM disk by an earlier run, only if it has this SHA-256.
    pub clear_result: Option<String>,
    /// Leave this run's result on the RAM disk (by default it is deleted once it has been read).
    pub keep_result: bool,
}

/// How far a step got, and what it saw. `stopped` says why it stopped early; the other fields hold what came before.
#[derive(Debug, Clone, Default)]
pub struct StepReport {
    pub log: Vec<String>,
    pub deviceinfo: Option<Vec<u8>>,
    pub leftover_removed: bool,
    pub old_result_cleared: bool,
    pub library_sent: bool,
    pub write_status: Option<u32>,
    pub library_gone: Option<bool>,
    pub result: Option<Vec<u8>>,
    /// The result ends with the kits' "== done, bytes written before this line: N" line, N being right.
    pub result_complete: bool,
    pub result_cleared: Option<bool>,
    pub stopped: Option<Error>,
}

impl StepReport {
    pub(crate) fn say(&mut self, line: impl Into<String>) {
        self.log.push(line.into());
    }
}

/// The kits' end-of-report line: "== done, bytes written before this line: N\n", where N is the byte offset of N itself.
pub fn result_complete(data: &[u8]) -> bool {
    const MARK: &[u8] = b"== done, bytes written before this line: ";
    let Some(body) = data.strip_suffix(b"\n") else {
        return false;
    };
    let line_start = body.iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
    let line = &body[line_start..];
    let Some(number) = line.strip_prefix(MARK) else {
        return false;
    };
    let Ok(text) = std::str::from_utf8(number) else {
        return false;
    };
    text.parse::<usize>().ok() == Some(line_start + MARK.len())
}

/// How a result ends, for the log. Some of the kits' read libraries close with a bare "== done" line, which carries no byte count: such a
/// result is not called complete, since nothing says how long it should be, but it was not cut off before its last line either.
pub fn result_ending(data: &[u8]) -> &'static str {
    if result_complete(data) {
        "complete"
    } else if data == b"== done\n" || data.ends_with(b"\n== done\n") {
        "ends with \"== done\" without a byte count, so its length was not checked"
    } else {
        "NOT complete (no correct \"== done\" line at the end)"
    }
}

/// Delete the library and confirm it is gone. Never stops the step: the answer is recorded.
pub(crate) fn remove_library(s: &mut Service, r: &mut StepReport) -> Result<bool, Error> {
    s.select(guard::LIB_PATH)?;
    match s.delete_selected() {
        Ok(st) => r.say(format!("Remove request: status {}", status_text(st))),
        Err(e @ Error::Refused(_)) => return Err(e),
        Err(e) => r.say(format!("Remove request got no answer ({e})")),
    }
    let gone = s.read_file(guard::LIB_PATH)?.is_none();
    r.say(if gone {
        "Confirmed: /tmp/jiritsu/libJit.so is not on the camera".to_string()
    } else {
        "!! THE LIBRARY MAY STILL BE ON THE SERVICE PARTITION. It is not loaded again by itself. Cold boot, then run again with --remove-leftover <its SHA-256>.".to_string()
    });
    Ok(gone)
}

pub(crate) fn clear_result(s: &mut Service) -> Result<bool, Error> {
    s.guard_mut().allow_result_delete_once();
    s.select(guard::RESULT_PATH)?;
    s.delete_selected()?;
    Ok(s.read_file(guard::RESULT_PATH)?.is_none())
}

/// The step's body, in an open session, for the library the guard is pointed at. [`run_step`] is this with its
/// report and the unmount; a plan ([`crate::plan`]) runs it once per library.
pub(crate) fn step(s: &mut Service, opts: &StepOptions, r: &mut StepReport) -> Result<(), Error> {
    let lib_sha = s.guard().library().sha256().to_string();
    let lib_len = s.guard().library().bytes().len();

    // 1. Known answer.
    let info = s.read_file_mounting(guard::KNOWN_PATH)?.ok_or_else(|| {
        Error::Stopped("the camera returned no DeviceInfo.xml; nothing else is sent".into())
    })?;
    r.say(format!(
        "DeviceInfo.xml: {} bytes, SHA-256 {}",
        info.len(),
        sha256_hex(&info)
    ));
    let known = known_answer(
        &opts.expect_deviceinfo,
        &info,
        "Nothing was written.",
        &mut r.log,
    );
    r.deviceinfo = Some(info);
    known?;

    // 2. Checks before anything is written.
    if let Some(left) = s.read_file(guard::LIB_PATH)? {
        let sha = sha256_hex(&left);
        if opts.remove_leftover.as_deref().map(str::to_ascii_lowercase) != Some(sha.clone()) {
            return Err(Error::Stopped(format!(
                "a libJit.so is already on the service partition ({} bytes, SHA-256 {sha}){}. Nothing was written. It is left alone; to delete it, run again with --remove-leftover {sha}.",
                left.len(),
                if sha == lib_sha { ", this library from an earlier run" } else { "" }
            )));
        }
        r.say(format!(
            "Deleting the library an earlier session left behind (SHA-256 {sha})"
        ));
        if !remove_library(s, r)? {
            return Err(Error::Stopped(
                "the leftover library could not be deleted. Nothing was written.".into(),
            ));
        }
        r.leftover_removed = true;
    }
    if let Some(old) = s.read_file(guard::RESULT_PATH)? {
        let sha = sha256_hex(&old);
        if opts.clear_result.as_deref().map(str::to_ascii_lowercase) != Some(sha.clone()) {
            return Err(Error::Stopped(format!(
                "a result file is already on the RAM disk ({} bytes, SHA-256 {sha}); the library would do nothing. Cold boot the camera (battery out for 10 seconds) to clear it; the command-line tool's --clear-result {sha} deletes one you have saved. Nothing was written.",
                old.len()
            )));
        }
        if !clear_result(s)? {
            return Err(Error::Stopped(
                "the earlier result could not be deleted. Nothing was written.".into(),
            ));
        }
        r.old_result_cleared = true;
        r.say("Deleted the earlier result");
    }
    if s.read_file(guard::BUSY_PATH)?.is_some() {
        return Err(Error::Stopped(
            "/tmp/jbusy exists; the camera would refuse the library. Nothing was written.".into(),
        ));
    }
    r.say("Checks passed: no library, no result, not busy");

    // 3. The write: the camera loads the library and runs its constructor once.
    s.select(guard::LIB_PATH)?;
    r.say(format!(
        "Sending the library ({lib_len} bytes, SHA-256 {lib_sha})"
    ));
    r.library_sent = true;
    let written = s.write_library();
    let write_error = match &written {
        Ok(st) => {
            r.write_status = *st;
            r.say(format!("Write and load: status {}", status_text(*st)));
            None
        }
        Err(Error::Refused(m)) => {
            r.library_sent = false;
            return Err(Error::Refused(m.clone()));
        }
        Err(e) => {
            r.say(format!("The write got no answer ({e})"));
            Some(e.clone())
        }
    };

    // 4. Always delete the library again, without masking an earlier write error if cleanup fails too.
    match remove_library(s, r) {
        Ok(gone) => r.library_gone = Some(gone),
        Err(cleanup_err) => {
            r.library_gone = Some(false);
            r.say(format!("Cleanup failed: {cleanup_err}"));
            if let Some(e) = write_error {
                return Err(Error::Stopped(format!(
                    "the write got no answer ({e}) and the library could not be removed ({cleanup_err}); the result is not read"
                )));
            }
            return Err(cleanup_err);
        }
    }
    if let Some(e) = write_error {
        return Err(Error::Stopped(format!(
            "the write got no answer ({e}); the result is not read"
        )));
    }

    // 5. The result.
    let result = s.read_file(guard::RESULT_PATH)?.ok_or_else(|| {
        Error::Stopped(format!(
            "no result file: the library did not get as far as writing one (write status {})",
            status_text(r.write_status)
        ))
    })?;
    r.result_complete = result_complete(&result);
    r.say(format!(
        "Result: {} bytes, SHA-256 {}, {}",
        result.len(),
        sha256_hex(&result),
        result_ending(&result)
    ));
    r.result = Some(result);
    if !opts.keep_result {
        let gone = clear_result(s)?;
        r.result_cleared = Some(gone);
        r.say(if gone {
            "Result deleted from the RAM disk (it is saved here)"
        } else {
            "!! The result could not be deleted from the RAM disk"
        });
    }
    Ok(())
}

/// One step in an open service session. Unmounts what the session mounted afterwards.
pub fn run_step(s: &mut Service, opts: &StepOptions) -> StepReport {
    let mut r = StepReport::default();
    if let Err(e) = step(s, opts, &mut r) {
        r.say(format!("Stopped: {e}"));
        r.stopped = Some(e);
    }
    if let Some(res) = s.release() {
        match res {
            Ok(st) => r.say(format!("Service partition unmounted: status {}", status_text(st))),
            Err(e) => r.say(format!("Unmount got no answer ({e}); the service partition may stay mounted until the camera is switched off")),
        }
    }
    r
}

/// The whole session on a camera already in service mode: start, login, the step, stop (always sent).
pub fn run_session(
    t: &mut dyn Transport,
    keys: &dyn auth::KeySource,
    lib: Library,
    opts: &StepOptions,
) -> StepReport {
    auth::start(t);
    let report = match auth::authenticate(t, keys) {
        Ok(()) => {
            let mut s = Service::new(t, Guard::new(lib));
            let mut r = run_step(&mut s, opts);
            r.log.insert(0, "Logged in to service mode".into());
            r
        }
        Err(e) => StepReport {
            log: vec![format!("Login failed: {e}")],
            stopped: Some(e),
            ..Default::default()
        },
    };
    auth::stop(t);
    report
}
