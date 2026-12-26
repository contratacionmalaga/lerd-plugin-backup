#!/usr/bin/env python3
"""Copias locales para Lerd en Linux, WSL y macOS."""
import argparse
import contextlib
import datetime
import getpass
import gzip
import hashlib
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
import lerd_host
from boundaries import (DATA, COPIES, RESTORES, check, ident, dbname, private,
                        confined, prepare, request, child_env)

from lerd_api import (databases, dump_path, export_settings, export_sql, import_jobs,
                      inventory, registered, restore_links, sql_selection)
from archive_compat import private_members, check_member, PRIVATE

META = ".lerd-backup"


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


def checked_file(tar, source, name, audit):
    if audit is None:
        tar.add(source, name, recursive=False)
        return
    info = tar.gettarinfo(str(source), name)
    check(info.isfile(), "Archivo no válido")
    digest = hashlib.sha256()
    with source.open("rb") as f:
        class Reader:
            def read(self, length):
                block = f.read(length)
                digest.update(block)
                return block
        tar.addfile(info, Reader())
    audit[name] = digest.digest()


def create_pair(args, plans, progress):
    """Publish each file only after rereading the encrypted bytes from disk."""
    name = ident(args.site)
    check(list(plans) == [name] and not args.allow_missing and not args.incremental,
          "Selecciona un proyecto sin omisiones ni incrementales.")
    original = plans[name]
    rows = original["sql"]
    check(rows and not original["missing"] and all(row.get("engine") == "mariadb" for row in rows),
          "Se necesitan todas las bases de MariaDB de un solo proyecto.")
    check(sql_selection(plans) == args.expected_sql, "Las bases han cambiado. Revisa la selección.")
    folder = confined(args.out or COPIES, COPIES)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = secret(args, True)
    batch = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12]
    results = []
    for kind in ("codigo", "mariadb"):
        sql = kind == "mariadb"
        plan = dict(site=dict(name=name) if sql else original["site"], sql=rows if sql else [],
                    missing=[], extra=None, component=kind, batch=batch)
        part_plans = {name: plan}
        dest = folder / f"{name}-{batch}-{kind}.tar.gz.gpg"
        progress(kind, "writing", results)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp)
            if sql:
                current = inventory(name, args.testing)
                check(not current[name]["missing"] and sql_selection(current) == args.expected_sql,
                      "Las bases han cambiado. Revisa la selección.")
                export_sql(part_plans, work)
            candidate = work / "archive.part"
            audit = {}
            with candidate.open("xb") as f:
                with cipher(key, output=f) as stream:
                    write_archive(stream, part_plans, work, audit=audit)
                f.flush()
                os.fsync(f.fileno())
            count = len(audit)
            check(count and (not sql or count == len(rows)), "Contenido incompleto.")
            progress(kind, "verifying", results)
            with candidate.open("rb") as f, cipher(key, source=f) as stream:
                checked, _, _ = extract(stream, None, None, audit=audit)
            check(not audit and checked == part_plans, "La verificación no coincide con el origen.")
            # Same filesystem, atomic no-clobber publication. Never overwrite an earlier backup.
            os.link(candidate, dest)
            candidate.unlink()
        results.append(dict(kind=kind, path=str(dest), size=dest.stat().st_size, count=count,
                            databases=list(args.expected_sql) if sql else []))
        progress(kind, "verified", results)
    return results


def tree(tar, root, arc, work, links, audit=None):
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
                            checked_file(tar, snap, key, audit)
                        return
            checked_file(tar, path, key, audit)
            after = path.stat()
            check((st.st_size, st.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
                  f"El archivo cambió durante la copia: {path}. Detén las escrituras y repite.")
        elif not stat.S_ISSOCK(st.st_mode):
            raise ValueError(f"Archivo especial no admitido: {path}")
    visit(root, arc)


def write_archive(stream, plans, work, raw=False, audit=None):
    wrapper = contextlib.nullcontext(stream) if raw else gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=2)
    with wrapper as compressed, \
            tarfile.open(fileobj=compressed, mode="w|", bufsize=256*1024) as tar:
        tar.dereference = True  # Los enlaces simbólicos se registran aparte.
        add_bytes(tar, "manifest.json", dict(format=5 if audit is not None else 2, projects=plans))
        links = {}
        for name, plan in plans.items():
            dest = f"{META}/{name}"
            site = plan["site"]
            if plan.get("component") != "mariadb":
                root = Path(site["path"])
                check(root.resolve(strict=True) == root, "Site path changed")
                print("Guardando", name, flush=True)
                tree(tar, root, name, work, links, audit)
            add_bytes(tar, dest + "/site.json", site)
            add_bytes(tar, dest + "/inventory.json", plan)
            for kind in ("nginx", "services"):
                directory = work / dest / kind
                if directory.is_dir():
                    tar.add(directory, dest + "/" + kind)
            for item in plan["sql"]:
                relative = dump_path(name, item)
                checked_file(tar, work / relative, relative, audit)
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


def extract(stream, stage, site, raw=False, audit=None):
    wrapper = contextlib.nullcontext(stream) if raw else gzip.GzipFile(fileobj=stream, mode="rb")
    with wrapper as decoded, \
            tarfile.open(fileobj=decoded, mode="r|", bufsize=64*1024, **({"stream": True} if sys.version_info >= (3, 13) else {})) as tar:
        first = tar.next()
        check(first and first.name == "manifest.json", "No es una copia de este plugin")
        manifest = load_json(tar, first)
        private_payload = private_members(manifest)
        plans = {ident(k): v for k, v in manifest["projects"].items() if not site or site == k}
        check(plans, "El proyecto no está en la copia.")
        required = {name for name, p in plans.items() if p.get("component") != "mariadb"} | set(private_payload)
        db_only = manifest["format"] == 5 and next(iter(plans.values()))["component"] == "mariadb"
        db_paths = set()
        volume_markers = {}
        for name, plan in plans.items():
            required.add(f"{META}/{name}/site.json")
            for item in plan["sql"]:
                required.add(dump_path(name, item))
                db_paths.add(dump_path(name, item))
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
            if db_only:
                check(m.isfile() and (m.name in db_paths or m.name in {
                    "links.json", f"{META}/{name}/site.json", f"{META}/{name}/inventory.json"}),
                      "El archivo de MariaDB contiene entradas ajenas.")
            if m.name in db_paths:
                check(m.isfile() and m.size > 0, "Volcado SQL vacío.")
            if audit is not None and m.isfile() and (m.name in db_paths or m.name.partition("/")[0] in plans):
                with tar.extractfile(m) as raw_file:
                    check(hashlib.file_digest(raw_file, "sha256").digest() == audit.pop(m.name, None),
                          "La suma SHA-256 no coincide con el origen.")
            if m.name == "links.json":
                links = load_json(tar, m)
            elif m.name.startswith(PRIVATE):
                check_member(tar, m, private_payload)
                required.discard(m.name)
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
        check(not required and isinstance(links, dict) and (not db_only or not links), "Copia incompleta")
        return plans, links, directories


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
            if plan.get("transfer") or plan.get("phpBundle"):
                print("Imágenes y cuentas sin instalar. Conserva la copia cifrada.")
            print("Verificado:", name, "· SQL:", len(plan["sql"]), "· extra:", plan["extra"] or "-")
        if stage:
            restore_links(links, plans, stage)
            with (stage / META / "links.json").open("x") as f:
                json.dump(
                    {k: v for k, v in links.items() if selected_path(k, plans)}, f, indent=2)
            for directory, mode in reversed(directories):
                directory.chmod(mode)
            linking = getattr(args, "link_sites", False)
            if linking:
                check(all(p.get("component") != "mariadb" for p in plans.values()),
                      "Una copia de MariaDB no contiene un proyecto para vincular.")
                lerd_host.check_links(target, plans, args)
            jobs = import_jobs(plans, stage, args)
            check(not os.path.lexists(target), "El destino apareció durante la restauración.")
            stage.rename(target)
            args.published = True
            print("Archivos restaurados:", target, flush=True)
            print("Configuración y datos:", target / META, flush=True)
            if jobs:
                args.definers = sql_restore.restore([(svc, db, target / path.relative_to(stage)) for svc, db, path in jobs])
            if linking:
                args.linked = lerd_host.link(target, plans)
    return plans


def main(action):
    from boundaries import isolate_token
    isolate_token()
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
    except (ValueError, KeyError, TypeError, OSError, tarfile.TarError, sqlite3.Error, sp.CalledProcessError,
            EOFError, KeyboardInterrupt) as exc:
        sys.exit(f"Error: {exc or 'operación interrumpida'}")
