"""Inventory, configuration and SQL export adapted from Backup 1.5.0."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess as sp
from urllib.parse import urlencode

from boundaries import DATA, COPIES, RESTORES, check, child_env, confined, dbname, ident, private, request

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
        prefix = key[:-8]
        host = env.get(prefix + "HOST") or env.get("DB_HOST") or ""
        if not host and len({svc for svc, db in dbs if db == name}) == 1:
            continue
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
              not DATA.is_relative_to(root), "Invalid site path")
        if root.is_relative_to(DATA):
            # A linked restore remains a registered project. Never back up private state as a site.
            check(root.is_relative_to(RESTORES) and len(root.relative_to(RESTORES).parts) >= 2
                  and root.name == name and ".lerd-backup" not in root.relative_to(RESTORES).parts
                  and confined(root.parent / ".lerd-backup" / name / "site.json", RESTORES).is_file(),
                  "Invalid restored site path")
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
        for item in sql:
            prefix = item["service"].partition("-")[0]
            if prefix in ("mysql", "mariadb", "postgres", "postgresql", "pgsql"):
                item["engine"] = prefix if prefix in ("mysql", "mariadb") else "postgres"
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


def restore_links(links, plans, stage):
    from backup import selected_path, valid_path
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


def sql_selection(plans):
    return [f"{ident(item['service'])}/{dbname(item['database'])}"
            for plan in plans.values() for item in plan["sql"]]



def validate(args):
    """Managed jobs never switch to direct operations if the API refuses a request."""
    for flag in ("images", "accounts", "php_images", "activate_data", "link_sites",
                 "adapt", "replace_root", "repair", "write_dbs", "probe"):
        check(not getattr(args, flag, False), "La API de Lerd no permite esta opción de traslado.")
    if getattr(args, "key_file", None):
        args.key_file = confined(args.key_file, DATA / "keys")
    if args.action in ("project", "all", "create"):
        args.out = confined(args.out or COPIES, COPIES)
    if args.action == "restore":
        args.to = confined(args.to, RESTORES)
        check(args.to != RESTORES, "Elige una carpeta nueva.")
    if hasattr(args, "file"):
        args.file = confined(args.file, COPIES)
        check(args.file.is_file(), "No se encuentra la copia.")


def import_jobs(plans, stage, args):
    if not args.import_db:
        return []
    import sql_restore
    if hasattr(args, "confirmed_sql"):
        check(args.confirmed_sql == sql_selection(plans), "Verifica de nuevo las bases seleccionadas.")
    entries = [(item["service"], item.get("engine"), item["database"], stage / dump_path(name, item))
               for name, plan in plans.items() for item in plan["sql"]]
    approval = getattr(args, "install_maria", None)
    if approval:
        import lerd_host
        check(all(source.split("-")[0] == "mariadb" and engine in (None, "mariadb", "mysql")
                  for source, engine, _, _ in entries), "Selecciona solo bases de MariaDB.")
        sql_restore.preflight(entries, args.service, planned=True)
        lerd_host.install(approval, args.service)
    return sql_restore.preflight(entries, args.service)


def download_path(job):
    """Offer only a completed encrypted archive in copies/, never the Restic repository."""
    import http.client
    if not job or job.get("state") != "done" or job.get("action") not in ("create", "verify", "portable"):
        return None
    try:
        path = confined(job.get("file" if job["action"] == "verify" else "path"), COPIES)
        if not path.name.endswith(".tar.gz.gpg") or not path.is_file() or path.stat().st_nlink != 1:
            return None
        relative = path.relative_to(DATA).as_posix()
        if request("plugin-files/backup?" + urlencode({"path": relative}), head=True):
            return relative
    except (ValueError, OSError, http.client.HTTPException):
        pass
    return None
