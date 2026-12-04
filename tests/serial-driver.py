#!/usr/bin/env python3
"""Tee a QEMU serial socket to a log and send Enter after the boot menu."""

import os
import select
import socket
import sys
import time

socket_path, log_path = sys.argv[1], sys.argv[2]
start = time.time()
key_deadline = start + 600

sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
while time.time() < key_deadline:
    try:
        sock.connect(socket_path)
        break
    except (FileNotFoundError, ConnectionRefusedError):
        time.sleep(0.2)
else:
    sys.exit(1)

log = open(log_path, "ab", buffering=0)
last_key = 0.0
while True:
    readable, _, _ = select.select([sock], [], [], 0.2)
    if readable:
        data = sock.recv(65536)
        if not data:
            break
        log.write(data)
    now = time.time()
    if now - start > 60 and now < key_deadline and now - last_key >= 2:
        sock.sendall(b"\r\n")
        last_key = now
log.close()
sock.close()
