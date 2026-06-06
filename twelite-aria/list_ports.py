#!/usr/bin/env python3
from __future__ import annotations

from serial.tools import list_ports


def main() -> int:
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
        return 1

    for port in ports:
        print(f"{port.device}\t{port.description}\t{port.hwid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
