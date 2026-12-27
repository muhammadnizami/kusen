# Kusen

A free operating system that runs Windows programs. It combines the Linux kernel, [Wine](https://www.winehq.org/) and a Windows-style desktop of its own. *Kusen* is Indonesian for "window frame".

**Status: milestone 1. The system starts to its own desktop in a virtual machine. There is nothing to install yet.**

| Where | What |
|---|---|
| [kusen-docs](https://github.com/muhammadnizami/kusen-docs) | Plans, specifications, decisions and test reports |
| [kusen-skills](https://github.com/muhammadnizami/kusen-skills) | Claude Code skills used to build Kusen |
| [Issues](https://github.com/muhammadnizami/kusen/issues) | Work items for all three repositories |

## In this repository

| Folder | Purpose |
|---|---|
| `branding/` | The name and web address, in one file, so a fork can rename the system with one edit. The places for a logo and a short description are not used yet |
| `desktop/` | The desktop, an ordinary Windows program written in Rust |
| `image/` | Builds the system image, for now only a test image |
| `tests/conformance/` | The probe, a program that reports how Windows functions behave |
| `tests/desktop/` | Steps that use the desktop with the mouse and the keyboard, and check what happens |
| `wine/` | Builds our own Wine: one release and our patches |
| `tools/` | Scripts that check, build and test |
| `.githooks/` | Runs the safety check before each push |

After cloning, turn on the safety check once:

```
git config core.hooksPath "$(pwd)/.githooks"
```

It reads every version of every file in a push and stops the usual kinds of passwords and keys, personal email addresses, names of user folders, Microsoft files, programs, fonts, archives and disk images. [FSD 003](https://github.com/muhammadnizami/kusen-docs/blob/main/fsd/003-safety-check.md) lists them. The same check runs on GitHub. No tool recognises every password, so also look at what you push. If it stops something harmless, add the code it shows to `guard-accepted.json`, with the reason, and commit that file.

## Ground rules

- No Microsoft files, and no code copied from Windows or taken from disassembling it. The [full rules](https://github.com/muhammadnizami/kusen-docs/blob/main/docs/05-ground-rules.md) apply to every contribution.
- Most of the code here is written by an AI, Claude, directed by a person. Wine does not accept AI-written code, so please do not send code from this repository to Wine.

## Licence

[MIT](LICENSE): use it, change it, rename it, sell it. Our changes to Wine in `wine/patches/` have [Wine's licence](wine/patches/LICENSE), LGPL 2.1 or later. Linux, Wine and other bundled software keep their own licences.

Kusen is not affiliated with or endorsed by Microsoft. Windows is a trademark of the Microsoft group of companies.
