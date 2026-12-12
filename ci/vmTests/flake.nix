{
  description = "ojuny-minimal-installer vmTests CI target";

  inputs.target.url = "path:../..";
  inputs.nixpkgs.follows = "target/nixpkgs";

  outputs =
    { self, target, nixpkgs }:
    let
      systems = [ "x86_64-linux" ];

      mkFull =
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          lib = pkgs.lib;
          mkFixture =
            module:
            nixpkgs.lib.nixosSystem {
              inherit system;
              specialArgs = { inputs = target.inputs; };
              modules = [
                (target.outPath + "/nixos/iso.nix")
                (target.outPath + "/nixos/${module}")
              ];
            };
          heavy = import (target.outPath + "/tests/heavy-checks.nix") {
            inherit pkgs;
            iso = target.nixosConfigurations.ojuny-minimal-iso;
            testIso = mkFixture "test.nix";
            tuiTestIso = mkFixture "tui-test.nix";
          };
          checks = lib.filterAttrs (
            name: _:
            builtins.elem name [
              "installed-disk"
              "iso-boot-console"
              "tui-script-smoke"
              "tui-serial"
            ]
          ) heavy;
        in
        pkgs.linkFarm "ojuny-minimal-installer-vmTests-full-${system}" (
          lib.mapAttrsToList (name: check: { inherit name; path = check; }) checks
        );
    in
    {
      hydraJobs = builtins.listToAttrs (
        map (system: {
          name = system;
          value = { full = mkFull system; };
        }) systems
      );
    };
}
