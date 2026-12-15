{
  lib,
  pkgs,
  inputs,
  ...
}@args:

let
  installer = pkgs.callPackage ../installer { };
  home = args.home or null;
  root = args.root or null;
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
    home_mode = "none";
    home_disk = "";
    home_partition = "";
    home_filesystem = "ext4";
    home_encrypt = false;
    home_passphrase = "";
    swap = "none";
    encrypt = false;
    serial_console = true;
    clone_relative = "repos/nix-flake";
    final_action = "poweroff";
  }
  // (
    if root == null then
      { }
    else
      {
        encrypt = root.encrypt or false;
        passphrase = root.passphrase or "";
      }
  )
  // (
    if home == null then
      { }
    else
      {
        home_mode = home.mode or "none";
        home_disk = home.disk or "";
        home_partition = home.partition or "";
        home_filesystem = home.filesystem or "ext4";
        home_encrypt = home.encrypt or false;
        home_passphrase = home.passphrase or "";
      }
  );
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
    templateSystem.toplevel
    template.apps.${pkgs.stdenv.hostPlatform.system}.prepare-repo.program
    template.apps.${pkgs.stdenv.hostPlatform.system}.regenerate-hardware.program
    pkgs.cpio
    pkgs.gzip
    pkgs.kmod
    pkgs.makeInitrdNGTool
    pkgs.xz
    pkgs.zstd
  ]
  ++ lib.mapAttrsToList (_: input: input.outPath) template.inputs;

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
