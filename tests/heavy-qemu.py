#!/usr/bin/env python3
"""Boot an ISO under QEMU and wait for text on serial or the VGA screen."""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--iso", required=True)
    parser.add_argument("--firmware", choices=["bios", "uefi"], default="bios")
    parser.add_argument("--mode", choices=["serial", "screen"], default="serial")
    parser.add_argument("--log", required=True)
    parser.add_argument("--expect", action="append", default=[])
    parser.add_argument("--forbid", action="append", default=[])
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--settle", type=int, default=0)
    parser.add_argument("--memory", default="6144")
    parser.add_argument("--ovmf")
    return parser.parse_args()


def read_until(sock, needle, timeout=5):
    sock.settimeout(timeout)
    data = b""
    deadline = time.time() + timeout
    while needle not in data and time.time() < deadline:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        data += chunk
    return data


def monitor_command(monitor, command, timeout=10):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(monitor)
    try:
        read_until(sock, b"(qemu)", timeout)
        sock.sendall(command.encode() + b"\n")
        return read_until(sock, b"(qemu)", timeout).decode(errors="replace")
    finally:
        sock.close()


def wait_for_socket(monitor, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(monitor):
            return True
        time.sleep(1)
    return False


def send_enter(monitor):
    if not wait_for_socket(monitor):
        return
    time.sleep(5)
    for _ in range(60):
        try:
            monitor_command(monitor, "sendkey ret", timeout=5)
        except (OSError, socket.timeout):
            return
        time.sleep(2)


def read_text(path):
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except FileNotFoundError:
        return ""


def screen_text(monitor, work):
    if not os.path.exists(monitor):
        return ""
    parts = []
    screen = os.path.join(work, "screen.ppm")
    try:
        os.unlink(screen)
    except FileNotFoundError:
        pass
    monitor_command(monitor, "screendump " + screen)
    for _ in range(20):
        if os.path.exists(screen) and os.path.getsize(screen) > 0:
            break
        time.sleep(0.2)
    if os.path.exists(screen):
        result = subprocess.run(
            ["tesseract", screen, "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
        )
        parts.append(result.stdout)
    vga = os.path.join(work, "vga.bin")
    try:
        os.unlink(vga)
    except FileNotFoundError:
        pass
    monitor_command(monitor, "pmemsave 0xb8000 0x8000 " + vga)
    if os.path.exists(vga):
        data = open(vga, "rb").read()
        parts.append("".join(chr(data[i]) if 32 <= data[i] < 127 else " " for i in range(0, len(data), 2)))
    return "\n".join(parts)


def qemu_command(args, work):
    command = [
        "qemu-system-x86_64",
        "-m",
        args.memory,
        "-smp",
        "4",
        "-display",
        "none",
        "-no-reboot",
        "-boot",
        "order=d",
    ]
    if os.access("/dev/kvm", os.W_OK):
        command += ["-accel", "kvm"]
    else:
        command += ["-accel", "tcg,thread=multi"]
    command += ["-netdev", "user,id=net0", "-device", "virtio-net-pci,netdev=net0"]
    if args.firmware == "uefi":
        if not args.ovmf:
            raise SystemExit("--ovmf is required for uefi")
        variables = os.path.join(work, "OVMF_VARS.fd")
        shutil.copyfile(os.path.join(args.ovmf, "FV", "OVMF_VARS.fd"), variables)
        os.chmod(variables, 0o600)
        command += [
            "-drive",
            "if=pflash,format=raw,readonly=on,file=" + os.path.join(args.ovmf, "FV", "OVMF_CODE.fd"),
            "-drive",
            "if=pflash,format=raw,file=" + variables,
        ]
    command += ["-monitor", "unix:" + os.path.join(work, "monitor.sock") + ",server,nowait"]
    if args.mode == "serial":
        command += ["-serial", "file:" + args.log]
    else:
        command += ["-vga", "std"]
    command += ["-drive", "file=" + args.iso + ",media=cdrom,readonly=on"]
    return command


def main():
    args = parse_args()
    work = tempfile.mkdtemp(prefix="ojuny-qemu-")
    monitor = os.path.join(work, "monitor.sock")
    error_log = os.path.join(work, "qemu.err")
    errors = open(error_log, "wb")
    process = subprocess.Popen(qemu_command(args, work), stdout=subprocess.DEVNULL, stderr=errors)
    if args.mode == "serial":
        threading.Thread(target=send_enter, args=(monitor,), daemon=True).start()
    try:
        deadline = time.time() + args.timeout
        text = ""
        while time.time() < deadline:
            if process.poll() is not None:
                break
            text = read_text(args.log) if args.mode == "serial" else screen_text(monitor, work)
            if all(item in text for item in args.expect):
                if args.settle:
                    time.sleep(args.settle)
                if args.mode == "serial":
                    text = read_text(args.log)
                else:
                    text = screen_text(monitor, work)
                break
            time.sleep(3)
        if not all(item in text for item in args.expect):
            sys.stderr.write("missing expected text: " + repr(args.expect) + "\n")
            sys.stderr.write(text[-8000:] + "\n")
            sys.stderr.write(read_text(error_log)[-4000:] + "\n")
            return 1
        for item in args.forbid:
            if item in text:
                sys.stderr.write("found forbidden text: " + repr(item) + "\n")
                sys.stderr.write(text[-8000:] + "\n")
                return 1
        return 0
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        errors.close()


if __name__ == "__main__":
    sys.exit(main())
