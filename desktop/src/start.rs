//! Starting what is behind an icon, and saying why if that does not work.

use crate::api::*;
use crate::logic;
use std::mem::{size_of, zeroed};
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};

/// A missing library shows within this time, because Windows then ends the program while loading it.
const LOADING: u32 = 5000;

/// Starts it in the background, so that the desktop never waits.
pub fn start(path: PathBuf) {
    std::thread::spawn(move || {
        if let Err(reason) = try_to_start(&path) {
            let name = path.file_name().unwrap_or_default().to_string_lossy();
            let text = wide(&format!("{name} cannot start.\n\n{reason}"));
            let title = wide(&std::env::var("NAME").unwrap_or_default());
            unsafe { MessageBoxW(null_mut(), text.as_ptr(), title.as_ptr(), MB_ICONERROR | MB_SETFOREGROUND) };
        }
    });
}

fn try_to_start(path: &Path) -> Result<(), String> {
    let Ok(about) = std::fs::metadata(path) else { return Err("The file does not exist any more.".into()) };
    if about.is_dir() {
        return Err("Folders cannot be opened yet.".into());
    }
    let ending = path.extension().unwrap_or_default().to_string_lossy().to_lowercase();
    let process = match ending.as_str() {
        "exe" => start_program(path).map_err(|code| reason(path, code))?,
        "lnk" => follow_link(path).map_err(|code| format!("The link does not work (error {code})."))?,
        _ => return Err("Only programs can be started yet, not documents.".into()),
    };
    if process.is_null() {
        return Ok(()); // a link to something that already runs
    }
    unsafe {
        let mut code = 0;
        let ended = WaitForSingleObject(process, LOADING) == 0 && GetExitCodeProcess(process, &mut code) != 0;
        CloseHandle(process);
        match logic::problem_while_loading(code) {
            Some(problem) if ended => Err(problem.into()),
            _ => Ok(()),
        }
    }
}

fn reason(path: &Path, code: u32) -> String {
    let known = match code {
        2 | 3 => Some("The file does not exist any more."),
        5 => Some("It is not allowed."),
        740 => Some("It asks for administrator rights."),
        _ => std::fs::read(path).ok().and_then(|content| logic::problem_in(&content)),
    };
    known.map_or_else(|| format!("Error {code}."), String::from)
}

/// Starts a program in its own folder. Returns the process, or the error code.
fn start_program(path: &Path) -> Result<Handle, u32> {
    let program = wide(&path.to_string_lossy());
    let mut command = wide(&format!("\"{}\"", path.display()));
    let folder = path.parent().map(|folder| wide(&folder.to_string_lossy()));
    unsafe {
        let startup = StartupInfo { size: size_of::<StartupInfo>() as u32, ..zeroed() };
        let mut started: ProcessInformation = zeroed();
        if CreateProcessW(program.as_ptr(), command.as_mut_ptr(), null(), null(), 0, 0, null(), folder.as_ref().map_or(null(), |f| f.as_ptr()), &startup, &mut started) == 0 {
            return Err(GetLastError());
        }
        CloseHandle(started.thread);
        Ok(started.process)
    }
}

fn follow_link(path: &Path) -> Result<Handle, u32> {
    let file = wide(&path.to_string_lossy());
    unsafe {
        CoInitializeEx(null(), COINIT_APARTMENTTHREADED);
        let mut info = ShellExecuteInfo {
            size: size_of::<ShellExecuteInfo>() as u32,
            mask: SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI,
            file: file.as_ptr(),
            show: SW_SHOWNORMAL,
            ..zeroed()
        };
        if ShellExecuteExW(&mut info) == 0 { Err(GetLastError()) } else { Ok(info.process) }
    }
}
