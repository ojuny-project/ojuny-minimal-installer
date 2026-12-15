# ojuny-minimal-installer

The reference terminal installer for Ojuny templates. It boots a console-only
Ojuny live ISO, installs any template that follows the Ojuny module contract,
and leaves an installed system that boots and runs.

It is the companion to
[ojuny-minimal-template](https://github.com/ojuny-project/ojuny-minimal-template)
and the terminal counterpart of
[ojuny-installer](https://github.com/ojuny-project/ojuny-installer), which is
the Calamares path. This repository has an online ISO and a discovery ISO, no
desktop environment and no offline variant.

> Status: the ISO builds at 1.39 GiB, `nix flake check` passes and the engine is
> covered by the layout and settings checks. No hardware install has been
> completed. Applies to commit at the time of writing, 2026-11-12.

## Requirements

- `x86_64-linux` with Nix and flakes enabled.
- 3.5 GB RAM, a 30 GB target disk and a wired network.
- An 8 GB USB key for the ISO.

The RAM minimum covers the installer and the minimal template. A template with
large source builds needs much more time, not more parallelism: the online ISO
caps builds from available RAM so the install runs slowly instead of being
OOM-killed.

## Build

```sh
nix build .#ojuny-minimal-iso              # the online live ISO
nix build .#ojuny-minimal-iso-discovery    # the LAN cache discovery ISO
nix run .#install                          # the installer on an existing NixOS system
nix develop                                # python3, qemu, OVMF, formatters
```

Images land in `result/iso/*.iso`.

## Install

Boot the ISO. The installer starts on the console; use `console=ttyS0` on a
headless machine. With no repository URL it installs the
`ojuny-minimal-template` that is embedded in the ISO. Enter a repository URL to
install a fork instead.

The screens are Welcome, Template, Git origin, System, Disk, Summary, Progress
and Finished. See [docs/screen-flow.md](docs/screen-flow.md) for the key map
and every field.

The discovery ISO runs `nix-cache-discovery` and sends every substitution
through the local daemon. It discovers cache peers on the LAN and falls back to
`cache.nixos.org`. The online ISO keeps building under a memory-based cap; the
discovery ISO avoids the builds when a peer holds the closures. Without a
reachable peer it behaves like the online ISO.

The cap is one Nix job with one, two or four cores depending on installed RAM,
so a template with large source-built options can take a long time but is not
OOM-killed.

The installed configuration is written to `/home/<user>/repos/nix-flake`,
committed to git, with an optional origin. `~/ojuny-install.log` and
`~/install-report.json` are copied into the installed system.

## A second drive for /home

The Disk screen has an optional `Home drive` row:

- `none` keeps `/home` on the root filesystem. This is the default.
- `reformat` destroys a whole disk, writes one GPT partition and formats it as
  ext4, btrfs, xfs or f2fs. `Encrypt home` optionally wraps that partition in
  LUKS2. With plain root it requires a home passphrase of at least 8 characters;
  with encrypted root it uses the root passphrase so one key unlocks both.
- `existing` mounts an existing ext4, btrfs, xfs or f2fs partition without
  formatting it. A `crypto_LUKS` partition is detected and opened with the
  supplied home passphrase; plain partitions need no passphrase. With encrypted
  root, an empty home passphrase uses the root passphrase, and a different home
  passphrase opens the partition and then adds the root passphrase as an extra
  key.

The target disk, the live medium, mounted devices, the ESP and removable or USB
disks are refused. The home device is mounted at `/mnt/home` before hardware
generation, so the installed hardware module records it, and the primary user
directory is normalized to `/home/<user>` with mode `0700` and owner `1000:100`.
An existing `/home` with several top-level directories and no matching username
stops with a named error. Home LUKS uses the `crypthome` mapper and asks for a
passphrase at boot; it does not install a persistent key file. Adding the root
key to an existing home uses a temporary mode-0600 file that is deleted
immediately, and passphrases are never logged or reported.

## What the installer writes

Only the generated modules the contract defines: system configuration, users,
host registration, hardware, bootloader, host imports and the facter report.
Hand-written template pages are never edited. See
[docs/install-engine.md](docs/install-engine.md).

## Limits

`x86_64-linux` only, online only, erase or free-space installs, no NTFS resize,
no filesystem shrink, LUKS2 root and optional home encryption, one optional
home disk or partition, no swap encryption, no secure boot enrollment, no
Wi-Fi. Read
[docs/limits.md](docs/limits.md) before reporting a missing feature.

## Documentation

- [Screen flow](docs/screen-flow.md)
- [Install engine](docs/install-engine.md)
- [Disk layout](docs/disk-layout.md)
- [Limits](docs/limits.md)
- [Testing](docs/testing.md)
- [Scope](DRAFT.md)

## Contributing

Report issues on GitHub. A patch includes the change, a passing
`nix flake check`, and a matching documentation update.

## License

GPL-3.0. See [LICENSE](LICENSE).
