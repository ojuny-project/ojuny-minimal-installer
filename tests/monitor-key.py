#!/usr/bin/env python3
"""Switch a QEMU graphical boot menu to the text menu."""

import socket
import sys
import time

sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
sock.settimeout(2)
sock.connect(sys.argv[1])
time.sleep(1)
for _ in range(150):
    sock.sendall(b"sendkey t\n")
    time.sleep(2)
sock.close()
