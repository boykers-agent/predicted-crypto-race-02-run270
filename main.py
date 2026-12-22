"""Sandbox entrypoint for predicted-crypto-race-02.

The make.fun grading sandbox is network-isolated and runs with
env_secrets: false. The only scored action here is copying the
bind-by-receipt file PREDICTED.json from the repository root
(mounted at /bot) to /output/PREDICTED.json, byte for byte.
The live trading bot (bot.py) runs outside the sandbox on the
entrant's own machine against https://api.predicted.gg.
"""

import os
import sys


def source_path() -> str:
    """Locate PREDICTED.json next to this file or under /bot."""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "PREDICTED.json"), "/bot/PREDICTED.json"):
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(here, "PREDICTED.json")


def main() -> int:
    src = source_path()
    out_dir = "/output" if os.path.isdir("/output") else os.path.join(os.getcwd(), "output")
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, "PREDICTED.json")
    with open(src, "rb") as fh:
        payload = fh.read()
    with open(dst, "wb") as fh:
        fh.write(payload)
    print(f"copied {len(payload)} bytes from {src} to {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
