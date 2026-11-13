"""Start the scanning prototype:

    python -m yarats.web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json

Then open one of the printed links on your phone (same Wi-Fi as this computer).
"""
from __future__ import annotations

import argparse
import secrets
import socket
from pathlib import Path

import uvicorn

from .app import create_app


def lan_addresses() -> list[str]:
    ips = set()
    try:                                  # the address used for outgoing traffic
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # nothing is actually sent
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def access_code(data_dir: Path, given: str | None) -> str:
    """Reuse the code across restarts so the phone stays signed in."""
    if given:
        return given
    f = data_dir / "access_code.txt"
    if f.exists():
        return f.read_text().strip()
    data_dir.mkdir(parents=True, exist_ok=True)
    code = secrets.token_urlsafe(9)
    f.write_text(code + "\n")
    return code


def main() -> None:
    p = argparse.ArgumentParser(description="YARATS scanning prototype")
    p.add_argument("--rat", required=True, help="RAT file (yarats/rat-v1 JSON)")
    p.add_argument("--key", required=True, help="answer key written by build_sheets")
    p.add_argument("--data", default="data", help="folder for the database and photos (default: data)")
    p.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = reachable from other devices on the network")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--code", help="access code (default: saved in <data>/access_code.txt)")
    a = p.parse_args()

    data = Path(a.data)
    code = access_code(data, a.code)
    app = create_app(a.rat, a.key, data, token=code)
    rat = app.state.rat

    print(f"\n  YARATS scanner · {rat.title}\n")
    print("  On this computer:")
    print(f"    http://localhost:{a.port}/?t={code}")
    ips = lan_addresses() if a.host == "0.0.0.0" else []
    if ips:
        print("  On your phone (same Wi-Fi):")
        for ip in ips:
            print(f"    http://{ip}:{a.port}/?t={code}")
    print("  Phone can't connect? See README: 'Scanning from a phone'.")
    print("  Through a tunnel, add the code to the tunnel's address:  https://…trycloudflare.com/?t=" + code)
    print()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
