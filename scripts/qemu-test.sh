#!/usr/bin/env bash
# Boot a test ISO, install to an empty disk, then boot the installed disk.
#
# The test ISO is a fixture: it runs ojuny-install --settings ... --yes with
# /dev/vda and powers off. Usage:
#
#   scripts/qemu-test.sh [workdir]
#
# Set HOME_MODES="none reformat existing" to run every home case, or
# HOME_MODE=reformat for one. A reformat case attaches a blank /dev/vdb; an
# existing case attaches a prepared ext4 partition on /dev/vdb1.
#
# Set HOME_ENCRYPT=1 with HOME_MODE=reformat to exercise LUKS2 home. For
# HOME_MODE=existing it requires HOME_LUKS_IMAGE, a raw GPT image whose first
# partition is LUKS2 with an inner ext4 filesystem. Use the fixture passphrase
# ojuny-home-test. Prepare that image on a host where cryptsetup and a loop
# device are available, for example:
#
#   truncate -s 20G home-luks.raw
#   sfdisk home-luks.raw < gpt-partition.txt
#   losetup --find --show --partscan home-luks.raw
#   cryptsetup luksFormat --type luks2 --batch-mode --key-file - /dev/loopXp1
#   cryptsetup open --key-file - /dev/loopXp1 crypthome
#   mkfs.ext4 -L ojuny-home /dev/mapper/crypthome
#   cryptsetup close crypthome
#   losetup -d /dev/loopX
#
# Requires qemu, OVMF, sfdisk, mkfs.ext4, blkid and debugfs. Set ISO=/path to
# reuse one built image; that works for a single mode only.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${1:-${TMPDIR:-/tmp}/ojuny-minimal-test}"
IMAGE_SIZE="${IMAGE_SIZE:-40G}"
HOME_IMAGE_SIZE="${HOME_IMAGE_SIZE:-20G}"
INSTALL_TIMEOUT="${INSTALL_TIMEOUT:-5400}"
BOOT_TIMEOUT="${BOOT_TIMEOUT:-900}"
HOME_MODES="${HOME_MODES:-${HOME_MODE:-none}}"
HOME_ENCRYPT="${HOME_ENCRYPT:-0}"
HOME_LUKS_IMAGE="${HOME_LUKS_IMAGE:-}"
STAMP="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$WORK"

if [[ -n "${ISO:-}" && "$(wc -w <<<"$HOME_MODES")" -gt 1 ]]; then
  echo "ISO= selects one image, so HOME_MODES must name one mode" >&2
  exit 1
fi

for mode in $HOME_MODES; do
  case "$mode" in
    none | reformat | existing) ;;
    *)
      echo "unknown home mode: $mode (use none, reformat or existing)" >&2
      exit 1
      ;;
  esac
done

case "$HOME_ENCRYPT" in
  0 | 1) ;;
  *)
    echo "HOME_ENCRYPT must be 0 or 1" >&2
    exit 1
    ;;
esac

if [[ "$HOME_ENCRYPT" == 1 && " $HOME_MODES " == *" existing "* &&
  -z "$HOME_LUKS_IMAGE" ]]; then
  echo "HOME_ENCRYPT=1 with HOME_MODE=existing needs HOME_LUKS_IMAGE" >&2
  exit 1
fi

ovmf="$(nix build nixpkgs#OVMF.fd --no-link --print-out-paths)"

iso_for_mode() {
  local suffix=""
  if [[ "$HOME_ENCRYPT" == 1 && "$1" != none ]]; then
    suffix="-luks"
  fi
  case "$1" in
    none) printf '%s#ojuny-minimal-iso-test' "$ROOT" ;;
    reformat) printf '%s#ojuny-minimal-iso-test-home-reformat%s' "$ROOT" "$suffix" ;;
    existing) printf '%s#ojuny-minimal-iso-test-home-existing%s' "$ROOT" "$suffix" ;;
  esac
}

build_iso() {
  local mode="$1"
  local attribute
  local output
  attribute="$(iso_for_mode "$mode")"
  echo "building $attribute" >&2
  output="$(nix build "$attribute" --no-link --print-out-paths)"
  echo "$output"/iso/*.iso
}

create_home_disk() {
  local mode="$1"
  local path="$2"
  local bytes total sectors offset start type
  case "$mode" in
    reformat)
      qemu-img create -f qcow2 "$path" "$HOME_IMAGE_SIZE" >/dev/null
      ;;
    existing)
      if [[ "$HOME_ENCRYPT" == 1 ]]; then
        if [[ ! -f "$HOME_LUKS_IMAGE" ]]; then
          echo "HOME_LUKS_IMAGE not found: $HOME_LUKS_IMAGE" >&2
          return 1
        fi
        cp "$HOME_LUKS_IMAGE" "$path"
        start="$(partition_field "$path" 1 start)"
        offset=$((start * 512))
        type="$(blkid -p -o value -s TYPE -O "$offset" "$path")"
        if [[ "$type" != "crypto_LUKS" ]]; then
          echo "HOME_LUKS_IMAGE partition 1 is not LUKS: $type" >&2
          return 1
        fi
        blkid -p -o value -s UUID -O "$offset" "$path"
        return 0
      fi
      qemu-img create -f raw "$path" "$HOME_IMAGE_SIZE" >/dev/null
      bytes="$(qemu-img info --output=json "$path" |
        sed -n 's/.*"virtual-size": *\([0-9][0-9]*\).*/\1/p')"
      total=$((bytes / 512))
      sectors=$((total - 2048 - 34))
      printf 'label: gpt\nstart=2048, size=%s, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4\n' \
        "$sectors" | sfdisk "$path" >/dev/null
      offset=$((2048 * 512))
      mkfs.ext4 -F -b 4096 -E "offset=$offset" "$path" $((sectors * 512 / 4096)) >/dev/null
      blkid -p -o value -s UUID -O "$offset" "$path"
      ;;
  esac
}

partition_field() {
  local image="$1"
  local number="$2"
  local field="$3"
  sfdisk -d "$image" |
    grep -E "^[^ ]+${number} *:" |
    head -n 1 |
    sed -n "s/.*${field}= *\\([0-9][0-9]*\\).*/\\1/p"
}

verify_home() {
  local mode="$1"
  local target="$2"
  local home_disk="$3"
  local expected_uuid="$4"
  local run="$5"
  local expected_encrypted="$6"
  local target_raw="$run/target.raw"
  local home_raw="$run/home.raw"
  local root_start root_size home_start home_size home_uuid home_type

  qemu-img convert -O raw "$target" "$target_raw"
  qemu-img convert -O raw "$home_disk" "$home_raw"

  root_start="$(partition_field "$target_raw" 3 start)"
  root_size="$(partition_field "$target_raw" 3 size)"
  home_start="$(partition_field "$home_raw" 1 start)"
  home_size="$(partition_field "$home_raw" 1 size)"
  if [[ -z "$root_start" || -z "$home_start" ]]; then
    echo "could not read the installed partition tables" >&2
    return 1
  fi

  dd if="$target_raw" of="$run/root.ext4" bs=1M \
    iflag=skip_bytes,count_bytes skip=$((root_start * 512)) \
    count=$((root_size * 512)) conv=sparse status=none
  dd if="$home_raw" of="$run/home.ext4" bs=1M \
    iflag=skip_bytes,count_bytes skip=$((home_start * 512)) \
    count=$((home_size * 512)) conv=sparse status=none

  home_type="$(blkid -p -o value -s TYPE -O $((home_start * 512)) "$home_raw")"
  home_uuid="$(blkid -p -o value -s UUID -O $((home_start * 512)) "$home_raw")"
  if [[ -z "$home_uuid" ]]; then
    echo "the home partition has no filesystem UUID" >&2
    return 1
  fi
  if [[ "$expected_encrypted" == 1 && "$home_type" != "crypto_LUKS" ]]; then
    echo "expected a LUKS home partition, found $home_type" >&2
    return 1
  fi
  if [[ "$expected_encrypted" == 0 && "$home_type" == "crypto_LUKS" ]]; then
    echo "unexpected LUKS home partition" >&2
    return 1
  fi
  if [[ "$mode" == existing && "$home_uuid" != "$expected_uuid" ]]; then
    echo "existing /home was reformatted: $expected_uuid became $home_uuid" >&2
    return 1
  fi

  debugfs -R "cat /etc/fstab" "$run/root.ext4" >"$run/fstab" 2>/dev/null
  if [[ "$home_type" == "crypto_LUKS" ]]; then
    if ! grep -Eq '[[:space:]]/home([[:space:]]|$)' "$run/fstab"; then
      echo "the installed fstab does not mount /home from the encrypted disk" >&2
      cat "$run/fstab" >&2
      return 1
    fi
    echo "[$mode] home is LUKS2; inner ownership is checked at boot" >&2
    return 0
  fi
  if ! grep -Fq "$home_uuid" "$run/fstab"; then
    echo "the installed fstab does not mount /home from the second disk" >&2
    cat "$run/fstab" >&2
    return 1
  fi

  debugfs -R "stat /user" "$run/home.ext4" >"$run/user.stat" 2>/dev/null
  if ! grep -Eq 'User: +1000' "$run/user.stat" ||
    ! grep -Eq 'Group: +100' "$run/user.stat"; then
    echo "the primary home directory is not owned by 1000:100" >&2
    cat "$run/user.stat" >&2
    return 1
  fi
}

run_case() {
  local mode="$1"
  local run="$WORK/run-$STAMP-$mode"
  local iso disk vars install_log boot_log home_disk existing_uuid encrypted
  local qemu_pid install_status finished qemu_status deadline grace boot_ok

  encrypted=0
  if [[ "$HOME_ENCRYPT" == 1 && "$mode" != none ]]; then
    encrypted=1
  fi
  mkdir -p "$run"
  if [[ -n "${ISO:-}" ]]; then
    iso="$ISO"
  else
    iso="$(build_iso "$mode")"
  fi
  if [[ ! -f "$iso" ]]; then
    echo "ISO not found: $iso" >&2
    return 1
  fi

  disk="$run/target.qcow2"
  vars="$run/OVMF_VARS.fd"
  install_log="$run/install-console.log"
  boot_log="$run/boot-console.log"
  home_disk=""

  qemu-img create -f qcow2 "$disk" "$IMAGE_SIZE" >/dev/null
  cp "$ovmf/FV/OVMF_VARS.fd" "$vars"
  chmod u+w "$vars"

  if [[ "$mode" == reformat ]]; then
    home_disk="$run/home.qcow2"
    create_home_disk "$mode" "$home_disk" >/dev/null
  elif [[ "$mode" == existing ]]; then
    home_disk="$run/home.raw"
    existing_uuid="$(create_home_disk "$mode" "$home_disk")"
  fi

  local qemu_args=(
    -accel "${ACCEL:-kvm}"
    -m 6144
    -smp 4
    -display none
    -monitor none
    -no-reboot
    -drive "if=pflash,format=raw,readonly=on,file=$ovmf/FV/OVMF_CODE.fd"
    -drive "if=pflash,format=raw,file=$vars"
    -netdev "user,id=net0"
    -device "virtio-net-pci,netdev=net0"
  )
  local -a home_args=()
  if [[ -n "$home_disk" ]]; then
    home_args=(-drive "file=$home_disk,if=virtio")
  fi

  echo "[$mode] installing to $disk"
  set +e
  qemu-system-x86_64 "${qemu_args[@]}" -serial "file:$install_log" \
    -drive file="$iso",media=cdrom,readonly=on \
    -drive file="$disk",if=virtio "${home_args[@]}" &
  qemu_pid=$!
  install_status=0
  finished=0
  deadline=$((SECONDS + INSTALL_TIMEOUT))
  while kill -0 "$qemu_pid" 2>/dev/null; do
    if grep -q "installation finished" "$install_log" 2>/dev/null; then
      finished=1
      break
    fi
    if grep -q "installation failed" "$install_log" 2>/dev/null; then
      echo "[$mode] the installer reported a failure" >&2
      kill "$qemu_pid" 2>/dev/null || true
      install_status=1
      break
    fi
    if ((SECONDS >= deadline)); then
      echo "[$mode] install run exceeded ${INSTALL_TIMEOUT}s without finishing" >&2
      kill "$qemu_pid" 2>/dev/null || true
      install_status=124
      break
    fi
    sleep 5
  done
  if ((finished)); then
    grace=$((SECONDS + 120))
    while kill -0 "$qemu_pid" 2>/dev/null && ((SECONDS < grace)); do
      sleep 2
    done
    kill "$qemu_pid" 2>/dev/null || true
  fi
  wait "$qemu_pid" 2>/dev/null
  qemu_status=$?
  if ((install_status == 0 && !finished)); then
    install_status=$qemu_status
  fi
  set -e
  if [[ "$install_status" -ne 0 ]]; then
    echo "[$mode] install run exited with $install_status" >&2
    tail -n 40 "$install_log" >&2
    return 1
  fi
  if ! grep -q "installation finished" "$install_log"; then
    echo "[$mode] the installer did not report completion" >&2
    tail -n 40 "$install_log" >&2
    return 1
  fi

  if [[ -n "$home_disk" ]]; then
    verify_home "$mode" "$disk" "$home_disk" "${existing_uuid:-}" "$run" "$encrypted"
  fi

  echo "[$mode] booting the installed disk"
  boot_ok=0
  set +e
  timeout "$BOOT_TIMEOUT" qemu-system-x86_64 "${qemu_args[@]}" -serial "file:$boot_log" \
    -drive file="$disk",if=virtio "${home_args[@]}" &
  qemu_pid=$!
  deadline=$((SECONDS + BOOT_TIMEOUT))
  while ((SECONDS < deadline)); do
    if grep -q "login:" "$boot_log" 2>/dev/null; then
      boot_ok=1
      break
    fi
    if ((encrypted)) && grep -Eqi "passphrase" "$boot_log" 2>/dev/null; then
      boot_ok=1
      break
    fi
    if ! kill -0 "$qemu_pid" 2>/dev/null; then
      break
    fi
    sleep 5
  done
  kill "$qemu_pid" 2>/dev/null || true
  wait "$qemu_pid" 2>/dev/null
  set -e

  if ((!boot_ok)); then
    echo "[$mode] the installed system did not reach a login or passphrase prompt" >&2
    tail -n 40 "$boot_log" >&2
    return 1
  fi

  echo "[$mode] ok: the installed system boots"
  echo "[$mode] logs: $install_log $boot_log"
}

for mode in $HOME_MODES; do
  run_case "$mode"
done
