// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 alexeiu (contributor; see NOTICE)
//
// The command follows Sony-PMCA-RE's SonyExtCmdCamera.getCameraInfo (ma1co, MIT).
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! The model query in Mass Storage mode: Sony's external command 0x7A, DevInfoSender GetModelInfo, as PMCA-RE's
//! `getCameraInfo` sends it. It asks; it changes nothing.
//!
//! Only this one query can be built here: the command group and the command are constants, not parameters, so none of
//! the family's other commands (power off, the app installer, Wi-Fi settings) can leave through this module. The
//! firmware version is not in this answer: PMCA-RE reads it with the firmware updater's commands, which are never
//! sent from here.
//!
//! The answer also carries the camera's serial number. It is not read: parsing stops after the model code.

use super::msc::{self, cbw, status_or_sense};
use crate::{Error, Transport};
use std::time::{Duration, Instant};

/// The SCSI operation code of Sony's external commands.
pub const OP_EXT_CMD: u8 = 0x7A;
/// DevInfoSender's command group, and its GetModelInfo command.
pub const GROUP_DEV_INFO: u32 = 1;
pub const GET_MODEL_INFO: u16 = 1;
/// Each phase moves this many bytes, as PMCA-RE sends them.
pub const BUFFER: usize = 0x2000;
/// The header in front of the request and the answer: data size (u32), command (u16), direction (u16), 8 reserved.
pub const HEADER: usize = 16;
/// The sense a busy camera answers with; PMCA-RE then sends the same command again.
pub const SENSE_BUSY: (u8, u8, u8) = (0x9, 0x81, 0x81);
/// How long busy answers are tried again before giving up (PMCA-RE tries for ever). A camera that shows "Check the
/// connected device" (its Mass Storage not ready, sense 2/4/1) answers busy for as long as it shows it: an A7 IV took
/// about 2 s a try that way, and the kits never ask this query, so it is not waited on for long.
pub const BUSY_FOR: Duration = Duration::from_secs(10);

/// The 12-byte command block: 0x7A, the group (u32, little-endian), seven zeros.
pub fn command_block() -> [u8; 12] {
    let mut c = [0u8; 12];
    c[0] = OP_EXT_CMD;
    c[1..5].copy_from_slice(&GROUP_DEV_INFO.to_le_bytes());
    c
}

/// The request: the header for GetModelInfo with no data, padded with zeros to the buffer size.
pub fn request() -> Vec<u8> {
    let mut r = Vec::with_capacity(BUFFER);
    r.extend_from_slice(&0u32.to_le_bytes());
    r.extend_from_slice(&GET_MODEL_INFO.to_le_bytes());
    r.extend_from_slice(&0u16.to_le_bytes());
    r.resize(BUFFER, 0);
    r
}

/// What the camera says about itself. No serial number.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ModelInfo {
    /// For example "ILCE-7M4".
    pub model: String,
    /// The five-byte model code, in hex.
    pub model_code: String,
    /// The names of the keys in the answer's property list (names only: values can be private).
    pub plist_keys: Vec<String>,
}

fn take<'a>(data: &'a [u8], at: &mut usize, n: usize, what: &str) -> Result<&'a [u8], Error> {
    let end = at
        .checked_add(n)
        .filter(|e| *e <= data.len())
        .ok_or_else(|| Error::Stopped(format!("the model answer is too short for {what}")))?;
    let s = &data[*at..end];
    *at = end;
    Ok(s)
}

/// The key names of a property list, `<key>…</key>`.
pub fn plist_key_names(plist: &[u8]) -> Vec<String> {
    let text = String::from_utf8_lossy(plist);
    let mut keys = Vec::new();
    let mut rest = text.as_ref();
    while let Some(i) = rest.find("<key>") {
        rest = &rest[i + 5..];
        let Some(j) = rest.find("</key>") else { break };
        keys.push(rest[..j].trim().to_string());
        rest = &rest[j + 6..];
    }
    keys
}

/// The answer: the header (its data size says how much follows), then the property list's size and bytes, four
/// bytes, the model name's length and text, and the model code. The serial number after it is left unread.
pub fn parse_answer(data: &[u8]) -> Result<ModelInfo, Error> {
    if data.len() < HEADER {
        return Err(Error::Stopped(format!(
            "the model answer is {} bytes",
            data.len()
        )));
    }
    let size = u32::from_le_bytes([data[0], data[1], data[2], data[3]]) as usize;
    let body = data
        .get(HEADER..HEADER.saturating_add(size))
        .ok_or_else(|| {
            Error::Stopped(format!("the model answer says {size} bytes but has fewer"))
        })?;
    let mut at = 0;
    let n = take(body, &mut at, 4, "the property list's size")?;
    let plist_len = u32::from_le_bytes([n[0], n[1], n[2], n[3]]) as usize;
    let plist = take(body, &mut at, plist_len, "the property list")?;
    take(body, &mut at, 4, "the field after the property list")?;
    let len = take(body, &mut at, 1, "the model name's length")?[0] as usize;
    let model = String::from_utf8_lossy(take(body, &mut at, len, "the model name")?)
        .trim_end_matches('\0')
        .to_string();
    let code: String = take(body, &mut at, 5, "the model code")?
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect();
    if model.is_empty() {
        return Err(Error::Stopped("the camera gave an empty model name".into()));
    }
    Ok(ModelInfo {
        model,
        model_code: code,
        plist_keys: plist_key_names(plist),
    })
}

/// One phase of the query: its data, or `None` when the camera still answered busy at `until`.
fn phase(
    t: &mut dyn Transport,
    read: bool,
    say: &mut dyn FnMut(String),
    until: Instant,
) -> Result<Option<Vec<u8>>, Error> {
    let block = command_block();
    loop {
        let (data, stalled) = if read {
            t.write(&cbw(&block, BUFFER as u32, true))?;
            match t.read(BUFFER) {
                Ok(data) => (data, None),
                Err(e @ Error::Transport(_)) => {
                    // A bulk-only mass-storage device may STALL the data-in phase (e.g. while busy).
                    // On Windows/libusb0 this surfaces as ERROR_GEN_FAILURE: clear the halt before
                    // reading the CSW and REQUEST SENSE, as PMCA-RE's sendReadCommand does.
                    if t.clear_halt(true).is_err() {
                        return Err(e);
                    }
                    (Vec::new(), Some(e))
                }
                Err(e) => return Err(e),
            }
        } else {
            t.write(&cbw(&block, BUFFER as u32, false))?;
            let stalled = match t.write(&request()) {
                Ok(()) => None,
                Err(e @ Error::Transport(_)) => {
                    if t.clear_halt(false).is_err() {
                        return Err(e);
                    }
                    Some(e)
                }
                Err(e) => return Err(e),
            };
            (Vec::new(), stalled)
        };
        let status = match (status_or_sense(t), &stalled) {
            // Nothing more can be read after the stall: the first error is the one that says what happened.
            (Err(e), Some(first)) => {
                say(format!(
                    "After that error the camera's status could not be read either: {}",
                    e.text()
                ));
                return Err(first.clone());
            }
            (status, _) => status?,
        };
        match status {
            None => {
                if let Some(e) = stalled {
                    return Err(e);
                }
                return Ok(Some(data));
            }
            Some(SENSE_BUSY) => {
                if Instant::now() >= until {
                    say("The camera is still busy; not asked again".into());
                    return Ok(None);
                }
                say("The camera is busy; asking again".into());
                std::thread::sleep(Duration::from_millis(100));
            }
            Some((k, a, q)) => {
                return Err(Error::Camera(format!(
                    "the camera refused the model query (sense 0x{k:x} 0x{a:x} 0x{q:x}): it may not support it. Nothing was changed."
                )))
            }
        }
    }
}

/// What the model query came to: the model, or a camera that answered busy until the time ran out.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ModelAnswer {
    Model(ModelInfo),
    Busy,
}

/// The whole query on a camera in Mass Storage: TEST UNIT READY and INQUIRY (it must say Sony DSC or Camcorder; after a
/// USB link reset if they get no answer, [`msc::identify_or_reset`]), then GetModelInfo's two phases, asked again while
/// the camera answers busy, for at most `busy_for`. Returns what it came to and a log.
pub fn ask_model(
    t: &mut dyn Transport,
    busy_for: Duration,
) -> Result<(ModelAnswer, Vec<String>), Error> {
    let mut log = Vec::new();
    let answer = ask_model_logged(t, busy_for, &mut |line| log.push(line))?;
    Ok((answer, log))
}

/// [`ask_model`], each log line handed to `say` as it happens (the app shows them while the query runs).
pub fn ask_model_logged(
    t: &mut dyn Transport,
    busy_for: Duration,
    say: &mut dyn FnMut(String),
) -> Result<ModelAnswer, Error> {
    let who = msc::identify_or_reset(t, say)?;
    say(format!("INQUIRY: {} {}", who.vendor, who.product));
    if !who.is_sony_camera() {
        return Err(Error::Refused(format!(
            "the mass-storage device says it is \"{} {}\", not a Sony camera. Nothing else was sent.",
            who.vendor, who.product
        )));
    }
    let until = Instant::now() + busy_for;
    if phase(t, false, say, until)?.is_none() {
        return Ok(ModelAnswer::Busy);
    }
    say("Model query sent (Sony command 0x7A, GetModelInfo)".into());
    let Some(answer) = phase(t, true, say, until)? else {
        return Ok(ModelAnswer::Busy);
    };
    let info = parse_answer(&answer)?;
    say(format!(
        "Model: {} (code {}); property list keys: {}",
        info.model,
        info.model_code,
        if info.plist_keys.is_empty() {
            "none".to_string()
        } else {
            info.plist_keys.join(", ")
        }
    ));
    Ok(ModelAnswer::Model(info))
}

/// The query, where only a model will do: a camera still busy after `BUSY_FOR` stops it.
pub fn query_model(t: &mut dyn Transport) -> Result<(ModelInfo, Vec<String>), Error> {
    match ask_model(t, BUSY_FOR)? {
        (ModelAnswer::Model(info), log) => Ok((info, log)),
        (ModelAnswer::Busy, _) => Err(Error::Stopped(busy_text())),
    }
}

/// Why a busy camera's model is not known, for the person.
pub fn busy_text() -> String {
    format!(
        "the camera answered \"busy\" to its model query for {} s, as it does while its Mass Storage is not ready \
         (it may show \"Check the connected device\"). Nothing was changed",
        BUSY_FOR.as_secs()
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_command_and_request_are_pmca_res_bytes() {
        assert_eq!(command_block(), [0x7A, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
        let r = request();
        assert_eq!(r.len(), BUFFER);
        assert_eq!(&r[..8], &[0, 0, 0, 0, 1, 0, 0, 0]);
        assert!(r[8..].iter().all(|b| *b == 0));
    }

    #[test]
    fn key_names_only() {
        let p = b"<plist><dict><key>A</key><string>x</string><key> B </key><integer>1</integer></dict></plist>";
        assert_eq!(plist_key_names(p), vec!["A", "B"]);
    }

    #[test]
    fn stalled_read_clears_halt_checks_busy_sense_and_retries() {
        struct StallOnce {
            reads: std::collections::VecDeque<Result<Vec<u8>, Error>>,
            cleared: Vec<bool>,
        }
        impl Transport for StallOnce {
            fn write(&mut self, _data: &[u8]) -> Result<(), Error> {
                Ok(())
            }
            fn read(&mut self, _max_len: usize) -> Result<Vec<u8>, Error> {
                self.reads.pop_front().expect("unexpected read")
            }
            fn vendor_out(&mut self, _r: u8, _v: u16, _i: u16) -> Result<(), Error> {
                Ok(())
            }
            fn product_id(&self) -> u16 {
                0x0E72
            }
            fn clear_halt(&mut self, read: bool) -> Result<(), Error> {
                self.cleared.push(read);
                Ok(())
            }
        }

        let mut csw_fail = vec![0u8; 13];
        csw_fail[..4].copy_from_slice(b"USBS");
        csw_fail[12] = 1;
        let mut sense_busy = vec![0u8; 18];
        sense_busy[2] = 0x09;
        sense_busy[12] = 0x81;
        sense_busy[13] = 0x81;
        let mut csw_ok = vec![0u8; 13];
        csw_ok[..4].copy_from_slice(b"USBS");
        let answer = b"model-bytes".to_vec();

        let mut t = StallOnce {
            reads: [
                Err(Error::Transport("bulk read: ERROR_GEN_FAILURE".into())),
                Ok(csw_fail),
                Ok(sense_busy),
                Ok(csw_ok.clone()),
                Ok(answer.clone()),
                Ok(csw_ok),
            ]
            .into(),
            cleared: Vec::new(),
        };
        let mut log = Vec::new();
        let got = phase(
            &mut t,
            true,
            &mut |line| log.push(line),
            Instant::now() + Duration::from_secs(2),
        )
        .unwrap();
        assert_eq!(got, Some(answer));
        assert_eq!(t.cleared, vec![true]);
        assert!(log.iter().any(|l| l.contains("busy")));
    }

    #[test]
    fn stalled_read_with_ok_status_returns_original_error() {
        struct StallOk {
            reads: std::collections::VecDeque<Result<Vec<u8>, Error>>,
            cleared: Vec<bool>,
        }
        impl Transport for StallOk {
            fn write(&mut self, _data: &[u8]) -> Result<(), Error> {
                Ok(())
            }
            fn read(&mut self, _max_len: usize) -> Result<Vec<u8>, Error> {
                self.reads.pop_front().expect("unexpected read")
            }
            fn vendor_out(&mut self, _r: u8, _v: u16, _i: u16) -> Result<(), Error> {
                Ok(())
            }
            fn product_id(&self) -> u16 {
                0x0E72
            }
            fn clear_halt(&mut self, read: bool) -> Result<(), Error> {
                self.cleared.push(read);
                Ok(())
            }
        }
        let mut csw_ok = vec![0u8; 13];
        csw_ok[..4].copy_from_slice(b"USBS");
        let mut t = StallOk {
            reads: [
                Err(Error::Transport("bulk read: real failure".into())),
                Ok(csw_ok),
            ]
            .into(),
            cleared: Vec::new(),
        };
        let err = phase(
            &mut t,
            true,
            &mut |_| {},
            Instant::now() + Duration::from_secs(2),
        )
        .unwrap_err();
        assert_eq!(t.cleared, vec![true]);
        assert!(err.text().contains("real failure"));
    }

    type Reads = std::collections::VecDeque<Result<Vec<u8>, Error>>;

    /// A camera that answers from lists: what each read gives, and what each data-out phase gives (a command block
    /// always goes out). Past the end of the reads it is gone.
    #[derive(Default)]
    struct Listed {
        reads: Reads,
        data_out: std::collections::VecDeque<Result<(), Error>>,
        cleared: Vec<bool>,
        asked: usize,
    }

    impl Transport for Listed {
        fn write(&mut self, data: &[u8]) -> Result<(), Error> {
            if data.len() == 31 && data.starts_with(b"USBC") {
                self.asked += usize::from(data[15] == OP_EXT_CMD);
                return Ok(());
            }
            self.data_out.pop_front().unwrap_or(Ok(()))
        }
        fn read(&mut self, _max_len: usize) -> Result<Vec<u8>, Error> {
            self.reads
                .pop_front()
                .unwrap_or_else(|| Err(Error::Transport("bulk read: timed out".into())))
        }
        fn vendor_out(&mut self, _r: u8, _v: u16, _i: u16) -> Result<(), Error> {
            unreachable!("the model query makes no vendor request")
        }
        fn product_id(&self) -> u16 {
            0x0E72
        }
        fn clear_halt(&mut self, read: bool) -> Result<(), Error> {
            self.cleared.push(read);
            Ok(())
        }
    }

    fn csw(status: u8) -> Result<Vec<u8>, Error> {
        let mut c = b"USBS".to_vec();
        c.resize(12, 0);
        c.push(status);
        Ok(c)
    }

    /// What follows a refused phase: a failed status, then REQUEST SENSE's answer and its status.
    fn refusal(sense: (u8, u8, u8)) -> [Result<Vec<u8>, Error>; 3] {
        let mut s = vec![0u8; 18];
        (s[2], s[12], s[13]) = sense;
        [csw(1), Ok(s), csw(0)]
    }

    fn stall() -> Result<Vec<u8>, Error> {
        Err(Error::Transport("bulk read: ERROR_GEN_FAILURE".into()))
    }

    fn read_phase(
        t: &mut dyn Transport,
        wait: Duration,
    ) -> (Result<Option<Vec<u8>>, Error>, String) {
        let mut log = Vec::new();
        let got = phase(t, true, &mut |l| log.push(l), Instant::now() + wait);
        (got, log.join("\n"))
    }

    #[test]
    fn a_camera_that_refuses_twice_is_asked_a_third_time() {
        let mut reads = Reads::new();
        for _ in 0..2 {
            reads.push_back(stall());
            reads.extend(refusal(SENSE_BUSY));
        }
        reads.extend([Ok(b"model-bytes".to_vec()), csw(0)]);
        let mut t = Listed {
            reads,
            ..Default::default()
        };
        let (got, _) = read_phase(&mut t, Duration::from_secs(5));
        assert_eq!(got, Ok(Some(b"model-bytes".to_vec())));
        assert_eq!((t.asked, t.cleared), (3, vec![true, true]));
    }

    #[test]
    fn a_camera_that_goes_on_refusing_is_given_up_at_the_time_limit() {
        let mut reads = Reads::new();
        for _ in 0..200 {
            reads.push_back(stall());
            reads.extend(refusal(SENSE_BUSY));
        }
        let mut t = Listed {
            reads,
            ..Default::default()
        };
        let (got, log) = read_phase(&mut t, Duration::from_millis(250));
        assert_eq!(got, Ok(None));
        assert!((2..=4).contains(&t.asked), "asked {} times", t.asked);
        assert!(
            log.ends_with("The camera is still busy; not asked again"),
            "{log}"
        );
    }

    #[test]
    fn a_refused_request_clears_the_way_out_and_is_sent_again() {
        let mut t = Listed {
            reads: refusal(SENSE_BUSY).into_iter().chain([csw(0)]).collect(),
            data_out: [Err(Error::Transport("bulk write: stalled".into()))].into(),
            ..Default::default()
        };
        let got = phase(
            &mut t,
            false,
            &mut |_| {},
            Instant::now() + Duration::from_secs(5),
        );
        assert_eq!(got, Ok(Some(Vec::new())));
        assert_eq!((t.asked, t.cleared), (2, vec![false]));
    }

    #[test]
    fn a_camera_without_the_query_is_named_after_a_stall_too() {
        let mut t = Listed {
            reads: [stall()]
                .into_iter()
                .chain(refusal((0x5, 0x20, 0)))
                .collect(),
            ..Default::default()
        };
        let (got, _) = read_phase(&mut t, Duration::from_secs(5));
        let text = got.unwrap_err().text().to_string();
        assert!(
            text.contains("refused the model query (sense 0x5 0x20 0x0)"),
            "{text}"
        );
        assert_eq!(t.asked, 1);
    }

    #[test]
    fn when_nothing_more_can_be_read_the_first_error_is_kept() {
        for after in [
            Err(Error::Transport("bulk read: timed out".into())),
            Ok(vec![0u8; 13]),
        ] {
            let mut t = Listed {
                reads: [stall(), after].into(),
                ..Default::default()
            };
            let (got, log) = read_phase(&mut t, Duration::from_secs(5));
            assert_eq!(got, stall().map(Some));
            assert!(log.contains("could not be read either"), "{log}");
            assert_eq!(t.asked, 1);
        }
    }

    #[test]
    fn a_connection_that_cannot_clear_a_halt_keeps_the_first_error() {
        struct Plain(Listed);
        impl Transport for Plain {
            fn write(&mut self, data: &[u8]) -> Result<(), Error> {
                self.0.write(data)
            }
            fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
                self.0.read(max_len)
            }
            fn vendor_out(&mut self, r: u8, v: u16, i: u16) -> Result<(), Error> {
                self.0.vendor_out(r, v, i)
            }
            fn product_id(&self) -> u16 {
                self.0.product_id()
            }
        }
        let mut t = Plain(Listed {
            reads: [stall(), csw(0)].into(),
            ..Default::default()
        });
        assert!(t.clear_halt(true).is_err() && t.clear_halt(false).is_err());
        let (got, _) = read_phase(&mut t, Duration::from_secs(5));
        assert_eq!(got, stall().map(Some));
        assert_eq!(t.0.reads.len(), 1, "nothing more is read");
    }
}
