"""Launch the unpacked Windows edition on this computer only."""
import argparse
import os
from pathlib import Path
import socket
import threading
import time
import webbrowser

import uvicorn


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8730)
    options = parser.parse_args()
    os.chdir(ROOT)
    for name in ("TRAVEL_PREVIEW_HOST", "TRAVEL_PREVIEW_DB", "TRAVEL_PREVIEW_INVITE", "TRAVEL_PREVIEW_TUNNEL_EVENTS"):
        os.environ.pop(name, None)
    os.environ["PATH"] = str(ROOT / "runtime" / "node") + os.pathsep + os.environ.get("PATH", "")
    from backend.app.main import app

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(("127.0.0.1", options.port))
        except OSError as error:
            if getattr(error, "winerror", None) != 10048:
                raise
            listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, loop="asyncio", http="h11", access_log=False))

        def show_when_ready():
            for _ in range(100):
                if server.started:
                    print(f"Xingjian: {url}", flush=True)
                    if not options.no_browser:
                        webbrowser.open(url)
                    return
                time.sleep(.1)

        threading.Thread(target=show_when_ready, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
