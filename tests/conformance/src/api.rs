//! Declarations of the Windows functions the probe calls, written from
//! Microsoft's public documentation. Kept by hand so the probe has no
//! dependencies and nothing sits between a case and the function it tests.
#![allow(non_snake_case, dead_code)]

use core::ffi::c_void;

pub type Handle = *mut c_void;
pub const INVALID_HANDLE: Handle = -1isize as Handle;

pub const GENERIC_READ: u32 = 0x8000_0000;
pub const GENERIC_WRITE: u32 = 0x4000_0000;
pub const CREATE_NEW: u32 = 1;
pub const CREATE_ALWAYS: u32 = 2;
pub const OPEN_EXISTING: u32 = 3;
pub const FILE_ATTRIBUTE_READONLY: u32 = 0x1;
pub const FILE_ATTRIBUTE_NORMAL: u32 = 0x80;
pub const LCMAP_UPPERCASE: u32 = 0x200;
pub const CP_UTF8: u32 = 65001;
pub const WC_ERR_INVALID_CHARS: u32 = 0x80;
pub const MEM_COMMIT_RESERVE: u32 = 0x3000;
pub const MEM_RELEASE: u32 = 0x8000;
pub const PAGE_READWRITE: u32 = 0x4;
pub const SEM_FAILCRITICALERRORS: u32 = 0x1;
pub const PROCESS_TERMINATE_AND_WAIT: u32 = 0x10_0001;
pub const WAIT_TIMEOUT: u32 = 258;
pub const SEE_MASK_NOCLOSEPROCESS: u32 = 0x40;
pub const SEE_MASK_FLAG_NO_UI: u32 = 0x400;
pub const RT_ICON: *const u16 = 3 as *const u16;
pub const RT_GROUP_ICON: *const u16 = 14 as *const u16;
pub const SM_CXSCREEN: i32 = 0;
pub const SM_CYSCREEN: i32 = 1;
pub const SM_CXDOUBLECLK: i32 = 36;
pub const SM_CYDOUBLECLK: i32 = 37;
pub const WS_OVERLAPPEDWINDOW: u32 = 0xCF_0000;
pub const CW_USEDEFAULT: i32 = i32::MIN;
pub const SW_SHOWNORMAL: i32 = 1;

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct FileTime {
    pub low: u32,
    pub high: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct SystemTime {
    pub year: u16,
    pub month: u16,
    pub day_of_week: u16,
    pub day: u16,
    pub hour: u16,
    pub minute: u16,
    pub second: u16,
    pub milliseconds: u16,
}

#[repr(C)]
pub struct MemoryInfo {
    pub base_address: *mut c_void,
    pub allocation_base: *mut c_void,
    pub allocation_protect: u32,
    pub partition_id: u16,
    pub region_size: usize,
    pub state: u32,
    pub protect: u32,
    pub kind: u32,
}

#[repr(C)]
pub struct OsVersion {
    pub size: u32,
    pub major: u32,
    pub minor: u32,
    pub build: u32,
    pub platform: u32,
    pub service_pack: [u16; 128],
}

#[repr(C)]
pub struct StartupInfo {
    pub size: u32,
    pub reserved: *mut u16,
    pub desktop: *mut u16,
    pub title: *mut u16,
    pub place_and_size: [u32; 8],
    pub show: u16,
    pub reserved_size: u16,
    pub reserved_bytes: *mut u8,
    pub standard_handles: [Handle; 3],
}

#[repr(C)]
pub struct ProcessInformation {
    pub process: Handle,
    pub thread: Handle,
    pub process_id: u32,
    pub thread_id: u32,
}

#[repr(C)]
pub struct ShellExecuteInfo {
    pub size: u32,
    pub mask: u32,
    pub window: Handle,
    pub verb: *const u16,
    pub file: *const u16,
    pub parameters: *const u16,
    pub directory: *const u16,
    pub show: i32,
    pub instance: Handle,
    pub id_list: *mut c_void,
    pub class: *const u16,
    pub class_key: Handle,
    pub hot_key: u32,
    pub icon_or_monitor: Handle,
    pub process: Handle,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct Rect {
    pub left: i32,
    pub top: i32,
    pub right: i32,
    pub bottom: i32,
}

#[repr(C)]
#[derive(Default)]
pub struct WindowPlacement {
    pub size: u32,
    pub flags: u32,
    pub show: u32,
    pub minimised: [i32; 2],
    pub maximised: [i32; 2],
    pub normal: Rect,
}

#[link(name = "kernel32")]
extern "system" {
    pub fn SetErrorMode(mode: u32) -> u32;
    pub fn CreateProcessW(program: *const u16, command: *mut u16, process_security: *const c_void, thread_security: *const c_void, inherit: i32, flags: u32, environment: *const c_void, folder: *const u16, startup: *const StartupInfo, information: *mut ProcessInformation) -> i32;
    pub fn OpenProcess(access: u32, inherit: i32, process_id: u32) -> Handle;
    pub fn TerminateProcess(process: Handle, code: u32) -> i32;
    pub fn WaitForSingleObject(handle: Handle, milliseconds: u32) -> u32;
    pub fn BeginUpdateResourceW(file: *const u16, delete_existing: i32) -> Handle;
    pub fn UpdateResourceW(update: Handle, kind: *const u16, name: *const u16, language: u16, data: *const c_void, size: u32) -> i32;
    pub fn EndUpdateResourceW(update: Handle, discard: i32) -> i32;
    pub fn GetLastError() -> u32;
    pub fn SetLastError(code: u32);
    pub fn CloseHandle(handle: Handle) -> i32;
    pub fn GetFullPathNameW(name: *const u16, size: u32, buffer: *mut u16, file_part: *mut *mut u16) -> u32;
    pub fn CreateFileW(name: *const u16, access: u32, share: u32, security: *const c_void, disposition: u32, flags: u32, template: Handle) -> Handle;
    pub fn CreateDirectoryW(name: *const u16, security: *const c_void) -> i32;
    pub fn RemoveDirectoryW(name: *const u16) -> i32;
    pub fn DeleteFileW(name: *const u16) -> i32;
    pub fn MoveFileExW(from: *const u16, to: *const u16, flags: u32) -> i32;
    pub fn SetFileAttributesW(name: *const u16, attributes: u32) -> i32;
    pub fn FindFirstFileW(name: *const u16, data: *mut c_void) -> Handle;
    pub fn FindClose(handle: Handle) -> i32;
    pub fn CompareStringOrdinal(a: *const u16, a_len: i32, b: *const u16, b_len: i32, ignore_case: i32) -> i32;
    pub fn CompareStringEx(locale: *const u16, flags: u32, a: *const u16, a_len: i32, b: *const u16, b_len: i32, version: *const c_void, reserved: *const c_void, param: isize) -> i32;
    pub fn LCMapStringEx(locale: *const u16, flags: u32, source: *const u16, source_len: i32, target: *mut u16, target_len: i32, version: *const c_void, reserved: *const c_void, sort: isize) -> i32;
    pub fn WideCharToMultiByte(code_page: u32, flags: u32, source: *const u16, source_len: i32, target: *mut u8, target_len: i32, default: *const u8, used_default: *mut i32) -> i32;
    pub fn FileTimeToSystemTime(source: *const FileTime, target: *mut SystemTime) -> i32;
    pub fn SystemTimeToFileTime(source: *const SystemTime, target: *mut FileTime) -> i32;
    pub fn MulDiv(number: i32, numerator: i32, denominator: i32) -> i32;
    pub fn VirtualAlloc(address: *const c_void, size: usize, kind: u32, protect: u32) -> *mut c_void;
    pub fn VirtualQuery(address: *const c_void, info: *mut MemoryInfo, size: usize) -> usize;
    pub fn VirtualFree(address: *mut c_void, size: usize, kind: u32) -> i32;
    pub fn LoadLibraryW(name: *const u16) -> Handle;
    pub fn GetModuleHandleW(name: *const u16) -> Handle;
    pub fn GetProcAddress(module: Handle, name: *const u8) -> *const c_void;
    pub fn SetEnvironmentVariableW(name: *const u16, value: *const u16) -> i32;
    pub fn GetEnvironmentVariableW(name: *const u16, buffer: *mut u16, size: u32) -> u32;
    pub fn ExpandEnvironmentStringsW(source: *const u16, target: *mut u16, size: u32) -> u32;
}

#[link(name = "user32")]
extern "system" {
    pub fn GetDoubleClickTime() -> u32;
    pub fn GetSystemMetrics(index: i32) -> i32;
    pub fn IsHungAppWindow(window: Handle) -> i32;
    pub fn PrivateExtractIconsW(file: *const u16, index: i32, width: i32, height: i32, icons: *mut Handle, ids: *mut u32, count: u32, flags: u32) -> u32;
    pub fn DestroyIcon(icon: Handle) -> i32;
    pub fn CreateWindowExW(extended_style: u32, class: *const u16, title: *const u16, style: u32, x: i32, y: i32, width: i32, height: i32, parent: Handle, menu: Handle, instance: Handle, parameter: *const c_void) -> Handle;
    pub fn ShowWindow(window: Handle, command: i32) -> i32;
    pub fn GetWindowRect(window: Handle, rect: *mut Rect) -> i32;
    pub fn SetWindowPlacement(window: Handle, placement: *const WindowPlacement) -> i32;
    pub fn DestroyWindow(window: Handle) -> i32;
}

#[link(name = "shell32")]
extern "system" {
    pub fn ShellExecuteExW(info: *mut ShellExecuteInfo) -> i32;
}

#[link(name = "ntdll")]
extern "system" {
    pub fn RtlGetVersion(info: *mut OsVersion) -> i32;
}
