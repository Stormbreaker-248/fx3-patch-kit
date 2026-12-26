// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

//! Reading one service answer, as the kits' own reader does.
//!
//! PMCA-RE's reader reads 512 bytes after every 32 KB and throws them away. On Windows this camera sends no padding
//! there, so that reader drops real data and fails after the first megabyte. What the camera sends: a 12-byte header
//! as its own short transfer, then that part's data, at most 1 MB per part, then the next header. Every read here asks
//! for whole USB packets and never for more than the part still owes, so a read cannot swallow the next header.

use crate::wire::{Header, HEADER_SIZE, PART_MAX, READ_MAX, USB_PACKET};
use crate::{Error, Transport};

fn read_header(t: &mut dyn Transport) -> Result<Header, Error> {
    let mut raw = Vec::new();
    for _ in 0..4 {
        raw = t.read(HEADER_SIZE)?; // tolerate empty reads (zero-length packets)
        if !raw.is_empty() {
            break;
        }
    }
    Header::parse(&raw).ok_or_else(|| {
        Error::Stopped(format!(
            "service answer header is {} bytes, expected {}",
            raw.len(),
            HEADER_SIZE
        ))
    })
}

/// The largest service answer accepted before refusing the header (generously above DeviceInfo.xml, libJit.so, and 64 KiB reports).
pub const ANSWER_MAX: usize = 4 * PART_MAX;

/// One answer: (response code of its last header, data).
pub fn read_answer(t: &mut dyn Transport, sequence: u16) -> Result<(u8, Vec<u8>), Error> {
    let mut out: Vec<u8> = Vec::new();
    let mut total: Option<usize> = None;
    loop {
        let h = read_header(t)?;
        if h.sequence != sequence {
            return Err(Error::Stopped(format!(
                "service answer has sequence {}, expected {}",
                h.sequence, sequence
            )));
        }
        let declared = h.size as usize;
        if declared > ANSWER_MAX {
            return Err(Error::Stopped(format!(
                "service answer claims {declared} bytes, over the {ANSWER_MAX}-byte limit"
            )));
        }
        let total = *total.get_or_insert(declared);
        if declared != total && declared != total - out.len() {
            return Err(Error::Stopped(format!(
                "service answer header changed size from {total} to {declared} bytes at offset {}",
                out.len()
            )));
        }
        let part = (total - out.len()).min(PART_MAX);
        let mut got = 0usize;
        let mut empty = 0u32;
        while got < part {
            let want = (part - got).min(READ_MAX);
            let chunk = t.read(want.div_ceil(USB_PACKET) * USB_PACKET)?;
            if chunk.is_empty() {
                empty += 1;
                if empty > 4 {
                    return Err(Error::Stopped(format!(
                        "service answer stalled at {} of {} bytes",
                        out.len() + got,
                        total
                    )));
                }
                continue;
            }
            if chunk.len() > want {
                return Err(Error::Stopped(format!(
                    "service answer overran its part by {} bytes",
                    chunk.len() - want
                )));
            }
            empty = 0;
            out.extend_from_slice(&chunk);
            got += chunk.len();
        }
        if out.len() >= total {
            return Ok((h.response, out));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    struct FakeTransport {
        reads: VecDeque<Vec<u8>>,
        read_calls: usize,
    }

    impl FakeTransport {
        fn new(reads: Vec<Vec<u8>>) -> Self {
            Self {
                reads: reads.into(),
                read_calls: 0,
            }
        }
    }

    impl Transport for FakeTransport {
        fn vendor_out(&mut self, _: u8, _: u16, _: u16) -> Result<(), Error> {
            Ok(())
        }
        fn product_id(&self) -> u16 {
            0x0336
        }
        fn write(&mut self, _: &[u8]) -> Result<(), Error> {
            Ok(())
        }
        fn read(&mut self, _: usize) -> Result<Vec<u8>, Error> {
            self.read_calls += 1;
            Ok(self.reads.pop_front().unwrap_or_default())
        }
    }

    fn hdr(size: u32, seq: u16, resp: u8) -> Vec<u8> {
        Header {
            size,
            pfunc: 0x40,
            sequence: seq,
            version: 0,
            micon: 0,
            offset: 0,
            response: resp,
        }
        .to_bytes()
        .to_vec()
    }

    #[test]
    fn oversized_header_is_refused_before_allocating() {
        for bad in [u32::MAX, (ANSWER_MAX + 1) as u32] {
            let mut t = FakeTransport::new(vec![hdr(bad, 7, 0)]);
            let err = read_answer(&mut t, 7).unwrap_err();
            assert!(err.text().contains("limit"), "{}", err.text());
            assert_eq!(t.read_calls, 1, "must stop right after the header");
        }
    }

    #[test]
    fn continuation_header_size_change_is_refused() {
        let first_len = PART_MAX + 16;
        // Build full 1 MiB first part in READ_MAX chunks, then a mismatched continuation header.
        let mut reads = vec![hdr(first_len as u32, 3, 0)];
        for _ in 0..(PART_MAX / READ_MAX) {
            reads.push(vec![0xaa; READ_MAX]);
        }
        reads.push(hdr((first_len + 1) as u32, 3, 0));
        let mut t = FakeTransport::new(reads);
        let err = read_answer(&mut t, 3).unwrap_err();
        assert!(err.text().contains("changed size"), "{}", err.text());
    }

    #[test]
    fn single_and_multipart_answers_succeed() {
        let mut t = FakeTransport::new(vec![hdr(5, 1, 2), b"hello".to_vec()]);
        assert_eq!(read_answer(&mut t, 1).unwrap(), (2, b"hello".to_vec()));

        let total = PART_MAX + 4;
        let mut reads = vec![hdr(total as u32, 2, 0)];
        for _ in 0..(PART_MAX / READ_MAX) {
            reads.push(vec![1u8; READ_MAX]);
        }
        // Remaining-length continuation header (4 bytes left).
        reads.push(hdr(4, 2, 9));
        reads.push(b"tail".to_vec());
        let mut t2 = FakeTransport::new(reads);
        let (resp, body) = read_answer(&mut t2, 2).unwrap();
        assert_eq!(resp, 9);
        assert_eq!(body.len(), total);
        assert_eq!(&body[PART_MAX..], b"tail");
    }
}
