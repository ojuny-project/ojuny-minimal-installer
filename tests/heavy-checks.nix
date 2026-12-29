{
  pkgs,
  iso,
  testIso,
  tuiTestIso,
}:
let
  inherit (pkgs) lib;

  ovmf = pkgs.OVMF.fd;

  isoGlob = system: "${system.config.system.build.isoImage}/iso/*.iso";

  bootInvocation =
    {
      firmware,
      mode,
      expect,
      forbid ? [ ],
      log,
      timeout ? 1800,
      settle ? 0,
    }:
    ''
      ${pkgs.python3}/bin/python3 ${./heavy-qemu.py} \
        --iso ${isoGlob iso} \
        --firmware ${firmware} \
        --mode ${mode} \
        --log "$TMPDIR/${log}" \
        --timeout ${toString timeout} \
        --settle ${toString settle} \
        ${lib.optionalString (mode == "screen") "--ovmf ${ovmf}"} \
        ${lib.concatMapStringsSep " " (item: "--expect ${lib.escapeShellArg item}") expect} \
        ${lib.concatMapStringsSep " " (item: "--forbid ${lib.escapeShellArg item}") forbid}
    '';

  stubNix = pkgs.writeShellScriptBin "nix" ''
    if [ "$1" = "build" ] && [ "$2" = "nixpkgs#OVMF.fd" ]; then
      printf '%s\n' "${ovmf}"
      exit 0
    fi
    echo "unexpected nix invocation: $*" >&2
    exit 1
  '';

  qemuHeadless = pkgs.writeShellScriptBin "qemu-system-x86_64" ''
    monitor_socket="''${TMPDIR:-/tmp}/qemu-monitor-$$.sock"
    serial_socket="''${TMPDIR:-/tmp}/qemu-serial-$$.sock"
    rm -f "$monitor_socket" "$serial_socket"
    args=("$@")
    filtered=()
    serial_log=""
    index=0
    while [ "$index" -lt "''${#args[@]}" ]; do
      if [ "''${args[$index]}" = "-monitor" ] &&
        [ "$((index + 1))" -lt "''${#args[@]}" ] &&
        [ "''${args[$((index + 1))]}" = "none" ]; then
        index=$((index + 2))
        continue
      fi
      if [ "''${args[$index]}" = "-serial" ] &&
        [ "$((index + 1))" -lt "''${#args[@]}" ] &&
        [ "''${args[$((index + 1))]#file:}" != "''${args[$((index + 1))]}" ]; then
        serial_log="''${args[$((index + 1))]#file:}"
        filtered+=("-serial" "unix:$serial_socket,server=on,wait=off")
        index=$((index + 2))
        continue
      fi
      filtered+=("''${args[$index]}")
      index=$((index + 1))
    done
    if [ -n "$serial_log" ]; then
      ${pkgs.python3}/bin/python3 ${./serial-driver.py} \
        "$serial_socket" "$serial_log" &
    fi
    (
      for _ in $(seq 1 120); do
        if [ -S "$monitor_socket" ]; then
          sleep 5
          ${pkgs.python3}/bin/python3 ${./monitor-key.py} "$monitor_socket" || true
          break
        fi
        sleep 1
      done
    ) &
    exec ${pkgs.qemu}/bin/qemu-system-x86_64 "''${filtered[@]}" \
      -monitor "unix:$monitor_socket,server,nowait"
  '';
in
{
  # INVENTORY: flake.3.3
  iso-test-image = pkgs.runCommand "check-iso-test-image" { } ''
    test -f ${isoGlob testIso}
    touch $out
  '';

  # INVENTORY: flake.3.4
  iso-tui-test-image = pkgs.runCommand "check-iso-tui-test-image" { } ''
    test -f ${isoGlob tuiTestIso}
    touch $out
  '';

  # INVENTORY: iso.1.6
  # INVENTORY: iso.2.6
  iso-boot-console =
    pkgs.runCommand "check-iso-boot-console"
      {
        nativeBuildInputs = [
          pkgs.python3
          pkgs.qemu
          pkgs.tesseract
          pkgs.coreutils
        ];
      }
      ''
        ${bootInvocation {
          firmware = "bios";
          mode = "screen";
          expect = [ "Welcome" ];
          forbid = [ "login:" ];
          log = "boot-bios.log";
        }}
        ${bootInvocation {
          firmware = "uefi";
          mode = "screen";
          expect = [ "Welcome" ];
          forbid = [ "login:" ];
          log = "boot-uefi.log";
        }}
        touch $out
      '';

  # INVENTORY: iso.11.6
  # INVENTORY: screens.1.10
  tui-serial =
    pkgs.runCommand "check-tui-serial"
      {
        nativeBuildInputs = [
          pkgs.python3
          pkgs.qemu
          pkgs.coreutils
        ];
      }
      ''
        ${pkgs.python3}/bin/python3 ${./heavy-qemu.py} \
          --iso ${isoGlob tuiTestIso} \
          --firmware bios \
          --mode serial \
          --log "$TMPDIR/tui-serial.log" \
          --timeout 1800 \
          --expect Welcome \
          --expect ${lib.escapeShellArg "ojuny-minimal-template, embedded"} \
          --expect Continue
        touch $out
      '';

  # INVENTORY: scripts.2.5
  tui-script-smoke =
    pkgs.runCommand "check-tui-script-smoke"
      {
        nativeBuildInputs = [
          pkgs.bash
          pkgs.coreutils
          pkgs.qemu
          pkgs.OVMF
          pkgs.gnugrep
        ];
      }
      ''
        export PATH=${stubNix}/bin:$PATH
        export ISO=$(echo ${isoGlob tuiTestIso})
        export ACCEL=tcg
        export TUI_TIMEOUT=1800
        bash ${../scripts/qemu-tui-test.sh} "$TMPDIR/tui-script"
        touch $out
      '';

  # INVENTORY: scripts.1.10
  # INVENTORY: integration.3.1
  installed-disk =
    pkgs.runCommand "check-installed-disk"
      {
        nativeBuildInputs = [
          pkgs.bash
          pkgs.coreutils
          pkgs.python3
          pkgs.qemu
          pkgs.OVMF
          pkgs.e2fsprogs
          pkgs.gnugrep
          pkgs.util-linux
          pkgs.jq
        ];
      }
      ''
        export PATH=${stubNix}/bin:${qemuHeadless}/bin:${pkgs.qemu}/bin:$PATH
        export ISO=$(echo ${isoGlob testIso})
        export ACCEL=tcg
        export INSTALL_TIMEOUT=3600
        export BOOT_TIMEOUT=1800
        WORK="$TMPDIR/installed"
        if ! bash ${../scripts/qemu-test.sh} "$WORK"; then
          exit 1
        fi
        run_dir=$(ls -d "$WORK"/run-* | tail -n 1)
        disk="$run_dir/target.qcow2"
        test -f "$disk"
        qemu-img convert -O raw "$disk" "$TMPDIR/disk.raw"
        start=$(sfdisk -J "$TMPDIR/disk.raw" | jq -r '.partitiontable.partitions[2].start')
        size=$(sfdisk -J "$TMPDIR/disk.raw" | jq -r '.partitiontable.partitions[2].size')
        dd if="$TMPDIR/disk.raw" of="$TMPDIR/root.ext4" bs=1M \
          iflag=skip_bytes,count_bytes skip=$((start * 512)) count=$((size * 512)) \
          conv=sparse status=none
        debugfs -R "cat /home/user/.config/nix-settings-gui/config.json" \
          "$TMPDIR/root.ext4" >"$TMPDIR/gui.json" 2>/dev/null
        if [ -s "$TMPDIR/gui.json" ]; then
          echo "unexpected installer-written gui config in the minimal template install" >&2
          exit 1
        fi
        if grep -q '"reload_dms_on_rebuild"' "$TMPDIR/gui.json"; then
          echo "desktop reload key leaked into the installed gui config" >&2
          exit 1
        fi
        touch $out
      '';
}
