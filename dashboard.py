#!/usr/bin/env python3
"""API local del panel de copias de Lerd. Un solo trabajo gráfico por usuario."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess as sp
import sys
import tarfile
import time
from types import SimpleNamespace

import backup as b

DATA = b.DATA
STATE = DATA / "last-job.json"
LOCK = DATA / "dashboard.lock"
DEFAULT = b.HOME / "Backups"
ACTIONS = ("create", "verify", "restore")
check = b.check


def registered():
    return {b.ident(s["name"]): Path(s["path"]).resolve() for s in b.registered()}


def local(raw, linux=False):
    check(isinstance(raw, str) and raw.strip() and len(raw) <= 4096 and
          not any(ord(ch) < 32 for ch in raw), "Elige una ruta válida.")
    raw = raw.strip()
    if re.match(r"^[A-Za-z]:[\\/]", raw):
        raw = "/mnt/" + raw[0].lower() + raw[2:].replace("\\", "/")
    if raw == "~" or raw.startswith("~/"):
        raw = str(b.HOME) + raw[1:]
    path = Path(raw)
    check(path.is_absolute() and ".." not in path.parts, "Usa una ruta absoluta o ~/carpeta.")
    check(not path.is_symlink(), "Usa la ruta real en lugar de un enlace.")
    path = path.resolve()
    check(path.is_relative_to(b.HOME) or path.is_relative_to(DATA / "copies") or
          (not linux and re.match(r"^/mnt/[a-z](/|$)", str(path))),
          "Elige una ruta de tu carpeta local." if linux else
          "Elige una ruta de tu carpeta local o una unidad de Windows.")
    return path


def destination(raw, restore=False):
    path = local(raw, linux=restore)
    check(not any(path.is_relative_to(p) for p in [*registered().values(), b.OPEN, b.RUST]),
          "Elige un destino fuera de los sitios y sus datos.")
    if path.is_relative_to(b.HOME):
        parts = path.relative_to(b.HOME).parts
        check(not any(p.startswith(".") for p in parts) or
              (not restore and path.is_relative_to(DATA / "copies")),
              "Elige una carpeta de trabajo visible.")
    if restore:
        check(not os.path.lexists(path), "El destino ya existe. Escribe el nombre de una carpeta nueva.")
    else:
        check(not path.exists() or path.is_dir(), "El destino debe ser una carpeta.")
    return path


def browse(data):
    path = local(data.get("path") or str(b.HOME))
    check(path.is_dir(), "No se encuentra la carpeta.")
    files, folders = [], []
    for entry in path.iterdir():
        if entry.name.startswith(".") or entry.is_symlink():
            continue
        try:
            if entry.is_dir():
                folders.append(entry.name)
            elif entry.name.endswith((".gpg", b.snapshots.SUFFIX)) and entry.is_file():
                files.append([entry.name, entry.stat().st_size, int(entry.stat().st_mtime)])
        except OSError:
            continue
    try:
        parent = str(local(str(path.parent)))
    except ValueError:
        parent = None
    return dict(path=str(path), parent=parent, folders=sorted(folders, key=str.casefold),
                files=sorted(files, key=lambda x: -x[-1]))


def save(job):
    tmp = DATA / (job["id"] + ".tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False))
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
    return [dict(name=b.ident(name), databases=[b.dbname(x["database"]) for x in v["sql"]],
                 missing=v.get("missing", []), extra=v.get("extra"), admin=v.get("admin") is True,
                 maria=any(x.get("engine", "mariadb")=="mariadb" for x in v["sql"]),
                 custom=v.get("site",{}).get("runtime")=="fpm-custom",php="phpBundle" in v,
                 origin=v.get("originNet",""),envWarning=bool(v.get("envWarning")),connections=v.get("connections",[]),
                 images=[k for k,m in v.get("transfer", {}).items() if "image" in m],
                 users=sum(m.get("accounts",0) for m in v.get("transfer", {}).values())) for name, v in plans.items()]


def arguments(data):
    action = data.get("action")
    check(action in ACTIONS, "Operación no válida.")
    site = b.ident(data["site"]) if data.get("site") else None
    password = data.get("password")
    check(isinstance(password, str) and 12 <= len(password) <= 1024 and len(password.encode()) <= 1024
          and not any(c in password for c in "\x00\r\n"), "Introduce una contraseña de 12 caracteres como mínimo.")
    args = SimpleNamespace(action=action, site=site, passphrase=password, key_file=None)
    args.php_images = data.get("php") is True
    args.images = data.get("images") is True
    args.accounts = data.get("accounts") is True
    args.link_sites = action=="restore" and data.get("link") is True
    if action == "create":
        check(not site or site in registered(), "El proyecto ya no está vinculado.")
        args.out = destination(data.get("out"))
        args.incremental = data.get("incremental") is True
        args.testing = data.get("testing") is True
        args.allow_missing = data.get("missing") is True
    else:
        args.file = local(data.get("file"))
        check(args.file.is_file() and args.file.suffix in (".gpg", b.snapshots.SUFFIX), "Selecciona un archivo .gpg o .lerd-snapshot.")
        if action == "restore":
            check(data.get("confirmed") is True, "Confirma la restauración.")
            args.to = destination(data.get("to"), True)
            args.service = b.ident(data["service"]) if data.get("service") else None
            args.import_db = data.get("sql") is True
            args.activate_data = data.get("extras") is True
            args.adapt=data.get("adapt") is True
            args.replace_root=data.get("replaceRoot") is True
            args.repair=data.get("repair") is True
            args.network=data.get("network")
            args.probe=data.get("probe") is True
            args.write_dbs=data.get("write",[])
            check(isinstance(args.write_dbs,list) and all(isinstance(x,str) for x in args.write_dbs)
                  and len(set(args.write_dbs))==len(args.write_dbs)
                  and (args.replace_root or args.repair or not args.write_dbs), "Selección de permisos no válida")
            b.portable.options(args)
            check(not (args.accounts or args.images) or args.import_db, "Activa la restauración SQL.")
            check(not (args.images and args.service), "Deja el servicio de destino vacío para instalar la imagen.")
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
        return "Error de Podman o del motor SQL. Comprueba el servicio y sus permisos. Si importabas, revisa las bases creadas."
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
            if msg.startswith(("Guardando ", "Exportando ", "Importando en ", "Archivos restaurados:",
                               "Verificado:", "Datos instalados:", "Vinculando ", "Instalando PHP ", "Preparando MariaDB ", "Restaurando usuarios de ")):
                self.job.update(message=msg[:300])
                if msg.startswith("Archivos restaurados:"):
                    self.job["path"] = msg.partition(": ")[2]
                save(self.job)
        return len(text)

    def flush(self):
        pass


def worker():
    job = json.loads(STATE.read_text())
    try:
        args = arguments(json.load(sys.stdin))
        with contextlib.redirect_stdout(Progress(job)):
            if args.action == "create":
                job.update(message="Consultando bases de datos…")
                save(job)
                plans = b.inventory(args.site, args.testing)
                path = b.create(args, plans)
                size = json.loads(path.read_text())["added"] if args.incremental else path.stat().st_size
                job.update(path=str(path), size=size, incremental=args.incremental)
            else:
                job.update(message="Descifrando y verificando…", file=str(args.file))
                save(job)
                plans = b.read_copy(args)
                if args.action == "restore":
                    job.update(path=str(args.to),replaced=getattr(args,"replaced",0),checks=getattr(args,"results",[]))
                else:
                    job.update(network=b.portable.available_network())
            job.update(projects=summary(plans))
        job.update(state="done", message={"create": "Copia cifrada creada", "verify": "Copia verificada",
                                         "restore": "Restauración completada"}[args.action])
        if getattr(args,"probe",False) and (not job["checks"] or any(x[1]!="OK" for x in job["checks"])):
            job.update(message="Archivos restaurados. Revisa las conexiones pendientes.",warning=True)
    except Exception as exc:
        job.update(state="error", message=explain(exc))
    job.update(finished=int(time.time()))
    save(job)


PREFS = DATA / "preferences.json"
INTERVALS = (0, 1, 6, 12, 24, 168)


def preferences(private=False):
    data = {"out": str(DEFAULT), "hours": 0, "site": "", "testing": False,
            "incremental": False, "last": 0}
    if PREFS.exists():
        check(not PREFS.is_symlink() and not PREFS.stat().st_mode & 0o077, "Unsafe settings permissions")
        data.update(json.loads(PREFS.read_text()))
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
    with (DATA / "settings.lock").open("a") as lock:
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
    with (DATA / "settings.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        prefs = preferences(private=True)
        now = int(time.time())
        if not prefs["hours"] or now < prefs["last"] + prefs["hours"] * 3600:
            return
        if not Path(prefs["out"]).is_dir():
            raise ValueError("Scheduled destination not mounted or missing")
        if (status() or {}).get("state") == "running":
            return
        job = start(dict(prefs, action="create", scheduled=True))
        prefs["last"] = now
        write_preferences(prefs)
        print("Started scheduled backup", job["id"])


def recent():
    copies = []
    for folder in {DEFAULT, DATA / "copies", Path(preferences()["out"])}:
        if not folder.is_dir() or folder.is_symlink() or not os.access(folder, os.R_OK | os.X_OK):
            continue
        for path in folder.iterdir():
            try:
                if path.name.endswith((".tar.gz.gpg", b.snapshots.SUFFIX)) and path.is_file() and not path.is_symlink():
                    stat = path.stat()
                    copies.append([str(path), stat.st_size, int(stat.st_mtime)])
            except OSError:
                continue
    return sorted(copies, key=lambda x: -x[-1])[:5]


def api(op, data):
    if op == "state":
        return dict(job=status(), home=str(b.HOME), default=preferences()["out"], prefs=preferences(), restic=bool(shutil.which("restic")), cli=str(DATA / "copies"),
                    recent=recent(),
                    drives=[str(p) for p in Path("/mnt").glob("[a-z]") if p.is_dir()],
                    sites=list(registered()))
    if op == "status":
        job = status()
        return dict(job=job, recent=recent() if job and job["state"] == "done" else None)
    if op == "browse":
        return browse(data)
    if op == "plan":
        with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
            plans = b.inventory(data.get("site") or None, data.get("testing") is True)
        warning = ""
        if plans.get("openship", {}).get("extra") == "openship":
            try:
                with b.openship_lock():
                    pass
            except (OSError, ValueError) as exc:
                warning = explain(exc)
        return dict(projects=summary(plans), warning=warning)
    if op == "settings":
        check(os.environ.get("LERD_METHOD") == "POST", "Se requiere POST.")
        return dict(prefs=configure(data))
    if op == "run":
        check(os.environ.get("LERD_METHOD") == "POST", "Se requiere POST.")
        return dict(job=start(data))
    raise ValueError("Operación desconocida")


if __name__ == "__main__":
    os.umask(0o077)
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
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
