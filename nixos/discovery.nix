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
    fallbackSubstituters = [
      "https://cache.nixos.org"
      "https://nix-cache.duxlabs.dev"
    ];
  };

  environment.etc."ojuny/discovery".text = "";

  # The daemon holds requests while no cache source is reachable, so the live
  # Nix waits through a short network drop instead of falling back to a build.
  nix.settings = {
    connect-timeout = 30;
    download-attempts = 10;
    stalled-download-timeout = 600;
    trusted-substituters = [
      "https://cache.nixos.org"
      "https://nix-cache.duxlabs.dev"
    ];
    trusted-public-keys = [
      "cache.nixos.org-1:6NCHdD59X431o0gWypbMrAURkbJ16ZPMQFGspcDShjY="
      "dux-1:lrBykuzHKu9F6WsCbK83C9/uOrfqUY1kflRZtrUcMF0="
    ];
  };

  isoImage.edition = lib.mkOverride 40 "minimal-discovery";
  isoImage.volumeID = lib.mkOverride 40 "OJUNY_MINIMAL_DISCOVERY";
  image.baseName = lib.mkOverride 40 "ojuny-minimal-discovery";
}
