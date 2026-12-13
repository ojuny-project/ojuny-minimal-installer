{
  lib,
  pkgs,
  inputs,
  ...
}:

let
  installer = pkgs.callPackage ../installer { };
  template = inputs.ojuny-minimal-template;
  templateSystem = template.nixosConfigurations.ojuny.config.system.build;

  settings = {
    locale = "en_US.UTF-8";
    keymap = "us";
    timezone = "UTC";
    hostname = "ojuny";
    username = "user";
    fullname = "Test User";
    password = "ojuny-test";
    shell = "bash";
    firmware = "efi";
    disk = "/dev/vda";
    disk_mode = "erase";
    filesystem = "ext4";
    swap = "none";
    encrypt = false;
    serial_console = true;
    clone_relative = "repos/nix-flake";
    final_action = "poweroff";
  };
in
{
  # Test fixture: an ISO that installs without screens. It is not a product
  # variant; scripts/qemu-test.sh builds it to prove the engine works.
  environment.etc."ojuny/settings.json".text = builtins.toJSON settings;

  boot.kernelParams = lib.mkForce [
    "console=ttyS0"
    "quiet"
    "loglevel=0"
    "systemd.show_status=0"
    "systemd.getty_auto=0"
  ];

  image.baseName = lib.mkOverride 60 "ojuny-minimal-installer-test";

  systemd.services.ojuny-minimal-install.serviceConfig.ExecStart = lib.mkForce (
    "${installer}/bin/ojuny-install --settings /etc/ojuny/settings.json --yes"
  );

  # Test fixture: the build sandbox has no network, so the ISO carries the
  # template system and every flake input. nixos-install then rebuilds only
  # the generated configuration instead of downloading the closure.
  isoImage.storeContents = [
    inputs.nixpkgs.outPath
    template.outPath
    template.inputs.flake-parts.outPath
    template.inputs.import-tree.outPath
    template.inputs.flake-parts.inputs.nixpkgs-lib.outPath
    templateSystem.toplevel
    pkgs.cpio
    pkgs.gzip
    pkgs.kmod
    pkgs.makeInitrdNGTool
    pkgs.xz
    pkgs.zstd
  ];

  nix.settings.substituters = lib.mkForce [ ];

  # Test fixture: the engine checks that its cache endpoint accepts a TCP
  # connection. A loopback listener answers that check without a network.
  networking.extraHosts = "127.0.0.1 cache.nixos.org";

  systemd.sockets.ojuny-test-network-check = {
    wantedBy = [ "sockets.target" ];
    listenStreams = [ "127.0.0.1:443" ];
    socketConfig.Accept = true;
  };

  systemd.services."ojuny-test-network-check@" = {
    serviceConfig.ExecStart = "${pkgs.coreutils}/bin/true";
  };
}
