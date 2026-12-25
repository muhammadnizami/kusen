//! The Kusen probe calls Windows API functions and prints what happened, one
//! line per case: `group.case = value`.
//!
//! It never says pass or fail. `tools/compare.py` does that, by comparing a run
//! on real Windows with a run on Kusen. Specification: FSD 001 in kusen-docs.
//!
//! Usage: probe.exe [RESULTS-FILE]

mod api;
mod cases;

use std::fs::File;
use std::io::{self, Write};

fn main() -> io::Result<()> {
    let mut out: Box<dyn Write> = match std::env::args_os().nth(1) {
        Some(path) => Box::new(File::create(path)?),
        None => Box::new(io::stdout()),
    };
    writeln!(out, "# version = {}", cases::windows_version())?;
    // Each line is written at once, so a crash cannot hide the cases before it.
    cases::run_all(&mut |id, value| {
        writeln!(out, "{id} = {value}")
            .and_then(|()| out.flush())
            .expect("cannot write the results");
    });
    writeln!(out, "# finished")
}
