#!/usr/bin/env python3
"""Copias locales para Lerd en Linux, WSL y macOS."""
import argparse
import contextlib
import datetime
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

import snapshots
import sql_restore
from boundaries import (DATA, COPIES, RESTORES, check, ident, dbname, private,
                        confined, prepare, request, child_env)

META = ".lerd-backup"


def registered():
    fields = ("name", "path", "domain", "domains", "php_version", "node_version",
              "framework", "tls", "services", "db_database", "has_database", "databases")
    return [{k: site[k] for k in fields if k in site} for site in request("sites")]


def services():
    engines = {}
    for item in request("databases"):
        name = ident(item["service"])
        if item.get("dump_format") not in (None, "", "sql"):
            continue
        engines[name] = dict(port=item.get("port"), active=item.get("status") in ("running", "active"),
                             names={d["name"] for d in item.get("databases") or []})
    # Older Lerd versions can expose a custom MariaDB service only under /services.
    for item in request("services"):
        name = item["name"]
        if not re.fullmatch(r"(?:mysql|mariadb|postgres|pgsql)(?:-[A-Za-z0-9_.-]+)?", name):
            continue
        port = item.get("published_port") or item.get("port")
        engine = engines.setdefault(name, dict(names=None, port=port))
        engine.update(active=item.get("status") in ("active", "running"), port=port or engine["port"])
    return engines


def databases(root, site, engines):
    env = {}
    for filename in (".env", ".env.lerd_override"):
        path = root / filename
        check(not path.is_symlink(), "No se admiten enlaces simbólicos.")
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            k, _, value = line.partition("=")
            k = k.strip().removeprefix("export ").strip()
            if re.fullmatch(r"DB_(?:[A-Z0-9_]+_)?(?:HOST|PORT|DATABASE|CONNECTION|URL)", k):
                env[k] = value.strip().split(" #")[0].strip().strip("\"'")
    dbs = {(ident(x["service"]), dbname(x["database"])) for x in site.get("databases") or []}
    sqlite = env.get("DB_CONNECTION") == "sqlite"
    if sqlite:
        path = root / (env.get("DB_DATABASE") or "database/database.sqlite")
        check(path.is_relative_to(root) and ".." not in path.parts, "SQLite outside project")
        part = root
        for name in path.relative_to(root).parts:
            part /= name
            check(not part.is_symlink(), "SQLite symlink")
        check(path.is_file() and path.suffix in (".sqlite", ".sqlite3", ".db"), "SQLite missing")
    for key, name in env.items():
        if not key.endswith("_DATABASE") or not name or (sqlite and key == "DB_DATABASE"):
            continue
        if any(db == name for _, db in dbs) and key == "DB_DATABASE":
            continue
        prefix = key[:-8]
        host = env.get(prefix + "HOST") or env.get("DB_HOST") or ""
        if host in ("127.0.0.1", "localhost", "::1"):
            default = "5432" if env.get("DB_CONNECTION") in ("postgres", "pgsql", "postgresql") else "3306"
            port = env.get(prefix + "PORT") or env.get("DB_PORT") or default
            found = [svc for svc, e in engines.items() if str(e["port"]) == port and e["active"]]
            check(port.isdigit() and len(found) == 1, "Cannot identify a unique local database service")
            service = found[0]
        else:
            check(host.startswith("lerd-"), f"{key}: host desconocido o externo.")
            service = host[5:]
        dbs.add((ident(service), dbname(name)))
    check(sqlite or dbs or not (env.get("DB_CONNECTION") or env.get("DB_URL")
                                or site.get("db_database") or site.get("has_database")),
          f"{root.name}: falta identificar la base.")
    return dbs


def inventory(selected=None, testing=False):
    sites = registered()
    engines = services()
    plans = {}
    config = private("config.json")
    overrides = json.loads(config.read_text()).get("sites", {}) if config.is_file() else {}
    for site in sites:
        name = ident(site["name"])
        if selected and name != selected:
            continue
        root = Path(site["path"])
        check(root.is_absolute() and not root.is_symlink(), "Invalid site path")
        root = root.resolve(strict=True)
        check(root.is_dir() and root not in (Path("/"), Path.home()) and
              not DATA.is_relative_to(root) and not root.is_relative_to(DATA), "Invalid site path")
        check(name not in ("manifest.json", "links.json") and name not in plans, "Reserved site name")
        site["path"] = str(root)
        sql, missing, unlisted = [], [], []
        options = overrides.get(name, {})
        if "databases" in options:
            dbs = {(ident(x["service"]), dbname(x["database"])) for x in options["databases"]}
        else:
            dbs = databases(root, site, engines)
        for service, db in sorted(dbs):
            engine = engines.get(service)
            if not engine or not engine["active"]:
                missing.append(f"{service}/{db}")
                continue
            catalog = engine["names"]
            if catalog is None:
                unlisted.append(f"{service}/{db}")
                check(not testing, "Lerd cannot list test databases for " + service)
            elif db not in catalog:
                missing.append(f"{service}/{db}")
                continue
            sql.append(dict(service=service, database=db))
            if (testing and not db.endswith("_testing") and db + "_testing" in catalog
                    and (service, db + "_testing") not in dbs):
                sql.append(dict(service=service, database=dbname(db + "_testing")))
        plans[name] = dict(site=site, sql=sql, extra=None, missing=missing, unlisted=unlisted)
        print(name, "·", root, flush=True)
        for absent in missing:
            print("  AVISO: base no disponible:", absent)
        for item in sql:
            print("  SQL", item["service"], "/", item["database"])
        if unlisted:
            print("  Lerd will check these databases during export:", ", ".join(unlisted))
    check(plans, "No hay sitios para la selección indicada.")
    return plans


def snapshot_sqlite(source, target):
    for suffix in ("-wal", "-shm", "-journal"):
        check(not Path(str(source) + suffix).is_symlink(), "Invalid SQLite sidecar")
    with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        with contextlib.closing(sqlite3.connect(target)) as dst:
            src.backup(dst, pages=2048)
            check(dst.execute("PRAGMA quick_check").fetchone() == ("ok",), f"SQLite dañada: {source}")
    shutil.copymode(source, target)


def add_bytes(tar, name, obj):
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode()
    member = tarfile.TarInfo(name)
    member.size = len(data)
    member.mode = 0o600
    tar.addfile(member, io.BytesIO(data))


def tree(tar, root, arc, work, links):
    def visit(path, key):
        st = path.lstat()
        if stat.S_ISLNK(st.st_mode):
            links[key] = os.readlink(path)
        elif stat.S_ISDIR(st.st_mode):
            tar.add(path, key, recursive=False)
            for child in sorted(path.iterdir()):
                if child.name.endswith(("-shm", "-wal", "-journal")):
                    base = child.with_name(child.name.rsplit("-", 1)[0])
                    if base.suffix in (".db", ".sqlite", ".sqlite3") and not base.is_symlink() and base.is_file():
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


def export_settings(plans, work):
    # Read only overrides exposed by Lerd for sites selected for this backup.
    tuning = {}
    for name, plan in plans.items():
        site = plan["site"]
        folder = work / META / ident(name)
        domains = set(site.get("domains") or [])
        if site.get("domain"):
            domains.add(site["domain"])
        for domain in sorted(domains):
            ident(domain)
            for scope, suffix in (("server", ".conf"), ("location", ".location.conf")):
                data = request(f"sites/{domain}/nginx?scope={scope}")
                if data.get("exists") is True:
                    path = folder / "nginx" / (domain + suffix)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(data["content"])
        services = set(site.get("services") or []) | {item["service"] for item in plan["sql"]}
        for service in sorted(services):
            ident(service)
            if service not in tuning:
                tuning[service] = request(f"services/{service}/config", optional_tuning=True)
            data = tuning[service]
            if data and data.get("supported") and data.get("exists"):
                path = folder / "services" / (service + ".conf")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data["content"])


def export_sql(plans, work):
    for name, plan in plans.items():
        for item in plan["sql"]:
            target = work / dump_path(name, item)
            target.parent.mkdir(parents=True, exist_ok=True)
            print("Exportando", item["database"], flush=True)
            binary = Path(os.environ["LERD_BIN"])
            check(binary.is_absolute(), "Invalid LERD_BIN")
            sp.run([str(binary), "db:export", "--service", item["service"], "--database",
                    item["database"], "--output", str(target)], check=True, cwd=work,
                   stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                   env=dict(child_env(), LERD_OFFLINE="1"))
            check(not target.is_symlink() and target.is_file() and target.stat().st_size,
                  "Volcado SQL vacío")


def write_archive(stream, plans, work, raw=False):
    wrapper = contextlib.nullcontext(stream) if raw else gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=2)
    with wrapper as compressed, \
            tarfile.open(fileobj=compressed, mode="w|", bufsize=256*1024) as tar:
        tar.dereference = True  # Los enlaces simbólicos se registran aparte.
        add_bytes(tar, "manifest.json", dict(format=2, projects=plans))
        links = {}
        for name, plan in plans.items():
            dest = f"{META}/{name}"
            site = plan["site"]
            root = Path(site["path"])
            check(root.resolve(strict=True) == root, "Site path changed")
            print("Guardando", name, flush=True)
            tree(tar, root, name, work, links)
            add_bytes(tar, dest + "/site.json", site)
            add_bytes(tar, dest + "/inventory.json", plan)
            for kind in ("nginx", "services"):
                directory = work / dest / kind
                if directory.is_dir():
                    tar.add(directory, dest + "/" + kind)
            for item in plan["sql"]:
                relative = dump_path(name, item)
                tar.add(work / relative, relative, recursive=False)
        add_bytes(tar, "links.json", links)


def secret(args, new):
    if getattr(args, "passphrase", None) is not None:
        key = args.passphrase.encode()
    elif args.key_file:
        path = confined(args.key_file, DATA / "keys")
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
    home = private("gpg")
    home.mkdir(mode=0o700, exist_ok=True)
    check(not any(p.is_symlink() for p in home.rglob("*")), "Invalid GnuPG directory")
    args = ["gpg", "--no-autostart", "--homedir", str(home), "--no-options", "--batch", "--no-tty", "--no-symkey-cache",
            "--pinentry-mode", "loopback", "--passphrase-fd", str(r), "--output", "-"]
    if source is None:
        args += ["--cipher-algo", "AES256", "--s2k-count", "65011712", "--compress-algo",
                 "none", "--force-mdc", "--symmetric"]
    else:
        args += ["--decrypt"]
    with os.fdopen(r, "rb"):
        proc = sp.Popen(args, env=child_env(), pass_fds=(r,), stdin=source or sp.PIPE, stdout=output or sp.PIPE)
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
    folder = confined(args.out or COPIES, COPIES)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    label = ident(args.site or "all")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = folder / f"{label}-{stamp}-{uuid.uuid4().hex[:6]}.tar.gz.gpg"
    key = secret(args, True)
    with tempfile.TemporaryDirectory(dir=DATA) as workname:
        work = Path(workname)
        export_settings(plans, work)
        export_sql(plans, work)
        if getattr(args, "incremental", False):
            return snapshots.create(dest, plans, work, key)
        part = folder / (dest.name + ".part")
        try:
            with part.open("xb") as f:
                with cipher(key, output=f) as stream:
                    write_archive(stream, plans, work)
                f.flush()
                os.fsync(f.fileno())
            check(not dest.exists(), "El fichero ya existe")
            part.rename(dest)
        finally:
            part.unlink(missing_ok=True)
    print("Copia cifrada:", dest)
    return dest


def portable(args):
    """Turn a complete local Restic snapshot into one verified, encrypted file."""
    marker = confined(args.file, COPIES)
    check(marker.is_file() and marker.suffix == snapshots.SUFFIX, "Selecciona un archivo .lerd-snapshot.")
    check(not args.site, "La copia portátil incluye todos los proyectos de la instantánea.")
    key = secret(args, False)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = COPIES / f"portable-{stamp}-{uuid.uuid4().hex[:8]}.tar.gz.gpg"
    with tempfile.TemporaryDirectory(dir=COPIES) as tmp:
        part = Path(tmp) / "portable.gpg"
        with part.open("xb") as output:
            with snapshots.restore(marker, key) as source, cipher(key, output=output) as encrypted:
                with gzip.GzipFile(fileobj=encrypted, mode="wb", compresslevel=2) as compressed:
                    shutil.copyfileobj(source, compressed, length=1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        # Publish only after Restic, GPG and the archive reader all succeed.
        with part.open("rb") as source, cipher(key, source=source) as decrypted:
            plans, _, _ = extract(decrypted, None, None)
        os.link(part, dest)
    print("Copia portátil verificada:", dest, flush=True)
    return dest, plans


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
    # Only recreate relative links that stay inside this project lexically.
    # Never resolve a path supplied by the archive against the host filesystem.
    for key, value in links.items():
        if not selected_path(key, plans):
            continue
        parts = valid_path(key)
        check(len(parts) > 1 and isinstance(value, str), "Enlace no válido")
        if parts[0] == META or not value or os.path.isabs(value) or ".." in PurePosixPath(value).parts:
            continue
        path = stage / key
        parent = stage
        for part in parts[:-1]:
            parent /= part
            check(not parent.is_symlink() and parent.is_dir(), "Ruta de enlace no válida")
        path.symlink_to(value)


def extract(stream, stage, site, raw=False):
    wrapper = contextlib.nullcontext(stream) if raw else gzip.GzipFile(fileobj=stream, mode="rb")
    with wrapper as decoded, \
            tarfile.open(fileobj=decoded, mode="r|", bufsize=64*1024, **({"stream": True} if sys.version_info >= (3, 13) else {})) as tar:
        first = tar.next()
        check(first and first.name == "manifest.json", "No es una copia de este plugin")
        manifest = load_json(tar, first)
        check(manifest["format"] in (1, 2), "Formato incompatible")
        plans = {ident(k): v for k, v in manifest["projects"].items() if not site or site == k}
        check(plans, "El proyecto no está en la copia.")
        required = set(plans)
        volume_markers = {}
        for name, plan in plans.items():
            required.add(f"{META}/{name}/site.json")
            for item in plan["sql"]:
                required.add(dump_path(name, item))
            extra = plan.get("extra")
            check(extra is None or extra == name and extra in ("openship", "rustrak"),
                  "Volumen externo no reconocido.")
            if extra:
                marker = "rustrak.db" if extra == "rustrak" else "data/PG_VERSION"
                volume_markers[f"{META}/{name}/{extra}/{marker}"] = extra
        required.update(volume_markers)
        links = None
        seen = set()
        directories = []
        while (m := tar.next()) is not None:
            check(m.name not in seen and (m.isfile() or m.isdir()), "Entrada duplicada o no segura")
            seen.add(m.name)
            if m.name == "links.json":
                links = load_json(tar, m)
            elif selected_path(m.name, plans):
                required.discard(m.name)
                if m.name in volume_markers:
                    check(m.isfile() and m.size > 0, "Falta un archivo esencial del volumen.")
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
        return plans, links, directories


def sql_selection(plans):
    return [f"{ident(item['service'])}/{dbname(item['database'])}"
            for plan in plans.values() for item in plan["sql"]]


def read_copy(args):
    args.file = confined(args.file, COPIES)
    check(args.file.is_file() and args.file.suffix in (".gpg", snapshots.SUFFIX), "Invalid backup")
    target = None
    if args.action == "restore":
        target = confined(args.to, RESTORES)
        check(target != RESTORES, "Choose a new folder")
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
            plans, links, directories = extract(stream, stage, args.site, raw=raw)
        for name, plan in plans.items():
            for absent in plan.get("missing", []):
                print("AVISO: base ausente en origen:", absent)
            print("Verificado:", name, "· SQL:", len(plan["sql"]), "· extra:", plan["extra"] or "-")
        if stage:
            jobs = []
            if getattr(args, "import_db", False):
                if hasattr(args, "confirmed_sql"):
                    check(args.confirmed_sql == sql_selection(plans), "Verifica de nuevo las bases seleccionadas.")
                entries = [(item["service"], item.get("engine"), item["database"], stage / dump_path(name, item))
                           for name, plan in plans.items() for item in plan["sql"]]
                jobs = sql_restore.preflight(entries, args.service)
            restore_links(links, plans, stage)
            with (stage / META / "links.json").open("x") as f:
                json.dump(
                    {k: v for k, v in links.items() if selected_path(k, plans)}, f, indent=2)
            for directory, mode in reversed(directories):
                directory.chmod(mode)
            check(not os.path.lexists(target), "El destino apareció durante la restauración.")
            stage.rename(target)
            print("Archivos restaurados:", target, flush=True)
            print("Configuración y datos:", target / META, flush=True)
            if jobs:
                sql_restore.restore([(svc, db, target / path.relative_to(stage)) for svc, db, path in jobs])
    return plans


def main(action):
    prepare()
    p = argparse.ArgumentParser(prog="lerd backup:" + action)
    p.set_defaults(action=action, site=None)
    if action in ("plan", "project"):
        p.add_argument("site", **({"nargs": "?"} if action == "plan" else {}), help="Nombre del sitio")
    if action in ("plan", "all", "project"):
        p.add_argument("--testing", action="store_true", help="Incluir también las bases _testing")
        if action != "plan":
            p.add_argument("--allow-missing", action="store_true", help="Aceptar bases declaradas inexistentes")
            p.add_argument("--incremental", action="store_true", help="Restic: encrypted incremental snapshot")
            p.add_argument("--out", type=Path, help="Subcarpeta de copies/")
    else:
        hint = "Instantánea .lerd-snapshot" if action == "portable" else "Archivo .tar.gz.gpg o .lerd-snapshot"
        p.add_argument("file", type=Path, help=hint)
        if action != "portable":
            p.add_argument("--site", help="Seleccionar solo este proyecto")
        if action == "restore":
            p.add_argument("--import-db", action="store_true",
                           help="Confiar en los volcados SQL y restaurarlos en bases nuevas mediante Lerd")
            p.add_argument("--service", type=ident, help="Servicio SQL compatible de destino")
            p.add_argument("--to", required=True, type=Path, help="Carpeta nueva en restores/")
    if action != "plan":
        p.add_argument("--key-file", type=Path, help="Fichero privado en keys/")
    args = p.parse_args()
    if action == "restore" and args.service and not args.import_db:
        p.error("--service requiere --import-db")
    if action == "portable":
        portable(args)
    elif action in ("verify", "restore"):
        read_copy(args)
    else:
        plans = inventory(args.site, args.testing)
        if action != "plan":
            create(args, plans)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv.pop(1)))
    except (ValueError, KeyError, OSError, tarfile.TarError, sqlite3.Error, sp.CalledProcessError,
            EOFError, KeyboardInterrupt) as exc:
        sys.exit(f"Error: {exc or 'operación interrumpida'}")
