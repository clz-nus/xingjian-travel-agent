"""Read the current hostname from the local SSH connector's authenticated event log."""
import json
import re
from pathlib import Path

_PUBLIC_HOST = re.compile(r"[a-z0-9]+\.app\.lhr\.life")


def current_hostname(events_file):
    try:
        with Path(events_file).open("rb") as events:
            events.seek(max(0, events.seek(0, 2) - 65536))
            lines = events.read().splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(event, dict):
            continue
        hostname = event.get("subject")
        if not isinstance(hostname, str) or not _PUBLIC_HOST.fullmatch(hostname):
            continue
        if event.get("type") == "run.localhost.tunnel.removed":
            return ""
        if event.get("type") == "run.localhost.tunnel.registered":
            return hostname
    return ""
