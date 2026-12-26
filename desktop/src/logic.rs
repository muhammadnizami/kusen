//! Everything that can be decided without a screen.

/// Space for one icon and its name, in pixels.
pub const CELL: (i32, i32) = (100, 104);
/// Kept free at the bottom for minimised windows and the version.
pub const BOTTOM: i32 = 40;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Direction {
    Up,
    Down,
    Left,
    Right,
}

/// How many icons fit below each other.
pub fn rows(screen_height: i32) -> usize {
    ((screen_height - BOTTOM) / CELL.1).max(1) as usize
}

/// The top left corner of an icon's space. Icons fill the first column from the top, then the next.
pub fn place(index: usize, rows: usize) -> (i32, i32) {
    ((index / rows) as i32 * CELL.0, (index % rows) as i32 * CELL.1)
}

/// The icon at a point of the screen.
pub fn icon_at(x: i32, y: i32, count: usize, rows: usize) -> Option<usize> {
    if x < 0 || y < 0 || y >= rows as i32 * CELL.1 {
        return None;
    }
    let index = (x / CELL.0) as usize * rows + (y / CELL.1) as usize;
    (index < count).then_some(index)
}

/// The icon that an arrow key moves to. Without a selection, any arrow selects the first.
pub fn neighbour(selected: Option<usize>, direction: Direction, count: usize, rows: usize) -> Option<usize> {
    let Some(now) = selected else { return (count > 0).then_some(0) };
    let next = match direction {
        Direction::Up if now % rows > 0 => now - 1,
        Direction::Down if now % rows + 1 < rows => now + 1,
        Direction::Left if now >= rows => now - rows,
        // A shorter last column: go to its last icon.
        Direction::Right if now / rows < (count - 1) / rows => (now + rows).min(count - 1),
        _ => now,
    };
    Some(if next < count { next } else { now })
}

/// The name below an icon. The ending of programs and links is left out, as on Windows.
pub fn shown_name(file: &str) -> &str {
    match file.char_indices().rev().nth(3) {
        Some((at, _)) if at > 0 && [".exe", ".lnk"].iter().any(|end| file[at..].eq_ignore_ascii_case(end)) => &file[..at],
        _ => file,
    }
}

/// Why the content of a file cannot be a program that starts here, if that shows.
pub fn problem_in(content: &[u8]) -> Option<&'static str> {
    let number = |at: usize| content.get(at..at + 4).map(|bytes| u32::from_le_bytes(bytes.try_into().unwrap()));
    if content.is_empty() {
        return Some("The file is empty.");
    }
    if !content.starts_with(b"MZ") {
        return Some("It is not a Windows program.");
    }
    let cut_off = Some("The file is damaged or not complete.");
    let Some(header) = number(0x3C).map(|at| at as usize) else { return cut_off };
    if header > content.len() || content.get(header..header + 4) != Some(b"PE\0\0") {
        return cut_off;
    }
    match number(header + 4).map(|machine| machine as u16) {
        Some(0xAA64 | 0x1C0 | 0x1C4) => Some("It is made for another kind of processor (ARM)."),
        Some(0x14C) => Some("It is a 32-bit program. They do not run here yet."),
        _ => cut_off,
    }
}

/// Why a program ended at once, if Windows ended it while loading.
pub fn problem_while_loading(exit_code: u32) -> Option<&'static str> {
    match exit_code {
        0xC000_0135 => Some("A library that it needs is missing."),
        0xC000_0138 | 0xC000_0139 => Some("It needs a function that this system does not have."),
        0xC000_007B => Some("One of its files is damaged or made for another kind of processor."),
        0xC000_0142 => Some("One of its libraries could not start."),
        _ => None,
    }
}

/// Where to move a window whose title bar cannot be reached, or None if it can.
/// The window is left, top, right, bottom.
pub fn rescue(window: [i32; 4], screen: (i32, i32)) -> Option<(i32, i32)> {
    const REACH: i32 = 60; // this much of the title bar has to be visible
    let [left, top, right, bottom] = window;
    let reachable = top > -10 && top < screen.1 - 20 && right >= REACH && left <= screen.0 - REACH;
    if reachable {
        return None;
    }
    let inside = |at: i32, length: i32, space: i32| at.min(space - length).max(0);
    Some((inside(left, right - left, screen.0), inside(top, bottom - top, screen.1)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn icons_fill_columns_from_the_top() {
        assert_eq!(rows(800), 7);
        assert_eq!(rows(1080), 10);
        assert_eq!(rows(10), 1);
        assert_eq!(place(0, 7), (0, 0));
        assert_eq!(place(6, 7), (0, 624));
        assert_eq!(place(7, 7), (100, 0));
        for index in 0..30 {
            let (x, y) = place(index, 7);
            assert_eq!(icon_at(x, y, 30, 7), Some(index));
            assert_eq!(icon_at(x + 99, y + 103, 30, 7), Some(index));
        }
        assert_eq!(icon_at(0, 0, 0, 7), None);
        assert_eq!(icon_at(100, 0, 7, 7), None);
        assert_eq!(icon_at(5, 730, 30, 7), None);
        assert_eq!(icon_at(-1, 5, 30, 7), None);
    }

    #[test]
    fn arrows_move_between_icons() {
        use Direction::*;
        // 0 3 6
        // 1 4 7
        // 2 5
        let go = |from, direction| neighbour(Some(from), direction, 8, 3).unwrap();
        assert_eq!([go(4, Up), go(4, Down), go(4, Left), go(4, Right)], [3, 5, 1, 7]);
        assert_eq!([go(3, Up), go(2, Down), go(1, Left), go(7, Right), go(7, Down)], [3, 2, 1, 7, 7]);
        assert_eq!(go(5, Right), 7);
        assert_eq!(neighbour(None, Down, 8, 3), Some(0));
        assert_eq!(neighbour(None, Down, 0, 3), None);
    }

    #[test]
    fn names_lose_the_ending_of_programs_only() {
        assert_eq!(shown_name("7-Zip.exe"), "7-Zip");
        assert_eq!(shown_name("Editor.LNK"), "Editor");
        assert_eq!(shown_name("notes.txt"), "notes.txt");
        assert_eq!(shown_name(".exe"), ".exe");
        assert_eq!(shown_name("a"), "a");
        assert_eq!(shown_name("é日本.exe"), "é日本");
        assert_eq!(shown_name("日本語"), "日本語");
    }

    #[test]
    fn the_file_itself_tells_why_it_cannot_start() {
        let mut program = vec![0u8; 256];
        program[..2].copy_from_slice(b"MZ");
        program[0x3C] = 128;
        program[128..132].copy_from_slice(b"PE\0\0");
        let with = |machine: u16| {
            let mut copy = program.clone();
            copy[132..134].copy_from_slice(&machine.to_le_bytes());
            problem_in(&copy).unwrap()
        };
        assert!(with(0xAA64).contains("ARM"));
        assert!(with(0x14C).contains("32-bit"));
        assert!(with(0x8664).contains("damaged"));
        assert!(problem_in(b"").unwrap().contains("empty"));
        assert!(problem_in(b"This is text").unwrap().contains("not a Windows program"));
        for cut in [2, 0x3D, 100, 130, 134] {
            assert!(problem_in(&program[..cut]).unwrap().contains("damaged"), "{cut}");
        }
        program[0x3C..0x40].copy_from_slice(&[255; 4]);
        assert!(problem_in(&program).unwrap().contains("damaged"));
        assert_eq!(problem_while_loading(0), None);
        assert!(problem_while_loading(0xC000_0135).unwrap().contains("missing"));
    }

    #[test]
    fn lost_windows_come_back() {
        let screen = (1280, 800);
        for reachable in [[0, 0, 300, 200], [-240, 0, 60, 200], [1220, 700, 1520, 900], [-4, -4, 1284, 804]] {
            assert_eq!(rescue(reachable, screen), None, "{reachable:?}");
        }
        assert_eq!(rescue([20000, 100, 20300, 300], screen), Some((980, 100)));
        assert_eq!(rescue([100, 20000, 400, 20200], screen), Some((100, 600)));
        assert_eq!(rescue([100, -1000, 400, -800], screen), Some((100, 0)));
        assert_eq!(rescue([-1000, 100, -700, 300], screen), Some((0, 100)));
        // Bigger than the screen: the title bar counts.
        assert_eq!(rescue([-3000, -50, 0, 2000], screen), Some((0, 0)));
    }
}
