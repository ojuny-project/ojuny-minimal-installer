# Disk layout

The planner is a pure function in `installer/oj_installer/disk.py`, covered by
`checks.layout-plan`. Partitioning uses `sgdisk`, formatting uses the per-
filesystem tools, and mounting goes through `/mnt`.

## Region

- Erase mode: the whole disk, from sector 2048 to the last usable sector
  (total sectors minus the 34 sectors the backup GPT needs).
- Free mode: the largest unallocated region on the target disk that is at least
  30 GiB. It installs alongside existing systems and never resizes them.

A disk with existing partitions is eligible in both modes. Erase mode wipes
them. Free mode uses only the unallocated region, including on a disk that
already holds a Windows ESP; the installer creates its own ESP and never writes
next to `EFI/Microsoft`. A disk with a mounted partition is skipped until the
partition is unmounted.

## Partitions

| Role | Size | Type | Filesystem |
| --- | --- | --- | --- |
| `bios-boot` | 1 MiB | `EF02` | none |
| `esp` | 4 GiB | `EF00` | vfat, mounted at `/boot` |
| `swap` | none, 4 GiB, or RAM rounded up to GiB | `8200` | swap |
| `root` | remainder, at least 20 GiB | `8300` | ext4, btrfs, xfs or f2fs |

Every partition starts and ends on a 2048-sector boundary. The layout is
checked against the region before anything is written, so a region that can
not hold the fixed partitions plus a 20 GiB root stops with an error instead of
a half-written disk.

## Filesystems

- ext4: `mkfs.ext4 -F`
- btrfs: `mkfs.btrfs -f`, then `@`, `@home` and `@nix` subvolumes mounted at
  `/`, `/home` and `/nix`
- xfs: `mkfs.xfs -f`
- f2fs: `mkfs.f2fs -f`

LUKS2 wraps the root partition when root encryption is enabled. The root mapper
is always `cryptroot`; the passphrase is passed on standard input, never on the
command line.

## Optional home drive

The home step is separate from the root layout. It runs after the root disk is
mounted and before hardware generation.

- `reformat`: the selected whole disk is wiped with `sgdisk --zap-all`, gets one
  GPT partition of type `8300`, and is formatted as ext4, btrfs, xfs or f2fs.
  When `home_encrypt` is true the partition is first formatted as LUKS2 and the
  filesystem is created on `/dev/mapper/crypthome`.
- `existing`: the selected partition is mounted read-write with its detected
  filesystem and is never formatted. A detected `crypto_LUKS` partition is
  opened as `crypthome`; the inner filesystem is detected on the mapper.
- `none`: no second device is used and `/home` stays on the root filesystem.

The target disk, live medium, mounted devices, ESP, removable and USB disks are
refused for reformat. Existing mode refuses the target disk, the ESP, mounted
devices and unsupported filesystems. vfat, NTFS and other filesystems without
POSIX ownership are not accepted. Plain existing partitions do not need a
passphrase; only LUKS existing partitions do.

When root is also LUKS2, home reformat encryption uses the root passphrase for
`luksFormat` and `cryptsetup open` instead of a separate home passphrase. An
existing `crypto_LUKS` home with encrypted root uses `home_passphrase` when it
is set, or the root passphrase when it is empty. If `home_passphrase` differs
from the root passphrase, the installer opens with `home_passphrase` and then
runs `cryptsetup luksAddKey` to add the root passphrase; the root passphrase is
written to a temporary mode-0600 file and deleted immediately afterwards. When
root is plain, existing LUKS still requires `home_passphrase`.

## Mount order

1. root device (or `/dev/mapper/cryptroot`) at `/mnt`
2. `@home` and `@nix` for btrfs
3. the ESP at `/mnt/boot`
4. the optional home device, or `/dev/mapper/crypthome`, at `/mnt/home`

The external home mount covers a btrfs `@home` when both exist. The unused
subvolume is harmless. `nixos-generate-config` then sees exactly the layout that
the hardware module records, including `fileSystems."/home"`. On shutdown the
installer unmounts `/mnt/home` before `cryptsetup close crypthome`; the final
recursive unmount handles the rest of the target tree.
