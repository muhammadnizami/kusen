//! QA of FSD 005: dates that do not exist, in every function that takes one, and what a 32-bit program sees.
#![allow(non_snake_case)]
use std::ffi::c_void;
use std::ptr::null;

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct SystemTime {
    year: u16,
    month: u16,
    weekday: u16,
    day: u16,
    hour: u16,
    minute: u16,
    second: u16,
    milliseconds: u16,
}

#[link(name = "kernel32")]
extern "system" {
    fn SystemTimeToFileTime(source: *const SystemTime, target: *mut u64) -> i32;
    fn FileTimeToSystemTime(source: *const u64, target: *mut SystemTime) -> i32;
    fn DosDateTimeToFileTime(date: u16, time: u16, target: *mut u64) -> i32;
    fn TzSpecificLocalTimeToSystemTime(zone: *const c_void, local: *const SystemTime, universal: *mut SystemTime) -> i32;
    fn GetDateFormatW(locale: u32, flags: u32, date: *const SystemTime, format: *const u16, text: *mut u16, size: i32) -> i32;
    fn GetSystemDirectoryW(text: *mut u16, size: u32) -> u32;
    fn GetCurrentProcess() -> *mut c_void;
    fn IsWow64Process(process: *mut c_void, answer: *mut i32) -> i32;
    fn GetLastError() -> u32;
    fn SetLastError(code: u32);
}

#[link(name = "oleaut32")]
extern "system" {
    fn SystemTimeToVariantTime(source: *const SystemTime, target: *mut f64) -> i32;
}

fn result(worked: bool, value: String) -> String {
    if worked { value } else { format!("error {}", unsafe { GetLastError() }) }
}

fn show(time: &SystemTime) -> String {
    format!("{:04}-{:02}-{:02} {:02}:{:02}:{:02}.{:03} day {}", time.year, time.month, time.day, time.hour, time.minute, time.second, time.milliseconds, time.weekday)
}

fn machine(path: &str) -> String {
    match std::fs::read(path) {
        Ok(data) => {
            let at = u32::from_le_bytes([data[60], data[61], data[62], data[63]]) as usize;
            format!("{:04x}", u16::from_le_bytes([data[at + 4], data[at + 5]]))
        }
        Err(problem) => format!("{:?}", problem.kind()),
    }
}

fn main() {
    let dates: [(u16, u16, u16); 24] = [
        (1900, 2, 28), (1900, 2, 29), (2000, 2, 29), (2000, 2, 30), (2100, 2, 28), (2100, 2, 29), (2400, 2, 29), (1700, 2, 29),
        (1604, 2, 29), (2023, 2, 28), (2023, 2, 29), (2024, 2, 29), (2024, 2, 30), (2024, 4, 30), (2024, 4, 31), (2024, 6, 31),
        (2024, 12, 31), (2024, 12, 32), (2024, 0, 1), (2024, 13, 1), (2024, 1, 0), (1601, 1, 1), (30827, 12, 31), (30828, 12, 31),
    ];
    for (year, month, day) in dates {
        let date = SystemTime { year, month, day, hour: 12, ..Default::default() };
        let name = format!("{year}-{month}-{day}");
        unsafe {
            let mut time = 0u64;
            SetLastError(0);
            let worked = SystemTimeToFileTime(&date, &mut time) != 0;
            println!("filetime {name} = {}", result(worked, time.to_string()));
            if worked {
                let mut again = SystemTime::default();
                let worked = FileTimeToSystemTime(&time, &mut again) != 0;
                println!("back {name} = {}", result(worked, show(&again)));
            }
            let mut universal = SystemTime::default();
            SetLastError(0);
            let worked = TzSpecificLocalTimeToSystemTime(null(), &date, &mut universal) != 0;
            println!("local {name} = {}", if worked { "ok".to_string() } else { result(false, String::new()) });
            let mut text = [0u16; 64];
            let format: Vec<u16> = "yyyy-MM-dd dddd\0".encode_utf16().collect();
            SetLastError(0);
            let length = GetDateFormatW(0x409, 0, &date, format.as_ptr(), text.as_mut_ptr(), 64);
            println!("format {name} = {}", result(length > 0, String::from_utf16_lossy(&text[..(length.max(1) - 1) as usize])));
            let mut number = 0f64;
            let worked = SystemTimeToVariantTime(&date, &mut number) != 0;
            println!("variant {name} = {}", if worked { number.to_string() } else { "refused".to_string() });
            if (1980..2108).contains(&year) && month < 16 && day < 32 {
                SetLastError(0);
                let worked = DosDateTimeToFileTime((year - 1980) << 9 | month << 5 | day, 12 << 11, &mut time) != 0;
                println!("dos {name} = {}", result(worked, time.to_string()));
            }
        }
    }
    for (name, hour, minute, second, milliseconds) in [("hour 24", 24, 0, 0, 0), ("minute 60", 0, 60, 0, 0), ("second 60", 0, 0, 60, 0), ("millisecond 1000", 0, 0, 0, 1000)] {
        let date = SystemTime { year: 2024, month: 2, day: 29, hour, minute, second, milliseconds, ..Default::default() };
        let mut time = 0u64;
        unsafe { SetLastError(0) };
        let worked = unsafe { SystemTimeToFileTime(&date, &mut time) } != 0;
        println!("{name} = {}", result(worked, time.to_string()));
    }
    unsafe {
        let mut wow = 0;
        IsWow64Process(GetCurrentProcess(), &mut wow);
        let mut text = [0u16; 260];
        let length = GetSystemDirectoryW(text.as_mut_ptr(), 260) as usize;
        println!("32-bit on 64-bit = {wow}, system folder {}", String::from_utf16_lossy(&text[..length]).to_lowercase());
    }
    for folder in ["system32", "syswow64", "sysnative"] {
        println!("kernel32 in {folder} = {}", machine(&format!(r"C:\Windows\{folder}\kernel32.dll")));
    }
    println!("# finished");
}
