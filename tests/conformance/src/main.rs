//! The probe calls Windows API functions and prints what happened, one line
//! per case: `group.case = value`.
//!
//! It never says pass or fail. `tools/compare.py` does that, by comparing a run
//! on real Windows with a run on our system. Specification: FSD 001 in kusen-docs.
//!
//! Usage: probe.exe [RESULTS-FILE]

mod api;
mod cases;
mod desktop;

use std::fs::File;
use std::io::{self, Write};

/// Keeps an answer on one line and makes invisible characters visible.
fn one_line(value: &str) -> String {
    let show = |c: char| if c.is_control() { format!("<U+{:04X}>", c as u32) } else { c.to_string() };
    value.chars().map(show).collect()
}

#[test]
fn a_line_break_does_not_look_like_part_of_a_path() {
    assert_eq!(one_line("C:\\new\n\u{85}é"), "C:\\new<U+000A><U+0085>é");
}

fn main() -> io::Result<()> {
    // One case starts the probe again to act as other programs.
    match std::env::args().nth(1).as_deref() {
        Some("--start-another") => return desktop::start_another(),
        Some("--wait") => {
            std::thread::sleep(std::time::Duration::from_secs(30));
            return Ok(());
        }
        _ => {}
    }
    let mut out: Box<dyn Write> = match std::env::args_os().nth(1) {
        Some(path) => Box::new(File::create(path)?),
        None => Box::new(io::stdout()),
    };
    writeln!(out, "# version = {}", cases::windows_version())?;
    cases::run_all(&mut |id, value| {
        // Each line is written at once, so a crash cannot hide the cases before it.
        writeln!(out, "{id} = {}", one_line(&value))
            .and_then(|()| out.flush())
            .expect("cannot write the results");
    });
    writeln!(out, "# finished")
}
