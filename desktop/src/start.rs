//! Starting what is behind an icon, and saying why if that does not work.

use crate::api::*;
use crate::{link, logic, program_file};
use std::mem::{size_of, zeroed};
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};

/// A missing library shows within this time, because Windows then ends the program while loading it.
const LOADING: u32 = 5000;

/// Starts it in the background, so that the desktop never waits.
pub fn start(path: PathBuf, product: String) {
    std::thread::spawn(move || {
        if let Err(reason) = try_to_start(&path) {
            let name = path.file_name().unwrap_or_default().to_string_lossy();
            let text = wide(&format!("{name} cannot start.\n\n{reason}"));
            let title = wide(&product);
            unsafe { MessageBoxW(null_mut(), text.as_ptr(), title.as_ptr(), MB_ICONERROR | MB_SETFOREGROUND) };
        }
    });
}

fn try_to_start(path: &Path) -> Result<(), String> {
    unsafe { CoInitializeEx(null(), COINIT_APARTMENTTHREADED) };
    let ending = |path: &Path| path.extension().unwrap_or_default().to_string_lossy().to_lowercase();
    let mut link = None;
    if ending(path) == "lnk" {
        let found = link::read(path).ok_or("The link is damaged, or does not lead to a file.")?;
        if !found.target.exists() {
            return Err(format!("It is a link to a file that does not exist:\n{}", found.target.display()));
        }
        link = Some(found);
    }
    let program = link.as_ref().map_or(path, |link| &link.target);
    let about = std::fs::metadata(program).map_err(|_| "The file does not exist any more.")?;
    if about.is_dir() {
        return Err("Folders cannot be opened yet.".into());
    }
    if ending(program) != "exe" {
        return Err("Only files that end in .exe can be started yet.".into());
    }
    let start = program_file::read_start(program).map_err(|problem| format!("The file cannot be read: {problem}"))?;
    if let Some(problem) = logic::problem_in(&start) {
        return Err(problem.into());
    }
    if program_file::is_cut_off(&start, about.len()) {
        return Err("The file is damaged or not complete.".into());
    }
    let (options, folder) = link.as_ref().map_or(("", None), |link| (link.options.as_str(), Some(link.folder.as_path()).filter(|folder| folder.is_dir())));
    let process = start_program(program, options, folder.or(program.parent()), link.as_ref().map_or(SW_SHOWNORMAL, |link| link.show)).map_err(logic::problem_at_start)?;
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

/// Starts a program. Returns the process, or the error code.
fn start_program(path: &Path, options: &str, folder: Option<&Path>, show: i32) -> Result<Handle, u32> {
    let program = wide(&path.to_string_lossy());
    let mut command = wide(format!("\"{}\" {options}", path.display()).trim_end());
    let folder = folder.map(|folder| wide(&folder.to_string_lossy()));
    unsafe {
        let mut startup = StartupInfo { size: size_of::<StartupInfo>() as u32, show: show as u16, ..zeroed() };
        if show != SW_SHOWNORMAL {
            // Otherwise the program decides. Some open maximised by themselves.
            startup.place_and_size[7] = STARTF_USESHOWWINDOW;
        }
        let mut started: ProcessInformation = zeroed();
        if CreateProcessW(program.as_ptr(), command.as_mut_ptr(), null(), null(), 0, 0, null(), folder.as_ref().map_or(null(), |f| f.as_ptr()), &startup, &mut started) == 0 {
            return Err(GetLastError());
        }
        CloseHandle(started.thread);
        Ok(started.process)
    }
}

/// Shows a minimised window whose program does not answer, and moves it if a place is given.
/// Only the window manager can do that.
/// On Windows itself this does nothing.
pub fn activate_hanging(window: Handle, place: Option<(i32, i32)>) {
    let number = unsafe { GetPropW(window, wide("__wine_x11_whole_window").as_ptr()) } as usize;
    if number != 0 {
        // xdotool counts from the inside of a window: 4 pixels of edge, 30 with the title bar.
        let options = format!("windowactivate {number}") + &place.map_or(String::new(), |(x, y)| format!(" windowmove {number} {} {}", x + 4, y + 30));
        if let Ok(process) = start_program(Path::new(r"Z:\usr\bin\xdotool"), &options, None, SW_SHOWNORMAL) {
            unsafe { CloseHandle(process) };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::windows::fs::OpenOptionsExt;

    #[test]
    fn every_reason_not_to_start_has_its_message() {
        let folder = std::env::temp_dir().join(format!("start-{}", std::process::id()));
        std::fs::create_dir_all(folder.join("folder.exe")).unwrap();
        for (name, content) in [("notes.txt", "text"), ("text.exe", "text"), ("empty.exe", ""), ("half.exe", "MZ"), ("damaged.lnk", "text"), ("busy.exe", "MZ")] {
            std::fs::write(folder.join(name), content).unwrap();
        }
        let in_use = std::fs::OpenOptions::new().read(true).share_mode(0).open(folder.join("busy.exe")).unwrap();
        for (name, message) in [
            ("gone.exe", "The file does not exist any more."),
            ("folder.exe", "Folders cannot be opened yet."),
            ("notes.txt", "Only files that end in .exe can be started yet."),
            ("text.exe", "It is not a Windows program."),
            ("empty.exe", "The file is empty."),
            ("half.exe", "The file is damaged or not complete."),
            ("damaged.lnk", "The link is damaged, or does not lead to a file."),
            ("busy.exe", "The file cannot be read: "),
        ] {
            let answer = try_to_start(&folder.join(name)).unwrap_err();
            assert!(answer.starts_with(message), "{name}: {answer}");
        }
        drop(in_use);
        std::fs::remove_dir_all(folder).unwrap();
    }
}
