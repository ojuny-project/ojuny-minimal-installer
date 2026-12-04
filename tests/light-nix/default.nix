{
  pkgs,
  lib,
  self,
  inputs,
  nixpkgs,
  system,
  iso,
  testIso,
  tuiTestIso,
  discoveryIso,
  installer,
}:
let
  repo = ../..;
  lock = builtins.fromJSON (builtins.readFile (repo + "/flake.lock"));

  q = lib.escapeShellArg;

  check = name: script: checkWith [ ] name script;

  checkWith =
    extraInputs: name: script:
    pkgs.runCommand "check-${name}"
      {
        nativeBuildInputs = [
          pkgs.coreutils
          pkgs.gnugrep
        ]
        ++ extraInputs;
      }
      ''
        set -eu
        ${script}
        touch $out
      '';

  checkBool =
    name: label: value:
    check name ''
      if [ ${q (if value then "true" else "false")} != true ]; then
        echo ${q label} >&2
        exit 1
      fi
    '';

  checkStrEq =
    name: actual: expected:
    check name ''
      test ${q (toString actual)} = ${q (toString expected)}
    '';

  checkJsonEq =
    name: actual: expected:
    check name ''
      test ${q (builtins.toJSON actual)} = ${q (builtins.toJSON expected)}
    '';

  checkHas =
    name: values: value:
    check name ''
      printf '%s\n' ${q (lib.concatStringsSep "\n" (map toString values))} | grep -Fxq ${q value}
    '';

  isoCfg = iso.config;
  testCfg = testIso.config;
  tuiCfg = tuiTestIso.config;
  discoveryCfg = discoveryIso.config;

  fixtureSettings = builtins.fromJSON testCfg.environment.etc."ojuny/settings.json".text;

  revisionFixture =
    template:
    (nixpkgs.lib.nixosSystem {
      inherit system;
      specialArgs = {
        inputs = {
          ojuny-minimal-template = template;
        };
      };
      modules = [ (repo + "/nixos/common.nix") ];
    }).config.environment.etc."ojuny/template-revision".text;

  devShellPackages = self.devShells.${system}.default.drvAttrs.nativeBuildInputs;

  ciApp = self.apps.${system}.ci.program;

  stubNix = pkgs.writeShellScriptBin "nix" ''
    printf '%s\n' "$*" >> "$ARGV_LOG"
    exit "''${STUB_EXIT:-0}"
  '';

  copyInstaller = ''
    cp -r ${repo}/installer installer
    chmod -R u+w installer
  '';
in
{
  # INVENTORY: flake.1.1
  flake-1-1 = checkBool "flake-inputs" "flake.lock is missing a declared input node" (
    lib.all (name: lock.nodes ? ${name}) [
      "nixpkgs"
      "flake-parts"
      "ojuny-minimal-template"
      "nix-cache-discovery"
    ]
  );

  # INVENTORY: flake.1.2
  flake-1-2 = checkStrEq "flake-nixpkgs-ref"
    lock.nodes.${lock.nodes.root.inputs.nixpkgs}.original.ref
    "nixos-unstable";

  # INVENTORY: flake.2.1
  flake-2-1 = checkBool "flake-systems" "per-system outputs are not exactly x86_64-linux" (
    builtins.attrNames self.packages == [ system ]
    && builtins.attrNames self.checks == [ system ]
    && builtins.attrNames self.apps == [ system ]
  );

  # INVENTORY: flake.2.3
  flake-2-3 = checkBool "flake-test-fixture" "the scripted fixture modules did not apply" (
    testCfg.image.baseName == "ojuny-minimal-installer"
    && builtins.isAttrs fixtureSettings
    && fixtureSettings ? hostname
  );

  # INVENTORY: flake.2.4
  flake-2-4 = checkBool "flake-tui-fixture" "the tui fixture does not add console=ttyS0" (
    builtins.elem "console=ttyS0" tuiCfg.boot.kernelParams
  );

  # INVENTORY: flake.2.5
  flake-2-5 =
    checkBool "flake-discovery-fixture" "the discovery host does not enable the cache service"
      (discoveryCfg.services.nix-cache-discovery.enable);

  # INVENTORY: flake.2.6
  flake-2-6 = checkBool "flake-specialargs" "a nixosSystem does not receive the flake inputs" (
    lib.all
      (
        config:
        let
          configuredInputs = config._module.specialArgs.inputs;
        in
        configuredInputs ? nixpkgs
        && configuredInputs ? ojuny-minimal-template
        && configuredInputs ? nix-cache-discovery
      )
      [
        iso
        testIso
        tuiTestIso
        discoveryIso
      ]
  );

  # INVENTORY: flake.3.1
  flake-3-1 = check "flake-install" ''
    test -x ${installer}/bin/ojuny-install
  '';

  # INVENTORY: flake.3.6
  flake-3-6 = checkBool "flake-foreign-systems" "a non-x86_64-linux package set is exposed" (
    !(self.packages ? aarch64-linux) && !(self.packages ? x86_64-darwin)
  );

  # INVENTORY: flake.4.1
  flake-4-1 = checkBool "flake-install-app" "apps.install.program is not the packaged wrapper" (
    self.apps.${system}.install.program == "${installer}/bin/ojuny-install"
  );

  # INVENTORY: flake.4.2
  flake-4-2 = checkWith [ installer ] "flake-install-help" ''
    ${installer}/bin/ojuny-install --help > help.txt
    grep -Fq -- --settings help.txt
    grep -Fq -- --yes help.txt
  '';

  # INVENTORY: flake.4.3
  flake-4-3 = checkWith [ pkgs.gnugrep ] "flake-ci-invocation" ''
    cp ${ciApp} app
    chmod +x app
    grep -v '^export PATH=' app > app-nopath
    chmod +x app-nopath
    export ARGV_LOG="$TMPDIR/argv"
    : > "$ARGV_LOG"
    export PATH=${stubNix}/bin:${pkgs.gnugrep}/bin:${pkgs.coreutils}/bin
    ./app-nopath
    grep -Fxq 'flake check' "$ARGV_LOG"
  '';

  # INVENTORY: flake.4.4
  flake-4-4 = checkWith [ pkgs.gnugrep ] "flake-ci-arguments" ''
    cp ${ciApp} app
    chmod +x app
    grep -v '^export PATH=' app > app-nopath
    chmod +x app-nopath
    export ARGV_LOG="$TMPDIR/argv"
    : > "$ARGV_LOG"
    export PATH=${stubNix}/bin:${pkgs.coreutils}/bin
    ./app-nopath --no-build
    test "$(cat "$ARGV_LOG")" = 'flake check --no-build'
  '';

  # INVENTORY: flake.4.5
  flake-4-5 = checkWith [ pkgs.gnugrep ] "flake-ci-exit" ''
    cp ${ciApp} app
    chmod +x app
    grep -v '^export PATH=' app > app-nopath
    chmod +x app-nopath
    export ARGV_LOG="$TMPDIR/argv"
    : > "$ARGV_LOG"
    export PATH=${stubNix}/bin:${pkgs.coreutils}/bin
    export STUB_EXIT=1
    if ./app-nopath; then
      echo "apps.ci returned success after a failed flake check" >&2
      exit 1
    fi
  '';

  # INVENTORY: flake.4.6
  flake-4-6 = checkWith [ pkgs.coreutils pkgs.gnugrep ] "flake-ci-runtime" ''
    env -i PATH=/nonexistent HOME="$TMPDIR" ${ciApp} --help > help.txt
    grep -Fq 'flake check' help.txt
  '';

  # INVENTORY: flake.5.1
  flake-5-1 = checkWith devShellPackages "dev-shell-python" ''
    command -v python3 >/dev/null
  '';

  # INVENTORY: flake.5.2
  flake-5-2 = checkWith devShellPackages "dev-shell-qemu-ovmf" ''
    command -v qemu-system-x86_64 >/dev/null
    ${
      if lib.any (package: lib.hasPrefix "OVMF" (package.name or "")) devShellPackages then
        ":"
      else
        "echo 'OVMF is absent from the dev shell' >&2; exit 1"
    }
  '';

  # INVENTORY: flake.5.3
  flake-5-3 = checkWith devShellPackages "dev-shell-linters" ''
    command -v nixfmt deadnix statix shellcheck >/dev/null
  '';

  # INVENTORY: flake.5.4
  flake-5-4 = checkWith devShellPackages "dev-shell-tools" ''
    command -v git jq nix xorriso mksquashfs >/dev/null
  '';

  # INVENTORY: flake.5.5
  flake-5-5 = checkWith devShellPackages "dev-shell-path" ''
    ${lib.concatMapStrings (package: ''
      if [ -d ${package}/bin ]; then
        case ":$PATH:" in
          *:${package}/bin:*) ;;
          *) echo "missing ${package}/bin from the dev shell PATH" >&2; exit 1 ;;
        esac
      fi
    '') devShellPackages}
  '';

  # INVENTORY: flake.6.1
  flake-6-1 = checkBool "nixos-online-host" "the online ISO host is absent" (
    self.nixosConfigurations ? ojuny-minimal-iso
  );

  # INVENTORY: flake.6.2
  flake-6-2 = checkBool "nixos-discovery-host" "the discovery ISO host is absent" (
    self.nixosConfigurations ? ojuny-minimal-iso-discovery
  );

  # INVENTORY: flake.6.3
  flake-6-3 = checkBool "nixos-no-test-host" "nixosConfigurations exposes the scripted fixture" (
    !(lib.any (name: lib.hasInfix "test" name) (builtins.attrNames self.nixosConfigurations))
  );

  # INVENTORY: flake.6.4
  flake-6-4 = checkBool "nixos-no-tui-host" "nixosConfigurations exposes the tui fixture" (
    !(lib.any (name: lib.hasInfix "tui-test" name) (builtins.attrNames self.nixosConfigurations))
  );

  # INVENTORY: flake.6.5
  flake-6-5 = checkBool "nixos-host-systems" "an exposed host is not x86_64-linux" (
    self.nixosConfigurations.ojuny-minimal-iso.config.nixpkgs.system == system
    && self.nixosConfigurations.ojuny-minimal-iso-discovery.config.nixpkgs.system == system
  );

  # INVENTORY: flake.7.1
  flake-7-1 = checkBool "hydra-mirrors-checks" "hydraJobs names differ from checks names" (
    builtins.attrNames self.hydraJobs.${system} == [
      "checks"
      "full"
    ]
    && builtins.attrNames self.hydraJobs.${system}.checks == builtins.attrNames self.checks.${system}
  );

  # INVENTORY: flake.7.2
  flake-7-2 = checkBool "hydra-format-python" "hydraJobs is missing format or python" (
    self.hydraJobs.${system}.checks ? format && self.hydraJobs.${system}.checks ? python
  );

  # INVENTORY: flake.7.3
  flake-7-3 = checkBool "hydra-iso-sizes" "hydraJobs is missing an ISO size check" (
    self.hydraJobs.${system}.checks ? iso-size && self.hydraJobs.${system}.checks ? discovery-iso-size
  );

  # INVENTORY: flake.7.4
  flake-7-4 = checkBool "hydra-no-hosts" "hydraJobs lists a host configuration" (
    !(self.hydraJobs.${system} ? ojuny-minimal-iso)
    && !(self.hydraJobs.${system} ? ojuny-minimal-iso-discovery)
    && !(self.hydraJobs.${system}.checks ? ojuny-minimal-iso)
    && !(self.hydraJobs.${system}.checks ? ojuny-minimal-iso-discovery)
  );

  # INVENTORY: pkg.1.1
  pkg-1-1 = checkStrEq "package-name" installer.name "ojuny-install";

  # INVENTORY: iso.1.1
  iso-1-1 = checkStrEq "iso-name" isoCfg.isoImage.isoName "${isoCfg.image.baseName}.iso";

  # INVENTORY: iso.1.2
  iso-1-2 = checkStrEq "iso-edition" isoCfg.isoImage.edition "minimal";

  # INVENTORY: iso.1.3
  iso-1-3 = checkStrEq "iso-volume-id" isoCfg.isoImage.volumeID "OJUNY_MINIMAL";

  # INVENTORY: iso.1.4
  iso-1-4 = checkJsonEq "iso-bios" isoCfg.isoImage.makeBiosBootable true;

  # INVENTORY: iso.1.5
  iso-1-5 = checkStrEq "iso-base-name" isoCfg.image.baseName "ojuny-minimal-installer";

  # INVENTORY: iso.2.1
  iso-2-1 = checkJsonEq "iso-getty-autologin" isoCfg.services.getty.autologinUser null;

  # INVENTORY: iso.2.2
  iso-2-2 = checkHas "iso-kernel-quiet" isoCfg.boot.kernelParams "quiet";

  # INVENTORY: iso.2.3
  iso-2-3 = checkHas "iso-kernel-loglevel" isoCfg.boot.kernelParams "loglevel=0";

  # INVENTORY: iso.2.4
  iso-2-4 = checkHas "iso-kernel-show-status" isoCfg.boot.kernelParams "systemd.show_status=0";

  # INVENTORY: iso.2.5
  iso-2-5 = checkHas "iso-kernel-getty-auto" isoCfg.boot.kernelParams "systemd.getty_auto=0";

  # INVENTORY: iso.3.1
  iso-3-1 = checkBool "iso-service-description" "the installer service description is unrelated" (
    lib.hasInfix "minimal TTY installer" isoCfg.systemd.services.ojuny-minimal-install.description
  );

  # INVENTORY: iso.3.2
  iso-3-2 = checkBool "iso-service-targets" "the installer service targets are wrong" (
    builtins.elem "multi-user.target" isoCfg.systemd.services.ojuny-minimal-install.wantedBy
    && builtins.elem "local-fs.target" isoCfg.systemd.services.ojuny-minimal-install.after
  );

  # INVENTORY: iso.3.3
  iso-3-3 =
    checkHas "iso-service-conflicts" isoCfg.systemd.services.ojuny-minimal-install.conflicts
      "getty@tty1.service";

  # INVENTORY: iso.3.4
  iso-3-4 =
    checkStrEq "iso-service-term" isoCfg.systemd.services.ojuny-minimal-install.environment.TERM
      "linux";

  # INVENTORY: iso.3.5
  iso-3-5 = checkBool "iso-service-type" "the installer service is not a persistent oneshot" (
    isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.Type == "oneshot"
    && isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.RemainAfterExit
  );

  # INVENTORY: iso.3.6
  iso-3-6 = checkBool "iso-service-console" "the installer service console settings differ" (
    isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.TTYPath == "/dev/console"
    && isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.StandardInput == "tty-force"
    && isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.StandardOutput == "tty"
    && isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.StandardError == "tty"
  );

  # INVENTORY: iso.3.7
  iso-3-7 =
    checkStrEq "iso-service-timeout"
      isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.TimeoutStartSec
      "0";

  # INVENTORY: iso.3.8
  iso-3-8 =
    checkStrEq "iso-service-exec" isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.ExecStart
      "${installer}/bin/ojuny-install";

  # INVENTORY: iso.4.1
  iso-4-1 =
    checkBool "iso-experimental-features" "the live system does not enable nix-command and flakes"
      (
        builtins.elem "nix-command" isoCfg.nix.settings.experimental-features
        && builtins.elem "flakes" isoCfg.nix.settings.experimental-features
      );

  # INVENTORY: iso.4.2
  iso-4-2 =
    checkStrEq "iso-template-source" isoCfg.environment.etc."ojuny/flake".source
      inputs.ojuny-minimal-template.outPath;

  # INVENTORY: iso.4.3
  iso-4-3 = checkBool "iso-live-packages" "a live package is missing" (
    let
      names = map (package: package.name or "") isoCfg.environment.systemPackages;
    in
    lib.any (name: name == "ojuny-install") names
    && lib.any (name: lib.hasPrefix "git-" name) names
    && lib.any (name: lib.hasPrefix "nixos-facter" name) names
  );

  # INVENTORY: iso.4.5
  iso-4-5 = check "iso-template-flake" ''
    test -r ${inputs.ojuny-minimal-template.outPath}/flake.nix
  '';

  # INVENTORY: iso.5.1
  iso-5-1 = checkStrEq "iso-template-revision" isoCfg.environment.etc."ojuny/template-revision".text (
    inputs.ojuny-minimal-template.rev or inputs.ojuny-minimal-template.dirtyRev or "unknown"
  );

  # INVENTORY: iso.5.2
  iso-5-2 = checkStrEq "iso-template-revision-rev" (revisionFixture {
    rev = "abc123";
    outPath = "/fake";
  }) "abc123";

  # INVENTORY: iso.5.3
  iso-5-3 = checkStrEq "iso-template-revision-dirty" (revisionFixture {
    dirtyRev = "def456";
    outPath = "/fake";
  }) "def456";

  # INVENTORY: iso.5.4
  iso-5-4 = checkStrEq "iso-template-revision-none" (revisionFixture {
    outPath = "/fake";
  }) "unknown";

  # INVENTORY: iso.6.1
  iso-6-1 = checkStrEq "iso-distro-name" isoCfg.system.nixos.distroName "Ojuny";

  # INVENTORY: iso.6.2
  iso-6-2 = checkStrEq "iso-distro-id" isoCfg.system.nixos.distroId "ojuny";

  # INVENTORY: iso.6.3
  iso-6-3 = checkJsonEq "iso-documentation-nixos" isoCfg.documentation.nixos.enable false;

  # INVENTORY: iso.6.4
  iso-6-4 = checkJsonEq "iso-documentation" isoCfg.documentation.enable false;

  # INVENTORY: iso.6.5
  iso-6-5 = checkJsonEq "iso-openssh" isoCfg.services.openssh.enable true;

  # INVENTORY: iso.6.6
  iso-6-6 = checkHas "iso-kernel-console" isoCfg.boot.kernelParams "console=tty0";

  # INVENTORY: iso.7.1
  iso-7-1 =
    checkHas "iso-eject-wantedby" isoCfg.systemd.services.ojuny-live-media-eject.wantedBy
      "final.target";

  # INVENTORY: iso.7.2
  iso-7-2 = checkBool "iso-eject-ordering" "the eject unit ordering is wrong" (
    builtins.elem "shutdown.target" isoCfg.systemd.services.ojuny-live-media-eject.after
    && builtins.elem "umount.target" isoCfg.systemd.services.ojuny-live-media-eject.after
    && builtins.elem "final.target" isoCfg.systemd.services.ojuny-live-media-eject.before
  );

  # INVENTORY: iso.7.3
  iso-7-3 =
    checkJsonEq "iso-eject-default-dependencies"
      isoCfg.systemd.services.ojuny-live-media-eject.unitConfig.DefaultDependencies
      false;

  # INVENTORY: iso.7.4
  iso-7-4 = checkBool "iso-eject-service" "the eject service settings differ" (
    isoCfg.systemd.services.ojuny-live-media-eject.serviceConfig.Type == "oneshot"
    && isoCfg.systemd.services.ojuny-live-media-eject.serviceConfig.TimeoutStartSec == "infinity"
    && isoCfg.systemd.services.ojuny-live-media-eject.serviceConfig.RemainAfterExit
  );

  # INVENTORY: iso.8.5
  iso-8-5 = checkBool "iso-discovery-timing" "the discovery timing differs" (
    discoveryCfg.services.nix-cache-discovery.discovery.auto
    && discoveryCfg.services.nix-cache-discovery.discovery.interval == 60
    && discoveryCfg.services.nix-cache-discovery.discovery.timeout == 2000
  );

  # INVENTORY: iso.8.6
  iso-8-6 =
    checkStrEq "iso-discovery-proxy-wait" discoveryCfg.services.nix-cache-discovery.proxy.wait
      240;

  # INVENTORY: iso.8.7
  iso-8-7 = checkStrEq "iso-discovery-connect-timeout" discoveryCfg.nix.settings.connect-timeout 30;

  # INVENTORY: iso.8.8
  iso-8-8 =
    checkStrEq "iso-discovery-download-attempts" discoveryCfg.nix.settings.download-attempts
      10;

  # INVENTORY: iso.8.9
  iso-8-9 =
    checkStrEq "iso-discovery-stalled-timeout" discoveryCfg.nix.settings.stalled-download-timeout
      600;

  # INVENTORY: iso.9.1
  iso-9-1 = checkStrEq "iso-discovery-marker" discoveryCfg.environment.etc."ojuny/discovery".text "";

  # INVENTORY: iso.10.1
  iso-10-1 =
    checkBool "iso-test-settings-json" "the scripted fixture settings are not a JSON object"
      (builtins.isAttrs fixtureSettings);

  # INVENTORY: iso.10.2
  iso-10-2 =
    checkBool "iso-test-settings-values" "the scripted fixture hostname or username differs"
      (fixtureSettings.hostname == "ojuny" && fixtureSettings.username == "user");

  # INVENTORY: iso.10.3
  iso-10-3 = checkBool "iso-test-settings-disk" "the scripted fixture disk settings differ" (
    fixtureSettings.disk == "/dev/vda"
    && fixtureSettings.disk_mode == "erase"
    && fixtureSettings.filesystem == "ext4"
    && fixtureSettings.swap == "none"
    && fixtureSettings.encrypt == false
  );

  # INVENTORY: iso.10.4
  iso-10-4 = checkStrEq "iso-test-settings-final" fixtureSettings.final_action "poweroff";

  # INVENTORY: iso.10.5
  iso-10-5 = checkHas "iso-test-kernel-console" testCfg.boot.kernelParams "console=ttyS0";

  # INVENTORY: iso.10.6
  iso-10-6 = checkStrEq "iso-test-base-name" testCfg.image.baseName "ojuny-minimal-installer";

  # INVENTORY: iso.10.7
  iso-10-7 = checkBool "iso-test-exec" "the scripted fixture installer command is missing arguments" (
    lib.hasInfix "--settings /etc/ojuny/settings.json" testCfg.systemd.services.ojuny-minimal-install.serviceConfig.ExecStart
    && lib.hasInfix "--yes" testCfg.systemd.services.ojuny-minimal-install.serviceConfig.ExecStart
  );

  # INVENTORY: iso.10.8
  iso-10-8 = checkBool "iso-test-template" "the scripted fixture carries a template_url" (
    !(fixtureSettings ? template_url)
  );

  # INVENTORY: iso.11.1
  iso-11-1 = checkHas "iso-tui-kernel-tty0" tuiCfg.boot.kernelParams "console=tty0";

  # INVENTORY: iso.11.2
  iso-11-2 = checkHas "iso-tui-kernel-ttyS0" tuiCfg.boot.kernelParams "console=ttyS0";

  # INVENTORY: iso.11.3
  iso-11-3 = checkBool "iso-tui-kernel-quiet" "the tui fixture kernel parameters differ" (
    builtins.elem "quiet" tuiCfg.boot.kernelParams
    && builtins.elem "loglevel=0" tuiCfg.boot.kernelParams
    && builtins.elem "systemd.show_status=0" tuiCfg.boot.kernelParams
    && builtins.elem "systemd.getty_auto=0" tuiCfg.boot.kernelParams
  );

  # INVENTORY: iso.11.4
  iso-11-4 = checkStrEq "iso-tui-base-name" tuiCfg.image.baseName "ojuny-minimal-installer";

  # INVENTORY: iso.11.5
  iso-11-5 = checkBool "iso-tui-service" "the tui fixture installer service differs" (
    tuiCfg.systemd.services.ojuny-minimal-install.serviceConfig.ExecStart
    == isoCfg.systemd.services.ojuny-minimal-install.serviceConfig.ExecStart
    &&
      tuiCfg.systemd.services.ojuny-minimal-install.environment
      == isoCfg.systemd.services.ojuny-minimal-install.environment
  );

  # INVENTORY: preflight.2.5
  preflight-2-5 =
    checkWith
      [
        installer
        pkgs.systemd
        pkgs.gnugrep
      ]
      "preflight-check"
      ''
        mkdir -p site
        printf '%s\n' \
          'import oj_installer.preflight as preflight' \
          'preflight.block_report = lambda: {"blockdevices": []}' > site/sitecustomize.py
        PYTHONPATH="$PWD/site" ${installer}/bin/ojuny-install --check > preflight.txt
        grep -Fq 'missing commands: none' preflight.txt
      '';

  # INVENTORY: checks.1.2
  checks-1-2 = checkWith [ pkgs.nixfmt ] "negative-format" ''
    cp ${repo}/flake.nix flake.nix
    chmod u+w flake.nix
    printf ' ' >> flake.nix
    if ${pkgs.nixfmt}/bin/nixfmt --check flake.nix; then
      echo "format accepted an unformatted flake" >&2
      exit 1
    fi
  '';

  # INVENTORY: checks.2.2
  checks-2-2 = checkWith [ pkgs.python3 ] "negative-python" ''
    cp ${repo}/installer/oj_installer/tui.py tui.py
    chmod u+w tui.py
    printf '\ndef broken(:\n' >> tui.py
    if ${pkgs.python3}/bin/python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' tui.py; then
      echo "python accepted a syntax error" >&2
      exit 1
    fi
  '';

  # INVENTORY: checks.3.2
  checks-3-2 = checkWith [ pkgs.python3 ] "negative-installer-help" ''
    ${copyInstaller}
    printf '\nimport definitely_missing_module\n' >> installer/oj_installer/main.py
    if PYTHONPATH=installer ${pkgs.python3}/bin/python3 -c 'import oj_installer.main'; then
      echo "the installer imported a broken module" >&2
      exit 1
    fi
  '';

  # INVENTORY: checks.4.1
  checks-4-1 = checkWith [ pkgs.python3 ] "negative-fixed-paths" ''
    ${copyInstaller}
    printf '\n# modules/07-system\n' >> installer/default.nix
    if ${pkgs.python3}/bin/python3 ${repo}/tests/check-fixed-paths.py --root . > log 2>&1; then
      echo "fixed-paths accepted a fixed template path" >&2
      exit 1
    fi
    grep -Fq 'modules/07-system' log
  '';

  # INVENTORY: checks.4.2
  checks-4-2 = checkWith [ pkgs.python3 ] "negative-fixed-paths-exempt" ''
    ${copyInstaller}
    printf '\nVALUE = "modules/07-system"\n' >> installer/oj_installer/flake_structure.py
    ${pkgs.python3}/bin/python3 ${repo}/tests/check-fixed-paths.py --root . > log 2>&1
    grep -Fq 'fixed-paths: ok' log
  '';

  # INVENTORY: checks.4.4
  checks-4-4 = checkWith [ pkgs.python3 ] "negative-fixed-paths-contract" ''
    ${copyInstaller}
    printf '\n# modules/07-system\n' >> installer/default.nix
    if ${pkgs.python3}/bin/python3 ${repo}/tests/check-fixed-paths.py --root . > log 2>&1; then
      echo "fixed-paths accepted a fixed template path" >&2
      exit 1
    fi
    grep -Fq '12-flake-module-contract' log
  '';

  # INVENTORY: checks.5.1
  checks-5-1 = checkWith [ pkgs.python3 ] "negative-live-paths" ''
    ${copyInstaller}
    printf '\nBROKEN = "/bin/bash"\n' >> installer/oj_installer/tui.py
    if ${pkgs.python3}/bin/python3 ${repo}/tests/check-live-paths.py --root . > log 2>&1; then
      echo "live-paths accepted an absolute interpreter" >&2
      exit 1
    fi
  '';

  # INVENTORY: checks.5.2
  checks-5-2 = checkWith [ pkgs.python3 ] "negative-live-paths-nested" ''
    ${copyInstaller}
    printf '\ndef broken():\n    return "/usr/bin/env"\n' >> installer/oj_installer/tui.py
    if ${pkgs.python3}/bin/python3 ${repo}/tests/check-live-paths.py --root . > log 2>&1; then
      echo "live-paths missed a nested absolute path" >&2
      exit 1
    fi
  '';

  # INVENTORY: checks.5.3
  checks-5-3 = checkWith [ pkgs.python3 ] "negative-live-paths-message" ''
    ${copyInstaller}
    printf '\nBROKEN = "/bin/sh"\n' >> installer/oj_installer/tui.py
    if ${pkgs.python3}/bin/python3 ${repo}/tests/check-live-paths.py --root . > log 2>&1; then
      echo "live-paths accepted an absolute interpreter" >&2
      exit 1
    fi
    grep -Fq 'Resolve the command from PATH' log
  '';

  # INVENTORY: checks.9.2
  checks-9-2 = checkWith [ pkgs.diffutils ] "negative-flake-structure" ''
    cp ${inputs.ojuny-minimal-template}/scripts/flake_structure.py copy.py
    chmod u+w copy.py
    printf 'X' | dd of=copy.py bs=1 count=1 conv=notrunc status=none
    if cmp -s copy.py ${inputs.ojuny-minimal-template}/scripts/flake_structure.py; then
      echo "cmp accepted a changed parser byte" >&2
      exit 1
    fi
    cmp copy.py ${inputs.ojuny-minimal-template}/scripts/flake_structure.py > log 2>&1 || true
    grep -Fq 'differ' log
  '';

  # INVENTORY: checks.14.3
  checks-14-3 = checkBool "negative-iso-size" "the online ISO size guard is wrong" (
    let
      command = builtins.unsafeDiscardStringContext self.checks.${system}.iso-size.drvAttrs.buildCommand;
    in
    lib.hasInfix "1600000000" command && lib.hasInfix "minimal ISO exceeds 1.6 GB" command
  );

  # INVENTORY: checks.15.3
  checks-15-3 = checkBool "negative-discovery-iso-size" "the discovery ISO size guard is wrong" (
    let
      command =
        builtins.unsafeDiscardStringContext
          self.checks.${system}.discovery-iso-size.drvAttrs.buildCommand;
    in
    lib.hasInfix "1600000000" command && lib.hasInfix "discovery ISO exceeds 1.6 GB" command
  );

  # INVENTORY: checks.17.2
  checks-17-2 = checkBool "negative-default" "the default check does not aggregate the named checks" (
    let
      command = builtins.unsafeDiscardStringContext self.checks.${system}.default.drvAttrs.buildCommand;
      formatPath = builtins.unsafeDiscardStringContext (toString self.checks.${system}.format);
      isoSizePath = builtins.unsafeDiscardStringContext (toString self.checks.${system}.iso-size);
    in
    lib.hasInfix formatPath command && lib.hasInfix isoSizePath command
  );

  # INVENTORY: docs.7.2
  docs-7-2 = checkBool "documented-outputs" "a documented flake output is absent" (
    self.packages.${system} ? ojuny-minimal-iso
    && self.packages.${system} ? ojuny-minimal-iso-test
    && self.packages.${system} ? ojuny-install
    && self.apps.${system} ? install
    && self.apps.${system} ? ci
    && self.devShells.${system} ? default
    && builtins.attrNames self.checks.${system} != [ ]
    && self.nixosConfigurations ? ojuny-minimal-iso
  );

  # INVENTORY: integration.1.1
  integration-1-1 = checkBool "integration-template-input" "the template input is not declared" (
    lock.nodes ? ojuny-minimal-template
  );

  # INVENTORY: integration.2.1
  integration-2-1 =
    checkBool "integration-discovery-input" "the cache discovery input is not declared"
      (lock.nodes ? nix-cache-discovery);

  # INVENTORY: integration.2.6
  integration-2-6 = checkWith [ pkgs.nix pkgs.gnugrep ] "installer-closure" ''
    count=$(${pkgs.nix}/bin/nix --extra-experimental-features nix-command path-info -r ${installer} | grep -c 'nix-cache-discovery' || true)
    test "$count" = 0
  '';
}
