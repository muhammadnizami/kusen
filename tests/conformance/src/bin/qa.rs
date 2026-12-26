//! Windows that behave badly, for the QA of FSD 002. The first word of the file name says how.
#![windows_subsystem = "windows"]
use std::ffi::c_void;
use std::ptr::{null, null_mut};
use std::time::{Duration, Instant};
type H = *mut c_void;
#[repr(C)]
struct Message { window: H, message: u32, wide: usize, long: isize, time: u32, point: [i32; 2] }
#[link(name = "user32")]
extern "system" {
    fn CreateWindowExW(ex: u32, class: *const u16, title: *const u16, style: u32, x: i32, y: i32, w: i32, h: i32, parent: H, menu: H, instance: H, p: *const c_void) -> H;
    fn PeekMessageW(m: *mut Message, w: H, a: u32, b: u32, r: u32) -> i32;
    fn TranslateMessage(m: *const Message) -> i32;
    fn DispatchMessageW(m: *const Message) -> isize;
    fn ShowWindow(w: H, how: i32) -> i32;
    fn IsWindow(w: H) -> i32;
    fn ClipCursor(r: *const [i32; 4]) -> i32;
    fn DestroyWindow(w: H) -> i32;
}
fn wide(t: &str) -> Vec<u16> { t.encode_utf16().chain([0]).collect() }
fn answer(window: H, seconds: u64) {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(seconds) {
        unsafe {
            if IsWindow(window) == 0 { std::process::exit(0) }
            let mut m: Message = std::mem::zeroed();
            while PeekMessageW(&mut m, null_mut(), 0, 0, 1) != 0 { TranslateMessage(&m); DispatchMessageW(&m); }
        }
        std::thread::sleep(Duration::from_millis(5));
    }
}
fn main() {
    let own = std::env::current_exe().unwrap();
    let mode = std::env::args().nth(1).unwrap_or_else(|| own.file_stem().unwrap().to_string_lossy().into_owned());
    if mode == "starter" {
        std::process::Command::new(&own).arg("child").spawn().unwrap();
        return;
    }
    if mode == "report" {
        let all: Vec<String> = std::env::args().collect();
        let text = format!("{} options, last one {} long, folder {}\n", all.len() - 1, all.last().unwrap().len(), std::env::current_dir().unwrap().display());
        std::fs::write(r"C:\qa\report.txt", text).unwrap();
        return;
    }
    if mode == "slow" { std::thread::sleep(Duration::from_secs(6)) }
    if mode == "splash" {
        let splash = unsafe { CreateWindowExW(0x0800_0088, wide("STATIC").as_ptr(), wide("QA: loading").as_ptr(), 0x9000_0000, 500, 300, 300, 150, null_mut(), null_mut(), null_mut(), null()) };
        answer(splash, 3);
        unsafe { DestroyWindow(splash) };
        std::thread::sleep(Duration::from_secs(3));
    }
    let class = if mode == "slow" || mode == "splash" { "EDIT" } else { "STATIC" };
    let caption = 0x10CF_0000u32;
    let (style, x, y, w, h) = match mode.as_str() {
        "nocaption" => (0x900A_0000, 400, 200, 400, 300),
        "full" | "fullcrash" | "clip" | "clipcrash" => (0x9000_0000, 0, 0, 1280, 800),
        "big" => (caption, 100, 100, 3000, 2000),
        "bigabove" => (caption, -200, -200, 3000, 2000),
        "offhang" => (caption, 20000, 100, 400, 300),
        _ => (caption, 400, 200, 400, 300),
    };
    let window = unsafe { CreateWindowExW(0, wide(class).as_ptr(), wide(&format!("QA: {mode}")).as_ptr(), style, x, y, w, h, null_mut(), null_mut(), null_mut(), null()) };
    match mode.as_str() {
        "nocaption" => { answer(window, 2); unsafe { ShowWindow(window, 6) }; }
        "offhang" => std::thread::sleep(Duration::from_secs(600)),
        "minhang" => { answer(window, 2); unsafe { ShowWindow(window, 6) }; answer(window, 1); std::thread::sleep(Duration::from_secs(600)); }
        "clip" | "clipcrash" => {
            unsafe { ClipCursor(&[500, 300, 700, 400]) };
            if mode == "clipcrash" { answer(window, 3); unsafe { null_mut::<u32>().write_volatile(1) } }
        }
        "fullcrash" => { answer(window, 3); unsafe { null_mut::<u32>().write_volatile(1) }; }
        _ => {}
    }
    answer(window, 600);
}
