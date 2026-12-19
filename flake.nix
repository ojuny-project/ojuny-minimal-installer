{
  description = "Ojuny minimal installer - TTY installer ISO for Ojuny templates";

  nixConfig = {
    extra-substituters = [ "https://nix-cache.duxlabs.dev" ];
    extra-trusted-public-keys = [ "dux-1:lrBykuzHKu9F6WsCbK83C9/uOrfqUY1kflRZtrUcMF0=" ];
  };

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

      testHomeReformatIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = {
          inherit inputs;
          home = {
            mode = "reformat";
            disk = "/dev/vdb";
            filesystem = "ext4";
          };
        };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
        ];
      };

      testHomeExistingIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = {
          inherit inputs;
          home = {
            mode = "existing";
            partition = "/dev/vdb1";
            filesystem = "ext4";
          };
        };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
        ];
      };

      testHomeReformatLuksIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = {
          inherit inputs;
          home = {
            mode = "reformat";
            disk = "/dev/vdb";
            filesystem = "ext4";
            encrypt = true;
            passphrase = "ojuny-home-test";
          };
        };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
        ];
      };

      testHomeExistingLuksIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = {
          inherit inputs;
          home = {
            mode = "existing";
            partition = "/dev/vdb1";
            filesystem = "ext4";
            passphrase = "ojuny-home-test";
          };
        };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
        ];
      };

      testHomeReformatRootLuksIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = {
          inherit inputs;
          root = {
            encrypt = true;
            passphrase = "ojuny-root-test";
          };
          home = {
            mode = "reformat";
            disk = "/dev/vdb";
            filesystem = "ext4";
            encrypt = true;
          };
        };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
        ];
      };

      testHomeExistingRootLuksIso = nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = {
          inherit inputs;
          root = {
            encrypt = true;
            passphrase = "ojuny-root-test";
          };
          home = {
            mode = "existing";
            partition = "/dev/vdb1";
            filesystem = "ext4";
          };
        };
        modules = [
          ./nixos/iso.nix
          ./nixos/test.nix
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
    in
    flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [ system ];

      perSystem =
        { pkgs, ... }:
        let
          installer = pkgs.callPackage ./installer { };
          python = pkgs.python3;
        in
        {
          packages = {
            ojuny-install = installer;
            ojuny-minimal-iso = iso.config.system.build.isoImage;
            ojuny-minimal-iso-test = testIso.config.system.build.isoImage;
            ojuny-minimal-iso-tui-test = tuiTestIso.config.system.build.isoImage;
            ojuny-minimal-iso-test-home-reformat = testHomeReformatIso.config.system.build.isoImage;
            ojuny-minimal-iso-test-home-existing = testHomeExistingIso.config.system.build.isoImage;
            ojuny-minimal-iso-test-home-reformat-luks = testHomeReformatLuksIso.config.system.build.isoImage;
            ojuny-minimal-iso-test-home-existing-luks = testHomeExistingLuksIso.config.system.build.isoImage;
            ojuny-minimal-iso-test-home-reformat-root-luks =
              testHomeReformatRootLuksIso.config.system.build.isoImage;
            ojuny-minimal-iso-test-home-existing-root-luks =
              testHomeExistingRootLuksIso.config.system.build.isoImage;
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

            home =
              pkgs.runCommand "check-home"
                {
                  nativeBuildInputs = [ python ];
                }
                ''
                  PYTHONPATH=${./installer} ${python}/bin/python3 ${./tests/check-home.py}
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
              echo ${self.checks.${system}.home} >/dev/null
              echo ${self.checks.${system}.iso-size} >/dev/null
              echo ${self.checks.${system}.discovery-iso-size} >/dev/null
              echo ${self.checks.${system}.discovery-config} >/dev/null
              touch $out
            '';
          };
        };

      flake.nixosConfigurations.ojuny-minimal-iso = iso;
      flake.nixosConfigurations.ojuny-minimal-iso-discovery = discoveryIso;
    };
}
