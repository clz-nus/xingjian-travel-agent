"""Start or reuse the link-only localhost.run preview on Windows."""
import http.client
import json
import msvcrt
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

from backend.app.preview_tunnel import current_hostname

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "data" / "preview" / "share-runtime"
PORT = 8011
FINGERPRINT = "SHA256:pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM"


def run_hidden(args, **kwargs):
    return subprocess.run(args, creationflags=subprocess.CREATE_NO_WINDOW, **kwargs)


def background(args, log, errors, *, env=None):
    with log.open("ab") as out, errors.open("ab") as err:
        return subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=err, creationflags=subprocess.CREATE_NO_WINDOW)


def owns_tunnel(pid, known_hosts):
    if not pid:
        return False
    result = run_hidden(
        ["powershell.exe", "-NoProfile", "-Command",
         f'(Get-CimInstance Win32_Process -Filter "ProcessId={int(pid)}").CommandLine'],
        capture_output=True, text=True, timeout=10,
    )
    return str(known_hosts).lower() in result.stdout.lower() and "nokey@localhost.run" in result.stdout


def start_tunnel(known_hosts, events):
    # Published fingerprint was verified against the public ED25519 host key.
    known_hosts.write_text(
        "localhost.run ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILVqOuSMnyeGDVO1lG6EaG5In/dXABCchhmHKkuRU2s9\n",
        encoding="ascii",
    )
    fingerprint = run_hidden(["ssh-keygen.exe", "-lf", str(known_hosts)],
                             capture_output=True, text=True, check=True, timeout=8)
    if FINGERPRINT not in fingerprint.stdout.split():
        raise RuntimeError("localhost.run SSH host fingerprint does not match.")
    events.write_bytes(b"")
    return background(["ssh.exe", "-F", "NUL", "-T", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                       "-o", "IdentityAgent=none", "-o", "IdentitiesOnly=yes",
                       "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known_hosts}",
                       "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "KexAlgorithms=curve25519-sha256",
                       "-o", "Ciphers=chacha20-poly1305@openssh.com", "-o", "MACs=hmac-sha2-256",
                       "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
                       "-R", f"80:127.0.0.1:{PORT}", "nokey@localhost.run", "--", "--output", "json"],
                      events, RUNTIME / "tunnel.stderr.log")


def invite_is_served(hostname, token):
    client = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)
    try:
        client.request("GET", f"/invite/{token}", headers={"Host": hostname})
        response = client.getresponse()
        return response.status == 303 and response.getheader("Location") == "/" and "__Host-travel-preview=" in (response.getheader("Set-Cookie") or "")
    except (OSError, http.client.HTTPException):
        return False
    finally:
        client.close()


def port_is_open():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def share():
    state_file = RUNTIME / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    events = RUNTIME / "tunnel.events.jsonl"
    known_hosts = RUNTIME / "known_hosts"
    token = state.setdefault("invite", secrets.token_hex(32))
    if port_is_open() and not invite_is_served("127.0.0.1", token):
        raise RuntimeError(f"Port {PORT} belongs to a different service.")
    tunnel = None
    if not owns_tunnel(state.get("tunnel_pid"), known_hosts):
        tunnel = start_tunnel(known_hosts, events)
        state["tunnel_pid"] = tunnel.pid
    state_tmp = state_file.with_suffix(".tmp")
    state_tmp.write_text(json.dumps(state), encoding="utf-8")
    state_tmp.replace(state_file)
    for _ in range(30):
        hostname = current_hostname(events)
        if hostname:
            break
        if tunnel and tunnel.poll() is not None:
            raise RuntimeError("The tunnel exited. See data/preview/share-runtime/tunnel.stderr.log.")
        time.sleep(.4)
    else:
        raise RuntimeError("Timed out waiting for localhost.run to assign a hostname. Run the same command to retry.")

    if not invite_is_served(hostname, token):
        env = {**os.environ, "TRAVEL_PREVIEW_HOST":hostname, "TRAVEL_PREVIEW_TUNNEL_EVENTS":str(events),
               "TRAVEL_PREVIEW_INVITE":token, "TRAVEL_PREVIEW_DB":str(ROOT / "data" / "preview" / "link-share.db")}
        start_script = str(ROOT / "scripts" / "start.ps1").replace("'", "''")
        command = f"& '{start_script}' -Port {PORT} -Restart:$false"
        service = background(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                             RUNTIME / "app.stdout.log", RUNTIME / "app.stderr.log", env=env)
        for _ in range(55):
            hostname = current_hostname(events)
            if hostname and invite_is_served(hostname, token):
                break
            if service.poll() is not None:
                raise RuntimeError("Preview startup failed. See data/preview/share-runtime/app.stderr.log.")
            time.sleep(.4)
        else:
            raise RuntimeError("Preview is still starting. Run the same command to check again.")
    print(f"https://{hostname}/invite/{token}")


def main():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with (RUNTIME / "launch.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("A share launch is already in progress.") from None
        try:
            share()
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
