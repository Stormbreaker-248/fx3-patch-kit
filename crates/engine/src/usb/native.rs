// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 alexeiu (contributor; see NOTICE)

// The endpoints, the reset and the vendor requests are picked as Sony-PMCA-RE picks them.
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! The native way in, through nusb: WinUSB on Windows, IOKit on macOS, usbfs on Linux.

use super::msc::MASS_STORAGE_RESET;
use super::TIMEOUT;
use crate::transport::{vendor_request_allowed, LinkReset};
use crate::{Error, Transport};
use nusb::descriptors::TransferType;
use nusb::transfer::{Buffer, Bulk, ControlOut, ControlType, Direction, In, Out, Recipient};
use nusb::{Endpoint, Interface, MaybeFuture};

pub struct NativeTransport {
    iface: Interface,
    ep_out: Endpoint<Bulk, Out>,
    ep_in: Endpoint<Bulk, In>,
    pid: u16,
}

fn usb(what: &str, e: impl std::fmt::Display) -> Error {
    Error::Transport(format!("{what}: {e}"))
}

/// The claim's error in plain words. On macOS the kernel's own mass-storage driver holds a camera's interface in Mass
/// Storage mode, and nusb does not take it from that driver (it detaches a kernel driver on Linux only), so the claim
/// ends with "could not open interface for exclusive access". The first testers on macOS saw only that line.
/// The flag says whether the program runs on macOS; it is a parameter so that both wordings can be tested on any system.
pub(crate) fn claim_error(macos: bool, e: impl std::fmt::Display) -> Error {
    let text = e.to_string();
    if macos && text.contains("exclusive access") {
        return Error::Transport(format!(
            "macOS keeps a camera in Mass Storage mode for its own disk driver, and this version of the app cannot take \
             it from that driver (claiming interface 0: {text}). Nothing was sent to the camera. The camera's steps do \
             not run on macOS yet; they run on Windows."
        ));
    }
    usb("claiming interface 0", text)
}

impl NativeTransport {
    /// Interface 0, its first bulk-in and first bulk-out endpoints (as PMCA-RE picks them). On Linux the kernel's
    /// driver is detached from the interface first, as PMCA-RE's reset does.
    pub fn open(info: &nusb::DeviceInfo) -> Result<Self, Error> {
        let device = info
            .open()
            .wait()
            .map_err(|e| usb("opening the camera", e))?;
        let iface = device
            .detach_and_claim_interface(0)
            .wait()
            .map_err(|e| claim_error(cfg!(target_os = "macos"), e))?;
        let desc = iface
            .descriptor()
            .ok_or_else(|| Error::Transport("interface 0 has no descriptor".into()))?;
        let bulk = |dir: Direction| {
            desc.endpoints()
                .find(|e| e.transfer_type() == TransferType::Bulk && e.direction() == dir)
                .map(|e| e.address())
        };
        let (out_addr, in_addr) = match (bulk(Direction::Out), bulk(Direction::In)) {
            (Some(o), Some(i)) => (o, i),
            _ => {
                return Err(Error::Transport(
                    "interface 0 has no bulk endpoint pair".into(),
                ))
            }
        };
        let ep_out = iface
            .endpoint::<Bulk, Out>(out_addr)
            .map_err(|e| usb("bulk out", e))?;
        let ep_in = iface
            .endpoint::<Bulk, In>(in_addr)
            .map_err(|e| usb("bulk in", e))?;
        Ok(NativeTransport {
            iface,
            ep_out,
            ep_in,
            pid: info.product_id(),
        })
    }
}

impl Transport for NativeTransport {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        self.ep_out.submit(Buffer::from(data.to_vec()));
        match self.ep_out.wait_next_complete(TIMEOUT) {
            Some(c) => {
                c.status.map_err(|e| usb("bulk write", e))?;
                if c.actual_len != data.len() {
                    return Err(Error::Transport(format!(
                        "bulk write sent {} of {} bytes",
                        c.actual_len,
                        data.len()
                    )));
                }
                Ok(())
            }
            None => {
                self.ep_out.cancel_all();
                let _ = self.ep_out.wait_next_complete(TIMEOUT);
                Err(Error::Transport("bulk write timed out".into()))
            }
        }
    }

    /// Asks for whole USB packets (nusb's rule for IN transfers); a short packet ends the read, so the camera's
    /// 12-byte header still arrives alone. More than `max_len` bytes is an overflow, as libusb would report it.
    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
        let mps = self.ep_in.max_packet_size().max(1);
        let want = max_len.max(1).div_ceil(mps) * mps;
        self.ep_in.submit(self.ep_in.allocate(want));
        match self.ep_in.wait_next_complete(TIMEOUT) {
            Some(c) => {
                c.status.map_err(|e| usb("bulk read", e))?;
                let mut data = c.buffer.into_vec();
                data.truncate(c.actual_len);
                if data.len() > max_len {
                    return Err(Error::Transport(format!(
                        "bulk read overflow: {} bytes for a {max_len}-byte read",
                        data.len()
                    )));
                }
                Ok(data)
            }
            None => {
                self.ep_in.cancel_all();
                let _ = self.ep_in.wait_next_complete(TIMEOUT);
                Err(Error::Transport("bulk read timed out".into()))
            }
        }
    }

    fn vendor_out(&mut self, request: u8, value: u16, index: u16) -> Result<(), Error> {
        if !vendor_request_allowed(request, value, index) {
            return Err(Error::Refused(format!("vendor request {request} 0x{value:04x} 0x{index:04x} is not one of the two the kits send")));
        }
        // bmRequestType 0x43: host to device, vendor, recipient "other", as PMCA-RE sends it.
        self.iface
            .control_out(
                ControlOut {
                    control_type: ControlType::Vendor,
                    recipient: Recipient::Other,
                    request,
                    value,
                    index,
                    data: &[],
                },
                TIMEOUT,
            )
            .wait()
            .map_err(|e| usb("vendor request", e))
    }

    fn product_id(&self) -> u16 {
        self.pid
    }

    fn clear_halt(&mut self, read: bool) -> Result<(), Error> {
        if read {
            self.ep_in
                .clear_halt()
                .wait()
                .map_err(|e| usb("clearing the bulk-in endpoint", e))
        } else {
            self.ep_out
                .clear_halt()
                .wait()
                .map_err(|e| usb("clearing the bulk-out endpoint", e))
        }
    }

    /// The mass-storage reset only (the class request with fixed bytes, then a cleared halt on both bulk endpoints):
    /// nusb makes no port reset on Windows, and this connection keeps no device handle for one elsewhere, so a camera
    /// that still does not answer is unplugged and plugged in again by hand.
    fn reset_link(&mut self, how: LinkReset) -> Result<(), Error> {
        match how {
            LinkReset::MassStorage => {
                // Request type 0x21: host to device, class, recipient interface.
                let (_, request, value, index) = MASS_STORAGE_RESET;
                self.iface
                    .control_out(
                        ControlOut {
                            control_type: ControlType::Class,
                            recipient: Recipient::Interface,
                            request,
                            value,
                            index,
                            data: &[],
                        },
                        TIMEOUT,
                    )
                    .wait()
                    .map_err(|e| usb("mass-storage reset", e))?;
                self.ep_in
                    .clear_halt()
                    .wait()
                    .map_err(|e| usb("clearing the bulk-in endpoint", e))?;
                self.ep_out
                    .clear_halt()
                    .wait()
                    .map_err(|e| usb("clearing the bulk-out endpoint", e))
            }
            LinkReset::Port => Err(Error::Transport(
                "this connection makes no port reset".into(),
            )),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn macos_holding_the_interface_is_said_in_plain_words() {
        let held = "could not open interface for exclusive access (error 0xe00002c5)";
        let text = claim_error(true, held).to_string();
        assert!(text.contains("macOS keeps a camera in Mass Storage mode for its own disk driver"));
        assert!(text.contains("Nothing was sent to the camera"));
        assert!(text.contains(held), "the system's own words stay in it");
        // Another system, or another failure on macOS, keeps the plain line.
        for (macos, e) in [(false, held), (true, "device disconnected")] {
            let text = claim_error(macos, e).to_string();
            assert!(text.contains(&format!("claiming interface 0: {e}")));
            assert!(!text.contains("macOS keeps"));
        }
    }
}
