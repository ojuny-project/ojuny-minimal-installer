{
  writeShellApplication,
  python3,
  ncurses,
  bashInteractive,
  btrfs-progs,
  cryptsetup,
  curl,
  dosfstools,
  e2fsprogs,
  efibootmgr,
  f2fs-tools,
  gptfdisk,
  git,
  lib,
  mkpasswd,
  nix,
  nixos-facter,
  nixos-install-tools,
  openssh,
  parted,
  tzdata,
  util-linux,
  xfsprogs,
}:

writeShellApplication {
  name = "ojuny-install";

  runtimeInputs = [
    bashInteractive
    btrfs-progs
    cryptsetup
    curl
    dosfstools
    e2fsprogs
    efibootmgr
    f2fs-tools
    gptfdisk
    git
    mkpasswd
    nix
    nixos-facter
    nixos-install-tools
    openssh
    parted
    python3
    tzdata
    util-linux
    xfsprogs
  ];

  text = ''
    export PYTHONPATH=${./.}''${PYTHONPATH:+:$PYTHONPATH}
    export TERMINFO_DIRS=${ncurses}/share/terminfo''${TERMINFO_DIRS:+:$TERMINFO_DIRS}
    export TZDIR=${tzdata}/share/zoneinfo
    exec ${lib.getExe python3} -m oj_installer "$@"
  '';
}
