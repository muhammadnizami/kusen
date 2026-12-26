//! Cases the desktop depends on (FSD 002, "How Windows behaves").
//! The safety note in cases.rs applies here too.

use crate::api::*;
use crate::cases::{error, wide, Emit};
use std::ffi::c_void;
use std::io::{self, BufRead, Write};
use std::mem::{size_of, zeroed};
use std::path::Path;
use std::process::{Command, Stdio};
use std::ptr::{null, null_mut};
use std::time::Duration;

pub fn run_all(emit: Emit) {
    // Otherwise Windows may wait for somebody to close a message.
    unsafe { SetErrorMode(SEM_FAILCRITICALERRORS) };
    let folder = std::env::temp_dir().join(format!("probe-desktop-{}", std::process::id()));
    std::fs::create_dir(&folder).expect("cannot create the test folder");
    mouse(emit);
    starting(emit, &folder);
    icons(emit, &folder);
    windows(emit);
    hanging(emit);
    processes(emit);
    // A program that was just stopped can hold its file for a moment.
    let _ = std::fs::remove_dir_all(&folder);
}

fn own_program() -> std::path::PathBuf {
    std::env::current_exe().expect("cannot find the probe's own file")
}

fn wide_path(path: &Path) -> Vec<u16> {
    wide(path.to_str().expect("a test path has an unusual name"))
}

fn mouse(emit: Emit) {
    emit("mouse.double_click_time", format!("{} milliseconds", unsafe { GetDoubleClickTime() }));
    let (width, height) = unsafe { (GetSystemMetrics(SM_CXDOUBLECLK), GetSystemMetrics(SM_CYDOUBLECLK)) };
    emit("mouse.double_click_area", format!("{width} x {height}"));
}

fn starting(emit: Emit, folder: &Path) {
    let own = std::fs::read(own_program()).expect("cannot read the probe's own file");
    let mut other_processor = own.clone();
    let header = u32::from_le_bytes(own[0x3C..0x40].try_into().unwrap()) as usize;
    other_processor[header + 4..header + 6].copy_from_slice(&0xAA64u16.to_le_bytes()); // ARM64
    let files: [(&str, &str, Option<&[u8]>); 5] = [
        ("start.missing", "start.missing_from_desktop", None),
        ("start.empty", "start.empty_from_desktop", Some(b"")),
        ("start.text", "start.text_from_desktop", Some(b"This is a text file, not a program.\r\n")),
        ("start.cut_off", "start.cut_off_from_desktop", Some(&own[..1024])),
        ("start.other_processor", "start.other_processor_from_desktop", Some(&other_processor)),
    ];
    for (direct, from_desktop, content) in files {
        let path = folder.join(format!("{direct}.exe"));
        if let Some(content) = content {
            std::fs::write(&path, content).expect("cannot write a test program");
        }
        emit(direct, start(&path));
        emit(from_desktop, start_like_the_desktop(&path));
    }
    emit("start.folder", start(folder));
    let mut lacking = own;
    let (library, missing) = (b"kernel32.dll", b"missing0.dll");
    let mut found = 0;
    for at in 0..lacking.len() - library.len() {
        if lacking[at..at + library.len()].eq_ignore_ascii_case(library) {
            lacking[at..at + library.len()].copy_from_slice(missing);
            found += 1;
        }
    }
    assert!(found > 0, "the probe does not name the library");
    let path = folder.join("start.missing_library.exe");
    std::fs::write(&path, lacking).expect("cannot write a test program");
    emit("start.missing_library", start_and_wait(&path));
}

/// Starts a program and says how it ended.
fn start_and_wait(path: &Path) -> String {
    match Command::new(path).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn() {
        Err(problem) => format!("error {}", problem.raw_os_error().unwrap_or(0)),
        Ok(mut program) => {
            for _ in 0..100 {
                if let Some(end) = program.try_wait().expect("cannot watch the program") {
                    return format!("started, then ended with {:#010X}", end.code().unwrap_or(0));
                }
                std::thread::sleep(Duration::from_millis(100));
            }
            let _ = program.kill();
            "started, and still running after 10 seconds".into()
        }
    }
}

fn start(path: &Path) -> String {
    unsafe {
        let startup = StartupInfo { size: size_of::<StartupInfo>() as u32, ..zeroed() };
        let mut started: ProcessInformation = zeroed();
        SetLastError(0);
        if CreateProcessW(wide_path(path).as_ptr(), null_mut(), null(), null(), 0, 0, null(), null(), &startup, &mut started) == 0 {
            return error();
        }
        TerminateProcess(started.process, 1);
        CloseHandle(started.thread);
        CloseHandle(started.process);
        "started".into()
    }
}

/// The way Windows' own desktop starts a file that is double-clicked.
fn start_like_the_desktop(path: &Path) -> String {
    let file = wide_path(path);
    unsafe {
        let mut info = ShellExecuteInfo {
            size: size_of::<ShellExecuteInfo>() as u32,
            mask: SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI,
            file: file.as_ptr(),
            show: SW_SHOWNORMAL,
            ..zeroed()
        };
        SetLastError(0);
        if ShellExecuteExW(&mut info) == 0 {
            return error();
        }
        if !info.process.is_null() {
            TerminateProcess(info.process, 1);
            CloseHandle(info.process);
        }
        "started".into()
    }
}

/// An empty picture in the format of an icon: a header, the colours and a mask.
fn picture(size: u32, bits: u16) -> Vec<u8> {
    let mut data = Vec::new();
    for number in [40, size, size * 2, 1 | (bits as u32) << 16, 0, 0, 0, 0, 0, 0] {
        data.extend_from_slice(&u32::to_le_bytes(number));
    }
    let line = |bits_per_line: u32| bits_per_line.div_ceil(32) * 4;
    data.resize(data.len() + ((line(size * bits as u32) + line(size)) * size) as usize, 0);
    data
}

/// Puts icons into a copy of the probe. Each picture is its number, size and bits per pixel.
fn add_icons(file: &Path, groups: &[(*const u16, &[(u16, u32, u16)])]) -> i32 {
    unsafe {
        let update = BeginUpdateResourceW(wide_path(file).as_ptr(), 0);
        if update.is_null() {
            return 0;
        }
        for (name, pictures) in groups {
            let mut list: Vec<u8> = [0u16, 1, pictures.len() as u16].iter().flat_map(|n| n.to_le_bytes()).collect();
            for &(id, size, bits) in *pictures {
                let data = picture(size, bits);
                list.extend_from_slice(&[size as u8, size as u8, 0, 0, 1, 0]); // 256 is written as 0
                list.extend_from_slice(&bits.to_le_bytes());
                list.extend_from_slice(&(data.len() as u32).to_le_bytes());
                list.extend_from_slice(&id.to_le_bytes());
                if UpdateResourceW(update, RT_ICON, id as usize as *const u16, 0, data.as_ptr() as *const c_void, data.len() as u32) == 0 {
                    return 0;
                }
            }
            if UpdateResourceW(update, RT_GROUP_ICON, *name, 0, list.as_ptr() as *const c_void, list.len() as u32) == 0 {
                return 0;
            }
        }
        EndUpdateResourceW(update, 0)
    }
}

fn icons(emit: Emit, folder: &Path) {
    let file = folder.join("icons.exe");
    std::fs::copy(own_program(), &file).expect("cannot copy the probe");
    emit("icon.program_without_icon", unsafe {
        let (mut icon, mut id) = (null_mut(), 0);
        let found = PrivateExtractIconsW(wide_path(&file).as_ptr(), 0, 32, 32, &mut icon, &mut id, 1, 0);
        format!("{found} found, {}", if icon.is_null() { "no picture" } else { "a picture" })
    });
    let name = wide("ZED");
    let number = |n: usize| n as *const u16;
    let added = add_icons(&file, &[
        (number(5), &[(256, 256, 32), (16, 16, 32), (48, 48, 32), (32, 32, 32)]),
        (number(3), &[(402, 32, 32)]),
        (name.as_ptr(), &[(401, 32, 32)]),
        (number(7), &[(124, 32, 24), (132, 32, 32)]),
    ]);
    emit("icon.add_to_program", if added != 0 { "ok".into() } else { error() });
    let pick = |index: i32, size: i32| unsafe {
        let (mut icon, mut id) = (null_mut(), 0);
        SetLastError(0);
        let found = PrivateExtractIconsW(wide_path(&file).as_ptr(), index, size, size, &mut icon, &mut id, 1, 0);
        if found != 1 || icon.is_null() {
            return format!("none, {}", error());
        }
        DestroyIcon(icon);
        format!("{id}")
    };
    emit("icon.first_of_several", match pick(0, 32).as_str() {
        "401" => "the one with a name".into(),
        "402" => "the one with the lowest number".into(),
        other => format!("another one: {other}"),
    });
    // A negative number asks for the icon with that number in the file.
    for (id, size) in [
        ("icon.size_16", 16),
        ("icon.size_24", 24),
        ("icon.size_32", 32),
        ("icon.size_40", 40),
        ("icon.size_64", 64),
        ("icon.size_128", 128),
        ("icon.size_256", 256),
    ] {
        emit(id, format!("the picture with {} pixels", pick(-5, size)));
    }
    emit("icon.colours", match pick(-7, 32).as_str() {
        "124" => "24 bits".into(),
        "132" => "32 bits".into(),
        other => format!("another one: {other}"),
    });
}

/// Where a window is. Screens differ in size, so the numbers stay out of it.
fn place(window: Handle, asked: Option<(i32, i32)>) -> String {
    let mut at = Rect::default();
    let (width, height) = unsafe {
        if GetWindowRect(window, &mut at) == 0 {
            return error();
        }
        (GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN))
    };
    let visible = at.top >= 0 && at.top + 30 <= height && at.left + 100 <= width && at.right >= 100;
    let screen = if visible { "title bar on the screen" } else { "title bar not on the screen" };
    match asked {
        Some(asked) if asked == (at.left, at.top) => format!("where it asked, {screen}"),
        Some(_) => format!("moved, {screen}"),
        None => screen.into(),
    }
}

fn windows(emit: Emit) {
    let open = |x: i32, y: i32| unsafe {
        let window = CreateWindowExW(0, wide("STATIC").as_ptr(), wide("Probe").as_ptr(), WS_OVERLAPPEDWINDOW, x, y, 300, 200, null_mut(), null_mut(), null_mut(), null());
        if !window.is_null() {
            ShowWindow(window, SW_SHOWNORMAL);
        }
        window
    };
    for (id, x, y) in [
        ("window.open_right_of_screen", 20000, 100),
        ("window.open_below_screen", 100, 20000),
        ("window.open_above_screen", 100, -1000),
        ("window.open_left_of_screen", -1000, 100),
    ] {
        let window = open(x, y);
        emit(id, if window.is_null() { error() } else { place(window, Some((x, y))) });
        unsafe { DestroyWindow(window) };
    }
    let window = open(CW_USEDEFAULT, CW_USEDEFAULT);
    if window.is_null() {
        let failed = error();
        emit("window.open_anywhere", failed.clone());
        return emit("window.restore_outside_screen", failed);
    }
    emit("window.open_anywhere", place(window, None));
    let normal = Rect { left: 20000, top: 20000, right: 20300, bottom: 20200 };
    let wanted = WindowPlacement { size: size_of::<WindowPlacement>() as u32, show: SW_SHOWNORMAL as u32, normal, ..Default::default() };
    let done = unsafe { SetWindowPlacement(window, &wanted) };
    emit("window.restore_outside_screen", if done == 0 { error() } else { place(window, Some((20000, 20000))) });
    unsafe { DestroyWindow(window) };
}

/// A window whose program stops answering.
fn hanging(emit: Emit) {
    let (tell, told) = std::sync::mpsc::channel();
    let program = std::thread::spawn(move || unsafe {
        let window = CreateWindowExW(0, wide("STATIC").as_ptr(), wide("Probe").as_ptr(), WS_OVERLAPPEDWINDOW, 100, 100, 300, 200, null_mut(), null_mut(), null_mut(), null());
        ShowWindow(window, SW_SHOWNORMAL);
        tell.send(window as usize).expect("nobody listens");
        std::thread::sleep(Duration::from_secs(9));
        DestroyWindow(window);
    });
    let window = told.recv().expect("no window") as Handle;
    for (id, more) in [("window.hanging_for_3_seconds", 3), ("window.hanging_for_8_seconds", 5)] {
        std::thread::sleep(Duration::from_secs(more));
        emit(id, if unsafe { IsHungAppWindow(window) } != 0 { "not responding" } else { "responding" }.into());
    }
    program.join().expect("the hanging program failed");
}

/// Acts as a desktop: starts a program, says its number and waits to be ended.
pub fn start_another() -> io::Result<()> {
    let child = Command::new(own_program()).arg("--wait").stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn()?;
    println!("{}", child.id());
    io::stdout().flush()?;
    std::thread::sleep(std::time::Duration::from_secs(30));
    Ok(())
}

fn processes(emit: Emit) {
    let mut starter = Command::new(own_program()).arg("--start-another").stdout(Stdio::piped()).spawn().expect("cannot start the probe again");
    let mut line = String::new();
    io::BufReader::new(starter.stdout.take().expect("no output")).read_line(&mut line).expect("cannot read the program's number");
    let program = unsafe { OpenProcess(PROCESS_TERMINATE_AND_WAIT, 0, line.trim().parse().expect("not a number")) };
    assert!(!program.is_null(), "cannot watch the program");
    starter.kill().expect("cannot end the starter");
    starter.wait().expect("cannot wait for the starter");
    let still_open = unsafe { WaitForSingleObject(program, 1000) } == WAIT_TIMEOUT;
    emit("process.after_its_starter_ends", if still_open { "keeps running" } else { "ends too" }.into());
    unsafe {
        TerminateProcess(program, 1);
        CloseHandle(program);
    }
}
