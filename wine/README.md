# Our own Wine

`build.sh` takes the source of one Wine release, adds the patches and builds it for 64-bit and 32-bit programs. [FSD 005](https://github.com/muhammadnizami/kusen-docs/blob/main/fsd/005-kernel-and-wine.md) says what it must do.

| File | Purpose |
|---|---|
| `release` | The version and its checksum |
| `packages.txt` | The Debian packages that the build needs |
| `patches/` | Our changes, in the order of their numbers |

## Adding a patch

1. Record what Windows does first, as a case of the probe.
2. Change the Wine source and save the difference as `patches/NUMBER-what-it-does.patch`. Its first lines say what it changes, for which work item, and which test shows it.
3. Push. A patch has to fit exactly, so a new Wine release may need a new version of it.

## Licence

The patches change Wine, so they have Wine's licence, [LGPL 2.1 or later](patches/LICENSE). Everything else here is MIT, like the rest of the repository.

Wine does not accept code written by an AI. Please do not send these patches to Wine.
