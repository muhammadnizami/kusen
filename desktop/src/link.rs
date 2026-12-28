//! Reads links (.lnk files) with the functions that Windows has for them.

use crate::api::*;
use std::fs::File;
use std::io::Read;
use std::mem::transmute;
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};

const SHELL_LINK: Guid = Guid(0x0002_1401, 0, 0, [0xC0, 0, 0, 0, 0, 0, 0, 0x46]);
const ISHELLLINKW: Guid = Guid(0x0002_14F9, 0, 0, [0xC0, 0, 0, 0, 0, 0, 0, 0x46]);
const IPERSISTFILE: Guid = Guid(0x0000_010B, 0, 0, [0xC0, 0, 0, 0, 0, 0, 0, 0x46]);
const IN_THIS_PROCESS: u32 = 1;

pub struct Link {
    pub target: PathBuf,
    pub options: String,
    pub folder: PathBuf,
    /// How the window should open: as usual, minimised or maximised.
    pub show: i32,
}

/// An object of Windows. Its first field points to a list of its functions.
struct Object(Handle);

impl Object {
    /// The function at this place in the list. The caller names its type.
    unsafe fn function(&self, number: usize) -> Handle {
        *(*(self.0 as *const *const Handle)).add(number)
    }
}

impl Drop for Object {
    fn drop(&mut self) {
        unsafe { transmute::<Handle, unsafe extern "system" fn(Handle) -> u32>(self.function(2))(self.0) };
    }
}

/// Where a link leads. The thread must have called CoInitializeEx.
pub fn read(path: &Path) -> Option<Link> {
    type Query = unsafe extern "system" fn(Handle, *const Guid, *mut Handle) -> i32;
    type Load = unsafe extern "system" fn(Handle, *const u16, u32) -> i32;
    type GetPath = unsafe extern "system" fn(Handle, *mut u16, i32, Handle, u32) -> i32;
    type GetText = unsafe extern "system" fn(Handle, *mut u16, i32) -> i32;
    let file = wide(&path.to_string_lossy());
    unsafe {
        let mut object = null_mut();
        if CoCreateInstance(&SHELL_LINK, null(), IN_THIS_PROCESS, &ISHELLLINKW, &mut object) != 0 {
            return None;
        }
        let link = Object(object);
        let mut object = null_mut();
        if transmute::<Handle, Query>(link.function(0))(link.0, &IPERSISTFILE, &mut object) != 0 {
            return None;
        }
        let on_disk = Object(object);
        if transmute::<Handle, Load>(on_disk.function(5))(on_disk.0, file.as_ptr(), 0) != 0 {
            return None;
        }
        let mut text = [0u16; 2048];
        let as_string = |text: &[u16]| String::from_utf16_lossy(text.split(|&unit| unit == 0).next().unwrap_or_default());
        transmute::<Handle, GetPath>(link.function(3))(link.0, text.as_mut_ptr(), 260, null_mut(), 0);
        let target = as_string(&text);
        text[0] = 0;
        transmute::<Handle, GetText>(link.function(8))(link.0, text.as_mut_ptr(), 260);
        let folder = as_string(&text);
        text[0] = 0;
        transmute::<Handle, GetText>(link.function(10))(link.0, text.as_mut_ptr(), text.len() as i32);
        (!target.is_empty()).then(|| Link { target: target.into(), options: as_string(&text), folder: folder.into(), show: window_state(path) })
    }
}

/// How the window should open. Read from the file (MS-SHLLINK, ShowCommand), because Wine's reader forgets it.
/// As the format demands, every other number means a usual window.
fn window_state(path: &Path) -> i32 {
    let mut start = [0u8; 64];
    let whole = File::open(path).and_then(|mut file| file.read_exact(&mut start)).is_ok();
    match start[60..] {
        [3, 0, 0, 0] if whole => SW_SHOWMAXIMIZED,
        [7, 0, 0, 0] if whole => SW_SHOWMINNOACTIVE,
        _ => SW_SHOWNORMAL,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_link_says_how_its_window_opens() {
        let path = std::env::temp_dir().join(format!("state-{}.lnk", std::process::id()));
        for (number, expected) in [(1, SW_SHOWNORMAL), (3, SW_SHOWMAXIMIZED), (7, SW_SHOWMINNOACTIVE), (0, SW_SHOWNORMAL), (99, SW_SHOWNORMAL)] {
            let mut content = vec![0u8; 76];
            content[60] = number;
            std::fs::write(&path, &content).unwrap();
            assert_eq!(window_state(&path), expected);
        }
        std::fs::write(&path, [3u8; 61]).unwrap();
        assert_eq!(window_state(&path), SW_SHOWNORMAL);
        std::fs::remove_file(&path).unwrap();
    }
}
