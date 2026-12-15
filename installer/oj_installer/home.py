"""Optional second drive mounted as /home.

The step runs between ``disk.prepare`` and ``hardware.prepare`` so
``nixos-generate-config`` records the external home filesystem. Reformat mode
writes one GPT partition on a whole disk; existing mode mounts a partition
without touching it. Both modes normalize the primary user directory after the
mount.
"""

import os
import subprocess
import tempfile

from . import disk, paths, preflight

MODE_NONE = "none"
MODE_REFORMAT = "reformat"
MODE_EXISTING = "existing"
HOME_MODES = (MODE_NONE, MODE_REFORMAT, MODE_EXISTING)
SUPPORTED_FILESYSTEMS = ("ext4", "btrfs", "xfs", "f2fs")
LUKS_FILESYSTEM = "crypto_luks"
MAPPER_NAME = "crypthome"
MAPPER_PATH = "/dev/mapper/" + MAPPER_NAME

ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
DEFAULT_UID = 1000
DEFAULT_GID = 100


class HomeError(Exception):
    pass


def target_home():
    return paths.TARGET / "home"


def _log(reporter, text):
    if reporter is not None and hasattr(reporter, "log"):
        reporter.log(text)


def _report():
    try:
        return preflight.block_report()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise HomeError("could not read the block device report: {}".format(error))


def _block_index(report):
    index = {}

    def walk(node, parent_disk):
        path = node.get("path")
        if path:
            index[os.path.realpath(path)] = {"node": node, "disk": parent_disk}
        for child in node.get("children") or []:
            walk(child, node if node.get("type") == "disk" else parent_disk)

    for node in report.get("blockdevices", []):
        walk(node, None)
    return index


def _entry(index, device):
    if not device:
        return None
    return index.get(os.path.realpath(device))


def _live_media():
    try:
        return {os.path.realpath(item) for item in preflight.live_medium_disks()}
    except (OSError, ValueError):
        return set()


def _has_mountpoints(node):
    if any(node.get("mountpoints") or []):
        return True
    return any(_has_mountpoints(child) for child in node.get("children") or [])


def _is_esp(node):
    mountpoints = node.get("mountpoints") or []
    return (
        (node.get("parttype") or "").lower() == ESP_TYPE
        or "/boot" in mountpoints
        or "/efi" in mountpoints
    )


def _is_mounted(device, entry):
    if preflight.is_mounted(device):
        return True
    return bool(entry and _has_mountpoints(entry["node"]))


def _root_disk(settings):
    return os.path.realpath(settings.disk) if settings.disk else ""


def _is_root_disk(device, entry, settings):
    real = os.path.realpath(device)
    target = _root_disk(settings)
    if not target:
        return False
    if real == target:
        return True
    disk_node = entry.get("disk") if entry else None
    return bool(disk_node and os.path.realpath(disk_node.get("path") or "") == target)


def _filesystem(entry, device):
    detected = disk.blkid(device).lower()
    if detected and detected != "unknown":
        return detected
    node = entry["node"] if entry else {}
    return (node.get("fstype") or "").lower()


def _uuid(device):
    return disk.uuid(device)


def luks_format(device, passphrase):
    disk.run(
        [
            "cryptsetup",
            "luksFormat",
            "--type",
            "luks2",
            "--batch-mode",
            "--key-file",
            "-",
            device,
        ],
        input_text=passphrase,
    )


def luks_open(device, passphrase):
    disk.run(
        ["cryptsetup", "open", "--key-file", "-", device, MAPPER_NAME],
        input_text=passphrase,
    )
    disk.wait_for_device(MAPPER_PATH)


def luks_add_key(device, existing_passphrase, new_passphrase):
    """Add new_passphrase with a temporary mode-0600 key file, deleted immediately."""
    descriptor, key_path = tempfile.mkstemp(prefix="ojuny-home-key-")
    os.close(descriptor)
    try:
        os.chmod(key_path, 0o600)
        with open(key_path, "w", encoding="utf-8") as handle:
            handle.write(new_passphrase)
        disk.run(
            [
                "cryptsetup",
                "luksAddKey",
                "--batch-mode",
                "--key-file",
                "-",
                device,
                key_path,
            ],
            input_text=existing_passphrase,
        )
    finally:
        try:
            os.unlink(key_path)
        except OSError:
            pass


def _close_mapper():
    try:
        disk.run(["cryptsetup", "close", MAPPER_NAME])
    except disk.DiskError:
        pass


def validate(settings):
    """Raise HomeError with a named condition when the selection is unsafe."""
    mode = settings.home_mode or MODE_NONE
    if mode not in HOME_MODES:
        raise HomeError(
            "home mode must be one of {}".format(", ".join(HOME_MODES))
        )
    if mode == MODE_NONE:
        return True

    index = _block_index(_report())
    live = _live_media()

    if mode == MODE_REFORMAT:
        device = (settings.home_disk or "").strip()
        entry = _entry(index, device)
        if entry is None or entry["node"].get("type") != "disk":
            raise HomeError("reformat requires a whole disk: {}".format(device or "none"))
        node = entry["node"]
        if _is_root_disk(device, entry, settings):
            raise HomeError("refusing to use the root disk as /home")
        if os.path.realpath(device) in live:
            raise HomeError("refusing to use the live install medium as /home")
        if _is_mounted(device, entry):
            raise HomeError("refusing to use a mounted device as /home")
        if node.get("rm") or node.get("ro") or (node.get("tran") or "").lower() == "usb":
            raise HomeError("refusing to reformat a removable or USB disk as /home")
        if settings.home_filesystem not in SUPPORTED_FILESYSTEMS:
            raise HomeError(
                "home filesystem must be one of {}".format(
                    ", ".join(SUPPORTED_FILESYSTEMS)
                )
            )
        if settings.home_encrypt:
            if settings.encrypt:
                if not (settings.passphrase or ""):
                    raise HomeError(
                        "root encryption passphrase is required for encrypted /home"
                    )
            elif len(settings.home_passphrase or "") < 8:
                raise HomeError(
                    "home encryption passphrase must be at least 8 characters"
                )
        return True

    device = (settings.home_partition or "").strip()
    entry = _entry(index, device)
    if entry is None or entry["node"].get("type") != "part":
        raise HomeError("existing home requires a partition: {}".format(device or "none"))
    node = entry["node"]
    if _is_root_disk(device, entry, settings):
        raise HomeError("refusing to use the root disk as /home")
    parent = entry.get("disk")
    if parent and os.path.realpath(parent.get("path") or "") in live:
        raise HomeError("refusing to use the live install medium as /home")
    if parent and (
        parent.get("rm")
        or parent.get("ro")
        or (parent.get("tran") or "").lower() == "usb"
        or node.get("ro")
    ):
        raise HomeError("refusing to use removable or USB media as /home")
    if _is_esp(node):
        raise HomeError("refusing to use the EFI system partition as /home")
    if _is_mounted(device, entry):
        raise HomeError("refusing to use a mounted device as /home")
    filesystem = _filesystem(entry, device)
    if filesystem == LUKS_FILESYSTEM:
        if settings.encrypt:
            if not (settings.passphrase or ""):
                raise HomeError(
                    "root encryption passphrase is required for encrypted /home"
                )
            return True
        if not (settings.home_passphrase or ""):
            raise HomeError("existing LUKS /home requires a passphrase")
        return True
    if filesystem not in SUPPORTED_FILESYSTEMS:
        raise HomeError(
            "existing /home must be ext4, btrfs, xfs or f2fs, or LUKS: {}".format(
                filesystem or "unknown"
            )
        )
    return True


def format_home(device, filesystem):
    if filesystem == "ext4":
        disk.run(["mkfs.ext4", "-F", "-L", "ojuny-home", device])
    elif filesystem == "btrfs":
        disk.run(["mkfs.btrfs", "-f", "-L", "ojuny-home", device])
    elif filesystem == "xfs":
        disk.run(["mkfs.xfs", "-f", "-L", "ojuny-home", device])
    elif filesystem == "f2fs":
        disk.run(["mkfs.f2fs", "-f", "-l", "ojuny-home", device])
    else:
        raise HomeError("unknown home filesystem: {}".format(filesystem))


def prepare(settings, reporter=None):
    """Reformat or mount the selected home device at <target>/home."""
    mode = settings.home_mode or MODE_NONE
    if mode == MODE_NONE:
        return None
    validate(settings)
    os.makedirs(target_home(), exist_ok=True)

    encrypted = False
    key_source = "none"
    root_key_added = False
    if mode == MODE_REFORMAT:
        device = (settings.home_disk or "").strip()
        filesystem = settings.home_filesystem
        disk.run(["sgdisk", "--zap-all", device])
        disk.run(["sgdisk", "--new=1:0:0", "--typecode=1:8300", device])
        disk.run(["partprobe", device])
        disk.run(["udevadm", "settle"])
        partition = disk.partition_path(os.path.realpath(device), 1)
        disk.wait_for_device(partition)
        encrypted = bool(settings.home_encrypt)
        if encrypted:
            if settings.encrypt:
                passphrase = settings.passphrase
                key_source = "root"
            else:
                passphrase = settings.home_passphrase
                key_source = "home"
            luks_format(partition, passphrase)
            luks_open(partition, passphrase)
            source = MAPPER_PATH
        else:
            source = partition
        format_home(source, filesystem)
    else:
        device = (settings.home_partition or "").strip()
        filesystem = _filesystem(_entry(_block_index(_report()), device), device)
        partition = device
        if filesystem == LUKS_FILESYSTEM:
            home_secret = settings.home_passphrase or ""
            root_secret = settings.passphrase or ""
            if settings.encrypt:
                if home_secret and home_secret != root_secret:
                    open_passphrase = home_secret
                    key_source = "home"
                    root_key_added = True
                else:
                    open_passphrase = home_secret or root_secret
                    key_source = "root"
            else:
                open_passphrase = home_secret
                key_source = "home"
            luks_open(device, open_passphrase)
            if root_key_added:
                luks_add_key(device, open_passphrase, root_secret)
            encrypted = True
            source = MAPPER_PATH
            filesystem = disk.blkid(source).lower()
            if filesystem not in SUPPORTED_FILESYSTEMS:
                _close_mapper()
                raise HomeError(
                    "existing encrypted /home must be ext4, btrfs, xfs or f2fs: {}".format(
                        filesystem or "unknown"
                    )
                )
        elif filesystem in SUPPORTED_FILESYSTEMS:
            source = device
        else:
            raise HomeError(
                "existing /home must be ext4, btrfs, xfs or f2fs, or LUKS: {}".format(
                    filesystem or "unknown"
                )
            )

    _log(
        reporter,
        "home: {} {} at {}{}".format(
            mode, filesystem, target_home(), " (LUKS2)" if encrypted else ""
        ),
    )
    disk.run(["mount", "-t", filesystem, source, str(target_home())])
    settings.extras["home_mode"] = mode
    settings.extras["home_device"] = device
    settings.extras["home_partition"] = partition
    settings.extras["home_filesystem"] = filesystem
    settings.extras["home_mounted"] = True
    settings.extras["home_encrypt"] = encrypted
    settings.extras["home_mapper"] = MAPPER_PATH if encrypted else None
    settings.extras["home_key_source"] = key_source
    settings.extras["home_root_key_added"] = root_key_added
    settings.extras["home_parent_uuid"] = _uuid(partition)
    inner_uuid = _uuid(source)
    settings.extras["home_uuid"] = inner_uuid
    settings.extras["home_inner_uuid"] = inner_uuid
    return partition


def _target_ids(username):
    """Use the installed account when its passwd already exists."""
    try:
        with open(paths.TARGET_PASSWD, encoding="utf-8") as handle:
            for line in handle:
                fields = line.strip().split(":")
                if len(fields) >= 4 and fields[0] == username:
                    return int(fields[2]), int(fields[3])
    except (OSError, ValueError):
        pass
    return DEFAULT_UID, DEFAULT_GID


def chown_tree(path, uid, gid):
    os.lchown(path, uid, gid)
    for current, directories, files in os.walk(path, followlinks=False):
        for name in directories + files:
            os.lchown(os.path.join(current, name), uid, gid)


def normalize(settings, reporter=None):
    """Make <target>/home/<user> the only real home and hand it to the user."""
    if (settings.home_mode or MODE_NONE) == MODE_NONE:
        return None
    if not target_home().is_dir():
        raise HomeError("the home mount is missing: {}".format(target_home()))

    entries = sorted(
        entry.name
        for entry in os.scandir(target_home())
        if entry.is_dir(follow_symlinks=False)
        and entry.name != "lost+found"
        and not entry.name.startswith(".")
    )
    username = settings.username
    if username in entries:
        target = target_home() / username
    elif len(entries) == 1:
        target = target_home() / username
        os.rename(target_home() / entries[0], target)
    elif not entries:
        target = target_home() / username
        os.makedirs(target, exist_ok=True)
    else:
        raise HomeError(
            "existing /home has multiple user directories and none matches {}: {}".format(
                username, ", ".join(entries)
            )
        )

    os.chmod(target, 0o700)
    uid, gid = _target_ids(username)
    chown_tree(target, uid, gid)
    _log(reporter, "home: normalized {} as {}:{}".format(target, uid, gid))
    return target


def unmount(settings=None, reporter=None):
    """Unmount /home, then close the mapper; the caller's recursive unmount follows."""
    if settings is not None and not hasattr(settings, "extras"):
        reporter = settings
        settings = None

    changed = False
    if preflight.mount_source(str(target_home())):
        disk.run(["umount", str(target_home())])
        _log(reporter, "home: unmounted {}".format(target_home()))
        changed = True

    encrypted = False
    if settings is not None:
        if "home_encrypt" in settings.extras:
            encrypted = bool(settings.extras["home_encrypt"])
        else:
            encrypted = bool(settings.home_encrypt)
    if encrypted:
        disk.run(["cryptsetup", "close", MAPPER_NAME])
        _log(reporter, "home: closed {}".format(MAPPER_NAME))
        changed = True
    return changed


def describe(settings):
    mode = settings.home_mode or MODE_NONE
    if mode == MODE_NONE:
        return "none"
    if mode == MODE_REFORMAT:
        return "{} ({}, reformat{})".format(
            settings.home_disk or "not selected",
            settings.home_filesystem,
            ", LUKS" if settings.home_encrypt else "",
        )
    return "{} (existing)".format(settings.home_partition or "not selected")
