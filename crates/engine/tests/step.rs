// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

//! One step on the simulated camera, the kits' way: every check before the write, the write, the clean-up, the result,
//! and every way it must stop without writing.

use alpk_engine::guard::{self, sha256_hex, Library};
use alpk_engine::sim::{HashKind, SimCamera, TestKeys};
use alpk_engine::step::{
    result_complete, result_ending, run_session, Known, StepOptions, StepReport,
};
use alpk_engine::Error;

fn lib() -> Library {
    let bytes: Vec<u8> = (0..300u32).map(|i| (i * 7 + 3) as u8).collect();
    let sha = sha256_hex(&bytes);
    Library::pinned("dev library", bytes, &sha).unwrap()
}

const RESULT: &[u8] = b"devhelper 1\nhello\n== done, bytes written before this line: 59\n";

fn camera() -> SimCamera {
    let mut c = SimCamera::new(0x0336, HashKind::Sha256);
    c.result_text = RESULT.to_vec();
    c
}

fn run(c: &mut SimCamera, opts: StepOptions) -> StepReport {
    run_session(c, &TestKeys::made_up(), lib(), &opts)
}

fn stopped(r: &StepReport) -> String {
    r.stopped
        .as_ref()
        .map(|e| e.text().to_string())
        .unwrap_or_default()
}

#[test]
fn the_done_line_is_checked_as_the_kits_do() {
    assert_eq!(RESULT.len(), 62);
    assert!(result_complete(RESULT));
    assert!(!result_complete(
        b"devhelper 1\nhello\n== done, bytes written before this line: 58\n"
    ));
    assert!(!result_complete(b"devhelper 1\nhello\n"));
    assert!(result_complete(
        b"== done, bytes written before this line: 41\n"
    ));
}

/// The FX3 kit's read library (fx3read.c) ends with "== done" alone. Its result was saved whole, and the log called it NOT complete.
#[test]
fn a_done_line_without_a_count_is_neither_complete_nor_cut_off() {
    let bare = b"fx3read 1\n== done\n";
    assert!(!result_complete(bare));
    assert!(result_ending(bare).starts_with("ends with \"== done\" without a byte count"));
    assert_eq!(result_ending(RESULT), "complete");
    for cut in [
        &b"fx3read 1\n== don"[..],
        b"fx3read 1\n== done",
        b"fx3read 1\nnot == done\n",
        b"fx3read 1\n== done, bytes written before this line: 7\n",
        b"",
    ] {
        assert!(result_ending(cut).starts_with("NOT complete"));
    }
}

#[test]
fn a_whole_step_writes_once_cleans_up_and_returns_the_result() {
    let mut c = camera();
    let r = run(&mut c, StepOptions::default());
    assert!(r.stopped.is_none(), "{:?}", r.log);
    assert_eq!(r.result.as_deref(), Some(RESULT));
    assert!(r.result_complete);
    assert_eq!(r.library_gone, Some(true));
    assert_eq!(r.result_cleared, Some(true));
    assert_eq!(r.write_status, Some(guard::ST_OK));
    assert_eq!(c.received.iter().filter(|n| **n == "SET_FILE2").count(), 1);
    assert!(!c.files.contains_key(guard::LIB_PATH) && !c.files.contains_key(guard::RESULT_PATH));
    assert!(!c.mounted, "what the session mounted is unmounted");
    assert_eq!(
        c.vendor,
        vec![alpk_engine::auth::START, alpk_engine::auth::STOP]
    );
}

#[test]
fn keep_result_leaves_it_on_the_ram_disk() {
    let mut c = camera();
    let r = run(
        &mut c,
        StepOptions {
            keep_result: true,
            ..Default::default()
        },
    );
    assert!(r.stopped.is_none());
    assert_eq!(r.result_cleared, None);
    assert!(c.files.contains_key(guard::RESULT_PATH));
}

#[test]
fn the_known_answer_may_be_given_by_its_sha256() {
    let info = b"<DeviceInfo>simulated</DeviceInfo>";
    let mut c = camera();
    let right = sha256_hex(info).to_ascii_uppercase();
    let r = run(
        &mut c,
        StepOptions {
            expect_deviceinfo: Known::Sha256(right),
            ..Default::default()
        },
    );
    assert!(r.stopped.is_none(), "{:?}", r.log);
    assert!(r
        .log
        .iter()
        .any(|l| l == "Known-answer read: DeviceInfo.xml is the expected one"));
    let mut c = camera();
    let r = run(
        &mut c,
        StepOptions {
            expect_deviceinfo: Known::Sha256(sha256_hex(b"another")),
            ..Default::default()
        },
    );
    assert!(stopped(&r).contains("not the expected one"));
    assert_eq!(r.deviceinfo.as_deref(), Some(&info[..]));
    assert!(!c.received.contains(&"SET_FILE2") && !r.library_sent);
}

#[test]
fn a_wrong_known_answer_stops_before_any_write() {
    let mut c = camera();
    let r = run(
        &mut c,
        StepOptions {
            expect_deviceinfo: Known::Bytes(b"<DeviceInfo>another</DeviceInfo>".to_vec()),
            ..Default::default()
        },
    );
    assert!(stopped(&r).contains("not the expected one"));
    assert!(!c.received.contains(&"SET_FILE2") && !r.library_sent);
}

#[test]
fn a_leftover_library_stops_unless_its_hash_is_named() {
    let left = b"someone else's library".to_vec();
    let sha = sha256_hex(&left);

    let mut c = camera();
    c.files.insert(guard::LIB_PATH.to_vec(), left.clone());
    let r = run(&mut c, StepOptions::default());
    assert!(stopped(&r).contains("already on the service partition") && stopped(&r).contains(&sha));
    assert!(!c.received.contains(&"SET_FILE2") && !c.received.contains(&"FILE_DELETE2"));
    assert!(c.files.contains_key(guard::LIB_PATH), "left alone");

    let mut c = camera();
    c.files.insert(guard::LIB_PATH.to_vec(), left);
    let r = run(
        &mut c,
        StepOptions {
            remove_leftover: Some(sha.to_uppercase()),
            ..Default::default()
        },
    );
    assert!(r.stopped.is_none(), "{:?}", r.log);
    assert!(r.leftover_removed);
}

#[test]
fn an_old_result_stops_unless_its_hash_is_named() {
    let old = b"an old result".to_vec();
    let mut c = camera();
    c.files.insert(guard::RESULT_PATH.to_vec(), old.clone());
    let r = run(&mut c, StepOptions::default());
    assert!(stopped(&r).contains("result file is already on the RAM disk"));
    assert!(!c.received.contains(&"SET_FILE2"));

    let mut c = camera();
    c.files.insert(guard::RESULT_PATH.to_vec(), old.clone());
    let r = run(
        &mut c,
        StepOptions {
            clear_result: Some(sha256_hex(&old)),
            ..Default::default()
        },
    );
    assert!(r.stopped.is_none() && r.old_result_cleared, "{:?}", r.log);
    assert_eq!(r.result.as_deref(), Some(RESULT));
}

#[test]
fn a_busy_camera_stops_before_the_write() {
    let mut c = camera();
    c.files.insert(guard::BUSY_PATH.to_vec(), Vec::new());
    let r = run(&mut c, StepOptions::default());
    assert!(stopped(&r).contains("/tmp/jbusy"));
    assert!(!c.received.contains(&"SET_FILE2"));
}

#[test]
fn a_library_that_does_not_load_is_still_deleted() {
    let mut c = camera();
    c.load_fails = true;
    let r = run(&mut c, StepOptions::default());
    assert_eq!(r.write_status, Some(guard::ST_LOAD_FAILED));
    assert_eq!(r.library_gone, Some(true));
    assert!(stopped(&r).contains("no result file"));
    assert!(!c.files.contains_key(guard::LIB_PATH));
}

#[test]
fn a_camera_that_goes_away_mid_step_is_reported() {
    let mut c = camera();
    c.die_after = Some(7);
    let r = run(&mut c, StepOptions::default());
    assert!(
        matches!(
            r.stopped,
            Some(Error::Transport(_)) | Some(Error::Stopped(_))
        ),
        "{:?}",
        r.log
    );
}

#[test]
fn mid_write_disconnect_preserves_write_error_and_marks_library_not_gone() {
    let c = camera();
    struct DisconnectOnWrite {
        inner: SimCamera,
        disconnected: bool,
    }
    impl alpk_engine::Transport for DisconnectOnWrite {
        fn vendor_out(&mut self, req: u8, val: u16, idx: u16) -> Result<(), Error> {
            self.inner.vendor_out(req, val, idx)
        }
        fn product_id(&self) -> u16 {
            self.inner.product_id()
        }
        fn write(&mut self, data: &[u8]) -> Result<(), Error> {
            if self.disconnected {
                return Err(Error::Transport("USB disconnected during cleanup".into()));
            }
            let cat = guard::CATEGORY.to_le_bytes();
            let cmd = guard::SET_FILE2.to_le_bytes();
            if data.len() >= 16 && data[12..14] == cat && data[14..16] == cmd {
                self.disconnected = true;
                return Err(Error::Transport("USB disconnected during write".into()));
            }
            self.inner.write(data)
        }
        fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
            if self.disconnected {
                return Err(Error::Transport("USB disconnected during read".into()));
            }
            self.inner.read(max_len)
        }
    }
    let mut t = DisconnectOnWrite {
        inner: c,
        disconnected: false,
    };
    let r = run_session(&mut t, &TestKeys::made_up(), lib(), &StepOptions::default());
    assert!(t.disconnected, "test must trigger disconnect on write");
    assert_eq!(r.library_gone, Some(false));
    let msg = stopped(&r);
    assert!(
        msg.contains("USB disconnected during write"),
        "must preserve original write error: {msg}"
    );
    assert!(
        msg.contains("could not be removed"),
        "must also report cleanup failure: {msg}"
    );
}

#[test]
fn wrong_keys_stop_at_the_login() {
    let mut c = camera();
    let mut keys = TestKeys::made_up();
    keys.sha256[0][0] ^= 1;
    let r = run_session(&mut c, &keys, lib(), &StepOptions::default());
    assert!(matches!(r.stopped, Some(Error::Camera(_))));
    assert!(c.received.is_empty());
    assert_eq!(
        c.vendor,
        vec![alpk_engine::auth::START, alpk_engine::auth::STOP],
        "the stop request is always sent"
    );
}
