//! Reads the picture out of a program file, following Microsoft's public description of the
//! PE format. The desktop does this itself because it must survive every file: a download
//! that is only half there, or one that was made to do harm.

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

const PICTURES: u32 = 3;
const GROUPS: u32 = 14;
/// Resources bigger than this are not searched for a picture.
const LIMIT: u32 = 64 << 20;

fn two(data: &[u8], at: usize) -> Option<usize> {
    Some(u16::from_le_bytes(data.get(at..at.checked_add(2)?)?.try_into().ok()?) as usize)
}

fn four(data: &[u8], at: usize) -> Option<u32> {
    Some(u32::from_le_bytes(data.get(at..at.checked_add(4)?)?.try_into().ok()?))
}

struct Section {
    address: u32,
    size: u32,
    place: u32,
}

/// The parts of the program that are stored in the file, and the address of its resources.
fn layout(start: &[u8]) -> Option<(Vec<Section>, u32)> {
    let header = four(start, 0x3C)? as usize;
    if !start.starts_with(b"MZ") || start.get(header..header.checked_add(4)?)? != b"PE\0\0" {
        return None;
    }
    let optional = header + 24;
    let directories = optional + match two(start, optional)? { 0x10B => 96, 0x20B => 112, _ => return None };
    let table = optional + two(start, header + 20)?;
    let sections = (0..two(start, header + 6)?)
        .map(|n| {
            let at = table + n * 40;
            Some(Section { address: four(start, at + 12)?, size: four(start, at + 16)?, place: four(start, at + 20)? })
        })
        .collect::<Option<Vec<_>>>()?;
    Some((sections, four(start, directories + 2 * 8)?))
}

/// The first part of a file. It holds everything that says what kind of program it is.
pub fn read_start(path: &Path) -> std::io::Result<Vec<u8>> {
    let mut start = Vec::new();
    File::open(path)?.take(1 << 16).read_to_end(&mut start)?;
    Ok(start)
}

/// Whether the file ends before the program does.
pub fn is_cut_off(start: &[u8], length: u64) -> bool {
    layout(start).is_some_and(|(sections, _)| sections.iter().any(|part| part.size > 0 && part.place as u64 + part.size as u64 > length))
}

/// The picture that Windows would show for this program, in the form Windows stores it.
pub fn picture(path: &Path, size: usize) -> Option<Vec<u8>> {
    let (sections, address) = layout(&read_start(path).ok()?)?;
    let part = sections.iter().find(|part| address != 0 && address >= part.address && address - part.address < part.size && part.size <= LIMIT)?;
    let mut data = vec![0; part.size as usize];
    let mut file = File::open(path).ok()?;
    file.seek(SeekFrom::Start(part.place as u64)).ok()?;
    file.read_exact(&mut data).ok()?;
    find(&Resources { data: &data, root: (address - part.address) as usize, address: part.address }, size)
}

struct Resources<'a> {
    data: &'a [u8],
    /// Where the list of resources starts in the data.
    root: usize,
    /// The address of the data when the program runs.
    address: u32,
}

impl Resources<'_> {
    /// Goes one level down: to the entry with this number, or to the first one.
    fn enter(&self, list: usize, wanted: Option<u32>) -> Option<usize> {
        let list = self.root.checked_add(list)?;
        if list >= self.data.len() {
            return None;
        }
        let count = two(self.data, list + 12)? + two(self.data, list + 14)?;
        let entry = (0..count).map(|n| list + 16 + n * 8).find(|&at| wanted.is_none() || four(self.data, at) == wanted)?;
        Some(four(self.data, entry + 4)? as usize)
    }

    /// The content of a resource. With several languages, the first one.
    fn get(&self, kind: u32, number: Option<u32>) -> Option<&[u8]> {
        const LIST: usize = 1 << 31;
        let names = self.enter(0, Some(kind))?.checked_sub(LIST)?;
        let languages = self.enter(names, number)?.checked_sub(LIST)?;
        let entry = self.root.checked_add(self.enter(languages, None)?)?;
        if entry >= self.data.len() {
            return None;
        }
        let at = four(self.data, entry)?.checked_sub(self.address)? as usize;
        self.data.get(at..at.checked_add(four(self.data, entry + 4)? as usize)?)
    }
}

fn find(resources: &Resources, size: usize) -> Option<Vec<u8>> {
    let group = resources.get(GROUPS, None)?;
    let mut choices: Vec<(usize, usize, u32)> = (0..two(group, 4)?)
        .map_while(|n| {
            let at = 6 + n * 14;
            let width = match *group.get(at)? { 0 => 256, width => width as usize };
            Some((width, two(group, at + 6)?, two(group, at + 12)? as u32))
        })
        .collect();
    // The smallest one that is big enough, otherwise the biggest. Then the one with most colours.
    choices.sort_by_key(|(width, bits, _)| (*width < size, width.abs_diff(size), usize::MAX - bits));
    // If one is damaged, the next best.
    choices.iter().filter_map(|choice| resources.get(PICTURES, Some(choice.2))).find(|picture| is_complete(picture)).map(<[u8]>::to_vec)
}

/// Pictures bigger than this, in pixels, are refused. A small file can hold one that needs
/// more memory than the machine has. Windows makes icons up to 256.
const BIGGEST: usize = 1024;

/// Whether a picture has a sensible size, and all the bytes that its own header promises.
fn is_complete(picture: &[u8]) -> bool {
    if picture.starts_with(b"\x89PNG\r\n\x1a\n") {
        let side = |at: usize| picture.get(at..at + 4).map(|bytes| u32::from_be_bytes(bytes.try_into().unwrap()) as usize);
        return [16, 20].into_iter().all(|at| side(at).is_some_and(|side| (1..=BIGGEST).contains(&side)));
    }
    let needed = || {
        let (header, width, height) = (four(picture, 0)? as usize, four(picture, 4)? as usize, four(picture, 8)? as usize / 2);
        let (bits, packed, used) = (two(picture, 14)?, four(picture, 16)?, four(picture, 32)? as usize);
        if header != 40 || packed != 0 || !(1..=BIGGEST).contains(&width) || !(1..=BIGGEST).contains(&height) || ![1, 4, 8, 16, 24, 32].contains(&bits) {
            return None;
        }
        let colours = if bits > 8 { used.min(256) } else if used == 0 { 1 << bits } else { used.min(1 << bits) };
        let row = |bits: usize| (width * bits).div_ceil(32) * 4;
        Some(header + colours * 4 + (row(bits) + row(1)) * height)
    };
    needed().is_some_and(|needed| picture.len() >= needed)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn put(data: &mut [u8], at: usize, bytes: &[u8]) {
        data[at..at + bytes.len()].copy_from_slice(bytes);
    }

    fn bitmap(size: u32, mark: u8) -> Vec<u8> {
        let mut data = Vec::new();
        for number in [40, size, size * 2, 1 | 32 << 16, 0, 0, 0, 0, 0, 0] {
            data.extend(number.to_le_bytes());
        }
        data.resize(40 + (size * size * 4 + size.div_ceil(32) * 4 * size) as usize, mark);
        data
    }

    fn png(width: u32, height: u32) -> Vec<u8> {
        [b"\x89PNG\r\n\x1a\n\0\0\0\x0DIHDR".as_slice(), &width.to_be_bytes(), &height.to_be_bytes()].concat()
    }

    #[test]
    fn giant_pictures_are_refused() {
        assert!(is_complete(&png(256, 256)));
        for (width, height) in [(20000, 20000), (256, 20000), (20000, 256), (0, 256), (u32::MAX, 1)] {
            assert!(!is_complete(&png(width, height)), "{width} x {height}");
        }
        assert!(!is_complete(&png(256, 256)[..20]));
        let mut giant = bitmap(48, 0);
        giant[4..8].copy_from_slice(&20000u32.to_le_bytes());
        assert!(!is_complete(&giant));
    }

    /// A program with one icon of three sizes: 16, 48 and 256.
    fn program() -> Vec<u8> {
        const BASE: u32 = 0x5000;
        let mut part = vec![0u8; 0x200];
        let list = |part: &mut Vec<u8>, at: usize, entries: &[(u32, u32)]| {
            put(part, at + 14, &(entries.len() as u16).to_le_bytes());
            for (n, (id, to)) in entries.iter().enumerate() {
                put(part, at + 16 + n * 8, &id.to_le_bytes());
                put(part, at + 20 + n * 8, &to.to_le_bytes());
            }
        };
        const LIST: u32 = 1 << 31;
        list(&mut part, 0, &[(3, LIST | 0x20), (14, LIST | 0x50)]);
        list(&mut part, 0x20, &[(1, LIST | 0x80), (2, LIST | 0xA0), (3, LIST | 0xC0)]);
        list(&mut part, 0x50, &[(7, LIST | 0xE0)]);
        let mut group = vec![0, 0, 1, 0, 3, 0];
        for (id, width) in [(1u8, 16u8), (2, 48), (3, 0)] {
            group.extend([width, width, 0, 0, 1, 0, 32, 0, 0, 0, 0, 0, id, 0]);
        }
        for (at, entry, content) in [(0x80, 0x100, bitmap(16, 1)), (0xA0, 0x110, bitmap(48, 2)), (0xC0, 0x120, png(256, 256)), (0xE0, 0x130, group)] {
            list(&mut part, at, &[(1033, entry)]);
            let place = part.len() as u32;
            put(&mut part, entry as usize, &(BASE + place).to_le_bytes());
            put(&mut part, entry as usize + 4, &(content.len() as u32).to_le_bytes());
            part.extend(content);
        }
        let mut file = vec![0u8; 0x400];
        put(&mut file, 0, b"MZ");
        put(&mut file, 0x3C, &[0x80]);
        put(&mut file, 0x80, b"PE\0\0\x64\x86\x01\0");
        put(&mut file, 0x80 + 20, &240u16.to_le_bytes());
        put(&mut file, 0x98, &0x20Bu16.to_le_bytes());
        put(&mut file, 0x98 + 112 + 16, &BASE.to_le_bytes());
        let section = 0x98 + 240;
        put(&mut file, section + 12, &BASE.to_le_bytes());
        put(&mut file, section + 16, &(part.len() as u32).to_le_bytes());
        put(&mut file, section + 20, &0x400u32.to_le_bytes());
        file.extend(part);
        file
    }

    fn with_file<T>(name: &str, content: &[u8], look: impl FnOnce(&Path) -> T) -> T {
        let path = std::env::temp_dir().join(format!("picture-{}-{name}", std::process::id()));
        std::fs::write(&path, content).unwrap();
        let answer = look(&path);
        std::fs::remove_file(&path).unwrap();
        answer
    }

    #[test]
    fn the_best_size_is_chosen() {
        with_file("whole", &program(), |path| {
            assert_eq!(picture(path, 48), Some(bitmap(48, 2)));
            assert_eq!(picture(path, 32), Some(bitmap(48, 2)));
            assert_eq!(picture(path, 16), Some(bitmap(16, 1)));
            assert!(picture(path, 64).unwrap().starts_with(b"\x89PNG"));
        });
    }

    #[test]
    fn a_damaged_picture_is_passed_over() {
        let mut file = program();
        let place = file.windows(8).position(|bytes| bytes == [40, 0, 0, 0, 48, 0, 0, 0]).unwrap();
        file[place + 16] = 1; // packed in a way that the desktop does not read
        with_file("damaged", &file, |path| assert!(picture(path, 48).unwrap().starts_with(b"\x89PNG")));
    }

    #[test]
    fn a_program_that_is_cut_off_has_no_picture() {
        let whole = program();
        assert!(!is_cut_off(&whole, whole.len() as u64));
        assert!(is_cut_off(&whole, whole.len() as u64 - 1));
        for length in (0..whole.len()).step_by(97) {
            assert_eq!(with_file("part", &whole[..length], |path| picture(path, 48)), None, "{length}");
        }
    }

    #[test]
    fn no_damage_brings_the_desktop_down() {
        let whole = program();
        let part = &whole[0x400..];
        // Every byte of the lists, each with several wrong values.
        for at in 0..0x200 {
            for wrong in [0, 1, 0x7F, 0x80, 0xFF] {
                let mut damaged = part.to_vec();
                damaged[at] = wrong;
                for root in [0, 1, damaged.len() - 1, usize::MAX] {
                    find(&Resources { data: &damaged, root, address: 0x5000 }, 48);
                }
            }
        }
        for at in 0..0x200 {
            for wrong in [0, 1, 0x7F, 0x80, 0xFF] {
                let mut damaged = whole[..0x400].to_vec();
                damaged[at] = wrong;
                layout(&damaged);
                is_cut_off(&damaged, 5000);
            }
        }
        let mut short = bitmap(48, 2);
        assert!(is_complete(&short));
        short.pop();
        assert!(!is_complete(&short));
        assert!(!is_complete(b""));
    }
}
