"""Opt-in SQL recovery using only Lerd's authenticated dashboard API."""
import json
import os
import secrets
import stat

import boundaries
from boundaries import check, confined, dbname, ident, request


def family(name):
    prefix = name.lower().split("-")[0]
    if prefix in ("mysql", "mariadb"):
        return "mysql"
    if prefix in ("postgres", "postgresql", "pgsql"):
        return "postgres"
    return None


def available():
    result = {}
    for entry in request("databases"):
        name = ident(entry["service"])
        kind = family(entry.get("family") or name)
        if (kind and entry.get("status") in ("running", "active") and not entry.get("error")
                and entry.get("supports_create") is True and entry.get("supports_import") is True
                and entry.get("dump_format") == "sql" and isinstance(entry.get("databases"), list)):
            result[name] = (kind, {row["name"].casefold() for row in entry["databases"]})
    return result


def upload(service, database, path):
    boundary = secrets.token_hex(24)
    prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="database"\r\n\r\n'
              f'{database}\r\n--{boundary}\r\n'
              'Content-Disposition: form-data; name="file"; filename="dump.sql"\r\n'
              'Content-Type: application/octet-stream\r\n\r\n').encode()
    suffix = f"\r\n--{boundary}--\r\n".encode()

    def chunks(file):
        yield prefix
        while block := file.read(1024 * 1024):
            yield block
        yield suffix

    with os.fdopen(os.open(confined(path, boundaries.RESTORES), os.O_RDONLY | os.O_NOFOLLOW), "rb") as file:
        size = os.fstat(file.fileno()).st_size
        return request(f"databases/{service}/import", body=chunks(file),
                       content_type="multipart/form-data; boundary=" + boundary,
                       length=len(prefix) + size + len(suffix))


def preflight(entries, override, *, planned=False):
    targets = {override: ("mysql", set())} if planned else available()
    jobs = {}
    for source, engine, database, path in entries:
        source, database = ident(source), dbname(database)
        service = ident(override or source)
        check(service in targets, f"{service}: Lerd no permite crear e importar SQL en este servicio.")
        kind, existing = targets[service]
        expected = family(engine or source)
        check(expected == kind or (expected is None and service == source),
              f"{service}: motor SQL incompatible.")
        check(database.casefold() not in existing, f"{service}/{database} ya existe. Se conserva sin modificar.")
        key = service, database.casefold()
        if key in jobs:
            check(jobs[key][:2] == (source, database), "Dos bases distintas comparten el mismo destino.")
            continue
        st = confined(path, boundaries.RESTORES).lstat()
        check(stat.S_ISREG(st.st_mode) and st.st_size > 0 and st.st_nlink == 1, "Volcado SQL no válido.")
        jobs[key] = (source, database, path)
    check(jobs, "La selección no contiene bases SQL.")
    return [(service, db, path) for (service, _), (_, db, path) in jobs.items()]


def check_report(report):
    """Distinguish Lerd's ownership rewrite from dropped statements or import errors."""
    check(report.get("ok") is True and not any(report.get(k) for k in
          ("error", "errors", "issues", "omitted")), "Incomplete SQL import")
    removed = 0
    notes = report.get("skipped", [])
    check(isinstance(notes, list), "Invalid SQL import report")
    for item in notes:
        check(isinstance(item, dict) and item.get("message") ==
              "DEFINER clauses naming users the local engine does not have"
              and type(item.get("count")) is int and item["count"] > 0,
              "Incomplete SQL import")
        removed += item["count"]
    return removed


def restore(jobs):
    finished = 0
    rewritten = 0
    for service, database, path in jobs:
        label = f"{service}/{database}"
        print("Importando en", label, flush=True)
        try:
            created = request(f"databases/{service}/create", body=json.dumps({"name": database}).encode())
            # Lerd also reports conflicts as HTTP 200 with ok=false.
            if created.get("ok") is not True or created.get("error"):
                raise ValueError("Database creation refused")
            removed = check_report(upload(service, database, path))
            if removed:
                rewritten += removed
                print(label, "· Lerd retiró cláusulas DEFINER de origen:", removed, flush=True)
        except Exception:
            # Never include raw server diagnostics or excerpts of the user's SQL.
            raise ValueError(f"{label}: revisa la base antes de reintentar. Puede estar incompleta. "
                             f"Importaciones completadas: {finished}. Se conservan los archivos.") from None
        finished += 1
    print("SQL:", finished, flush=True)
    return rewritten
