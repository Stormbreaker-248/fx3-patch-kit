// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 alexeiu (contributor; see NOTICE)
//
// The structure layout follows libusb-win32's lusb0_usb.h as pyusb's libusb0 backend declares it.

//! A camera that Zadig gave the libusb-win32 driver, through Zadig's own `libusb0.dll` (in System32), the way the
//! kits' Python reaches it. The DLL is loaded only when such a camera is found; nothing is installed or changed.
//!
//! libusb-win32 packs every structure to one byte, with 512-byte path fields.

use super::msc::MASS_STORAGE_RESET;
use super::TIMEOUT;
use crate::transport::{vendor_request_allowed, LinkReset};
use crate::{Error, Transport};
use libloading::Library;
use std::ffi::{c_char, c_int, c_uint, c_void, CStr};
use std::sync::OnceLock;
use std::time::{Duration, Instant};

const PATH: usize = 512;
/// How long the camera is looked for again after a port reset.
const REAPPEAR: Duration = Duration::from_secs(10);

#[repr(C, packed)]
struct EndpointDescriptor {
    b_length: u8,
    b_descriptor_type: u8,
    b_endpoint_address: u8,
    bm_attributes: u8,
    w_max_packet_size: u16,
    b_interval: u8,
    b_refresh: u8,
    b_synch_address: u8,
    extra: *mut u8,
    extralen: c_int,
}

#[repr(C, packed)]
struct InterfaceDescriptor {
    b_length: u8,
    b_descriptor_type: u8,
    b_interface_number: u8,
    b_alternate_setting: u8,
    b_num_endpoints: u8,
    b_interface_class: u8,
    b_interface_sub_class: u8,
    b_interface_protocol: u8,
    i_interface: u8,
    endpoint: *mut EndpointDescriptor,
    extra: *mut u8,
    extralen: c_int,
}

#[repr(C, packed)]
struct UsbInterface {
    altsetting: *mut InterfaceDescriptor,
    num_altsetting: c_int,
}

#[repr(C, packed)]
struct ConfigDescriptor {
    b_length: u8,
    b_descriptor_type: u8,
    w_total_length: u16,
    b_num_interfaces: u8,
    b_configuration_value: u8,
    i_configuration: u8,
    bm_attributes: u8,
    b_max_power: u8,
    interface: *mut UsbInterface,
    extra: *mut u8,
    extralen: c_int,
}

#[repr(C, packed)]
struct DeviceDescriptor {
    b_length: u8,
    b_descriptor_type: u8,
    bcd_usb: u16,
    b_device_class: u8,
    b_device_sub_class: u8,
    b_device_protocol: u8,
    b_max_packet_size0: u8,
    id_vendor: u16,
    id_product: u16,
    bcd_device: u16,
    i_manufacturer: u8,
    i_product: u8,
    i_serial_number: u8,
    b_num_configurations: u8,
}

#[repr(C, packed)]
struct UsbDevice {
    next: *mut UsbDevice,
    prev: *mut UsbDevice,
    filename: [c_char; PATH],
    bus: *mut UsbBus,
    descriptor: DeviceDescriptor,
    config: *mut ConfigDescriptor,
    dev: *mut c_void,
    devnum: u8,
    num_children: u8,
    children: *mut *mut UsbDevice,
}

#[repr(C, packed)]
struct UsbBus {
    next: *mut UsbBus,
    prev: *mut UsbBus,
    dirname: [c_char; PATH],
    devices: *mut UsbDevice,
    location: u32,
    root_dev: *mut UsbDevice,
}

type Handle = *mut c_void;

struct Api {
    _lib: Library,
    init: unsafe extern "C" fn(),
    find_busses: unsafe extern "C" fn() -> c_int,
    find_devices: unsafe extern "C" fn() -> c_int,
    get_busses: unsafe extern "C" fn() -> *mut UsbBus,
    open: unsafe extern "C" fn(*mut UsbDevice) -> Handle,
    close: unsafe extern "C" fn(Handle) -> c_int,
    claim_interface: unsafe extern "C" fn(Handle, c_int) -> c_int,
    release_interface: unsafe extern "C" fn(Handle, c_int) -> c_int,
    bulk_write: unsafe extern "C" fn(Handle, c_int, *const c_char, c_int, c_int) -> c_int,
    bulk_read: unsafe extern "C" fn(Handle, c_int, *mut c_char, c_int, c_int) -> c_int,
    control_msg: unsafe extern "C" fn(
        Handle,
        c_int,
        c_int,
        c_int,
        c_int,
        *mut c_char,
        c_int,
        c_int,
    ) -> c_int,
    strerror: unsafe extern "C" fn() -> *const c_char,
    /// Only for a link reset: optional, so a DLL without them still does everything else.
    clear_halt: Option<unsafe extern "C" fn(Handle, c_uint) -> c_int>,
    reset: Option<unsafe extern "C" fn(Handle) -> c_int>,
}

// SAFETY: libusb-win32's calls are made from one thread at a time here (the engine runs one session).
unsafe impl Send for Api {}
unsafe impl Sync for Api {}

fn load() -> Result<Api, String> {
    // SAFETY: loading Zadig's libusb0.dll from System32 by name runs its DllMain, as any program using it does.
    unsafe {
        let lib = Library::new("libusb0.dll").map_err(|e| e.to_string())?;
        macro_rules! sym {
            ($name:literal) => {
                *lib.get(concat!($name, "\0").as_bytes())
                    .map_err(|e| format!("{}: {e}", $name))?
            };
        }
        let api = Api {
            init: sym!("usb_init"),
            find_busses: sym!("usb_find_busses"),
            find_devices: sym!("usb_find_devices"),
            get_busses: sym!("usb_get_busses"),
            open: sym!("usb_open"),
            close: sym!("usb_close"),
            claim_interface: sym!("usb_claim_interface"),
            release_interface: sym!("usb_release_interface"),
            bulk_write: sym!("usb_bulk_write"),
            bulk_read: sym!("usb_bulk_read"),
            control_msg: sym!("usb_control_msg"),
            strerror: sym!("usb_strerror"),
            clear_halt: lib
                .get::<unsafe extern "C" fn(Handle, c_uint) -> c_int>(b"usb_clear_halt\0")
                .ok()
                .map(|s| *s),
            reset: lib
                .get::<unsafe extern "C" fn(Handle) -> c_int>(b"usb_reset\0")
                .ok()
                .map(|s| *s),
            _lib: lib,
        };
        (api.init)();
        Ok(api)
    }
}

fn api() -> Result<&'static Api, Error> {
    static API: OnceLock<Result<Api, String>> = OnceLock::new();
    API.get_or_init(load)
        .as_ref()
        .map_err(|e| Error::Transport(format!("libusb0.dll: {e}")))
}

/// True when Zadig's libusb0.dll can be loaded.
pub fn available() -> bool {
    api().is_ok()
}

fn last_error(api: &Api) -> String {
    // SAFETY: usb_strerror returns a pointer to libusb0's own static, NUL-terminated message.
    unsafe {
        let p = (api.strerror)();
        if p.is_null() {
            String::new()
        } else {
            CStr::from_ptr(p).to_string_lossy().trim_end().to_string()
        }
    }
}

pub struct Libusb0Transport {
    api: &'static Api,
    /// Null only after a port reset from which the camera did not come back.
    handle: Handle,
    ep_out: u8,
    ep_in: u8,
    vid: u16,
    pid: u16,
}

impl Libusb0Transport {
    /// The one device with this vendor and product id; interface 0, its first bulk-out and bulk-in endpoints.
    /// No configuration is set: libusb-win32 has already chosen the first one, and the kits never set one either.
    pub fn open(vid: u16, pid: u16) -> Result<Self, Error> {
        let api = api()?;
        // SAFETY: the bus and device lists are libusb0's own, walked read-only after a fresh find; every pointer is
        // checked for null and every packed field is read unaligned.
        unsafe {
            (api.find_busses)();
            (api.find_devices)();
            let mut matches: Vec<*mut UsbDevice> = Vec::new();
            let mut bus = (api.get_busses)();
            while !bus.is_null() {
                let mut dev = std::ptr::addr_of!((*bus).devices).read_unaligned();
                while !dev.is_null() {
                    let d = std::ptr::addr_of!((*dev).descriptor).read_unaligned();
                    if { d.id_vendor } == vid && { d.id_product } == pid {
                        matches.push(dev);
                    }
                    dev = std::ptr::addr_of!((*dev).next).read_unaligned();
                }
                bus = std::ptr::addr_of!((*bus).next).read_unaligned();
            }
            if matches.len() != 1 {
                return Err(Error::Transport(format!(
                    "libusb-win32 sees {} devices {vid:04x}:{pid:04x}; exactly one is needed",
                    matches.len()
                )));
            }
            let dev = matches[0];
            let (ep_out, ep_in) = endpoints(dev)
                .ok_or_else(|| Error::Transport("interface 0 has no bulk endpoint pair".into()))?;
            let handle = (api.open)(dev);
            if handle.is_null() {
                return Err(Error::Transport(format!(
                    "libusb-win32 could not open the camera: {}",
                    last_error(api)
                )));
            }
            if (api.claim_interface)(handle, 0) < 0 {
                let e = last_error(api);
                (api.close)(handle);
                return Err(Error::Transport(format!(
                    "libusb-win32 could not claim interface 0: {e}"
                )));
            }
            Ok(Libusb0Transport {
                api,
                handle,
                ep_out,
                ep_in,
                vid,
                pid,
            })
        }
    }

    /// The open handle, or why there is none.
    fn live(&self) -> Result<Handle, Error> {
        if self.handle.is_null() {
            Err(Error::Transport(
                "the camera did not come back on USB after the port reset".into(),
            ))
        } else {
            Ok(self.handle)
        }
    }
}

/// The first bulk-out and bulk-in endpoint addresses of the first configuration's interface 0, alternate 0.
unsafe fn endpoints(dev: *mut UsbDevice) -> Option<(u8, u8)> {
    let config = std::ptr::addr_of!((*dev).config).read_unaligned();
    if config.is_null() || std::ptr::addr_of!((*config).b_num_interfaces).read_unaligned() == 0 {
        return None;
    }
    let iface = std::ptr::addr_of!((*config).interface).read_unaligned();
    if iface.is_null() || std::ptr::addr_of!((*iface).num_altsetting).read_unaligned() < 1 {
        return None;
    }
    let alt = std::ptr::addr_of!((*iface).altsetting).read_unaligned();
    if alt.is_null() {
        return None;
    }
    let n = std::ptr::addr_of!((*alt).b_num_endpoints).read_unaligned() as usize;
    let eps = std::ptr::addr_of!((*alt).endpoint).read_unaligned();
    if eps.is_null() {
        return None;
    }
    let (mut out, mut inp) = (None, None);
    for i in 0..n {
        let ep = eps.add(i);
        let addr = std::ptr::addr_of!((*ep).b_endpoint_address).read_unaligned();
        let attr = std::ptr::addr_of!((*ep).bm_attributes).read_unaligned();
        if attr & 3 != 2 {
            continue; // bulk only
        }
        if addr & 0x80 != 0 {
            inp.get_or_insert(addr);
        } else {
            out.get_or_insert(addr);
        }
    }
    Some((out?, inp?))
}

impl Transport for Libusb0Transport {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        let handle = self.live()?;
        // SAFETY: the handle is open and claimed; the buffer outlives the call.
        let n = unsafe {
            (self.api.bulk_write)(
                handle,
                self.ep_out as c_int,
                data.as_ptr().cast(),
                data.len() as c_int,
                TIMEOUT.as_millis() as c_int,
            )
        };
        if n < 0 {
            return Err(Error::Transport(format!(
                "bulk write: {}",
                last_error(self.api)
            )));
        }
        if n as usize != data.len() {
            return Err(Error::Transport(format!(
                "bulk write sent {n} of {} bytes",
                data.len()
            )));
        }
        Ok(())
    }

    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
        let handle = self.live()?;
        let mut buf = vec![0u8; max_len.max(1)];
        // SAFETY: as above; libusb0 writes at most `max_len` bytes into the buffer.
        let n = unsafe {
            (self.api.bulk_read)(
                handle,
                self.ep_in as c_int,
                buf.as_mut_ptr().cast(),
                max_len as c_int,
                TIMEOUT.as_millis() as c_int,
            )
        };
        if n < 0 {
            return Err(Error::Transport(format!(
                "bulk read: {}",
                last_error(self.api)
            )));
        }
        buf.truncate(n as usize);
        Ok(buf)
    }

    fn vendor_out(&mut self, request: u8, value: u16, index: u16) -> Result<(), Error> {
        if !vendor_request_allowed(request, value, index) {
            return Err(Error::Refused(format!("vendor request {request} 0x{value:04x} 0x{index:04x} is not one of the two the kits send")));
        }
        let handle = self.live()?;
        // SAFETY: no data stage; the handle is open.
        let n = unsafe {
            (self.api.control_msg)(
                handle,
                0x43,
                request as c_int,
                value as c_int,
                index as c_int,
                std::ptr::null_mut(),
                0,
                TIMEOUT.as_millis() as c_int,
            )
        };
        if n < 0 {
            return Err(Error::Transport(format!(
                "vendor request: {}",
                last_error(self.api)
            )));
        }
        Ok(())
    }

    fn product_id(&self) -> u16 {
        self.pid
    }

    fn clear_halt(&mut self, read: bool) -> Result<(), Error> {
        let handle = self.live()?;
        let clear = self
            .api
            .clear_halt
            .ok_or_else(|| Error::Transport("libusb0.dll has no usb_clear_halt".into()))?;
        let ep = if read { self.ep_in } else { self.ep_out };
        // SAFETY: the handle is open; `ep` is one of its own endpoint addresses.
        if unsafe { clear(handle, ep as c_uint) } < 0 {
            return Err(Error::Transport(format!(
                "clearing endpoint 0x{ep:02x}: {}",
                last_error(self.api)
            )));
        }
        Ok(())
    }

    /// The mass-storage reset: the class request (fixed bytes), then `usb_clear_halt` on both bulk endpoints. The port
    /// reset: `usb_reset` (libusb-win32 resets the port the camera is on, and the camera enumerates again as at a
    /// replug), the old handle closed, then the camera found and opened again within [`REAPPEAR`].
    fn reset_link(&mut self, how: LinkReset) -> Result<(), Error> {
        let handle = self.live()?;
        let failed = |what: &str| Error::Transport(format!("{what}: {}", last_error(self.api)));
        match how {
            LinkReset::MassStorage => {
                let (request_type, request, value, index) = MASS_STORAGE_RESET;
                // SAFETY: no data stage; the handle is open.
                let n = unsafe {
                    (self.api.control_msg)(
                        handle,
                        request_type as c_int,
                        request as c_int,
                        value as c_int,
                        index as c_int,
                        std::ptr::null_mut(),
                        0,
                        TIMEOUT.as_millis() as c_int,
                    )
                };
                if n < 0 {
                    return Err(failed("mass-storage reset"));
                }
                let clear = self
                    .api
                    .clear_halt
                    .ok_or_else(|| Error::Transport("libusb0.dll has no usb_clear_halt".into()))?;
                for ep in [self.ep_in, self.ep_out] {
                    // SAFETY: the handle is open; `ep` is one of its own endpoint addresses.
                    if unsafe { clear(handle, ep as c_uint) } < 0 {
                        return Err(failed(&format!("clearing endpoint 0x{ep:02x}")));
                    }
                }
                Ok(())
            }
            LinkReset::Port => {
                let reset = self
                    .api
                    .reset
                    .ok_or_else(|| Error::Transport("libusb0.dll has no usb_reset".into()))?;
                // SAFETY: the handle is open. After a reset it no longer works: it is closed once, here, and Drop skips
                // a null handle.
                unsafe {
                    if reset(handle) < 0 {
                        return Err(failed("port reset"));
                    }
                    (self.api.close)(handle);
                }
                self.handle = std::ptr::null_mut();
                let until = Instant::now() + REAPPEAR;
                std::thread::sleep(Duration::from_millis(1500));
                loop {
                    match Self::open(self.vid, self.pid) {
                        Ok(fresh) => {
                            *self = fresh;
                            return Ok(());
                        }
                        Err(e) if Instant::now() >= until => {
                            return Err(Error::Transport(format!(
                                "the camera did not come back on USB within {} s of the port reset ({})",
                                REAPPEAR.as_secs(),
                                e.text()
                            )))
                        }
                        Err(_) => std::thread::sleep(Duration::from_millis(500)),
                    }
                }
            }
        }
    }
}

impl Drop for Libusb0Transport {
    fn drop(&mut self) {
        if self.handle.is_null() {
            return;
        }
        // SAFETY: the handle was opened and claimed by `open` and is released once.
        unsafe {
            (self.api.release_interface)(self.handle, 0);
            (self.api.close)(self.handle);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn structures_have_libusb_win32s_packed_sizes() {
        assert_eq!(std::mem::size_of::<DeviceDescriptor>(), 18);
        assert_eq!(std::mem::size_of::<EndpointDescriptor>(), 9 + 8 + 4);
        assert_eq!(std::mem::size_of::<InterfaceDescriptor>(), 9 + 8 + 8 + 4);
        assert_eq!(
            std::mem::size_of::<UsbDevice>(),
            8 + 8 + PATH + 8 + 18 + 8 + 8 + 1 + 1 + 8
        );
        assert_eq!(std::mem::size_of::<UsbBus>(), 8 + 8 + PATH + 8 + 4 + 8);
    }
}
