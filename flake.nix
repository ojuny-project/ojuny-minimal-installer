{
  description = "Ojuny minimal installer - TTY installer ISO for Ojuny templates";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

    flake-parts = {
      url = "github:hercules-ci/flake-parts";
      inputs.nixpkgs-lib.follows = "nixpkgs";
    };

    ojuny-minimal-template = {
      url = "github:ojuny-project/ojuny-minimal-template";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    nix-cache-discovery = {
      url = "github:ojuny-project/nix-cache-discovery";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    inputs@{
      self,
      flake-parts,
      nixpkgs,
      ...
    }:
    let
      system = "x86_64-linux";

      iso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = { inherit inputs; };
        modules = [ ./nixos/iso.nix ];
      };

      testIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = { inherit inputs; };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
        ];
      };

      tuiTestIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = { inherit inputs; };
        modules = [
          ./nixos/iso.nix
          ./nixos/tui-test.nix
        ];
      };

      discoveryIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = { inherit inputs; };
        modules = [
          ./nixos/iso.nix
          ./nixos/discovery.nix
        ];
      };

      hydraPkgs = nixpkgs.legacyPackages.${system};
      hydraLib = nixpkgs.lib;
      hydraPackageNames = builtins.attrNames (
        hydraLib.filterAttrs (_: hydraLib.isDerivation) (self.packages.${system} or { })
      );
      hydraConfigNames = builtins.attrNames (
        hydraLib.filterAttrs (_: config: (config.pkgs.stdenv.hostPlatform.system or null) == system) (
          self.nixosConfigurations or { }
        )
      );
    in
    flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [ system ];

      perSystem =
        { pkgs, ... }:
        let
          installer = pkgs.callPackage ./installer { };
          lib = pkgs.lib;
          python = pkgs.python3;
        in
        {
          packages = {
            ojuny-install = installer;
            ojuny-minimal-iso = iso.config.system.build.isoImage;
            ojuny-minimal-iso-test = testIso.config.system.build.isoImage;
            ojuny-minimal-iso-tui-test = tuiTestIso.config.system.build.isoImage;
            ojuny-minimal-iso-discovery = discoveryIso.config.system.build.isoImage;
          };

          apps.install = {
            type = "app";
            program = "${installer}/bin/ojuny-install";
          };

          apps.ci = {
            type = "app";
            program = "${
              pkgs.writeShellApplication {
                name = "ci";
                runtimeInputs = [ pkgs.nix ];
                text = ''
                  exec nix flake check "$@"
                '';
              }
            }/bin/ci";
          };

          devShells.default = pkgs.mkShell {
            packages = with pkgs; [
              deadnix
              git
              jq
              nix
              nixfmt
              OVMF
              python3
              qemu
              shellcheck
              squashfsTools
              statix
              xorriso
            ];
          };

          checks = {
            # INVENTORY: checks.1.1
            # INVENTORY: checks.1.3
            format =
              pkgs.runCommand "check-format"
                {
                  nativeBuildInputs = [ pkgs.nixfmt ];
                }
                ''
                  cd ${./.}
                  nixfmt --check flake.nix installer/default.nix nixos/*.nix
                  touch $out
                '';

            # INVENTORY: checks.2.1
            # INVENTORY: checks.2.3
            python =
              pkgs.runCommand "check-python"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  for file in ${./installer}/oj_installer/*.py; do
                    ${python}/bin/python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$file"
                  done
                  touch $out
                '';

            # INVENTORY: pkg.1.8
            # INVENTORY: checks.3.1
            # INVENTORY: checks.3.3
            installer-help =
              pkgs.runCommand "check-installer-help"
                {
                  nativeBuildInputs = [ installer ];
                }
                ''
                  ojuny-install --help > $out
                '';

            fixed-paths =
              pkgs.runCommand "check-fixed-paths"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  ${python}/bin/python3 ${./tests/check-fixed-paths.py} --root ${./.}
                  touch $out
                '';

            live-paths =
              pkgs.runCommand "check-live-paths"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  ${python}/bin/python3 ${./tests/check-live-paths.py} --root ${./.}
                  touch $out
                '';

            tui-wiring =
              pkgs.runCommand "check-tui-wiring"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-tui-wiring.py}
                  touch $out
                '';

            tui-controls =
              pkgs.runCommand "check-tui-controls"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-tui-controls.py}
                  touch $out
                '';

            template-args =
              pkgs.runCommand "check-template-args"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-template-args.py}
                  touch $out
                '';

            # INVENTORY: checks.9.1
            flake-structure =
              pkgs.runCommand "check-flake-structure"
                {
                  nativeBuildInputs = [ pkgs.diffutils ];
                }
                ''
                  cmp ${./installer/oj_installer/flake_structure.py} ${inputs.ojuny-minimal-template}/scripts/flake_structure.py
                  touch $out
                '';

            layout-plan =
              pkgs.runCommand "check-layout-plan"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-layout-plan.py}
                  touch $out
                '';

            disk-candidates =
              pkgs.runCommand "check-disk-candidates"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-disk-candidates.py}
                  touch $out
                '';

            build-limits =
              pkgs.runCommand "check-build-limits"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-build-limits.py}
                  touch $out
                '';

            settings =
              pkgs.runCommand "check-settings"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-settings.py}
                  touch $out
                '';

            # INVENTORY: flake.3.2
            # INVENTORY: checks.14.1
            # INVENTORY: checks.14.2
            # INVENTORY: checks.14.4
            iso-size =
              pkgs.runCommand "check-iso-size"
                {
                  nativeBuildInputs = [ pkgs.coreutils ];
                }
                ''
                  size=$(stat -c %s ${iso.config.system.build.isoImage}/iso/*.iso)
                  echo "minimal ISO: $size bytes"
                  test "$size" -le 1600000000 || {
                    echo "minimal ISO exceeds 1.6 GB"
                    exit 1
                  }
                  touch $out
                '';

            # INVENTORY: flake.3.5
            # INVENTORY: checks.15.1
            # INVENTORY: checks.15.2
            discovery-iso-size =
              pkgs.runCommand "check-discovery-iso-size"
                {
                  nativeBuildInputs = [ pkgs.coreutils ];
                }
                ''
                  size=$(stat -c %s ${discoveryIso.config.system.build.isoImage}/iso/*.iso)
                  echo "discovery ISO: $size bytes"
                  test "$size" -le 1600000000 || {
                    echo "discovery ISO exceeds 1.6 GB"
                    exit 1
                  }
                  touch $out
                '';

            # INVENTORY: iso.8.1
            # INVENTORY: iso.8.2
            # INVENTORY: iso.8.3
            # INVENTORY: iso.8.4
            # INVENTORY: iso.8.10
            # INVENTORY: iso.9.2
            # INVENTORY: iso.9.3
            # INVENTORY: iso.9.4
            # INVENTORY: checks.16.1
            # INVENTORY: checks.16.2
            # INVENTORY: checks.16.3
            # INVENTORY: checks.16.4
            # INVENTORY: checks.16.5
            # INVENTORY: checks.16.6
            # INVENTORY: checks.16.7
            discovery-config = pkgs.runCommand "check-discovery-config" { } ''
              test "${pkgs.lib.boolToString discoveryIso.config.services.nix-cache-discovery.enable}" = true
              test "${toString discoveryIso.config.services.nix-cache-discovery.port}" = "5055"
              test "${pkgs.lib.boolToString discoveryIso.config.services.nix-cache-discovery.exclusive}" = true
              test "${pkgs.lib.concatStringsSep " " discoveryIso.config.nix.settings.substituters}" = "http://127.0.0.1:5055"
              test "${discoveryIso.config.image.baseName}" = "ojuny-minimal-discovery"
              test "${discoveryIso.config.isoImage.edition}" = "minimal-discovery"
              test "${discoveryIso.config.isoImage.volumeID}" = "OJUNY_MINIMAL_DISCOVERY"
              touch $out
            '';

            # INVENTORY: checks.17.1
            # INVENTORY: checks.17.3
            default = pkgs.runCommand "check-default" { } ''
              echo ${self.checks.${system}.format} >/dev/null
              echo ${self.checks.${system}.python} >/dev/null
              echo ${self.checks.${system}.installer-help} >/dev/null
              echo ${self.checks.${system}.fixed-paths} >/dev/null
              echo ${self.checks.${system}.live-paths} >/dev/null
              echo ${self.checks.${system}.tui-wiring} >/dev/null
              echo ${self.checks.${system}.tui-controls} >/dev/null
              echo ${self.checks.${system}.template-args} >/dev/null
              echo ${self.checks.${system}.flake-structure} >/dev/null
              echo ${self.checks.${system}.layout-plan} >/dev/null
              echo ${self.checks.${system}.disk-candidates} >/dev/null
              echo ${self.checks.${system}.build-limits} >/dev/null
              echo ${self.checks.${system}.settings} >/dev/null
              echo ${self.checks.${system}.iso-size} >/dev/null
              echo ${self.checks.${system}.discovery-iso-size} >/dev/null
              echo ${self.checks.${system}.discovery-config} >/dev/null
              touch $out
            '';
          }
          // (import ./tests/heavy-checks.nix {
            inherit
              pkgs
              iso
              testIso
              tuiTestIso
              ;
          })
          // (import ./tests/light-nix {
            inherit
              pkgs
              lib
              self
              inputs
              nixpkgs
              system
              iso
              testIso
              tuiTestIso
              discoveryIso
              installer
              ;
          });
        };

      flake = {
        hydraJobs.${system} =
          builtins.listToAttrs (
            map (name: { name = name; value = self.packages.${system}.${name}; }) hydraPackageNames
          )
          // builtins.listToAttrs (
            map (name: {
              name = "system-${name}";
              value = self.nixosConfigurations.${name}.config.system.build.toplevel;
            }) hydraConfigNames
          )
          // {
            full = hydraPkgs.linkFarm "ojuny-minimal-installer-full" (
              map (name: {
                name = "package-${name}";
                path = self.packages.${system}.${name};
              }) hydraPackageNames
              ++ map (name: {
                name = "nixos-${name}";
                path = self.nixosConfigurations.${name}.config.system.build.toplevel;
              }) hydraConfigNames
            );
            checks = self.checks.${system};
          };
        nixosConfigurations.ojuny-minimal-iso = iso;
        nixosConfigurations.ojuny-minimal-iso-discovery = discoveryIso;
      };
    };
}
