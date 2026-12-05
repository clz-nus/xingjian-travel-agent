"""Smoke-test an extracted Windows release with isolated settings and data."""
from pathlib import Path
from zipfile import ZipFile
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid

import httpx


def check(package):
    with tempfile.TemporaryDirectory(prefix="行间 portable test ") as folder:
        temp = Path(folder)
        with ZipFile(package) as archive:
            assert not any(part.startswith(".env") or part == "data"
                           for name in archive.namelist()
                           for part in name.split("/")[:2])
            assert not any(Path(name).suffix in {".db", ".sqlite", ".sqlite3"} for name in archive.namelist())
        subprocess.run(["tar.exe", "--exclude=*.map", "--exclude=*.d.ts", "--exclude=*.d.mts",
                        "-xf", str(package), "-C", str(temp)], check=True)
        print("Distribution extracted.", flush=True)
        app = next(temp.iterdir())
        env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA") if key in os.environ}
        env["PATH"] = str(Path(env["SystemRoot"]) / "System32")
        env["PYTHONUTF8"] = "1"
        logs = temp / "boot.log"
        with logs.open("wb") as output:
            proc = subprocess.Popen([str(app / "runtime/python/python.exe"), str(app / "scripts/portable_entry.py"),
                                     "--no-browser", "--port", "0"], cwd=temp, env=env,
                                    stdout=output, stderr=subprocess.STDOUT)
        try:
            for _ in range(360):
                log = logs.read_text(encoding="utf-8", errors="replace")
                ready = re.search(r"Xingjian: (http://127\.0\.0\.1:\d+)", log)
                if ready:
                    break
                if proc.poll() is not None:
                    raise RuntimeError(f"Portable process exited {proc.returncode}: " + logs.read_text(encoding="utf-8", errors="replace"))
                time.sleep(.25)
            else:
                raise RuntimeError(log)
            with httpx.Client(base_url=ready[1], timeout=15, trust_env=False) as client:
                homepage = client.get("/").raise_for_status().text
                script = re.search(r'src="(/assets/[^"]+)"', homepage)[1]
                assert client.get(script).is_success
                flags = client.get("/api/v1/capabilities").json()
                assert flags["default_mode"] == "demo" and not flags["model_configured"]
                account = client.get("/api/v1/account").json()
                assert account["configuration"]["rail"]["node_available"] and account["configuration"]["rail"]["installed"]
                assert account["configuration"]["flyai"]["installed"]
                assert not client.get("/api/v1/conversations").json()["sessions"]
                trip = client.post("/api/v1/conversations", json={"mode": "demo"}).raise_for_status().json()
                route = "/api/v1/conversations/" + trip["id"]
                turn = client.post(route + "/turns", json={"text": "帮我查一下杭州西湖",
                                   "expected_revision": trip["revision"], "references": [],
                                   "client_request_id": str(uuid.uuid4())}).raise_for_status().json()
                events = client.get("/api/v1/turns/" + turn["turn_id"] + "/events").raise_for_status().text
                assert "turn.completed" in events and "turn.failed" not in events
                assert client.get(route + "/places", params={"q": "西湖", "city": "杭州"}).json()["results"]
                assert client.get(route + "/export", params={"format": "pdf"}).content.startswith(b"%PDF")
                settings = {"profile": {"name": "Portable test"}, "settings": {}, "keys": {}}
                assert client.post("/api/v1/account", json=settings).raise_for_status().json()["profile"]["name"] == "Portable test"
                assert (app / ".env.local").exists()
                assert (app / "data/travel.db").exists()
            rail = subprocess.run([str(app / "runtime/node/node.exe"), str(app / "services/rail/query.mjs")],
                                  cwd=app, input='{"probe":true}\n', capture_output=True, text=True, timeout=25)
            assert rail.returncode == 0 and json.loads(rail.stdout)["ok"], rail.stdout + rail.stderr
            print("PORTABLE: demo startup, assets, chat, places, PDF, settings, clean database, rail MCP: PASS")
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    check(Path(sys.argv[1]))
