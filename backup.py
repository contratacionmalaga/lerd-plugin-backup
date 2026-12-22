#!/usr/bin/env python3
"""Copias locales para Lerd en Linux y WSL."""
import argparse
import contextlib
import datetime
import fcntl
import getpass
import gzip
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import subprocess as sp
import sys
import tarfile
import tempfile
import uuid

import yaml
import snapshots
import transfer
import portable

from engines import Server, dbname, engine_for

HOME = Path.home()
LERD = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share")) / "lerd"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "lerd"
DATA = Path(os.environ.get("LERD_PLUGIN_DATA", LERD / "plugin-data/backup"))
META = ".lerd-backup"
OPEN = HOME / ".openship"
RUST = LERD / "data/rustrak"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def ident(name):
    check(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", name),
          f"Nombre no válido: {name!r}")
    return name


def registered():
    source = LERD / "sites.yaml"
    if not source.exists():
        return []
    return (yaml.safe_load(source.read_text()) or {}).get("sites") or []


def profile(name, config):
    if "extra" in config:
        value = config["extra"]
        check(value is None or value == name and name in ("openship", "rustrak"), "Invalid extra profile")
        return value
    if name == "openship" and (OPEN / "data/PG_VERSION").is_file():
        return name
    if name == "rustrak" and RUST.is_dir():
        return name
    return None


def settings():
    file = DATA / "config.json"
    return json.loads(file.read_text()) if file.exists() else {}


def run(args, **kw):
    return sp.run(args, check=True, **kw)


def from_port(port):
    check(port.isdigit(), "Puerto de base no válido")
    lines = run(["podman", "ps", "--format", "{{.Names}} {{.Ports}}"],
                stdout=sp.PIPE, text=True).stdout.splitlines()
    found = {line.split()[0][5:] for line in lines if line.startswith("lerd-")
             and re.search(r":" + port + r"->(?:3306|5432)/tcp\b", line)}
    check(len(found) == 1, f"No se identifica el servicio local del puerto {port}. Revisa config.json.")
    return found.pop()


def databases(root, site, config):
    if "databases" in config:
        return {(ident(x["service"]), dbname(x["database"])) for x in config["databases"]}
    env = {}
    for filename in (".env", ".env.lerd_override"):
        path = root / filename
        if not path.is_file():
            continue
        check(not path.is_symlink(), f"{path} es un enlace. Define las bases en config.json.")
        for line in path.read_text().splitlines():
            k, _, value = line.partition("=")
            k = k.strip().removeprefix("export ").strip()
            if re.fullmatch(r"DB_(?:[A-Z0-9_]+_)?(?:HOST|PORT|DATABASE|CONNECTION|URL)", k):
                env[k] = value.strip().split(" #")[0].strip().strip("\"'")
    dbs = set()
    for item in site.get("databases") or []:
        dbs.add((ident(item["service"]), dbname(item["database"])))
    sqlite = env.get("DB_CONNECTION") == "sqlite"
    if sqlite:
        path = Path(env.get("DB_DATABASE") or "database/database.sqlite")
        path = (root / path).resolve()
        check(path.is_relative_to(root) and path.is_file() and path.suffix in (".sqlite", ".sqlite3", ".db"), f"SQLite externa o ausente: {path}")
    for key, name in env.items():
        if not key.endswith("_DATABASE") or not name or (sqlite and key == "DB_DATABASE"):
            continue
        prefix = key[:-8]
        host = env.get(prefix + "HOST") or env.get("DB_HOST")
        if not host:
            # Resolve only a unique explicit site mapping, never guess a service by name.
            mapped = {svc for svc,base in dbs if base==name}
            if len(mapped)==1:
                continue
        if host in ("127.0.0.1", "localhost", "::1"):
            default = "5432" if env.get("DB_CONNECTION") in ("postgres", "pgsql", "postgresql") else "3306"
            service = from_port(env.get(prefix + "PORT") or env.get("DB_PORT") or default)
        else:
            check(host and host.startswith("lerd-"), f"{key}: host desconocido o externo. Revisa config.json.")
            service = host[5:]
        dbs.add((ident(service), dbname(name)))
    check(sqlite or dbs or not (env.get("DB_CONNECTION") or env.get("DB_URL") or site.get("db_database")
                      or site.get("framework") == "laravel"),
          f"{root.name}: falta identificar la base. Revisa config.json.")
    return dbs


def inventory(selected=None, testing=False):
    sites = registered()
    cfg = settings().get("sites", {})
    plans = {}
    catalogs = {}
    for site in sites:
        name = ident(site["name"])
        if selected and name != selected:
            continue
        root = Path(site["path"]).resolve(strict=True)
        check(root.is_dir() and root != Path("/") and not DATA.resolve().is_relative_to(root),
              f"Ruta incompatible: {root}")
        check(root != HOME and name not in ("manifest.json", "links.json") and name not in plans,
              "Reserved or duplicate site name or unsafe project path")
        config = cfg.get(name, {})
        dbs = databases(root, site, config)
        overrides = {(x["service"], x["database"]): x for x in config.get("databases", [])}
        sql = []
        missing = []
        for service, db in sorted(dbs):
            options = overrides.get((service, db), {})
            engine = engine_for(service, options.get("engine"))
            auth = options.get("auth")
            key = (service, engine, auth)
            if key not in catalogs:
                server = Server(service, engine, auth)
                try:
                    catalogs[key] = server.catalog()
                except sp.CalledProcessError:
                    if engine != "mariadb" or auth:
                        raise
                    catalogs[key] = Server(service, engine, "container").catalog()
                    catalogs[("container", key)] = True
            if catalogs.get(("container", key)):
                auth = "container"
            catalog = catalogs[key]
            if db not in catalog:
                missing.append(f"{service}/{db}")
                continue
            names = [db]
            if testing and not db.endswith("_testing") and db + "_testing" in catalog and (service, db + "_testing") not in dbs:
                names.append(db + "_testing")
            for db in names:
                charset, collation = catalog[db]
                sql.append(dict(service=service, database=dbname(db), charset=charset,
                                collation=collation, engine=engine, auth=auth))
        extra = profile(name, config)
        plans[name] = dict(site=site, sql=sql, extra=extra, missing=missing, admin=transfer.uses_admin(root))
        portable.describe(root,plans[name])
        print(name, "·", root, flush=True)
        for absent in missing:
            print("  AVISO: base declarada inexistente:", absent)
        for item in sql:
            print("  SQL", item["service"], "/", item["database"])
        if extra:
            print("  Datos adicionales:", OPEN if extra == "openship" else RUST)
        elif not sql:
            print("  Solo archivos locales, incluida SQLite si existe.")
    check(plans, "No hay sitios para la selección indicada.")
    return plans


def snapshot_sqlite(source, target):
    with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        with contextlib.closing(sqlite3.connect(target)) as dst:
            src.backup(dst, pages=2048)
            check(dst.execute("PRAGMA quick_check").fetchone() == ("ok",), f"SQLite dañada: {source}")
    shutil.copymode(source, target)


def rust_copy(source, target, activate=False):
    # Se ejecuta en el espacio de usuarios de Podman. Rustrak utiliza UID 65532.
    def copier(a, b):
        a, b = Path(a), Path(b)
        check(a.is_file() and not a.is_symlink(), f"Tipo de archivo inesperado: {a}")
        if a.suffix in (".sqlite", ".db") and not activate:
            snapshot_sqlite(a, b)
        else:
            shutil.copy2(a, b)

    def ignore(_, files):
        return [n for n in files if n.endswith(("-wal", "-shm", "-journal"))]

    check(not source.is_symlink() and not any(p.is_symlink() for p in source.rglob("*")), "Volumen enlazado")
    check((source / "rustrak.db").is_file(), "No se encuentra el volumen SQLite de Rustrak")
    shutil.copytree(source, target, copy_function=copier, ignore=ignore)
    if activate:
        for path in [*target.rglob("*"), target]:
            os.chown(path, 65532, 65532, follow_symlinks=False)


@contextlib.contextmanager
def openship_lock():
    check((OPEN / "data/PG_VERSION").is_file(), "No se encuentra la base de OpenShip.")
    guard = OPEN / "data.lock.guard"
    check(guard.is_file(), "No se encuentra el bloqueo de esta versión de OpenShip.")
    with guard.open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Cierra OpenShip antes de copiar su base embebida.") from None
        marker = OPEN / "data.lock"
        if marker.exists():
            check(json.loads(marker.read_text()).get("kernelLock") is True,
                  "OpenShip tiene un bloqueo antiguo. Ciérralo antes de copiar.")
        yield


def add_bytes(tar, name, obj):
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode()
    member = tarfile.TarInfo(name)
    member.size = len(data)
    member.mode = 0o600
    tar.addfile(member, io.BytesIO(data))


def tree(tar, root, arc, work, links, *, openship=False):
    def visit(path, key):
        st = path.lstat()
        if stat.S_ISLNK(st.st_mode):
            links[key] = os.readlink(path)
        elif stat.S_ISDIR(st.st_mode):
            tar.add(path, key, recursive=False)
            for child in sorted(path.iterdir()):
                if openship and child.parent == root and child.name in (
                        "data.lock", "data.lock.guard", "cache", "logs", "ports.json"):
                    continue
                if child.name.endswith(("-shm", "-wal", "-journal")):
                    base = child.with_name(child.name.rsplit("-", 1)[0])
                    if base.suffix in (".db", ".sqlite", ".sqlite3") and base.is_file() and not base.is_symlink():
                        with base.open("rb") as f:
                            if f.read(16) == b"SQLite format 3\x00":
                                continue
                visit(child, key + "/" + child.name)
        elif stat.S_ISREG(st.st_mode):
            if path.suffix in (".sqlite", ".sqlite3", ".db") and st.st_size:
                with path.open("rb") as f:
                    if f.read(16) == b"SQLite format 3\x00":
                        with tempfile.TemporaryDirectory(dir=work) as tmp:
                            snap = Path(tmp) / path.name
                            snapshot_sqlite(path, snap)
                            tar.add(snap, key, recursive=False)
                        return
            tar.add(path, key, recursive=False)
            after = path.stat()
            check((st.st_size, st.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
                  f"El archivo cambió durante la copia: {path}. Detén las escrituras y repite.")
        elif not stat.S_ISSOCK(st.st_mode):
            raise ValueError(f"Archivo especial no admitido: {path}")
    visit(root, arc)


def dump_path(name, item):
    return f"{META}/{ident(name)}/sql/{ident(item['service'])}/{dbname(item['database'])}.sql"


def dump(tar, name, item, work):
    path = work / "dump.sql"
    print("Exportando", item["database"], flush=True)
    with path.open("xb") as f:
        Server(item["service"], item["engine"], item["auth"]).dump(item["database"], f)
    check(path.stat().st_size, "Volcado SQL vacío")
    tar.add(path, dump_path(name, item))
    path.unlink()


def write_archive(stream, plans, work, raw=False, bundle=None):
    wrapper = contextlib.nullcontext(stream) if raw else gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=2)
    with wrapper as compressed, \
            tarfile.open(fileobj=compressed, mode="w|", bufsize=256*1024) as tar:
        tar.dereference = True  # Los enlaces simbólicos se registran aparte.
        version = 2 if any(i["engine"] != "mariadb" or i["auth"] == "container"
                           for plan in plans.values() for i in plan["sql"]) else 1
        if bundle:
            version = 4 if any("phpBundle" in p for p in plans.values()) else 3
        add_bytes(tar, "manifest.json", dict(format=version, projects=plans))
        if bundle:
            accounts, images = bundle
            for key, records in accounts.items():
                add_bytes(tar, key, records)
            for identity in images:
                tar.add(work/(identity+".tar"), transfer.image_path(identity), recursive=False)
        links = {}
        for name, plan in plans.items():
            dest = f"{META}/{name}"
            site = plan["site"]
            root = Path(site["path"]).resolve()
            print("Guardando", name, flush=True)
            tree(tar, root, name, work, links)
            add_bytes(tar, dest + "/site.json", site)
            add_bytes(tar, dest + "/inventory.json", plan)
            for domain in site.get("domains", []):
                for suffix in (".conf", ".location.conf"):
                    path = LERD / "nginx/custom.d" / (ident(domain) + suffix)
                    if path.is_file():
                        tar.add(path, dest + "/nginx/" + path.name)
            services = set(site.get("wired_services") or []) | {x["service"] for x in plan["sql"]}
            if plan["extra"] == "rustrak":
                services.add("rustrak")
                run(["podman", "unshare", sys.executable, str(Path(__file__).resolve()),
                     "_rust", str(RUST), str(work / "rustrak")])
                tree(tar, work / "rustrak", dest + "/rustrak", work, links)
            if plan["extra"] == "openship":
                tree(tar, work / "openship", dest + "/openship", work, links, openship=True)
            for service in sorted(services):
                path = CONFIG / "services" / (ident(service) + ".yaml")
                if path.is_file():
                    tar.add(path, dest + "/services/" + path.name)
            for item in plan["sql"]:
                dump(tar, name, item, work)
        add_bytes(tar, "links.json", links)


def secret(args, new):
    if getattr(args, "passphrase", None) is not None:
        key = args.passphrase.encode()
    elif args.key_file:
        path = args.key_file.resolve(strict=True)
        check(path.is_file() and not path.stat().st_mode & 0o077,
              "La clave debe ser un archivo privado en Linux (chmod 600).")
        key = path.read_bytes().rstrip(b"\r\n")
    else:
        check(sys.stdin.isatty(), "Usa un terminal interactivo o --key-file.")
        key = getpass.getpass("Contraseña de la copia: ").encode()
        if new:
            check(key == getpass.getpass("Repite la contraseña: ").encode(), "Contraseñas distintas.")
    check(12 <= len(key) <= 1024 and not any(b in key for b in (b"\n", b"\r", b"\x00")),
          "Usa una contraseña de al menos 12 caracteres en una línea.")
    return key


@contextlib.contextmanager
def cipher(key, source=None, output=None):
    r, w = os.pipe()
    with os.fdopen(w, "wb") as fd:
        fd.write(key + b"\n")
    home = DATA / "gpg"
    home.mkdir(mode=0o700, exist_ok=True)
    args = ["gpg", "--homedir", str(home), "--no-options", "--batch", "--no-tty", "--no-symkey-cache",
            "--pinentry-mode", "loopback", "--passphrase-fd", str(r), "--output", "-"]
    if source is None:
        args += ["--cipher-algo", "AES256", "--s2k-count", "65011712", "--compress-algo",
                 "none", "--force-mdc", "--symmetric"]
    else:
        args += ["--decrypt"]
    with os.fdopen(r, "rb"):
        proc = sp.Popen(args, pass_fds=(r,), stdin=source or sp.PIPE, stdout=output or sp.PIPE)
    stream = proc.stdin if source is None else proc.stdout
    try:
        yield stream
        if source is not None:
            while stream.read(1024*1024):
                pass
        stream.close()
        check(proc.wait() == 0, "GPG no pudo cifrar o autenticar la copia.")
    finally:
        if proc.poll() is None:
            proc.kill()
        stream.close()
        proc.wait()


def create(args, plans):
    check(args.allow_missing or not any(p["missing"] for p in plans.values()),
          "Faltan bases declaradas. Revisa el plan o indica --allow-missing para omitir las ausentes.")
    folder = (args.out or DATA / "copies").resolve()
    for plan in plans.values():
        root = Path(plan["site"]["path"]).resolve()
        check(not folder.is_relative_to(root) and not folder.is_relative_to(OPEN) and not folder.is_relative_to(RUST),
              "Guarda las copias fuera de los proyectos y de sus volúmenes.")
        if args.key_file:
            check(not args.key_file.resolve().is_relative_to(root), "Guarda la clave fuera del proyecto.")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    label = args.site or "all"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = folder / f"{label}-{stamp}-{uuid.uuid4().hex[:6]}.tar.gz.gpg"
    key = secret(args, True)
    with tempfile.TemporaryDirectory(dir=DATA) as workname:
        work = Path(workname)
        if plans.get("openship", {}).get("extra") == "openship":
            with openship_lock():
                shutil.copytree(OPEN, work / "openship", symlinks=True,
                                ignore=shutil.ignore_patterns("data.lock", "data.lock.guard", "ports.json"))
        bundle = transfer.prepare(plans, args, work, CONFIG)
        if getattr(args, "incremental", False):
            return snapshots.create(dest, plans, work, key)
        part = folder / (dest.name + ".part")
        try:
            with part.open("xb") as f:
                with cipher(key, output=f) as stream:
                    write_archive(stream, plans, work, bundle=bundle if any(bundle) else None)
                f.flush()
                os.fsync(f.fileno())
            check(not dest.exists(), "El fichero ya existe")
            part.rename(dest)
        finally:
            part.unlink(missing_ok=True)
    print("Copia cifrada:", dest)
    return dest


def valid_path(s):
    p = PurePosixPath(s)
    check(s and not p.is_absolute() and ".." not in p.parts and str(p) == s and s != ".",
          "Ruta no segura en la copia")
    return p.parts


def load_json(tar, member):
    check(member.isfile() and member.size < 32*1024**2, "Metadatos no válidos")
    return json.load(tar.extractfile(member))


def selected_path(s, selected):
    parts = valid_path(s)
    if parts[0] == META:
        check(len(parts) >= 3, "Metadatos incompletos")
        return parts[1] in selected
    return parts[0] in selected


def restore_links(links, plans, stage):
    for key, value in links.items():
        if not selected_path(key, plans):
            continue
        parts = valid_path(key)
        check(len(parts) > 1 and isinstance(value, str), "Enlace no válido")
        path = stage / key
        base = stage / parts[0]
        if parts[0] == META:
            base = stage / META / parts[1]
        if os.path.isabs(value) and parts[0] != META:
            old = Path(plans[parts[0]]["site"]["path"])
            if Path(value).is_relative_to(old):
                value = os.path.relpath(base / Path(value).relative_to(old), path.parent)
            elif parts[1:] == ("public", "storage") and value.endswith("/storage/app/public"):
                value = "../storage/app/public"
        if not (path.parent / value).resolve().is_relative_to(base):
            print("Enlace externo omitido:", key)
            continue
        check(path.parent.resolve().is_relative_to(base) and not path.parent.is_symlink(),
              "Ruta de enlace no válida")
        path.symlink_to(value)


def extract(stream, stage, site, raw=False, restore=None):
    wrapper = contextlib.nullcontext(stream) if raw else gzip.GzipFile(fileobj=stream, mode="rb")
    with wrapper as decoded, \
            tarfile.open(fileobj=decoded, mode="r|", bufsize=64*1024, **({"stream": True} if sys.version_info >= (3, 13) else {})) as tar:
        first = tar.next()
        check(first and first.name == "manifest.json", "No es una copia de este plugin")
        manifest = load_json(tar, first)
        check(manifest["format"] in (1, 2, 3, 4), "Formato incompatible")
        plans = {ident(k): v for k, v in manifest["projects"].items() if not site or site == k}
        check(plans, "El proyecto no está en la copia.")
        for plan in plans.values():
            check("_accounts" not in plan and (manifest["format"]>=3 or "transfer" not in plan) and (manifest["format"]==4 or "phpBundle" not in plan),
                  "Metadatos de traslado no válidos")
        # Preview actual active files even for older manifests. Keep secrets in memory only.
        preview = {name:{} for name in plans}
        preview_budget = 32*1024*1024
        private = transfer.members(plans)
        required = set(plans) | set(private)
        for name, plan in plans.items():
            required.add(f"{META}/{name}/site.json")
            for item in plan["sql"]:
                required.add(dump_path(name, item))
            if plan["extra"] == "rustrak":
                required.add(f"{META}/{name}/rustrak/rustrak.db")
            if plan["extra"] == "openship":
                required.add(f"{META}/{name}/openship/data/PG_VERSION")
        links = None
        seen = set()
        directories = []
        while (m := tar.next()) is not None:
            check(m.name not in seen and (m.isfile() or m.isdir()), "Entrada duplicada o no segura")
            seen.add(m.name)
            if m.name == "links.json":
                links = load_json(tar, m)
            elif m.name in private:
                transfer.receive(tar, m, private[m.name], stage, restore)
                required.discard(m.name)
            elif selected_path(m.name, plans):
                required.discard(m.name)
                if not stage:
                    name, _, leaf = m.name.partition("/")
                    if name in preview and leaf in portable.PREVIEW_FILES:
                        allowed = m.isfile() and 0 <= m.size <= min(portable.MAX_ENV,preview_budget)
                        preview[name][leaf] = tar.extractfile(m).read() if allowed else None
                        if allowed:
                            preview_budget -= m.size
                if stage:
                    path = stage / m.name
                    if m.isdir():
                        path.mkdir(parents=True, mode=0o700, exist_ok=True)
                        directories.append((path, m.mode & 0o777))
                    else:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with path.open("xb") as f:
                            shutil.copyfileobj(tar.extractfile(m), f, 1024*1024)
                        path.chmod(m.mode & 0o777)
                        os.utime(path, (m.mtime, m.mtime))
        while decoded.read(1024*1024):
            pass
        check(not required and isinstance(links, dict), "Copia incompleta")
        if not stage:
            for name,plan in plans.items():
                for leaf in portable.PREVIEW_FILES:
                    if name+"/"+leaf in links:
                        preview[name][leaf] = None
                portable.describe(Path(name),plan,preview[name])
        return plans, links, directories


def activate(target, plans, args, work=None):
    extras = []
    if args.activate_data:
        for name, plan in plans.items():
            kind = plan["extra"]
            if not kind:
                continue
            check(kind in ("openship", "rustrak") and kind == name, "Datos externos no reconocidos")
            dest = OPEN if kind == "openship" else RUST
            check(not os.path.lexists(dest), f"{dest} ya existe. Se conserva sin modificar.")
            extras.append((kind, target / META / name / kind, dest))
    current=portable.options(args)
    replacements,changes={},{}
    replace_root, repair = getattr(args,"replace_root",False), getattr(args,"repair",False)
    if replace_root or repair:
        replacements,changes=portable.plan_replacements(target,plans,current,args.write_dbs,
                                                        repair=repair,replace_root=replace_root)
    installed, users = transfer.provision(target, plans, args, work, CONFIG, LERD, registered,current)
    servers = {}
    imports = {}
    if args.import_db:
        for name, plan in plans.items():
            for item in plan["sql"]:
                service = ident(args.service or item["service"])
                db = dbname(item["database"])
                engine = item.get("engine", "mariadb")  # Legacy 1.x archives
                origin = (item["service"], engine)
                if (service, db) in imports:
                    previous = imports[service, db][1]
                    check(origin == (previous["service"], previous.get("engine", "mariadb")),
                          "Multiple source databases would share one destination")
                    continue
                auth = "container" if service in installed else item.get("auth")
                server = Server(service, engine, auth)
                try:
                    existing = server.catalog()
                except sp.CalledProcessError:
                    if engine != "mariadb" or service in installed:
                        raise
                    server = Server(service, engine, "socket" if server.auth=="container" else "container")
                    existing = server.catalog()
                if service in users or any(a["service"]==service for a in replacements.values()):
                    check(engine=="mariadb", "Servicio de cuentas incompatible")
                    servers[service] = server
                check(db not in existing, f"{service}/{db} ya existe. Se conserva sin modificar.")
                imports[service, db] = (server, item, target / dump_path(name, item))
    for service, records in users.items():
        transfer.check_users(servers[service], records)
    for (service, db), (server, item, path) in imports.items():
        print("Importando en", service, db, flush=True)
        server.restore(item, path)
    for service, records in users.items():
        print("Restaurando usuarios de", service, flush=True)
        transfer.apply_users(servers[service], records)
    if replacements:
        portable.create_replacements(replacements,changes,servers)
        args.replaced=len(replacements)
    for kind, src, dest in extras:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if kind == "rustrak":
            run(["podman", "unshare", sys.executable, str(Path(__file__).resolve()),
                 "_activate", str(src), str(dest)])
        else:
            shutil.copytree(src, dest, symlinks=True)
        print("Datos instalados:", dest)
    if getattr(args, "link_sites", False):
        transfer.link_sites(target, plans, registered,getattr(args,"php_images",False))
    if getattr(args,"probe",False):
        args.results=portable.probe(target,plans)


def read_copy(args):
    target = None
    if args.action == "restore":
        target = args.to.absolute()
        check(not os.path.lexists(target), f"El destino ya existe: {target}. Elige una carpeta nueva.")
        target.parent.mkdir(parents=True, exist_ok=True)
    key = secret(args, False)
    with tempfile.TemporaryDirectory(dir=target.parent if target else DATA) as tmp:
        stage = Path(tmp) / "restored" if target else None
        if stage:
            stage.mkdir(mode=0o700)
        with contextlib.ExitStack() as stack:
            raw = args.file.suffix == snapshots.SUFFIX
            if raw:
                stream = stack.enter_context(snapshots.restore(args.file, key))
            else:
                f = stack.enter_context(args.file.open("rb"))
                stream = stack.enter_context(cipher(key, source=f))
            plans, links, directories = extract(stream, stage, args.site, raw=raw, restore=args if stage else None)
        for name, plan in plans.items():
            for absent in plan.get("missing", []):
                print("AVISO: base ausente en origen:", absent)
            print("Verificado:", name, "· SQL:", len(plan["sql"]), "· extra:", plan["extra"] or "-")
        if stage:
            restore_links(links, plans, stage)
            (stage / META / "links.json").write_text(json.dumps(
                {k: v for k, v in links.items() if selected_path(k, plans)}, indent=2))
            for directory, mode in reversed(directories):
                directory.chmod(mode)
            check(not os.path.lexists(target), "El destino apareció durante la restauración.")
            stage.rename(target)
            print("Archivos restaurados:", target, flush=True)
            print("Configuración y datos:", target / META, flush=True)
            activate(target, plans, args, Path(tmp))
            for plan in plans.values():
                plan.pop("_accounts", None)
    return plans


def main(action):
    os.umask(0o077)
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    p = argparse.ArgumentParser(prog="lerd backup:" + action)
    p.set_defaults(action=action, site=None)
    if action in ("plan", "project"):
        p.add_argument("site", **({"nargs": "?"} if action == "plan" else {}), help="Nombre del sitio")
    if action in ("plan", "all", "project"):
        p.add_argument("--testing", action="store_true", help="Incluir también las bases _testing")
        if action != "plan":
            p.add_argument("--allow-missing", action="store_true", help="Aceptar bases declaradas inexistentes")
            p.add_argument("--incremental", action="store_true", help="Restic: encrypted incremental snapshot")
            p.add_argument("--out", type=Path, help="Carpeta de salida")
    else:
        p.add_argument("file", type=Path, help="Archivo .tar.gz.gpg o .lerd-snapshot")
        p.add_argument("--site", help="Seleccionar solo este proyecto")
        if action == "restore":
            p.add_argument("--to", required=True, type=Path, help="Carpeta nueva en Linux")
            p.add_argument("--import-db", action="store_true", help="Crear e importar bases SQL nuevas")
            p.add_argument("--service", help="Servicio SQL de destino")
            p.add_argument("--activate-data", action="store_true", help="Instalar volúmenes externos ausentes")
    if action != "plan":
        if action != "verify":
            p.add_argument("--php-images", action="store_true", help="Incluir o instalar PHP personalizado")
            p.add_argument("--images", action="store_true", help="Trasladar imágenes de MariaDB")
            p.add_argument("--accounts", action="store_true", help="Trasladar usuarios de aplicación MariaDB")
        if action == "restore":
            p.add_argument("--link-sites", action="store_true", help="Vincular sitios con Lerd")
        p.add_argument("--key-file", type=Path, help="Fichero privado con la contraseña")
    args = p.parse_args()
    if action == "restore" and args.service and not args.import_db:
        p.error("--service requiere --import-db")
    if action in ("verify", "restore"):
        read_copy(args)
    else:
        plans = inventory(args.site, args.testing)
        if action != "plan":
            create(args, plans)
        elif plans.get("openship", {}).get("extra") == "openship":
            try:
                with openship_lock():
                    print("OpenShip: disponible para copia")
            except ValueError as exc:
                print("Aviso:", exc)
    return 0


if __name__ == "__main__":
    try:
        if sys.argv[1] in ("_rust", "_activate"):
            rust_copy(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[1] == "_activate")
        else:
            sys.exit(main(sys.argv.pop(1)))
    except (ValueError, KeyError, OSError, tarfile.TarError, sqlite3.Error, sp.CalledProcessError,
            EOFError, yaml.YAMLError, KeyboardInterrupt) as exc:
        sys.exit(f"Error: {exc or 'operación interrumpida'}")
