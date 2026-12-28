//! The desktop: a background with icons that starts programs, and a strip that
//! keeps minimised windows within reach. Specification: FSD 002 in kusen-docs.
//!
//! It is an ordinary Windows program. The name and version it shows come from
//! the environment (PRETTY_NAME and NAME, as in /etc/os-release).
//!
//! Safety: all windows belong to one thread, and every call below passes buffers
//! that outlive the call, as the documentation asks.
#![windows_subsystem = "windows"]

mod api;
mod link;
mod logic;
mod program_file;
mod start;

use api::*;
use logic::{Direction, Grid};
use std::cell::RefCell;
use std::collections::HashSet;
use std::mem::{size_of, zeroed};
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};
use std::time::SystemTime;

const BACKGROUND: u32 = 0x5A_3C_1E; // blue, green, red
const SELECTION: u32 = 0xA0_78_40;
const WHITE: u32 = 0xFF_FF_FF;
const BLACK: u32 = 0;
/// The size in which pictures are loaded. They can be drawn smaller.
const ICON: i32 = 48;
const STRIP_HEIGHT: i32 = 32;
const STRIP_BUTTON: i32 = 180;
/// How often the folder and the windows are looked at, in milliseconds.
const LOOK: u32 = 500;

struct Item {
    name: String,
    size: u64,
    changed: Option<SystemTime>,
    icon: Handle,
}

struct Minimised {
    window: Handle,
    title: String,
}

/// What systemd passes on from /etc/os-release.
const FROM_THE_SYSTEM: [&str; 7] = ["NAME", "PRETTY_NAME", "ID", "ID_LIKE", "VERSION_ID", "VERSION_CODENAME", "HOME_URL"];

struct State {
    /// The name of the system, without and with its version.
    product: [String; 2],
    /// For how many looks no window was active.
    nobody_active: u32,
    /// Whether a window was open at the last look, apart from minimised ones.
    window_open: bool,
    folder: PathBuf,
    items: Vec<Item>,
    selected: Option<usize>,
    minimised: Vec<Minimised>,
    /// Windows that have been on the screen since they opened. Unknown at the first look.
    placed: Option<HashSet<usize>>,
    strip: Handle,
    font: Handle,
}

thread_local! {
    static STATE: RefCell<State> = RefCell::new(State {
        product: [String::new(), String::new()], nobody_active: 0, window_open: false,
        folder: PathBuf::new(), items: Vec::new(), selected: None, minimised: Vec::new(), placed: None,
        strip: null_mut(), font: null_mut(),
    });
}

/// Windows can call a window procedure again while a call from here is still
/// running. So no function may call Windows with a borrowed state if that call
/// can send messages to our own windows.
fn with<T>(work: impl FnOnce(&mut State) -> T) -> T {
    STATE.with(|state| work(&mut state.borrow_mut()))
}

fn screen() -> (i32, i32) {
    unsafe { (GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN)) }
}

/// The size of the desktop's window. A window as big as the screen counts as a full-screen
/// game, and those come in front of all others when they are clicked. So one row stays free.
fn desktop_size() -> (i32, i32) {
    let (width, height) = screen();
    (width, height - 1)
}

fn desktop_folder() -> PathBuf {
    unsafe {
        let mut path = null_mut();
        if SHGetKnownFolderPath(&FOLDERID_DESKTOP, 0, null_mut(), &mut path) != 0 {
            return PathBuf::new();
        }
        let length = (0..).take_while(|&n| *path.add(n) != 0).count();
        let folder = String::from_utf16_lossy(std::slice::from_raw_parts(path, length));
        CoTaskMemFree(path.cast());
        folder.into()
    }
}

/// The picture of a file: its own if it has one, otherwise the usual one for its kind.
fn load_icon(path: &Path) -> Handle {
    let ends_in = |path: &Path, ending: &str| path.extension().is_some_and(|found| found.eq_ignore_ascii_case(ending));
    let target = if ends_in(path, "lnk") { link::read(path).map(|link| link.target) } else { None };
    let path = target.as_deref().unwrap_or(path);
    unsafe {
        if ends_in(path, "exe") {
            if let Some(picture) = program_file::picture(path, ICON as usize) {
                let icon = CreateIconFromResourceEx(picture.as_ptr(), picture.len() as u32, 1, 0x3_0000, ICON, ICON, 0);
                if !icon.is_null() {
                    return icon;
                }
            }
            // The usual picture for programs. It is shared, and ours gets destroyed later.
            return CopyIcon(LoadIconW(null_mut(), 32512 as *const u16));
        }
        let file = wide(&path.to_string_lossy());
        let kind = if path.is_dir() { FILE_ATTRIBUTE_DIRECTORY } else { FILE_ATTRIBUTE_NORMAL };
        let mut info: FileInfo = zeroed();
        SHGetFileInfoW(file.as_ptr(), kind, &mut info, size_of::<FileInfo>() as u32, SHGFI_ICON | SHGFI_USEFILEATTRIBUTES);
        info.icon
    }
}

/// Reads the folder again. Returns whether anything changed.
fn look_at_folder() -> bool {
    let folder = with(|state| state.folder.clone());
    let Ok(entries) = std::fs::read_dir(&folder) else { return false };
    let mut found: Vec<(String, u64, Option<SystemTime>)> = entries.flatten()
        .filter_map(|entry| {
            let about = entry.metadata().ok();
            let name = entry.file_name().to_string_lossy().into_owned();
            // Windows keeps its own notes about a folder in this file.
            (!name.eq_ignore_ascii_case("desktop.ini"))
                .then(|| (name, about.as_ref().map_or(0, |a| a.len()), about.and_then(|a| a.modified().ok())))
        })
        .collect();
    found.sort_by_key(|(name, ..)| (name.to_lowercase(), name.clone()));
    let same = with(|state| {
        state.items.len() == found.len()
            && state.items.iter().zip(&found).all(|(item, new)| (&item.name, item.size, &item.changed) == (&new.0, new.1, &new.2))
    });
    if same {
        return false;
    }
    let items: Vec<Item> = found.into_iter()
        .map(|(name, size, changed)| Item { icon: load_icon(&folder.join(&name)), name, size, changed })
        .collect();
    let old = with(|state| {
        let selected = state.selected.and_then(|index| state.items.get(index)).map(|item| item.name.clone());
        state.selected = selected.and_then(|name| items.iter().position(|item| item.name == name));
        std::mem::replace(&mut state.items, items)
    });
    for item in old {
        unsafe { DestroyIcon(item.icon) };
    }
    true
}

unsafe extern "system" fn collect(window: Handle, list: isize) -> i32 {
    (*(list as *mut Vec<Handle>)).push(window);
    1
}

/// Visible and minimised windows of other programs, without tooltips, menus and the like:
/// tool windows count only if they have a title bar.
fn program_windows() -> Vec<Handle> {
    let mut windows: Vec<Handle> = Vec::new();
    unsafe {
        EnumWindows(collect, &mut windows as *mut _ as isize);
        let own = GetCurrentProcessId();
        windows.retain(|&window| {
            let mut process = 0;
            GetWindowThreadProcessId(window, &mut process);
            process != own && IsWindowVisible(window) != 0
                && (GetWindowLongW(window, GWL_EXSTYLE) as u32 & WS_EX_TOOLWINDOW == 0 || has_title_bar(window))
        });
    }
    windows
}

/// Whether one of the desktop's own messages is open. Of its windows, only they have a title bar.
fn own_message_open() -> bool {
    let mut windows: Vec<Handle> = Vec::new();
    unsafe {
        EnumWindows(collect, &mut windows as *mut _ as isize);
        windows.iter().any(|&window| {
            let mut process = 0;
            GetWindowThreadProcessId(window, &mut process);
            process == GetCurrentProcessId() && IsWindowVisible(window) != 0 && has_title_bar(window)
        })
    }
}

fn has_title_bar(window: Handle) -> bool {
    unsafe { GetWindowLongW(window, GWL_STYLE) as u32 & WS_CAPTION == WS_CAPTION }
}

fn title(window: Handle) -> String {
    let mut text = [0u16; 200];
    let length = unsafe { GetWindowTextW(window, text.as_mut_ptr(), text.len() as i32) };
    String::from_utf16_lossy(&text[..length as usize])
}

/// Follows the size of the screen. Wine does not send WM_DISPLAYCHANGE when Linux changes it.
fn follow_the_screen(desktop: Handle) {
    let (width, height) = desktop_size();
    let mut at = Rect::default();
    unsafe {
        if GetWindowRect(desktop, &mut at) != 0 && (at.right - at.left, at.bottom - at.top) != (width, height) {
            SetWindowPos(desktop, HWND_BOTTOM, 0, 0, width, height, SWP_NOACTIVATE);
            InvalidateRect(desktop, null(), 0);
            // So that the next look finds a change and moves the strip.
            with(|state| state.minimised.iter_mut().for_each(|entry| entry.title.clear()));
        }
    }
}

/// Shows minimised windows in the strip, and brings back windows nobody can reach.
fn look_at_windows() {
    let screen = screen();
    let mut minimised = Vec::new();
    let before = with(|state| state.placed.take());
    let mut placed = HashSet::new();
    for window in program_windows() {
        unsafe {
            let hangs = IsHungAppWindow(window) != 0;
            let has_title_bar = has_title_bar(window);
            // After a crash of the desktop, open windows stay where the user put them.
            let just_opened = before.as_ref().is_some_and(|before| !before.contains(&(window as usize)));
            if IsIconic(window) != 0 || hangs && has_title_bar {
                // Nobody can tell whether a window that hangs is minimised, so it is always listed.
                minimised.push(Minimised { window, title: if hangs { "Not responding: " } else { "" }.to_string() + &title(window) });
            }
            let mut at = Rect::default();
            // While a button is down, somebody may be moving the window.
            if hangs || !has_title_bar || IsIconic(window) != 0 || IsZoomed(window) != 0 || GetAsyncKeyState(VK_LBUTTON) < 0 || GetWindowRect(window, &mut at) == 0 {
                if !just_opened {
                    placed.insert(window as usize);
                }
                continue;
            }
            placed.insert(window as usize);
            if let Some((x, y)) = logic::rescue([at.left, at.top, at.right, at.bottom], screen, just_opened) {
                // Without waiting, in case it starts to hang now.
                SetWindowPos(window, null_mut(), x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS);
            }
        }
    }
    minimised.sort_by_key(|entry| entry.window as usize); // the order must not change by itself
    let (changed, strip, count) = with(|state| {
        let changed = state.minimised.len() != minimised.len()
            || state.minimised.iter().zip(&minimised).any(|(a, b)| a.window != b.window || a.title != b.title);
        state.minimised = minimised;
        state.placed = Some(placed);
        (changed, state.strip, state.minimised.len() as i32)
    });
    if changed {
        unsafe {
            if count == 0 {
                ShowWindow(strip, SW_HIDE);
                return;
            }
            let width = (count * STRIP_BUTTON).min(screen.0);
            SetWindowPos(strip, HWND_TOPMOST, 0, screen.1 - STRIP_HEIGHT, width, STRIP_HEIGHT, SWP_NOACTIVATE);
            ShowWindow(strip, SW_SHOWNOACTIVATE);
            InvalidateRect(strip, null(), 0);
        }
    }
}

/// A full-screen program that crashed can leave the mouse locked up. This frees it when no
/// window of Windows is active. The window manager decides who gets the keyboard.
fn free_the_mouse() {
    unsafe {
        let active = GetForegroundWindow();
        let nobody = active.is_null() || active == GetDesktopWindow();
        // Not at once, because a program that just started may be about to become active.
        if with(|state| { state.nobody_active = if nobody { state.nobody_active + 1 } else { 0 }; state.nobody_active >= 2 }) {
            ClipCursor(null());
        }
    }
}

/// Gives the desktop the keyboard when the last window has closed. The window
/// manager does not do it, because the desktop is not one of the windows that Alt+Tab goes through.
/// Only once each time: something that is no window of Windows may have the keyboard later.
fn take_the_keyboard(desktop: Handle) {
    unsafe {
        if program_windows().iter().any(|&window| IsIconic(window) == 0) || own_message_open() {
            with(|state| state.window_open = true);
        } else if GetForegroundWindow() == desktop {
            with(|state| state.window_open = false);
        } else if with(|state| state.nobody_active > 0 && std::mem::replace(&mut state.window_open, false)) {
            SetForegroundWindow(desktop);
        }
    }
}

fn write(context: Handle, text: &str, area: Rect, format: u32, colour: u32) {
    let text = wide(text);
    unsafe {
        SetTextColor(context, colour);
        DrawTextW(context, text.as_ptr(), -1, &mut { area }, format | DT_NOPREFIX);
    }
}

fn draw_desktop(context: Handle, width: i32, height: i32) {
    with(|state| unsafe {
        let brush = CreateSolidBrush(BACKGROUND);
        FillRect(context, &Rect { left: 0, top: 0, right: width, bottom: height }, brush);
        DeleteObject(brush);
        let grid = Grid::new((width, height), state.items.len());
        let (space, icon) = (grid.cell, grid.icon);
        for (index, item) in state.items.iter().enumerate() {
            let (x, y) = grid.place(index);
            if state.selected == Some(index) {
                let brush = CreateSolidBrush(SELECTION);
                FillRect(context, &Rect { left: x + 2, top: y + 2, right: x + space.0 - 2, bottom: y + space.1 - 2 }, brush);
                DeleteObject(brush);
            }
            DrawIconEx(context, x + (space.0 - icon) / 2, y + 4, item.icon, icon, icon, 0, null_mut(), DI_NORMAL);
            let area = Rect { left: x + 4, top: y + icon + 8, right: x + space.0 - 4, bottom: y + space.1 - 4 };
            let shadow = Rect { left: area.left + 1, top: area.top + 1, right: area.right + 1, bottom: area.bottom + 1 };
            let format = DT_CENTER | DT_WORDBREAK | DT_EDITCONTROL | DT_END_ELLIPSIS;
            write(context, logic::shown_name(&item.name), shadow, format, BLACK);
            write(context, logic::shown_name(&item.name), area, format, WHITE);
        }
        let corner = Rect { left: width / 2, top: height - 30, right: width - 12, bottom: height - 8 };
        write(context, &state.product[1], corner, DT_RIGHT | DT_SINGLELINE, WHITE);
    });
}

fn draw_strip(context: Handle, width: i32, height: i32) {
    with(|state| unsafe {
        for (index, entry) in state.minimised.iter().enumerate() {
            let button = strip_button(index, state.minimised.len(), width, height);
            DrawFrameControl(context, &mut { button }, DFC_BUTTON, DFCS_BUTTONPUSH);
            let text = Rect { left: button.left + 8, right: button.right - 8, ..button };
            write(context, &entry.title, text, DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS, BLACK);
        }
    });
}

fn strip_button(index: usize, count: usize, width: i32, height: i32) -> Rect {
    let each = width / count.max(1) as i32;
    Rect { left: index as i32 * each, top: 0, right: (index as i32 + 1) * each, bottom: height }
}

/// Draws in memory first, so that nothing flickers.
unsafe fn paint(window: Handle, draw: fn(Handle, i32, i32)) {
    let mut about: Paint = zeroed();
    let target = BeginPaint(window, &mut about);
    let mut area = Rect::default();
    GetClientRect(window, &mut area);
    let memory = CreateCompatibleDC(target);
    let picture = CreateCompatibleBitmap(target, area.right, area.bottom);
    let before = SelectObject(memory, picture);
    let font = SelectObject(memory, with(|state| state.font));
    SetBkMode(memory, TRANSPARENT);
    draw(memory, area.right, area.bottom);
    BitBlt(target, 0, 0, area.right, area.bottom, memory, 0, 0, SRCCOPY);
    SelectObject(memory, font);
    SelectObject(memory, before);
    DeleteObject(picture);
    DeleteDC(memory);
    EndPaint(window, &about);
}

/// The mouse position in a message.
fn point(long: isize) -> (i32, i32) {
    (long as i16 as i32, (long >> 16) as i16 as i32)
}

fn select(window: Handle, choose: impl FnOnce(Option<usize>, usize, Grid) -> Option<usize>) {
    let size = desktop_size();
    with(|state| state.selected = choose(state.selected, state.items.len(), Grid::new(size, state.items.len())));
    unsafe { InvalidateRect(window, null(), 0) };
}

fn start_selected() {
    if let Some(path) = with(|state| state.selected.and_then(|index| state.items.get(index)).map(|item| state.folder.join(&item.name))) {
        start::start(path, with(|state| state.product[0].clone()));
    }
}

unsafe extern "system" fn desktop_procedure(window: Handle, message: u32, wide: usize, long: isize) -> isize {
    match message {
        WM_PAINT => paint(window, draw_desktop),
        WM_ERASEBKGND => return 1,
        WM_TIMER => {
            if look_at_folder() {
                InvalidateRect(window, null(), 0);
            }
            follow_the_screen(window);
            look_at_windows();
            free_the_mouse();
            take_the_keyboard(window);
        }
        WM_LBUTTONDOWN | WM_LBUTTONDBLCLK => {
            let (x, y) = point(long);
            SetFocus(window);
            select(window, |_, count, grid| grid.icon_at(x, y, count));
            if message == WM_LBUTTONDBLCLK {
                start_selected();
            }
        }
        WM_KEYDOWN => match wide {
            0x0D => {
                // Not again and again while the key is held.
                if long & 1 << 30 == 0 {
                    start_selected();
                }
            }
            0x25..=0x28 => {
                let direction = [Direction::Left, Direction::Up, Direction::Right, Direction::Down][wide - 0x25];
                select(window, |now, count, grid| logic::neighbour(now, direction, count, grid.rows));
            }
            _ => {}
        },
        // The desktop stays behind everything, and Alt+F4 does not close it.
        WM_WINDOWPOSCHANGING => (*(long as *mut WindowPosition)).insert_after = HWND_BOTTOM,
        WM_CLOSE => {}
        WM_DESTROY => std::process::exit(1),
        _ => return DefWindowProcW(window, message, wide, long),
    }
    0
}

unsafe extern "system" fn strip_procedure(window: Handle, message: u32, wide: usize, long: isize) -> isize {
    match message {
        WM_PAINT => paint(window, draw_strip),
        WM_ERASEBKGND => return 1,
        WM_MOUSEACTIVATE => return MA_NOACTIVATE,
        WM_LBUTTONUP => {
            let (x, _) = point(long);
            let mut area = Rect::default();
            GetClientRect(window, &mut area);
            let chosen = with(|state| {
                let count = state.minimised.len();
                (0..count).find(|&n| x < strip_button(n, count, area.right, area.bottom).right).map(|n| state.minimised[n].window)
            });
            if let Some(chosen) = chosen {
                if IsHungAppWindow(chosen) != 0 {
                    let mut at = Rect::default();
                    let known = GetWindowRect(chosen, &mut at) != 0 && IsIconic(chosen) == 0 && IsZoomed(chosen) == 0;
                    let place = if known { logic::rescue([at.left, at.top, at.right, at.bottom], screen(), true) } else { None };
                    start::activate_hanging(chosen, place);
                } else {
                    ShowWindowAsync(chosen, SW_RESTORE);
                    SetForegroundWindow(chosen);
                }
            }
        }
        WM_CLOSE => {}
        _ => return DefWindowProcW(window, message, wide, long),
    }
    0
}

/// Makes a window without a title bar. The window manager knows both by their titles.
unsafe fn make_window(name: &str, procedure: Procedure, extended_style: u32, style: u32, size: (i32, i32)) -> Handle {
    let name = wide(name);
    let class = WindowClass {
        style: CS_DBLCLKS, procedure, class_extra: 0, window_extra: 0, instance: null_mut(), icon: null_mut(),
        cursor: LoadCursorW(null_mut(), 32512 as *const u16), background: null_mut(), menu: null(), name: name.as_ptr(),
    };
    assert!(RegisterClassW(&class) != 0, "no window class");
    let window = CreateWindowExW(extended_style, name.as_ptr(), name.as_ptr(), WS_POPUP | style, 0, 0, size.0, size.1, null_mut(), null_mut(), null_mut(), null());
    assert!(!window.is_null(), "no window");
    window
}

fn main() {
    unsafe {
        CoInitializeEx(null(), COINIT_APARTMENTTHREADED);
        let product = ["NAME", "PRETTY_NAME"].map(|name| std::env::var(name).unwrap_or_default());
        with(|state| state.product = product);
        for name in FROM_THE_SYSTEM {
            std::env::remove_var(name); // programs started from here should not see them
        }
        let folder = desktop_folder();
        let font = CreateFontW(-13, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, wide("Tahoma").as_ptr());
        with(|state| (state.folder, state.font) = (folder, font));
        look_at_folder();
        let strip = make_window("strip", strip_procedure, WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, 0, (STRIP_BUTTON, STRIP_HEIGHT));
        with(|state| state.strip = strip);
        let desktop = make_window("desktop", desktop_procedure, 0, WS_VISIBLE, desktop_size());
        SetTimer(desktop, 1, LOOK, null());
        let mut message: Message = zeroed();
        while GetMessageW(&mut message, null_mut(), 0, 0) > 0 {
            DispatchMessageW(&message);
        }
    }
}
