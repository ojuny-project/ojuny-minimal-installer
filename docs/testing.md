# Testing

## Static checks

```sh
nix flake check
```

| Check | What it proves |
| --- | --- |
| `format` | Every Nix file is `nixfmt` clean |
| `python` | Every installer module parses |
| `installer-help` | The `ojuny-install` wrapper starts and imports every module |
| `fixed-paths` | No template-relative path outside `flake_structure.py` |
| `live-paths` | No installer module execs a fixed `/bin` or `/usr/bin` path |
| `tui-wiring` | `run_ui` hands `tui.App` to every screen and reaches the shell fallback |
| `tui-controls` | Text fields, lists, checkboxes, buttons and error focus work on a fake terminal |
| `template-args` | A URL prepares its clone in place; the embedded template copies from the live input |
| `flake-structure` | The vendored contract parser matches the template input |
| `layout-plan` | The sector planner handles both modes, both firmwares, every swap choice and 4k sectors |
| `disk-candidates` | Existing partitions are valid targets; mounted, small, USB, removable and live disks are skipped |
| `build-limits` | Build parallelism is capped from RAM and CPU count and passed to `nixos-install` |
| `settings` | Validation and JSON round-trip, including the home mode and devices |
| `home` | Plain and LUKS reformat/existing sequences, root-shared passphrases, root key addition, normalization, open/close ordering and the report |
| `iso-size` | The online ISO stays under 1.6 GB and prints its size |
| `discovery-iso-size` | The discovery ISO stays under 1.6 GB and prints its size |
| `discovery-config` | The discovery ISO enables the cache service and uses it as the only substituter |

## Preflight without installing

```sh
nix run .#install -- --check
```

Prints the model, firmware, memory, CPU count, network state, eligible disks and
every skipped disk with its reason.

## Scripted install in QEMU

```sh
scripts/qemu-test.sh
```

The script builds `packages.ojuny-minimal-iso-test`, creates a 40 GiB qcow2
disk, installs with the fixture settings (embedded template, `/dev/vda`, ext4,
no swap, no encryption, power off), then boots the installed disk with the same
OVMF NVRAM and waits for a login prompt.

Set `HOME_MODE=reformat` or `HOME_MODE=existing` to exercise the second-drive
step. `HOME_MODES="none reformat existing"` runs all three cases. A reformat case
attaches a blank `/dev/vdb`; an existing case attaches a prepared ext4
`/dev/vdb1`. Set `HOME_ENCRYPT=1` for an encrypted reformat; the fixture
passphrase is `ojuny-home-test`. The matching fixtures are
`packages.ojuny-minimal-iso-test-home-reformat` and
`packages.ojuny-minimal-iso-test-home-existing`, plus their `-luks` variants.
The `-root-luks` fixtures set an encrypted root with the shared passphrase
`ojuny-root-test` and no separate home passphrase.

The script then checks that the installed fstab mounts `/home` from the second
disk, that existing mode keeps the original filesystem UUID, and that
`/home/user` is owned by `1000:100`. The encrypted variants expect a LUKS2 home
partition and stop at the boot passphrase prompt; the inner UUID and ownership
are checked by the unit tests, not by mounting the encrypted image on the host.
Prepare any existing LUKS image with the fixture passphrase `ojuny-home-test`
and pass its path as `HOME_LUKS_IMAGE`. Preparing a LUKS existing image uses
`cryptsetup luksFormat`/`open` on the script host, so run those cases only on a
host where that is acceptable.

Set `ISO=/path/to.iso` to reuse a built image for one mode, `INSTALL_TIMEOUT` and
`BOOT_TIMEOUT` to change the limits.

## Attended UI smoke test in QEMU

```sh
scripts/qemu-tui-test.sh
```

The script builds `packages.ojuny-minimal-iso-tui-test`, which is the regular
ISO with `console=ttyS0` added and the installer service unchanged. It boots
the fixture headless with a target disk and a blank second home disk, waits for
the Welcome screen on the serial log, then waits `TUI_QUIET_SECONDS` and fails if
the log grew. The quiet window proves that kernel and systemd output no longer
draw over the installer. Set `TUI_WITH_HOME=0` to boot without the second disk.

Set `ISO=/path/to.iso` to reuse a built image, `TUI_TIMEOUT` and
`TUI_QUIET_SECONDS` to change the limits.

## Attended checklist

1. Build `nixosConfigurations.ojuny-minimal-iso` or `packages.ojuny-minimal-iso`.
2. Boot the ISO on the target machine, preferably over serial with
   `console=ttyS0`.
3. Walk the screens and confirm each value survives to the Summary.
4. Install with erase mode, ext4, no swap, no encryption, reboot.
5. Confirm the installed system reaches a login and the chosen password works.
6. Attach a second blank disk and repeat with `Home drive = reformat`, ext4.
   Confirm `findmnt /home` names the second disk and the Summary showed it.
7. Repeat with `Home drive = reformat`, `Encrypt home = yes`, and a passphrase.
   Confirm `findmnt /home` names `/dev/mapper/crypthome`, the installed system
   asks for the passphrase at boot, and `lsblk -f` shows `crypto_LUKS` on the
   home partition.
8. Prepare an ext4 partition on a second disk, repeat with
   `Home drive = existing`, and confirm the filesystem is not reformatted and
   no passphrase is requested.
9. Prepare a LUKS2 partition with an inner ext4 filesystem, repeat with
   `Home drive = existing`, and confirm the passphrase opens `crypthome` and the
   existing filesystem is mounted without formatting.
10. Confirm the primary directory is `/home/<user>`, mode `0700`, owner
    `1000:100`, even when the existing filesystem held one differently named
    directory.
11. Enable `Encrypt root`, then repeat `Home drive = reformat` with
    `Encrypt home = yes` and leave `Home passphrase` empty. Confirm the Disk
    screen says the root passphrase is used and the installed system unlocks
    both root and home with the same passphrase.
12. With encrypted root and an existing LUKS home created with a different
    passphrase, supply that home passphrase on the Disk screen. Confirm the
    install opens it and adds the root passphrase as an additional key.
13. Repeat with BIOS firmware.
14. Install a second template by URL to prove template neutrality.
15. Confirm `~/repos/nix-flake` is a git repository with one commit.
16. Confirm `~/ojuny-install.log` and `~/install-report.json` exist, and that
    the report records `home_encrypt`, `home_key_source`,
    `home_root_key_added`, `home_mapper`, `home_parent_uuid` and `home_uuid`
    without either passphrase.
