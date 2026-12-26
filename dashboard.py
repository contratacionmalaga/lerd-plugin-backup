#!/usr/bin/env python3
"""API local del panel de copias de Lerd. Un solo trabajo gráfico por usuario."""
import contextlib
import fcntl
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess as sp
import sys
import tarfile
import time
from types import SimpleNamespace

import backup as b
import lerd_api
import lerd_host
import boundaries
import sql_restore

DATA = b.DATA
STATE = b.private("catalog-job.json")
LOCK = b.private("dashboard.lock")
DEFAULT = b.COPIES
ACTIONS = ("create", "verify", "restore", "portable")
check = b.check


def registered():
    return {b.ident(s["name"]): Path(s["path"]).resolve() for s in b.registered()}


def destination(raw, restore=False):
    base = b.RESTORES if restore else DEFAULT
    path = b.confined(raw, base)
    if restore:
        check(path != base and not os.path.lexists(path),
              "El destino ya existe. Escribe el nombre de una carpeta nueva.")
    else:
        check(not path.exists() or path.is_dir(), "El destino debe ser una carpeta.")
    return path


def browse(data):
    base = b.RESTORES if data.get("restore") is True else DEFAULT
    path = b.confined(data.get("path") or base, base)
    check(path.is_dir(), "No se encuentra la carpeta.")
    files, folders = [], []
    for entry in path.iterdir():
        if entry.name.startswith(".") or entry.is_symlink():
            continue
        try:
            if entry.is_dir() and entry.name != b.snapshots.STORE:
                folders.append(entry.name)
            elif entry.name.endswith((".gpg", b.snapshots.SUFFIX)) and entry.is_file():
                files.append([entry.name, entry.stat().st_size, int(entry.stat().st_mtime)])
        except OSError:
            continue
    parent = str(path.parent) if path != base else None
    return dict(path=str(path), parent=parent, folders=sorted(folders, key=str.casefold),
                files=sorted(files, key=lambda x: -x[-1]))


def save(job):
    tmp = DATA / (secrets.token_hex(12) + ".tmp")
    with tmp.open("x") as f:
        json.dump(job, f, ensure_ascii=False)
    tmp.replace(STATE)


def alive(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    return False


def status():
    with LOCK.open("a") as f:
        busy = alive(f)
        job = json.loads(STATE.read_text()) if STATE.exists() else None
        if job and not busy and job["state"] == "running":
            job.update(state="error", message="El proceso se interrumpió. Revisa el destino antes de reintentar.")
            save(job)
        return job


def summary(plans):
    return [dict(name=b.ident(name), component=v.get("component"), batch=v.get("batch"),
                 maria=bool(v["sql"]) and all(x.get("engine") == "mariadb" for x in v["sql"]), inactive=bool(v.get("transfer") or v.get("phpBundle")), databases=[b.dbname(x["database"]) for x in v["sql"]],
                 sql=b.sql_selection({name: v}), missing=v.get("missing", []), extra=v.get("extra")) for name, v in plans.items()]


def arguments(data):
    action = data.get("action")
    check(not any(data.get(flag) for flag in (
        "images", "accounts", "php", "link", "extras", "adapt", "replaceRoot", "repair", "probe", "write"
    )), "Esta edición no activa recursos externos.")
    check(action in ACTIONS, "Operación no válida.")
    site = b.ident(data["site"]) if data.get("site") else None
    password = data.get("password")
    check(isinstance(password, str) and 12 <= len(password) <= 1024 and len(password.encode()) <= 1024
          and not any(c in password for c in "\x00\r\n"), "Introduce una contraseña de 12 caracteres como mínimo.")
    check(action == "restore" or not (data.get("linkSites") or data.get("installMaria")),
          "La vinculación y la instalación solo están disponibles al restaurar.")
    args = SimpleNamespace(action=action, site=site, passphrase=password, key_file=None)
    if action == "create":
        check(not site or site in registered(), "El proyecto ya no está vinculado.")
        args.out = destination(data.get("out"))
        args.incremental = data.get("incremental") is True
        args.testing = data.get("testing") is True
        args.allow_missing = data.get("missing") is True
        args.pair = data.get("pair") is True
        if args.pair:
            args.expected_sql = data.get("expectedSql")
            check(site and not args.allow_missing and not args.incremental and isinstance(args.expected_sql, list)
                  and args.expected_sql, "Elige un proyecto y revisa sus bases de MariaDB.")
    else:
        args.file = b.confined(data.get("file"), DEFAULT)
        check(args.file.is_file() and args.file.suffix in (".gpg", b.snapshots.SUFFIX), "Selecciona un archivo .gpg o .lerd-snapshot.")
        if action == "portable":
            check(args.file.suffix == b.snapshots.SUFFIX and not site and data.get("whole") is True,
                  "La copia portátil incluye todos los proyectos de la instantánea.")
        if action == "restore":
            check(data.get("confirmed") is True, "Confirma la restauración.")
            args.to = destination(data.get("to"), True)
            check(not data.get("extras"), "Los volúmenes externos solo se extraen.")
            args.import_db = data.get("sql") is True
            args.service = b.ident(data["service"]) if data.get("service") else None
            check(args.import_db or not args.service, "Selecciona la importación SQL.")
            args.install_maria = data.get("installMaria")
            if args.install_maria is not None:
                check(args.import_db and args.service and data.get("allowInstall") is True
                      and isinstance(args.install_maria, dict) and isinstance(args.install_maria.get("tag"), str),
                      "Confirma la instalación de MariaDB.")
            args.link_sites = data.get("linkSites") is True
            if args.link_sites:
                args.approved_sites = data.get("approvedSites")
                check(data.get("trustedCode") is True and isinstance(args.approved_sites, list)
                      and args.approved_sites, "Confirma los proyectos y la ejecución de su código.")
            if args.import_db:
                args.confirmed_sql = data.get("confirmedSql")
                check(data.get("trusted") is True and isinstance(args.confirmed_sql, list)
                      and args.confirmed_sql, "Confirma que confías en el SQL de la copia.")
    return args


def start(data):
    args = arguments(data)
    with LOCK.open("a") as f:
        check(not alive(f), "Ya hay una operación en curso.")
        job = dict(id=secrets.token_hex(12), state="running", action=args.action, site=args.site,
                   started=int(time.time()), message="Preparando la operación…")
        if args.action != "create":
            job["file"] = str(args.file)
        save(job)
        # Pass the password in an anonymous pipe, never in argv, logs, state or environment.
        proc = sp.Popen([sys.executable, "-B", __file__, "worker", str(f.fileno())],
                        stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL, cwd=DATA,
                        start_new_session=True, pass_fds=(f.fileno(),))
        with proc.stdin:
            proc.stdin.write(json.dumps(data, ensure_ascii=False).encode())
        return job


def explain(exc):
    if isinstance(exc, sp.CalledProcessError):
        return "Lerd no pudo exportar la base de datos. Comprueba el servicio y sus permisos."
    if isinstance(exc, (tarfile.TarError, EOFError, BrokenPipeError)) or "GPG" in str(exc):
        return "No se pudo procesar la copia. Comprueba la contraseña y la integridad del archivo."
    if isinstance(exc, (OSError, ValueError)) and not isinstance(exc, (json.JSONDecodeError, UnicodeError)):
        return str(exc)[:480] or "No se pudo procesar el archivo."
    return "No se pudo completar la operación. Revisa el archivo, la configuración y los servicios locales."


class Progress:
    def __init__(self, job):
        self.job = job
        self.line = ""

    def write(self, text):
        self.line += text
        if "\n" in self.line:
            msg, self.line = self.line.split("\n", 1)
            if msg.startswith(("Vinculando ", "Instalando ", "Guardando ", "Exportando ", "Importando en ", "Archivos restaurados:",
                               "Verificado:", "Datos instalados:")):
                self.job.update(message=msg[:300])
                if msg.startswith("Archivos restaurados:"):
                    self.job["path"] = msg.partition(": ")[2]
                save(self.job)
        return len(text)

    def flush(self):
        pass


def worker():
    boundaries.isolate_token()
    job = json.loads(STATE.read_text())
    args = None
    try:
        args = arguments(json.load(sys.stdin))
        with contextlib.redirect_stdout(Progress(job)):
            if args.action == "create":
                job.update(message="Consultando bases de datos…")
                save(job)
                plans = b.inventory(args.site, args.testing)
                if args.pair:
                    def progress(kind, phase, results):
                        job.update(component=kind, phase=phase, parts=list(results))
                        job["message"] = "Verificando el archivo cifrado…" if phase == "verifying" else "Preparando la copia…"
                        save(job)
                    parts = b.create_pair(args, plans, progress)
                    job.update(path=parts[0]["path"], size=sum(part["size"] for part in parts))
                else:
                    path = b.create(args, plans)
                    size = json.loads(path.read_text())["added"] if args.incremental else path.stat().st_size
                    job.update(path=str(path), size=size, incremental=args.incremental)
            elif args.action == "portable":
                job.update(message="Preparando y verificando la copia portátil…")
                save(job)
                path, plans = b.portable(args)
                job.update(path=str(path), size=path.stat().st_size)
            else:
                job.update(message="Descifrando y verificando…", file=str(args.file))
                save(job)
                plans = b.read_copy(args)
                if args.action == "restore":
                    job.update(path=str(args.to), imported=args.import_db, linked=getattr(args, "linked", []),
                               definers=getattr(args, "definers", 0))
                elif any(plan["sql"] for plan in plans.values()):
                    try:
                        job["targets"] = sorted(sql_restore.available())
                    except (OSError, ValueError, KeyError):
                        job["targets"] = []
                    if any(db["service"].split("-")[0] == "mariadb" for p in plans.values() for db in p["sql"]):
                        try:
                            job["maria"] = lerd_host.maria_versions()
                        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
                            job["maria"] = []
            job.update(projects=summary(plans))
        job.update(state="done", message={"create": "Copia cifrada creada", "verify": "Copia verificada",
                                         "portable": "Copia portátil verificada",
                                         "restore": ("Archivos y bases restaurados" if job.get("imported")
                                                     else "Restauración completada")}[args.action])
        if job.get("parts"):
            job["message"] = "Código y MariaDB verificados por separado."
        if args.action == "restore" and any(p["extra"] for p in job["projects"]):
            job["message"] = ("Archivos y bases restaurados. Volúmenes sin activar." if args.import_db
                              else "Archivos restaurados. Volúmenes sin activar.")
    except Exception as exc:
        job.update(state="error", message=explain(exc))
        if job.get("action") == "restore" and getattr(args, "published", False):
            job["path"] = str(args.to)
    job.update(finished=int(time.time()))
    save(job)


PREFS = b.private("catalog-preferences.json")
INTERVALS = (0, 1, 6, 12, 24, 168)


def preferences(private=False):
    data = {"out": str(DEFAULT), "hours": 0, "site": "", "testing": False,
            "incremental": False, "last": 0}
    if PREFS.exists():
        check(not PREFS.is_symlink() and not PREFS.stat().st_mode & 0o077, "Unsafe settings permissions")
        data.update(json.loads(PREFS.read_text()))
        destination(data["out"])
    if not private:
        data.pop("password", None)
    return data


def write_preferences(data):
    tmp = DATA / (secrets.token_hex(12) + ".tmp")
    with tmp.open("x", encoding="utf-8") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(data, f)
    tmp.replace(PREFS)


def configure(data):
    with b.private("settings.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        hours = data.get("hours", 0)
        check(type(hours) is int and hours in INTERVALS, "Invalid interval")
        out = destination(data.get("out"))
        site = b.ident(data["site"]) if data.get("site") else ""
        check(not site or site in registered(), "Unknown site")
        prefs = dict(out=str(out), hours=hours, site=site, testing=data.get("testing") is True,
                     incremental=data.get("incremental") is True, last=0)
        if prefs["incremental"]:
            check(shutil.which("restic"), "Install restic >= 0.17 first.")
        if hours:
            check(out.is_dir(), "Create the destination folder before scheduling.")
            check(data.get("consent") is True, "Confirm local passphrase storage")
            password = data.get("password")
            arguments(dict(prefs, action="create", password=password))
            prefs["password"] = password
            prefs["last"] = int(time.time())
        write_preferences(prefs)
        return preferences()


def tick():
    if not PREFS.exists():
        return
    with b.private("settings.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        prefs = preferences(private=True)
        now = int(time.time())
        if not prefs["hours"] or now < prefs["last"] + prefs["hours"] * 3600:
            return
        if not destination(prefs["out"]).is_dir():
            raise ValueError("Scheduled destination not mounted or missing")
        if (status() or {}).get("state") == "running":
            return
        job = start(dict(prefs, action="create", scheduled=True))
        prefs["last"] = now
        write_preferences(prefs)
        print("Started scheduled backup", job["id"])


def recent():
    copies = []
    for folder in {DEFAULT, destination(preferences()["out"])}:
        if not folder.is_dir() or folder.is_symlink() or not os.access(folder, os.R_OK | os.X_OK):
            continue
        for path in folder.iterdir():
            try:
                if path.name.endswith((".tar.gz.gpg", b.snapshots.SUFFIX)) and not path.is_symlink() and path.is_file():
                    stat = path.stat()
                    copies.append([str(path), stat.st_size, int(stat.st_mtime)])
            except OSError:
                continue
    return sorted(copies, key=lambda x: -x[-1])[:5]


def reveal(which):
    # The caller selects a known location. Paths are never accepted from the page.
    if which == "copies":
        folder = b.confined(DEFAULT, DEFAULT)
    else:
        job = status()
        check(job and (job["state"] == "done" or (job.get("parts") and job["state"] == "error")),
              "La operación aún no ha terminado.")
        action = job["action"]
        if which == "volumes":
            check(action == "restore" and any(p.get("extra") for p in job.get("projects", [])),
                  "No se han extraído volúmenes.")
            folder = b.confined(Path(job["path"]) / b.META, b.RESTORES)
        elif which == "result" and action == "restore":
            folder = b.confined(job["path"], b.RESTORES)
        else:
            check(which == "result" and action in ("create", "verify", "portable"), "Carpeta no válida.")
            path = job["parts"][0]["path"] if job.get("parts") else job.get("path")
            file = b.confined(job["file"] if action == "verify" else path, DEFAULT)
            check(file.is_file(), "No se encuentra la copia.")
            folder = file.parent
    check(folder.is_dir(), "No se encuentra la carpeta.")
    try:
        b.request("open-folder", body=json.dumps({"path": str(folder)}).encode())
        return {"opened": True}
    except (ValueError, OSError):
        return {"opened": False, "path": str(folder)}


def api(op, data):
    if op in ("state", "status"):
        current = status()
        if current:
            if current.get("parts"):
                if current["state"] != "running":
                    for part in current["parts"]:
                        part["download"] = lerd_api.download_path(dict(state="done", action="create", path=part["path"]))
            else:
                current["download"] = lerd_api.download_path(current)
    if op == "state":
        return dict(job=current, home=str(b.RESTORES), default=preferences()["out"], prefs=preferences(), restic=bool(shutil.which("restic")), cli=str(DEFAULT),
                    recent=recent(),
                    sites=list(registered()))
    if op == "status":
        job = current
        return dict(job=job, recent=recent() if job and job["state"] == "done" else None)
    if op == "browse":
        if "reveal" in data:
            check(os.environ.get("LERD_METHOD") == "POST", "Se requiere POST.")
            check(set(data) == {"reveal"}, "Carpeta no válida.")
            return reveal(data["reveal"])
        return browse(data)
    if op == "plan":
        if "mariaTag" in data:
            check(os.environ.get("LERD_METHOD") == "POST", "Se requiere POST.")
            return dict(estimate=lerd_host.quote(data["mariaTag"]))
        with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
            plans = b.inventory(data.get("site") or None, data.get("testing") is True)
        pending = [db for p in plans.values() for db in p["unlisted"]]
        return dict(projects=summary(plans), warning=", ".join(pending))
    if op == "settings":
        check(os.environ.get("LERD_METHOD") == "POST", "Se requiere POST.")
        return dict(prefs=configure(data))
    if op == "run":
        check(os.environ.get("LERD_METHOD") == "POST", "Se requiere POST.")
        return dict(job=start(data))
    raise ValueError("Operación desconocida")


if __name__ == "__main__":
    b.prepare()
    if sys.argv[1] == "tick":
        tick()
    elif sys.argv[1] == "worker":
        with os.fdopen(int(sys.argv[2]), "a"):
            worker()
    else:
        try:
            body = sys.stdin.buffer.read(8193) if os.environ.get("LERD_METHOD") == "POST" else b""
            check(len(body) <= 8192, "Solicitud demasiado larga.")
            data = json.loads(body or b"{}")
            check(isinstance(data, dict), "Petición no válida.")
            print(json.dumps(api(sys.argv[1], data)))
        except Exception as exc:
            print(json.dumps({"error": explain(exc)}))
