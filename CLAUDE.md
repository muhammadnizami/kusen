# Kusen: notes for Claude Code

Kusen is a Linux + Wine operating system that runs Windows programs. The three repositories sit next to each other: `kusen` (code), `kusen-docs` (plans, specifications, evidence) and `kusen-skills`.

## Start here

1. Read `../kusen-docs/STATUS.md`: what is done, what is next, what waits for the owner.
2. Read the FSD chapter of the item you are working on, in `../kusen-docs/fsd/`.
3. Work on one item at a time, on its own branch.

## Rules that never bend

- Write code only from the FSD chapter, Microsoft's public documentation and recorded test results. Never use leaked, decompiled or disassembled Microsoft code. Never copy code from Wine or ReactOS into MIT-licensed folders.
- No Microsoft files, program binaries or fonts in any repository.
- The repositories are public. Commit with the GitHub no-reply address already set in each clone, and never publish personal details or screenshots of the owner's PC.
- Real Windows is the answer key. When Kusen and Windows differ, Kusen is wrong, even if the documentation agrees with Kusen.
- Debian's signed kernel stays unchanged.
- The product name comes from `branding/branding.json`. Do not hard-code it in programs.

## Done means

The FSD section, tests, code and documentation are finished, the tests give the same result on Windows and Kusen, and a separate QA session that did not write the code has passed it.

## Commands

- Check before pushing: `python tools/guard.py` (the staged files and the history of the branch)
- Test the tools: `cd tools && python -m unittest`
- Compare Windows and Kusen: push the branch. GitHub runs the probe on Windows and in the virtual machine, and the `comparison` artifact of the run holds the report and the complete output of both systems.
- The same on a Debian 13 machine, as root: `image/build.sh build/image`, then `tools/run_vm.py`, then `tools/compare.py`. Each explains its options with `--help`.

## Adding a case to the probe

1. Add it in `tests/conformance/src/cases.rs`, and explain it in `cases.json`.
2. Push, and read what Windows did. Do not guess.
3. If Kusen differs, open a work item and list the case in `known-differences.json` with both answers, the reason and a link to the work item.
