//! Prints the title and the texts of every window on the screen, so that a test can read a
//! message instead of only taking a picture of it. Written from Microsoft's public documentation.
#![allow(non_snake_case)]

use std::ffi::c_void;

type Handle = *mut c_void;
type Callback = unsafe extern "system" fn(Handle, isize) -> i32;

#[link(name = "user32")]
extern "system" {
    fn EnumWindows(callback: Callback, parameter: isize) -> i32;
    fn EnumChildWindows(parent: Handle, callback: Callback, parameter: isize) -> i32;
    fn IsWindowVisible(window: Handle) -> i32;
    fn SendMessageTimeoutW(window: Handle, message: u32, wide: usize, long: isize, flags: u32, milliseconds: u32, answer: *mut usize) -> isize;
}

const WM_GETTEXT: u32 = 0xD;

unsafe extern "system" fn show(window: Handle, is_part: isize) -> i32 {
    if IsWindowVisible(window) != 0 {
        let (mut text, mut length) = ([0u16; 1000], 0);
        // A program that hangs does not answer.
        let answered = SendMessageTimeoutW(window, WM_GETTEXT, text.len(), text.as_mut_ptr() as isize, 2, 1000, &mut length) != 0;
        let text = if answered { String::from_utf16_lossy(&text[..length.min(text.len())]) } else { "(no answer)".into() };
        if !text.is_empty() {
            println!("{}: {text}", if is_part == 1 { "  text" } else { "window" });
        }
        if is_part == 0 && answered {
            EnumChildWindows(window, show, 1);
        }
    }
    1
}

fn main() {
    unsafe { EnumWindows(show, 0) };
}
