//! A window that behaves well, hangs, crashes or opens in odd places, for the desktop
//! tests (FSD 002, R13 to R16). Written from Microsoft's public documentation.
//!
//! The name of the file says what it does, so that a double-click can start each kind:
//! normal, hang, crash, full-crash, without-title, forbidden, outside, edge, tool or whole.
#![allow(non_snake_case)]
#![windows_subsystem = "windows"] // no console window in front of it

use std::ffi::c_void;
use std::io::Write;
use std::mem::zeroed;
use std::ptr::{null, null_mut};
use std::time::{Duration, Instant};

type Handle = *mut c_void;

#[repr(C)]
struct WindowClass {
    style: u32,
    procedure: unsafe extern "system" fn(Handle, u32, usize, isize) -> isize,
    class_extra: i32,
    window_extra: i32,
    instance: Handle,
    icon: Handle,
    cursor: Handle,
    background: Handle,
    menu: *const u16,
    name: *const u16,
}

#[repr(C)]
struct Message {
    window: Handle,
    message: u32,
    wide: usize,
    long: isize,
    time: u32,
    point: [i32; 2],
}

#[link(name = "user32")]
extern "system" {
    fn RegisterClassW(class: *const WindowClass) -> u16;
    fn CreateWindowExW(extended_style: u32, class: *const u16, title: *const u16, style: u32, x: i32, y: i32, width: i32, height: i32, parent: Handle, menu: Handle, instance: Handle, parameter: *const c_void) -> Handle;
    fn ShowWindow(window: Handle, command: i32) -> i32;
    fn DefWindowProcW(window: Handle, message: u32, wide: usize, long: isize) -> isize;
    fn PeekMessageW(message: *mut Message, window: Handle, first: u32, last: u32, remove: u32) -> i32;
    fn DispatchMessageW(message: *const Message) -> isize;
    fn PostQuitMessage(code: i32);
    fn LoadCursorW(instance: Handle, name: *const u16) -> Handle;
}

#[link(name = "kernel32")]
extern "system" {
    fn GetStartupInfoW(info: *mut u32);
}

const WM_DESTROY: u32 = 0x2;
const WM_QUIT: u32 = 0x12;
const WM_LBUTTONDOWN: u32 = 0x201;

unsafe extern "system" fn procedure(window: Handle, message: u32, wide: usize, long: isize) -> isize {
    if message == WM_DESTROY {
        PostQuitMessage(0);
        return 0;
    }
    if message == 0x100 {
        say(&format!("key {wide}")); // QA: proves who has the keyboard
    }
    if message == WM_LBUTTONDOWN {
        say("clicked"); // so that a test can see that the program still reacts
    }
    DefWindowProcW(window, message, wide, long)
}

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

fn mode() -> String {
    let file = std::env::current_exe().expect("no name");
    file.file_stem().expect("no name").to_string_lossy().into_owned()
}

/// Writes to a file, because the desktop does not pass on what a program prints.
fn say(line: &str) {
    let mode = mode();
    let line = format!("{mode}: {line}");
    let mut file = std::fs::OpenOptions::new().create(true).append(true).open(r"C:\test-record.txt").expect("cannot open the record");
    writeln!(file, "{line}").expect("cannot write the record");
}

/// Answers everything that waits. Returns false when the window has been closed.
fn answer_messages() -> bool {
    unsafe {
        let mut message: Message = zeroed();
        while PeekMessageW(&mut message, null_mut(), 0, 0, 1) != 0 {
            if message.message == WM_QUIT {
                return false;
            }
            DispatchMessageW(&message);
        }
    }
    true
}

fn answer_for(seconds: u64) -> bool {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(seconds) {
        if !answer_messages() {
            return false;
        }
        std::thread::sleep(Duration::from_millis(5));
    }
    true
}

fn main() {
    let mode = mode();
    // Outside the screen, at its right edge with the close button outside, or wherever the system likes.
    let (x, y) = match mode.as_str() {
        "outside" | "tool" => (20000, 20000),
        "edge" => (1150, 300),
        "left" => (-300, 100),
        "top" => (300, -200),
        "bottom" => (300, 790),
        "wide" => (-100, 200),
        "tall" => (300, -40),
        "hang-outside" => (20000, 300),
        "full-crash" => (0, 0),
        _ => (i32::MIN, i32::MIN),
    };
    let name = wide("TestWindow");
    let window = unsafe {
        let class = WindowClass { procedure, name: name.as_ptr(), background: 6 as Handle, cursor: LoadCursorW(null_mut(), 32512 as *const u16), ..zeroed_class() };
        assert!(RegisterClassW(&class) != 0, "no window class");
        // An ordinary window with a title bar, or one that is as big as the smallest screen. Visible at once.
        let (style, width, height) = match mode.as_str() {
            "full-crash" => (0x9000_0000, 1280, 800),
            "without-title" => (0x900A_0000, 480, 320),
            "whole" => (0x11CF_0000, 480, 320), // maximised from the start
            "wide" => (0x10CF_0000, 1600, 400),
            "tall" => (0x10CF_0000, 480, 1000),
            "fixed" => (0x10CA_0000, 480, 320), // no maximise button, no thick frame
            "links" => (0x00CF_0000, 480, 320), // shown below, as the one that starts it asks
            _ => (0x10CF_0000, 480, 320),
        };
        let extended_style = if mode == "tool" { 0x80 } else { 0 };
        CreateWindowExW(extended_style, name.as_ptr(), wide(&format!("Test: {mode}")).as_ptr(), style, x, y, width, height, null_mut(), null_mut(), null_mut(), null())
    };
    assert!(!window.is_null(), "no window");
    say("open");
    if mode.starts_with("links") {
        let mut info = [0u32; 26];
        unsafe {
            GetStartupInfoW(info.as_mut_ptr());
            ShowWindow(window, 10); // SW_SHOWDEFAULT
        }
        let arguments: Vec<String> = std::env::args().skip(1).collect();
        say(&format!("arguments {arguments:?} folder {:?} flags {} show {}", std::env::current_dir().unwrap(), info[15] & 1, info[16] & 0xFFFF));
    }
    if let Some(time) = mode.strip_prefix("blink") {
        std::thread::sleep(Duration::from_millis(time.parse().unwrap_or(100)));
        answer_messages();
        return;
    }
    match mode.as_str() {
        "hang-outside" => loop {
            std::thread::sleep(Duration::from_secs(60));
        },
        "hang" => {
            answer_for(3);
            say("hangs now");
            loop {
                std::thread::sleep(Duration::from_secs(60));
            }
        }
        "forbidden" => {
            // Drive Z: shows the files of Linux.
            match std::fs::OpenOptions::new().append(true).open(r"Z:\etc\hostname").and_then(|mut file| file.write_all(b"changed")) {
                Ok(()) => say("changed a system file"),
                Err(problem) => say(&format!("refused: {:?}", problem.kind())),
            }
            while answer_for(60) {}
        }
        "without-title" => {
            answer_for(1);
            unsafe { ShowWindow(window, 6) }; // minimise
            while answer_for(60) {}
        }
        "crash" | "full-crash" => {
            answer_for(3);
            say("crashes now");
            unsafe { std::ptr::write_volatile(null_mut::<u8>(), 1) };
        }
        _ => while answer_for(60) {},
    }
    say("closed");
}

fn zeroed_class() -> WindowClass {
    WindowClass { style: 0, procedure, class_extra: 0, window_extra: 0, instance: null_mut(), icon: null_mut(), cursor: null_mut(), background: null_mut(), menu: null(), name: null() }
}
