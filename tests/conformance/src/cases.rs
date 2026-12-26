//! The cases. Each has a plain-language explanation in ../cases.json.
//!
//! Safety: every call below passes buffers that outlive the call, with their
//! real length, and text that ends in a zero, as the documentation asks.

use crate::api::*;
use std::ffi::c_void;
use std::mem::size_of;
use std::ptr::{null, null_mut};

pub type Emit<'a> = &'a mut dyn FnMut(&str, String);

pub fn run_all(emit: Emit) {
    // No case may see an error code that an earlier one left behind.
    let emit: Emit = &mut |id: &str, value: String| {
        emit(id, value);
        unsafe { SetLastError(0) };
    };
    paths(emit);
    files(emit);
    strings(emit);
    times(emit);
    numbers(emit);
    memory(emit);
    modules(emit);
    environment(emit);
    crate::desktop::run_all(emit);
}

pub fn windows_version() -> String {
    let mut info = OsVersion { size: size_of::<OsVersion>() as u32, major: 0, minor: 0, build: 0, platform: 0, service_pack: [0; 128] };
    unsafe { RtlGetVersion(&mut info) };
    format!("{}.{}.{}", info.major, info.minor, info.build)
}

/// Text as Windows wants it: UTF-16 with a zero at the end.
pub fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

fn text(units: &[u16]) -> String {
    String::from_utf16_lossy(units)
}

/// The error of the call just before. Must come directly after that call.
pub fn error() -> String {
    format!("error {}", unsafe { GetLastError() })
}

fn outcome(succeeded: i32) -> String {
    if succeeded != 0 { "ok".into() } else { error() }
}

fn paths(emit: Emit) {
    let mut full = |id: &str, name: &str| {
        let name = wide(name);
        let mut buffer = [0u16; 512];
        let length = unsafe { GetFullPathNameW(name.as_ptr(), 512, buffer.as_mut_ptr(), null_mut()) };
        emit(id, if length == 0 { error() } else { text(&buffer[..length as usize]) });
    };
    full("path.dots", r"C:\a\..\b\.\c.txt");
    full("path.above_root", r"C:\..\..\x");
    full("path.trailing_dots_and_spaces", r"C:\folder\name. . .");
    full("path.forward_slashes", "C:/folder//sub/file");
    full("path.device_name", "NUL");
    full("path.device_name_in_folder", r"C:\folder\nul");
}

fn files(emit: Emit) {
    let root = std::env::temp_dir().join(format!("probe-{}", std::process::id()));
    std::fs::create_dir(&root).expect("cannot create the test folder");
    let at = |name: &str| wide(root.join(name).to_str().expect("the test folder has an unusual name"));
    // Opens a file nobody else may use meanwhile. Returns the handle and the
    // error code, which Windows also sets in some successful cases.
    let open = |name: &str, access: u32, disposition: u32| {
        let name = at(name);
        unsafe {
            SetLastError(0);
            let handle = CreateFileW(name.as_ptr(), access, 0, null(), disposition, FILE_ATTRIBUTE_NORMAL, null_mut());
            (handle, GetLastError())
        }
    };
    let try_open = |name: &str, access: u32, disposition: u32| {
        let (handle, code) = open(name, access, disposition);
        if handle == INVALID_HANDLE {
            return format!("error {code}");
        }
        unsafe { CloseHandle(handle) };
        if code == 0 { "ok".to_string() } else { format!("ok, code {code}") }
    };

    emit("file.open_missing_file", try_open("missing.txt", GENERIC_READ, OPEN_EXISTING));
    emit("file.open_missing_folder", try_open(r"missing\file.txt", GENERIC_READ, OPEN_EXISTING));
    emit("file.create_new", try_open("MixedCase.txt", GENERIC_WRITE, CREATE_NEW));
    emit("file.create_new_twice", try_open("MixedCase.txt", GENERIC_WRITE, CREATE_NEW));
    std::fs::write(root.join("MixedCase.txt"), "old text").expect("cannot write a test file");
    let replaced = try_open("MixedCase.txt", GENERIC_WRITE, CREATE_ALWAYS);
    let left = std::fs::metadata(root.join("MixedCase.txt")).expect("cannot read the size of a test file").len();
    emit("file.create_over_existing", format!("{replaced}, {left} bytes left"));
    emit("file.open_other_case", try_open("MIXEDCASE.TXT", GENERIC_READ, OPEN_EXISTING));

    let (held, _) = open("MixedCase.txt", GENERIC_READ, OPEN_EXISTING);
    emit("file.open_while_in_use", try_open("MixedCase.txt", GENERIC_READ, OPEN_EXISTING));
    emit("file.delete_while_in_use", outcome(unsafe { DeleteFileW(at("MixedCase.txt").as_ptr()) }));
    unsafe { CloseHandle(held) };

    std::fs::write(root.join("other.txt"), "x").expect("cannot write a test file");
    emit("file.move_onto_existing", outcome(unsafe { MoveFileExW(at("other.txt").as_ptr(), at("MixedCase.txt").as_ptr(), 0) }));
    unsafe { SetFileAttributesW(at("other.txt").as_ptr(), FILE_ATTRIBUTE_READONLY) };
    emit("file.delete_read_only", outcome(unsafe { DeleteFileW(at("other.txt").as_ptr()) }));
    unsafe { SetFileAttributesW(at("other.txt").as_ptr(), FILE_ATTRIBUTE_NORMAL) };

    emit("file.create_existing_folder", outcome(unsafe { CreateDirectoryW(at("").as_ptr(), null()) }));
    emit("file.remove_full_folder", outcome(unsafe { RemoveDirectoryW(at("").as_ptr()) }));
    let mut data = [0u32; 148]; // WIN32_FIND_DATAW is 592 bytes
    let search = unsafe { FindFirstFileW(at("*.none").as_ptr(), data.as_mut_ptr() as *mut c_void) };
    emit("file.search_without_match", if search == INVALID_HANDLE { error() } else {
        unsafe { FindClose(search) };
        "ok".into()
    });
    std::fs::remove_dir_all(&root).expect("cannot remove the test folder");
}

fn strings(emit: Emit) {
    let ordinal = unsafe { CompareStringOrdinal(wide("WINDOW").as_ptr(), -1, wide("window").as_ptr(), -1, 1) };
    emit("string.equal_ignoring_case", format!("{ordinal}"));

    // A plain insertion sort: the library's sort may stop the program if the
    // comparison contradicts itself, and that would hide the result. The words
    // go in backwards, so words that wrongly count as equal end up backwards.
    let mut words: Vec<&str> = Vec::new();
    for word in ["Zebra", "cooperate", "CO-OP", "co-op", "coop", "äpple", "apple", "9", "10", "_a"] {
        let place = words.iter().position(|other| compare(word, other) == 1).unwrap_or(words.len());
        words.insert(place, word);
    }
    emit("string.sort_order", words.join(" "));

    let source = wide("straße ı ǆ é");
    let mut buffer = [0u16; 64];
    let length = unsafe { LCMapStringEx(wide("").as_ptr(), LCMAP_UPPERCASE, source.as_ptr(), source.len() as i32 - 1, buffer.as_mut_ptr(), 64, null(), null(), 0) };
    emit("string.upper_case", if length == 0 { error() } else { text(&buffer[..length as usize]) });

    let broken = [0xD800u16];
    let mut bytes = [0u8; 8];
    let mut encode = |flags: u32| {
        let length = unsafe { WideCharToMultiByte(CP_UTF8, flags, broken.as_ptr(), 1, bytes.as_mut_ptr(), 8, null(), null_mut()) };
        if length == 0 { error() } else { format!("{:02X?}", &bytes[..length as usize]) }
    };
    emit("string.broken_text_strict", encode(WC_ERR_INVALID_CHARS));
    emit("string.broken_text_lenient", encode(0));
}

/// 1 = less, 2 = equal, 3 = greater, as Windows returns it.
fn compare(a: &str, b: &str) -> i32 {
    unsafe { CompareStringEx(wide("").as_ptr(), 0, wide(a).as_ptr(), -1, wide(b).as_ptr(), -1, null(), null(), 0) }
}

fn times(emit: Emit) {
    let ticks: u64 = 116_444_736_000_000_000;
    let source = FileTime { low: ticks as u32, high: (ticks >> 32) as u32 };
    let mut t = SystemTime::default();
    let done = unsafe { FileTimeToSystemTime(&source, &mut t) };
    emit("time.start_of_1970", if done == 0 { error() } else {
        format!("{:04}-{:02}-{:02} {:02}:{:02}:{:02}.{:03}, day {} of the week", t.year, t.month, t.day, t.hour, t.minute, t.second, t.milliseconds, t.day_of_week)
    });
    let mut convert = |id: &str, year: u16, month: u16, day: u16| {
        let source = SystemTime { year, month, day, day_of_week: 6, ..Default::default() };
        let mut target = FileTime::default();
        let done = unsafe { SystemTimeToFileTime(&source, &mut target) };
        emit(id, if done == 0 { error() } else { format!("{}", (target.high as u64) << 32 | target.low as u64) });
    };
    convert("time.leap_day", 2024, 2, 29);
    convert("time.leap_day_in_wrong_year", 2023, 2, 29);
    convert("time.before_1601", 1600, 1, 1);
}

fn numbers(emit: Emit) {
    let mut muldiv = |id: &str, a: i32, b: i32, c: i32| emit(id, format!("{}", unsafe { MulDiv(a, b, c) }));
    muldiv("number.rounds_half_up", 7, 3, 2);
    muldiv("number.rounds_negative_half", -7, 3, 2);
    muldiv("number.divide_by_zero", 1, 1, 0);
    muldiv("number.result_too_large", i32::MAX, 2, 1);
}

fn memory(emit: Emit) {
    unsafe {
        let block = VirtualAlloc(null(), 1, MEM_COMMIT_RESERVE, PAGE_READWRITE);
        assert!(!block.is_null(), "cannot allocate one byte");
        let mut info: MemoryInfo = std::mem::zeroed();
        VirtualQuery(block, &mut info, size_of::<MemoryInfo>());
        emit("memory.one_byte_block_size", format!("{} bytes", info.region_size));
        emit("memory.block_alignment", format!("{} bytes past a 64 KB boundary", block as usize % 65536));
        emit("memory.new_block_content", format!("{}", *(block as *const u8)));
        VirtualFree(block, 0, MEM_RELEASE);
        emit("memory.free_twice", outcome(VirtualFree(block, 0, MEM_RELEASE)));
    }
}

fn modules(emit: Emit) {
    let library = unsafe { LoadLibraryW(wide("no-such-library.dll").as_ptr()) };
    emit("module.load_missing", if library.is_null() { error() } else { "ok".into() });
    let kernel = unsafe { GetModuleHandleW(wide("kernel32.dll").as_ptr()) };
    let function = unsafe { GetProcAddress(kernel, c"NoSuchFunction".as_ptr() as *const u8) };
    emit("module.missing_function", if function.is_null() { error() } else { "ok".into() });
}

fn environment(emit: Emit) {
    unsafe {
        SetEnvironmentVariableW(wide("PROBE_SET").as_ptr(), wide("window").as_ptr());
        let mut buffer = [0u16; 64];
        let length = ExpandEnvironmentStringsW(wide("%PROBE_SET%-%PROBE_NOT_SET%").as_ptr(), buffer.as_mut_ptr(), 64);
        emit("environment.expand", format!("{} ({length})", text(&buffer[..(length as usize).saturating_sub(1)])));
        let missing = GetEnvironmentVariableW(wide("PROBE_NOT_SET").as_ptr(), buffer.as_mut_ptr(), 64);
        emit("environment.read_missing", if missing == 0 { error() } else { "ok".into() });
        let needed = GetEnvironmentVariableW(wide("PROBE_SET").as_ptr(), buffer.as_mut_ptr(), 3);
        emit("environment.buffer_too_small", format!("needs {needed}"));
    }
}
