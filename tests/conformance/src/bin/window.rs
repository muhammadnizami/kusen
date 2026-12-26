//! A window that behaves well, hangs, crashes or draws in 3D, for the desktop
//! tests (FSD 002, R13 to R15). Written from Microsoft's public documentation.
//!
//! Usage: window.exe normal|hang|crash|draw|outside|outside-hang|full-crash|without-title|forbidden [X Y]
//! Without options, the name of the file says what to do, so that a double-click can start each kind.
#![allow(non_snake_case)]
#![windows_subsystem = "windows"] // no console window in front of it

use std::ffi::c_void;
use std::io::Write;
use std::mem::{size_of, zeroed};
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

#[repr(C)]
struct PixelFormat {
    size: u16,
    version: u16,
    flags: u32,
    kind: u8,
    colour_bits: u8,
    other: [u8; 13],
    depth_bits: u8,
    rest: [u8; 4],
    masks: [u32; 3],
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
    fn GetDC(window: Handle) -> Handle;
}

#[link(name = "gdi32")]
extern "system" {
    fn ChoosePixelFormat(context: Handle, format: *const PixelFormat) -> i32;
    fn SetPixelFormat(context: Handle, number: i32, format: *const PixelFormat) -> i32;
    fn SwapBuffers(context: Handle) -> i32;
}

#[link(name = "opengl32")]
extern "system" {
    fn wglCreateContext(context: Handle) -> Handle;
    fn wglMakeCurrent(context: Handle, drawing: Handle) -> i32;
    fn glClearColor(red: f32, green: f32, blue: f32, alpha: f32);
    fn glClear(mask: u32);
    fn glBegin(mode: u32);
    fn glEnd();
    fn glColor3f(red: f32, green: f32, blue: f32);
    fn glVertex2f(x: f32, y: f32);
    fn glRotatef(angle: f32, x: f32, y: f32, z: f32);
    fn glGetString(name: u32) -> *const i8;
}

const WM_DESTROY: u32 = 0x2;
const WM_QUIT: u32 = 0x12;

unsafe extern "system" fn procedure(window: Handle, message: u32, wide: usize, long: isize) -> isize {
    if message == WM_DESTROY {
        PostQuitMessage(0);
        return 0;
    }
    DefWindowProcW(window, message, wide, long)
}

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

fn mode() -> String {
    std::env::args().nth(1).unwrap_or_else(|| {
        let file = std::env::current_exe().expect("no name");
        file.file_stem().expect("no name").to_string_lossy().into_owned()
    })
}

/// Writes to the file named in TEST_RECORD. The desktop does not pass on what a program prints.
fn say(line: &str) {
    let mode = mode();
    let line = format!("{mode}: {line}");
    let path = std::env::var_os("TEST_RECORD").unwrap_or_else(|| r"C:\test-record.txt".into());
    let mut file = std::fs::OpenOptions::new().create(true).append(true).open(path).expect("cannot open the record");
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

fn draw(window: Handle) {
    unsafe {
        let context = GetDC(window);
        // Draw to a window, support OpenGL, two buffers; 32 bits of colour, 24 of depth.
        let format = PixelFormat { size: size_of::<PixelFormat>() as u16, version: 1, flags: 0x4 | 0x20 | 0x1, colour_bits: 32, depth_bits: 24, ..zeroed() };
        assert!(SetPixelFormat(context, ChoosePixelFormat(context, &format), &format) != 0, "no pixel format");
        let drawing = wglCreateContext(context);
        assert!(wglMakeCurrent(context, drawing) != 0, "no 3D context");
        say(&format!("draws with {}", std::ffi::CStr::from_ptr(glGetString(0x1F01)).to_string_lossy()));
        glClearColor(0.1, 0.1, 0.3, 1.0);
        let (start, mut pictures) = (Instant::now(), 0);
        while start.elapsed() < Duration::from_secs(10) && answer_messages() {
            glClear(0x4000);
            glRotatef(1.0, 0.0, 0.0, 1.0);
            glBegin(4);
            for (red, x, y) in [(1.0, 0.0, 0.8), (0.0, -0.7, -0.5), (0.5, 0.7, -0.5)] {
                glColor3f(red, 1.0 - red, 0.5);
                glVertex2f(x, y);
            }
            glEnd();
            SwapBuffers(context);
            pictures += 1;
        }
        say(&format!("{:.0} pictures per second", pictures as f64 / start.elapsed().as_secs_f64()));
    }
}

fn main() {
    let options: Vec<String> = std::env::args().skip(1).collect();
    let mode = mode();
    let anywhere = if mode.starts_with("outside") { 20000 } else { i32::MIN };
    let place = |n: usize| options.get(n).map_or(anywhere, |text| text.parse().expect("not a number"));
    let name = wide("TestWindow");
    let window = unsafe {
        let class = WindowClass { procedure, name: name.as_ptr(), background: 6 as Handle, cursor: LoadCursorW(null_mut(), 32512 as *const u16), ..zeroed_class() };
        assert!(RegisterClassW(&class) != 0, "no window class");
        // An ordinary window with a title bar, or one that is as big as the smallest screen. Visible at once.
        let (style, width, height) = match mode.as_str() {
            "full-crash" => (0x9000_0000, 1280, 800),
            "without-title" => (0x900A_0000, 480, 320),
            _ => (0x10CF_0000, 480, 320),
        };
        let place = |n| if mode == "full-crash" { 0 } else { place(n) };
        CreateWindowExW(0, name.as_ptr(), wide(&format!("Test: {mode}")).as_ptr(), style, place(1), place(2), width, height, null_mut(), null_mut(), null_mut(), null())
    };
    assert!(!window.is_null(), "no window");
    say("open");
    match mode.as_str() {
        "draw" => draw(window),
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
        "outside-hang" => loop {
            std::thread::sleep(Duration::from_secs(60));
        },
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
