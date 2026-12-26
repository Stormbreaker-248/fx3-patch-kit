// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 alexeiu (contributor; see NOTICE)

use crate::Error;

/// The USB layer under the protocol: one bulk endpoint each way, and vendor requests.
///
/// A USB implementation claims the interface (and on Linux detaches the kernel's driver) when it opens; the
/// protocol never asks for that. The simulated camera ([`crate::sim::SimCamera`]) implements this too.
pub trait Transport {
    /// One bulk write.
    fn write(&mut self, data: &[u8]) -> Result<(), Error>;
    /// One bulk read of at most `max_len` bytes. An empty result is a zero-length packet, not an error.
    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error>;
    /// A vendor request with no data stage, host to device.
    fn vendor_out(&mut self, request: u8, value: u16, index: u16) -> Result<(), Error>;
    /// The USB product id (the login differs between 0x0336 and 0x02A9).
    fn product_id(&self) -> u16;
    /// One of the two USB link resets ([`LinkReset`]), made only when the first exchange of a session got no answer.
    /// A connection that cannot make it says so.
    fn reset_link(&mut self, how: LinkReset) -> Result<(), Error> {
        Err(Error::Transport(format!(
            "this connection cannot make {}",
            how.what()
        )))
    }
    /// Clear a halt (STALL) on the bulk-in (`read = true`) or bulk-out (`read = false`) endpoint.
    /// Bulk-only mass storage calls this after a stalled data phase before reading the CSW.
    /// A connection that cannot do it says so: the caller then keeps the error it had.
    fn clear_halt(&mut self, read: bool) -> Result<(), Error> {
        Err(Error::Transport(format!(
            "this connection cannot clear a halted bulk-{} endpoint",
            if read { "in" } else { "out" }
        )))
    }
}

/// The two USB link resets, in the order they are tried when a camera in Mass Storage does not answer the first exchange
/// of a session (the ready check: TEST UNIT READY and INQUIRY). Neither is a command to the camera's software: they are
/// the resets Windows' own mass-storage driver makes in the same case, and a replug makes the second one too. Nothing on
/// the camera changes, and nothing is ever tried again after the first exchange.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LinkReset {
    /// Bulk-only mass storage's reset recovery: its class reset request (`usb::msc::MASS_STORAGE_RESET`), then a
    /// cleared halt on the bulk-in and the bulk-out endpoint.
    MassStorage,
    /// A USB port reset: the camera leaves the bus and comes back as at a replug, and the connection opens it again.
    Port,
}

impl LinkReset {
    pub fn what(self) -> &'static str {
        match self {
            LinkReset::MassStorage => "the mass-storage reset",
            LinkReset::Port => "the USB port reset",
        }
    }
}

/// The only two vendor requests the kits send: start and stop of the service login.
pub fn vendor_request_allowed(request: u8, value: u16, index: u16) -> bool {
    (request, value, index) == crate::auth::START || (request, value, index) == crate::auth::STOP
}
