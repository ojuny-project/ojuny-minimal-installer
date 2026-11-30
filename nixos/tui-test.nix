{
  lib,
  ...
}:
{
  # Test fixture: the attended installer with the console on ttyS0, so a
  # headless QEMU run can read the screens. It is not a product variant.
  boot.kernelParams = lib.mkForce [
    "console=tty0"
    "console=ttyS0"
    "quiet"
    "loglevel=0"
    "systemd.show_status=0"
    "systemd.getty_auto=0"
  ];

  image.baseName = lib.mkOverride 60 "ojuny-minimal-installer-tui-test";
}
