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
    fn IsZoomed(window: Handle) -> i32;
    fn GetWindowPlacement(window: Handle, place: *mut [u32; 11]) -> i32;
    fn SetWindowPlacement(window: Handle, place: *const [u32; 11]) -> i32;
    fn IsIconic(window: Handle) -> i32;
    fn GetWindowRect(window: Handle, area: *mut [i32; 4]) -> i32;
    fn PostQuitMessage(code: i32);
    fn LoadCursorW(instance: Handle, name: *const u16) -> Handle;
}

const WM_DESTROY: u32 = 0x2;
const WM_QUIT: u32 = 0x12;
const WM_LBUTTONDOWN: u32 = 0x201;

unsafe extern "system" fn procedure(window: Handle, message: u32, wide: usize, long: isize) -> isize {
    if message == WM_DESTROY {
        PostQuitMessage(0);
        return 0;
    }
    if mode().starts_with("stubborn") && (message == 0x10 || message == 0x11) {
        say("refuses to close");
        return 0;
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

fn state(window: Handle) -> String {
    let mut area = [0i32; 4];
    unsafe {
        GetWindowRect(window, &mut area);
        let mut place = [0u32; 11];
        place[0] = 44;
        GetWindowPlacement(window, &mut place);
        let normal: Vec<i32> = place[7..11].iter().map(|&at| at as i32).collect();
        format!("zoomed {} iconic {} rect {:?} normal {:?}", IsZoomed(window), IsIconic(window), area, normal)
    }
}

fn watch(window: Handle) {
    let mut before = String::new();
    while answer_for_ms(250) {
        let now = state(window);
        if now != before {
            say(&now);
            before = now;
        }
    }
}

fn answer_for_ms(ms: u64) -> bool {
    let start = Instant::now();
    while start.elapsed() < Duration::from_millis(ms) {
        if !answer_messages() {
            return false;
        }
        std::thread::sleep(Duration::from_millis(5));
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
        "outside" | "tool" | "dialog" | "bare" | "smallout" => (20000, 20000),
        "neg" => (-3000, -3000),
        "above" => (400, -200),
        "wide" => (-900, 300),
        "tall" => (400, -600),
        "minout" => (5000, 5000),
        _ => (300, 200),
    };
    let name = wide("TestWindow");
    let window = unsafe {
        let class = WindowClass { procedure, name: name.as_ptr(), background: 6 as Handle, cursor: LoadCursorW(null_mut(), 32512 as *const u16), ..zeroed_class() };
        assert!(RegisterClassW(&class) != 0, "no window class");
        // An ordinary window with a title bar, or one that is as big as the smallest screen. Visible at once.
        let (style, width, height) = match mode.as_str() {
            "dialog" => (0x90C8_0000, 480, 320),            // popup, caption, close button, fixed size
            "bare" => (0x9000_0000, 480, 320),              // no title bar
            "whole" | "wholehang" => (0x11CF_0000, 480, 320),
            "wide" => (0x10CF_0000, 2600, 320),
            "tall" => (0x10CF_0000, 480, 1500),
            "minout" => (0x30CF_0000, 480, 320),            // minimised from the start
            "fixed" => (0x10CB_0000, 480, 320),             // title bar and buttons, but no resizing
            "smallout" => (0x10C8_0000, 150, 60),
            _ => (0x10CF_0000, 480, 320),
        };
        let extended_style = if mode == "tool" { 0x80 } else { 0 };
        CreateWindowExW(extended_style, name.as_ptr(), wide(&format!("Test: {mode}")).as_ptr(), style, x, y, width, height, null_mut(), null_mut(), null_mut(), null())
    };
    assert!(!window.is_null(), "no window");
    say("open");
    say(&format!("folder {:?} options {:?}", std::env::current_dir(), std::env::args().skip(1).collect::<Vec<_>>()));
    if mode.contains("hang") {
        answer_for(3);
        say(&format!("hangs now, {}", state(window)));
        loop {
            std::thread::sleep(Duration::from_secs(60));
        }
    }
    if mode == "fixed" {
        answer_for(2);
        unsafe { ShowWindow(window, 3) };
        answer_for(2);
        say(&state(window));
        unsafe { ShowWindow(window, 9) };
    }
    if mode == "saved" {
        // What a program does that remembers its place: maximised, and the normal place it had.
        answer_for(1);
        let mut place = [44u32, 0, 3, 0, 0, 0, 0, 500, 150, 940, 450];
        place[3..7].copy_from_slice(&[u32::MAX; 4]);
        unsafe { SetWindowPlacement(window, &place) };
    }
    if mode == "self" {
        for command in [3, 9, 3, 6, 9, 9, 6, 3, 9] {
            answer_for_ms(700);
            unsafe { ShowWindow(window, command) };
            answer_for_ms(500);
            say(&format!("command {command}: {}", state(window)));
        }
    }
    if mode == "storm" {
        answer_for(2);
        say(&format!("before {}", state(window)));
        for n in 0..80u64 {
            unsafe { ShowWindow(window, [3, 9, 6, 9, 3, 6, 9, 9][n as usize % 8]) };
            answer_for_ms(n * 7 % 30);
        }
        unsafe { ShowWindow(window, 9) };
        answer_for(2);
        say(&format!("after {}", state(window)));
    }
    watch(window);
    say("closed");
}

fn zeroed_class() -> WindowClass {
    WindowClass { style: 0, procedure, class_extra: 0, window_extra: 0, instance: null_mut(), icon: null_mut(), cursor: null_mut(), background: null_mut(), menu: null(), name: null() }
}
