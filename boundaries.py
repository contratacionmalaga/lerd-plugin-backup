"""Lerd's private storage and loopback API. No fallback to user or system paths."""
import http.client
import json
import os
from pathlib import Path
import re


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def ident(name):
    check(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", name),
          "Nombre no válido")
    return name


def dbname(name):
    reserved = {"information_schema", "performance_schema", "mysql", "sys", "postgres", "template0", "template1"}
    check(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}", name)
          and name.lower() not in reserved, "Invalid or reserved database name")
    return name


DATA = Path(os.environ["LERD_PLUGIN_DATA"])
check(DATA.is_absolute() and not DATA.is_symlink() and DATA.resolve() != Path("/"), "Invalid LERD_PLUGIN_DATA")
DATA = DATA.resolve()
COPIES = DATA / "copies"
RESTORES = DATA / "restores"


def confined(raw, base):
    check(isinstance(raw, (str, Path)) and str(raw).strip() and
          not any(ord(ch) < 32 for ch in str(raw)), "Elige una ruta válida.")
    path = base / raw
    check(path.is_relative_to(base) and ".." not in path.parts, "Ruta fuera de los datos del plugin.")
    current = DATA
    for part in path.relative_to(DATA).parts:
        current /= part
        check(not current.is_symlink(), "No se admiten enlaces simbólicos.")
    return path


def private(name):
    return confined(name, DATA)


def prepare():
    os.umask(0o077)
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    for folder in (COPIES, RESTORES):
        private(folder).mkdir(mode=0o700, exist_ok=True)
    for name in ("TMPDIR", "TMP", "TEMP", "SQLITE_TMPDIR"):
        os.environ[name] = str(DATA)


def child_env():
    return {k: v for k, v in os.environ.items()
            if k != "LERD_API_TOKEN" and not k.startswith(("RESTIC_", "GPG_", "GNUPG"))}


_worker_token = None


def isolate_token():
    """Only our local HTTP client needs this token once the worker has started."""
    global _worker_token
    _worker_token = os.environ.pop("LERD_API_TOKEN", None)


def request(route, *, body=None, content_type="application/json", length=None, optional_tuning=False, head=False, installing=None):
    url = os.environ.get("LERD_API_URL", "").rstrip("/")
    match = re.fullmatch(r"http://(127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})", url)
    token = _worker_token or os.environ.get("LERD_API_TOKEN")
    check(match and token, "Lerd local API required")
    host = "::1" if match[1] == "[::1]" else "127.0.0.1"
    headers = {"X-Lerd-Plugin-Token": token}
    if body is not None:
        headers["Content-Type"] = content_type
        if length is not None:
            headers["Content-Length"] = str(length)
    connection = http.client.HTTPConnection(host, int(match[2]), timeout=4 if head else (86400 if body is not None else 120))
    try:
        connection.request("HEAD" if head else "GET" if body is None else "POST", "/api/" + route, body=body, headers=headers)
        response = connection.getresponse()
        if head:
            return response.status == 200 and response.getheader("Content-Type") == "application/octet-stream" and (
                response.getheader("Content-Disposition") or "").startswith("attachment")
        if route == "open-folder" and body is not None and response.status == 204:
            return None
        if optional_tuning and response.status in (400, 404):
            return None  # Lerd uses 400 for services without tuning support.
        check(response.status == 200, f"Lerd API error ({response.status})")
        if installing:
            check(response.getheader("Content-Type", "").split(";")[0] == "application/x-ndjson",
                  "Respuesta de instalación no válida.")
            done = False
            while line := response.readline(65537):
                check(len(line) <= 65536 and not done, "Respuesta de instalación incompleta.")
                event = json.loads(line)
                check(event.get("phase") not in ("error", "reprovisioning_failed") and not event.get("error"),
                      "Error de instalación.")
                if event.get("phase") == "done":
                    check(event.get("name") == installing, "Nombre de servicio inesperado.")
                    done = True
            check(done, "Instalación sin confirmar.")
            return True
        return json.load(response)
    finally:
        connection.close()
