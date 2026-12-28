//! Declarations of the Windows functions the desktop calls, written from
//! Microsoft's public documentation.

use std::ffi::c_void;

pub type Handle = *mut c_void;
pub type Procedure = unsafe extern "system" fn(Handle, u32, usize, isize) -> isize;

pub const WM_DESTROY: u32 = 0x2;
pub const WM_PAINT: u32 = 0xF;
pub const WM_CLOSE: u32 = 0x10;
pub const WM_ERASEBKGND: u32 = 0x14;
pub const WM_MOUSEACTIVATE: u32 = 0x21;
pub const WM_WINDOWPOSCHANGING: u32 = 0x46;
pub const WM_KEYDOWN: u32 = 0x100;
pub const WM_TIMER: u32 = 0x113;
pub const WM_LBUTTONDOWN: u32 = 0x201;
pub const WM_LBUTTONUP: u32 = 0x202;
pub const WM_LBUTTONDBLCLK: u32 = 0x203;
pub const MA_NOACTIVATE: isize = 3;
pub const CS_DBLCLKS: u32 = 0x8;
pub const WS_POPUP: u32 = 0x8000_0000;
pub const WS_VISIBLE: u32 = 0x1000_0000;
pub const WS_CAPTION: u32 = 0xC0_0000;
pub const WS_EX_TOPMOST: u32 = 0x8;
pub const WS_EX_TOOLWINDOW: u32 = 0x80;
pub const WS_EX_NOACTIVATE: u32 = 0x800_0000;
pub const GWL_STYLE: i32 = -16;
pub const GWL_EXSTYLE: i32 = -20;
pub const HWND_BOTTOM: Handle = 1 as Handle;
pub const HWND_TOPMOST: Handle = -1isize as Handle;
pub const SWP_NOSIZE: u32 = 0x1;
pub const SWP_NOZORDER: u32 = 0x4;
pub const SWP_NOACTIVATE: u32 = 0x10;
pub const SWP_ASYNCWINDOWPOS: u32 = 0x4000;
pub const SW_HIDE: i32 = 0;
pub const SW_SHOWNORMAL: i32 = 1;
pub const SW_SHOWMAXIMIZED: i32 = 3;
pub const SW_SHOWNOACTIVATE: i32 = 4;
pub const SW_SHOWMINNOACTIVE: i32 = 7;
pub const SW_RESTORE: i32 = 9;
pub const STARTF_USESHOWWINDOW: u32 = 1;
pub const SM_CXSCREEN: i32 = 0;
pub const SM_CYSCREEN: i32 = 1;
pub const VK_LBUTTON: i32 = 1;
pub const DT_CENTER: u32 = 0x1;
pub const DT_RIGHT: u32 = 0x2;
pub const DT_VCENTER: u32 = 0x4;
pub const DT_WORDBREAK: u32 = 0x10;
pub const DT_SINGLELINE: u32 = 0x20;
pub const DT_NOPREFIX: u32 = 0x800;
pub const DT_EDITCONTROL: u32 = 0x2000;
pub const DT_END_ELLIPSIS: u32 = 0x8000;
pub const DFC_BUTTON: u32 = 4;
pub const DFCS_BUTTONPUSH: u32 = 0x10;
pub const DI_NORMAL: u32 = 3;
pub const SRCCOPY: u32 = 0xCC_0020;
pub const TRANSPARENT: i32 = 1;
pub const MB_ICONERROR: u32 = 0x10;
pub const MB_SETFOREGROUND: u32 = 0x1_0000;
pub const SHGFI_ICON: u32 = 0x100;
/// Look only at the name, never into the file.
pub const SHGFI_USEFILEATTRIBUTES: u32 = 0x10;
pub const FILE_ATTRIBUTE_DIRECTORY: u32 = 0x10;
pub const FILE_ATTRIBUTE_NORMAL: u32 = 0x80;
pub const COINIT_APARTMENTTHREADED: u32 = 0x2;
/// The folder "Desktop" of the current user.
pub const FOLDERID_DESKTOP: Guid = Guid(0xB4BF_CC3A, 0xDB2C, 0x424C, [0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41]);

#[repr(C)]
pub struct Guid(pub u32, pub u16, pub u16, pub [u8; 8]);

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct Rect {
    pub left: i32,
    pub top: i32,
    pub right: i32,
    pub bottom: i32,
}

#[repr(C)]
pub struct WindowClass {
    pub style: u32,
    pub procedure: Procedure,
    pub class_extra: i32,
    pub window_extra: i32,
    pub instance: Handle,
    pub icon: Handle,
    pub cursor: Handle,
    pub background: Handle,
    pub menu: *const u16,
    pub name: *const u16,
}

#[repr(C)]
pub struct Message {
    pub window: Handle,
    pub message: u32,
    pub wide: usize,
    pub long: isize,
    pub time: u32,
    pub point: [i32; 2],
}

#[repr(C)]
pub struct Paint {
    pub context: Handle,
    pub erase: i32,
    pub area: Rect,
    pub restore: i32,
    pub update: i32,
    pub reserved: [u8; 32],
}

#[repr(C)]
pub struct WindowPosition {
    pub window: Handle,
    pub insert_after: Handle,
    pub place_and_size: [i32; 4],
    pub flags: u32,
}

#[repr(C)]
pub struct FileInfo {
    pub icon: Handle,
    pub icon_index: i32,
    pub attributes: u32,
    pub display_name: [u16; 260],
    pub kind: [u16; 80],
}

#[repr(C)]
pub struct StartupInfo {
    pub size: u32,
    pub texts: [*mut u16; 3],
    pub place_and_size: [u32; 8],
    pub show: u16,
    pub reserved_size: u16,
    pub reserved: *mut u8,
    pub standard_handles: [Handle; 3],
}

#[repr(C)]
pub struct ProcessInformation {
    pub process: Handle,
    pub thread: Handle,
    pub process_id: u32,
    pub thread_id: u32,
}

#[link(name = "kernel32")]
extern "system" {
    pub fn GetLastError() -> u32;
    pub fn CloseHandle(handle: Handle) -> i32;
    pub fn CreateProcessW(program: *const u16, command: *mut u16, process_security: *const c_void, thread_security: *const c_void, inherit: i32, flags: u32, environment: *const c_void, folder: *const u16, startup: *const StartupInfo, information: *mut ProcessInformation) -> i32;
    pub fn WaitForSingleObject(handle: Handle, milliseconds: u32) -> u32;
    pub fn GetExitCodeProcess(process: Handle, code: *mut u32) -> i32;
    pub fn GetCurrentProcessId() -> u32;
}

#[link(name = "user32")]
extern "system" {
    pub fn RegisterClassW(class: *const WindowClass) -> u16;
    pub fn CreateWindowExW(extended_style: u32, class: *const u16, title: *const u16, style: u32, x: i32, y: i32, width: i32, height: i32, parent: Handle, menu: Handle, instance: Handle, parameter: *const c_void) -> Handle;
    pub fn DefWindowProcW(window: Handle, message: u32, wide: usize, long: isize) -> isize;
    pub fn GetMessageW(message: *mut Message, window: Handle, first: u32, last: u32) -> i32;
    pub fn DispatchMessageW(message: *const Message) -> isize;
    pub fn SetTimer(window: Handle, id: usize, milliseconds: u32, procedure: *const c_void) -> usize;
    pub fn SetFocus(window: Handle) -> Handle;
    pub fn SetForegroundWindow(window: Handle) -> i32;
    pub fn LoadCursorW(instance: Handle, name: *const u16) -> Handle;
    pub fn InvalidateRect(window: Handle, area: *const Rect, erase: i32) -> i32;
    pub fn BeginPaint(window: Handle, paint: *mut Paint) -> Handle;
    pub fn EndPaint(window: Handle, paint: *const Paint) -> i32;
    pub fn GetClientRect(window: Handle, area: *mut Rect) -> i32;
    pub fn GetWindowRect(window: Handle, area: *mut Rect) -> i32;
    pub fn SetWindowPos(window: Handle, after: Handle, x: i32, y: i32, width: i32, height: i32, flags: u32) -> i32;
    pub fn ShowWindow(window: Handle, command: i32) -> i32;
    pub fn ShowWindowAsync(window: Handle, command: i32) -> i32;
    pub fn EnumWindows(callback: unsafe extern "system" fn(Handle, isize) -> i32, parameter: isize) -> i32;
    pub fn IsWindowVisible(window: Handle) -> i32;
    pub fn IsIconic(window: Handle) -> i32;
    pub fn IsZoomed(window: Handle) -> i32;
    pub fn GetWindowLongW(window: Handle, index: i32) -> i32;
    pub fn GetWindowTextW(window: Handle, text: *mut u16, length: i32) -> i32;
    pub fn GetWindowThreadProcessId(window: Handle, process_id: *mut u32) -> u32;
    pub fn GetSystemMetrics(index: i32) -> i32;
    pub fn GetAsyncKeyState(key: i32) -> i16;
    pub fn CreateIconFromResourceEx(data: *const u8, size: u32, icon: i32, version: u32, width: i32, height: i32, flags: u32) -> Handle;
    pub fn GetForegroundWindow() -> Handle;
    pub fn GetDesktopWindow() -> Handle;
    pub fn ClipCursor(area: *const Rect) -> i32;
    pub fn IsHungAppWindow(window: Handle) -> i32;
    pub fn GetPropW(window: Handle, name: *const u16) -> Handle;
    pub fn LoadIconW(instance: Handle, name: *const u16) -> Handle;
    pub fn CopyIcon(icon: Handle) -> Handle;
    pub fn DestroyIcon(icon: Handle) -> i32;
    pub fn DrawIconEx(context: Handle, x: i32, y: i32, icon: Handle, width: i32, height: i32, step: u32, brush: Handle, flags: u32) -> i32;
    pub fn DrawTextW(context: Handle, text: *const u16, length: i32, area: *mut Rect, format: u32) -> i32;
    pub fn DrawFrameControl(context: Handle, area: *mut Rect, kind: u32, state: u32) -> i32;
    pub fn FillRect(context: Handle, area: *const Rect, brush: Handle) -> i32;
    pub fn MessageBoxW(owner: Handle, text: *const u16, title: *const u16, kind: u32) -> i32;
}

#[link(name = "gdi32")]
extern "system" {
    pub fn CreateSolidBrush(colour: u32) -> Handle;
    pub fn CreateFontW(height: i32, width: i32, escapement: i32, orientation: i32, weight: i32, italic: u32, underline: u32, strike_out: u32, character_set: u32, output: u32, clip: u32, quality: u32, pitch: u32, face: *const u16) -> Handle;
    pub fn CreateCompatibleDC(context: Handle) -> Handle;
    pub fn CreateCompatibleBitmap(context: Handle, width: i32, height: i32) -> Handle;
    pub fn SelectObject(context: Handle, object: Handle) -> Handle;
    pub fn DeleteObject(object: Handle) -> i32;
    pub fn DeleteDC(context: Handle) -> i32;
    pub fn BitBlt(target: Handle, x: i32, y: i32, width: i32, height: i32, source: Handle, source_x: i32, source_y: i32, operation: u32) -> i32;
    pub fn SetBkMode(context: Handle, mode: i32) -> i32;
    pub fn SetTextColor(context: Handle, colour: u32) -> u32;
}

#[link(name = "shell32")]
extern "system" {
    pub fn SHGetKnownFolderPath(folder: *const Guid, flags: u32, user: Handle, path: *mut *mut u16) -> i32;
    pub fn SHGetFileInfoW(path: *const u16, attributes: u32, info: *mut FileInfo, size: u32, flags: u32) -> usize;
}

#[link(name = "ole32")]
extern "system" {
    pub fn CoInitializeEx(reserved: *const c_void, model: u32) -> i32;
    pub fn CoCreateInstance(class: *const Guid, outer: *const c_void, context: u32, interface: *const Guid, object: *mut Handle) -> i32;
    pub fn CoTaskMemFree(memory: *mut c_void);
}

/// Text as Windows wants it: UTF-16 with a zero at the end.
pub fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}
