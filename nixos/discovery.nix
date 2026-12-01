{
  inputs,
  lib,
  ...
}:
{
  imports = [ inputs.nix-cache-discovery.nixosModules.default ];

  services.nix-cache-discovery = {
    enable = true;
    exclusive = true;
    port = 5055;
    discovery.auto = true;
    discovery.interval = 60;
    discovery.timeout = 2000;
    proxy.wait = 240;
  };

  environment.etc."ojuny/discovery".text = "";

  # The daemon holds requests while no cache source is reachable, so the live
  # Nix waits through a short network drop instead of falling back to a build.
  nix.settings = {
    connect-timeout = 30;
    download-attempts = 10;
    stalled-download-timeout = 600;
  };

  isoImage.edition = lib.mkOverride 60 "minimal-discovery";
  isoImage.volumeID = lib.mkOverride 60 "OJUNY_MINIMAL_DISCOVERY";
  image.baseName = lib.mkOverride 60 "ojuny-minimal-discovery";
}
