//! Everything that can be decided without a screen.

/// Kept free at the bottom for minimised windows and the version.
pub const BOTTOM: i32 = 40;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Direction {
    Up,
    Down,
    Left,
    Right,
}

/// How the icons are laid out: columns from the left, each filled from the top.
#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Grid {
    /// Space for one icon and its name, in pixels.
    pub cell: (i32, i32),
    /// The size of the picture.
    pub icon: i32,
    /// How many icons fit below each other.
    pub rows: usize,
}

impl Grid {
    /// Icons get smaller when there are too many. If that is not enough, the columns overlap.
    pub fn new(screen: (i32, i32), count: usize) -> Grid {
        let make = |cell: (i32, i32), icon| Grid { cell, icon, rows: ((screen.1 - BOTTOM) / cell.1).max(1) as usize };
        let columns = |grid: &Grid| count.div_ceil(grid.rows).max(1) as i32;
        let large = make((100, 104), 48);
        if columns(&large) * large.cell.0 <= screen.0 {
            return large;
        }
        let small = make((76, 72), 32);
        let width = small.cell.0.min((screen.0 - small.cell.0) / (columns(&small) - 1).max(1)).max(1);
        Grid { cell: (width, small.cell.1), ..small }
    }

    /// The top left corner of an icon's space.
    pub fn place(&self, index: usize) -> (i32, i32) {
        ((index / self.rows) as i32 * self.cell.0, (index % self.rows) as i32 * self.cell.1)
    }

    /// The icon at a point of the screen.
    pub fn icon_at(&self, x: i32, y: i32, count: usize) -> Option<usize> {
        if x < 0 || y < 0 || y >= self.rows as i32 * self.cell.1 {
            return None;
        }
        let index = (x / self.cell.0) as usize * self.rows + (y / self.cell.1) as usize;
        (index < count).then_some(index)
    }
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
    if content.get(header..header.saturating_add(2)) == Some(b"NE") {
        return Some("It is a 16-bit program. Those cannot start here.");
    }
    if header > content.len() || content.get(header..header + 4) != Some(b"PE\0\0") {
        return cut_off;
    }
    match number(header + 4).map(|machine| machine as u16) {
        Some(0x8664 | 0x14C) => None, // 64-bit and 32-bit
        Some(0xAA64 | 0x1C0 | 0x1C4) => Some("It is made for another kind of processor (ARM)."),
        Some(1..) => Some("It is made for another kind of processor."),
        _ => cut_off,
    }
}

/// Why Windows refused to start a program, by its error number.
pub fn problem_at_start(error: u32) -> String {
    match error {
        5 => "It is not allowed.".into(),
        193 => "The file is damaged or not complete.".into(),
        740 => "It asks for administrator rights.".into(),
        _ => format!("Error {error}."),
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
/// The window is left, top, right, bottom. One that just opened needs its whole title bar on the
/// screen, with the button that closes it. Later the user may push it over the edge, as on Windows.
pub fn rescue(window: [i32; 4], screen: (i32, i32), just_opened: bool) -> Option<(i32, i32)> {
    const REACH: i32 = 60; // this much of the title bar has to stay visible
    const EDGE: i32 = 10; // for the invisible edges of a window
    const LINE: i32 = 1;
    let [left, top, right, bottom] = window;
    let reachable = if just_opened {
        top > -EDGE && top <= screen.1 - BOTTOM && left > -EDGE && right < screen.0 + EDGE
    } else {
        top > -EDGE && top < screen.1 - 20 && right >= REACH && left <= screen.0 - REACH
    };
    if reachable {
        return None;
    }
    // The window manager draws a line around the window that Windows does not count.
    let place = (left.min(screen.0 - (right - left) - LINE).max(LINE), top.min(screen.1 - (bottom - top)).max(0));
    (place != (left, top)).then_some(place)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn icons_fill_columns_from_the_top() {
        let grid = Grid::new((1280, 800), 30);
        assert_eq!((grid.rows, grid.icon), (7, 48));
        assert_eq!(Grid::new((1920, 1080), 30).rows, 10);
        assert_eq!(Grid::new((1280, 10), 1).rows, 1);
        assert_eq!([grid.place(0), grid.place(6), grid.place(7)], [(0, 0), (0, 624), (100, 0)]);
        for index in 0..30 {
            let (x, y) = grid.place(index);
            assert_eq!(grid.icon_at(x, y, 30), Some(index));
            assert_eq!(grid.icon_at(x + 99, y + 103, 30), Some(index));
        }
        assert_eq!(grid.icon_at(0, 0, 0), None);
        assert_eq!(grid.icon_at(100, 0, 7), None);
        assert_eq!(grid.icon_at(5, 730, 30), None);
        assert_eq!(grid.icon_at(-1, 5, 30), None);
    }

    #[test]
    fn every_icon_is_on_the_screen() {
        for screen in [(1280, 799), (1920, 1079)] {
            for count in [0, 1, 84, 85, 95, 160, 161, 500, 3000] {
                let grid = Grid::new(screen, count);
                for index in 0..count {
                    let (x, y) = grid.place(index);
                    assert!(x + 76 <= screen.0 && y + grid.cell.1 <= screen.1, "{index} of {count} at {x} {y}");
                    assert_eq!(grid.icon_at(x, y, count), Some(index));
                }
            }
        }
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
            problem_in(&copy)
        };
        assert!(with(0xAA64).unwrap().contains("ARM"));
        assert!(with(0).unwrap().contains("damaged"));
        for other in [0x200, 0x1F0, 0x5064] {
            assert_eq!(with(other), Some("It is made for another kind of processor."));
        }
        assert_eq!(with(0x8664), None);
        assert_eq!(with(0x14C), None);
        assert!(problem_in(b"").unwrap().contains("empty"));
        assert!(problem_in(b"This is text").unwrap().contains("not a Windows program"));
        for cut in [2, 0x3D, 100, 130, 134] {
            assert!(problem_in(&program[..cut]).unwrap().contains("damaged"), "{cut}");
        }
        let mut old = program.clone();
        old[128..130].copy_from_slice(b"NE");
        assert!(problem_in(&old).unwrap().contains("16-bit"));
        program[0x3C..0x40].copy_from_slice(&[255; 4]);
        assert!(problem_in(&program).unwrap().contains("damaged"));
        assert_eq!(problem_while_loading(0), None);
        assert!(problem_while_loading(0xC000_0135).unwrap().contains("missing"));
        for code in [0xC000_0138, 0xC000_0139] {
            assert!(problem_while_loading(code).unwrap().contains("function"));
        }
        assert!(problem_while_loading(0xC000_007B).unwrap().contains("damaged or made for another kind of processor"));
        assert!(problem_while_loading(0xC000_0142).unwrap().contains("could not start"));
        let texts = [5, 193, 740, 1234].map(problem_at_start);
        assert_eq!(texts, ["It is not allowed.", "The file is damaged or not complete.", "It asks for administrator rights.", "Error 1234."]);
    }

    #[test]
    fn lost_windows_come_back() {
        let screen = (1280, 800);
        for reachable in [[0, 0, 300, 200], [-240, 0, 60, 200], [1220, 700, 1520, 900], [-4, -4, 1284, 804]] {
            assert_eq!(rescue(reachable, screen, false), None, "{reachable:?}");
        }
        // One that just opened has to show its whole title bar.
        for whole in [[0, 0, 300, 200], [-4, -4, 1284, 804], [980, 760, 1280, 960]] {
            assert_eq!(rescue(whole, screen, true), None, "{whole:?}");
        }
        assert_eq!(rescue([1220, 100, 1520, 300], screen, true), Some((979, 100)));
        assert_eq!(rescue([-240, 100, 60, 300], screen, true), Some((1, 100)));
        assert_eq!(rescue([100, 770, 400, 970], screen, true), Some((100, 600)));
        // Wider than the screen: its left side counts, and it is not moved again and again.
        assert_eq!(rescue([-100, 0, 1400, 700], screen, true), Some((1, 0)));
        assert_eq!(rescue([1, 0, 1501, 700], screen, true), None);
        assert_eq!(rescue([20000, 100, 20300, 300], screen, false), Some((979, 100)));
        assert_eq!(rescue([100, 20000, 400, 20200], screen, false), Some((100, 600)));
        assert_eq!(rescue([100, -1000, 400, -800], screen, false), Some((100, 0)));
        assert_eq!(rescue([-1000, 100, -700, 300], screen, false), Some((1, 100)));
        // Bigger than the screen: the title bar counts.
        assert_eq!(rescue([-3000, -50, 0, 2000], screen, false), Some((1, 0)));
    }
}
