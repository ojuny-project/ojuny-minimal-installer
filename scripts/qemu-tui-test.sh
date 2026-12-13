#!/usr/bin/env bash
# Boot the attended installer over serial and assert its Welcome screen draws.
#
# The test ISO is a fixture: the regular ISO with the console on ttyS0. The
# installer service and the UI are unchanged. Usage:
#
#   scripts/qemu-tui-test.sh [workdir]
#
# Requires qemu, OVMF and KVM. Set ISO=/path to reuse a built image and
# TUI_TIMEOUT to change the limit.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${1:-${TMPDIR:-/tmp}/ojuny-tui-test}"
TUI_TIMEOUT="${TUI_TIMEOUT:-900}"
TUI_QUIET_SECONDS="${TUI_QUIET_SECONDS:-15}"
TUI_WITH_HOME="${TUI_WITH_HOME:-1}"
DISK_SIZE="${TUI_DISK_SIZE:-40G}"
HOME_DISK_SIZE="${TUI_HOME_DISK_SIZE:-20G}"

mkdir -p "$WORK"
RUN="$WORK/run-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN"

if [[ -z "${ISO:-}" ]]; then
  echo "building the TUI test ISO"
  iso_dir="$(nix build "$ROOT#ojuny-minimal-iso-tui-test" --no-link --print-out-paths)"
  ISO="$(echo "$iso_dir"/iso/*.iso)"
fi
if [[ ! -f "$ISO" ]]; then
  echo "ISO not found: $ISO" >&2
  exit 1
fi

OVMF="$(nix build nixpkgs#OVMF.fd --no-link --print-out-paths)"
SERIAL_LOG="$RUN/tui-console.log"
TARGET_DISK="$RUN/target.qcow2"

qemu-img create -f qcow2 "$TARGET_DISK" "$DISK_SIZE" >/dev/null

qemu_args=(
  -accel "${ACCEL:-kvm}"
  -m 6144
  -smp 4
  -display none
  -monitor none
  -no-reboot
  -drive "if=pflash,format=raw,readonly=on,file=$OVMF/FV/OVMF_CODE.fd"
  -netdev user,id=net0
  -device virtio-net-pci,netdev=net0
  -drive "file=$TARGET_DISK,if=virtio"
)

if [[ "$TUI_WITH_HOME" == 1 ]]; then
  HOME_DISK="$RUN/home.qcow2"
  qemu-img create -f qcow2 "$HOME_DISK" "$HOME_DISK_SIZE" >/dev/null
  qemu_args+=(-drive "file=$HOME_DISK,if=virtio")
fi

echo "booting $ISO"
timeout "$TUI_TIMEOUT" qemu-system-x86_64 "${qemu_args[@]}" -serial "file:$SERIAL_LOG" \
  -drive file="$ISO",media=cdrom,readonly=on &
qemu_pid=$!

found=0
deadline=$((SECONDS + TUI_TIMEOUT))
while ((SECONDS < deadline)); do
  if grep -q "Welcome" "$SERIAL_LOG" 2>/dev/null &&
    grep -q "ojuny-minimal-template, embedded" "$SERIAL_LOG" 2>/dev/null &&
    grep -q "Continue" "$SERIAL_LOG" 2>/dev/null; then
    found=1
    break
  fi
  if ! kill -0 "$qemu_pid" 2>/dev/null; then
    break
  fi
  sleep 2
done

quiet_grew=0
quiet_start=0
if ((found)); then
  quiet_start=$(stat -c %s "$SERIAL_LOG")
  sleep "$TUI_QUIET_SECONDS"
  quiet_end=$(stat -c %s "$SERIAL_LOG")
  if ((quiet_end != quiet_start)); then
    quiet_grew=1
  fi
fi

kill "$qemu_pid" 2>/dev/null || true
wait "$qemu_pid" 2>/dev/null || true
set -e

if ((!found)); then
  echo "the attended UI did not draw its Welcome screen" >&2
  tail -n 60 "$SERIAL_LOG" >&2
  exit 1
fi
if ((quiet_grew)); then
  echo "console output drew over the TUI during the quiet window" >&2
  tail -c +$((quiet_start + 1)) "$SERIAL_LOG" >&2
  exit 1
fi
if grep -q "the installer UI could not start" "$SERIAL_LOG"; then
  echo "the attended UI reported a startup failure" >&2
  tail -n 60 "$SERIAL_LOG" >&2
  exit 1
fi

echo "ok: the attended UI reaches its Welcome screen"
echo "log: $SERIAL_LOG"
