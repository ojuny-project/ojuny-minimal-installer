# Limits

- `x86_64-linux` only.
- Two ISOs: the online installer and the discovery installer. The discovery
  image runs `nix-cache-discovery` and uses the local daemon as its only
  substituter. It needs a reachable LAN cache peer that holds the template
  closures; without one it falls back to `cache.nixos.org` like the online
  image. There is no offline closure, no persistent image and no unattended
  product variant. `nixos/test.nix` and `nixos/tui-test.nix` are test fixtures,
  not supported images.
- Build parallelism is capped from available memory: one Nix job, with one, two
  or four cores depending on RAM. The online image keeps building instead of
  being OOM-killed. A template with large source builds takes a long time on a
  low-memory machine; the discovery image avoids the builds when a cache peer
  has the closures.
- Erase-disk and free-space installs only. The installer never shrinks a
  filesystem and never resizes NTFS. Shrink a Windows partition in Windows Disk
  Management before installing alongside it.
- The installer always creates its own 4 GiB ESP. It never reuses a Windows ESP
  and never writes an entry next to `EFI/Microsoft`.
- LUKS2 encrypts the root partition. Swap is not encrypted and hibernate is not
  wired, so `swap = suspend` gives a swap partition without resume.
- The optional `/home` drive is a single whole disk or a single existing
  partition. Reformat mode always writes one GPT partition and formats it as
  ext4, btrfs, xfs or f2fs; `Encrypt home` optionally wraps it in LUKS2.
  Existing mode never formats and opens a `crypto_LUKS` partition when the home
  passphrase is supplied. vfat, NTFS and other filesystems are refused because
  they cannot carry POSIX ownership.
- When root is also LUKS2, home reformat encryption reuses the root passphrase
  instead of asking for a second one. Existing home LUKS with empty
  `home_passphrase` tries the root passphrase; if a different home passphrase is
  supplied, the installer opens with it and adds the root passphrase as an extra
  key. Adding that key uses a temporary mode-0600 file deleted immediately.
- Home LUKS uses the `crypthome` mapper and asks for the passphrase at boot.
  There is no persistent home key file and no home key file on the unencrypted
  ESP. Passphrases are passed on standard input to `cryptsetup`, or written only
  to the temporary root-key file while adding a key, and never appear in logs
  or reports.
- An external `/home` is mounted before `nixos-generate-config`, so the
  installed hardware module records it. Btrfs root still creates `@home`; the
  external home mounts over it and the unused subvolume is harmless. There is
  no home RAID and no multi-device btrfs.
- BIOS with encrypted root writes a key file to the unencrypted ESP so GRUB can
  open the root device without a typed passphrase. This matches the reference
  attended installer.
- No LVM, no RAID, no ZFS, no secure boot key enrollment, no Wi-Fi
  configuration.
- No nixos-hardware profile detection. A template that ships
  `system-hardware-quirks` keeps whatever it ships; the installer does not
  write one.
- A template URL selects the module source. It does not bring a prepared
  account or host registration. The account values on the System screen apply
  to every install, and the installer writes the configuration, users, host,
  hardware, bootloader and imports modules either way.
- Progress is phase based plus a count of store activity lines. It is not the
  item-completion counter of the Calamares installer.
- Serial operation follows `/dev/console`. Boot the ISO with `console=ttyS0` on
  a headless machine. The live image disables automatic getties
  (`systemd.getty_auto=0`), so the installer owns the console; leaving it starts
  a shell there. The `Serial console` option adds `console=tty0 console=ttyS0`
  to the installed system, which starts a getty on ttyS0.
- The live image silences kernel printk and systemd status output on the
  console (`quiet`, `loglevel=0`, `systemd.show_status=0`) so nothing draws
  over the installer. The installer's own stdout and stderr still appear; unit
  diagnostics remain in the journal.
