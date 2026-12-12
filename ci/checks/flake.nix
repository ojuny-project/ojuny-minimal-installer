{
  description = "ojuny-minimal-installer checks CI target";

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
          light =
            lib.filterAttrs
              (
                name: _:
                !(builtins.elem name [
                  "default"
                  "discovery-iso-size"
                  "iso-size"
                ])
              )
              target.checks.${system};
          checks =
            light
            // import (target.outPath + "/tests/light-nix") {
              inherit pkgs lib nixpkgs system;
              self = target;
              inputs = target.inputs;
              iso = target.nixosConfigurations.ojuny-minimal-iso;
              discoveryIso = target.nixosConfigurations.ojuny-minimal-iso-discovery;
              testIso = mkFixture "test.nix";
              tuiTestIso = mkFixture "tui-test.nix";
              installer = target.packages.${system}.ojuny-install;
            };
        in
        pkgs.linkFarm "ojuny-minimal-installer-checks-full-${system}" (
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
