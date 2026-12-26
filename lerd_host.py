"""Opt-in operations performed by the local Lerd dashboard, never by a shell."""
import json
import re
import time
from urllib.parse import urlencode

from boundaries import RESTORES, check, confined, ident, request


def maria_versions():
    services = {ident(row["name"]) for row in request("services")}
    services.update(ident(row["service"]) for row in request("databases"))
    choices = []
    for preset in request("services/presets"):
        if preset["name"] != "mariadb" or preset.get("missing_deps") or preset.get("depends_on"):
            continue
        for version in preset.get("versions") or []:
            tag = version["tag"]
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,2}", tag):
                continue
            if tag in (preset.get("installed_tags") or []):
                continue
            name = "mariadb" if version.get("canonical") else "mariadb-" + tag.replace(".", "-")
            image = version["image"]
            if name in services or image != "docker.io/library/mariadb:" + tag:
                continue
            choices.append(dict(tag=tag, name=name, image=image))
    return choices


def quote(tag):
    rows = [v for v in maria_versions() if v["tag"] == tag]
    check(len(rows) == 1, "Esta versión de MariaDB ya existe o no está disponible.")
    estimate = request("image-estimate?" + urlencode(dict(preset="mariadb", version=tag)))
    check(estimate.get("image") == rows[0]["image"] and type(estimate.get("local")) is bool
          and type(estimate.get("bytes")) is int, "Lerd no ha confirmado la imagen oficial.")
    return dict(rows[0], local=estimate["local"], size=estimate["bytes"])


def install(approved, service):
    current = quote(approved["tag"])
    check(current == approved and current["name"] == service,
          "Ha cambiado la instalación prevista. Revisa de nuevo la imagen y el destino.")
    route = "services/presets/mariadb?" + urlencode(dict(version=current["tag"]))
    try:
        print("Instalando", service, flush=True)
        request(route, body=b"{}", installing=service)
    except Exception:
        raise ValueError("No se confirmó la instalación de MariaDB. Revisa Servicios antes de reintentar.") from None


def check_links(target, plans, args):
    check(getattr(args, "approved_sites", None) == list(plans),
          "Ha cambiado la lista de proyectos. Vuelve a verificar la copia.")
    existing = request("sites")
    occupied = set()
    for site in existing:
        occupied.add(ident(site["name"]).casefold())
        occupied.update(d.casefold() for d in [site.get("domain"), *(site.get("domains") or [])] if d)
    for name, plan in plans.items():
        path = confined(target / ident(name), RESTORES)
        check(not any(item.get("path") == str(path) for item in existing), "Proyecto ya registrado.")
        site = plan["site"]
        labels = {d.casefold() for d in [name, site.get("domain"), *(site.get("domains") or [])] if d}
        check(not occupied.intersection(labels), f"{name}: nombre o dominio ocupado. Recupera sin vincular.")
        occupied.update(labels)
        if args.service:
            check(all(row["service"] == args.service for row in plan["sql"]),
                  "El servicio ha cambiado. Revisa las conexiones antes de vincular el proyecto.")


def link(target, plans):
    completed = []
    for name in plans:
        try:
            path = confined(target / ident(name), RESTORES)
            check(path.is_dir(), "No se encuentra el proyecto.")
            print("Vinculando", name, flush=True)
            body = json.dumps(dict(kind="link", dir=str(path))).encode()
            run = request("runs", body=body)["run"]
            task = run["id"]
            deadline = time.monotonic() + 900
            while True:
                check(task and run["id"] == task and run["kind"] == "link" and run["dir"] == str(path),
                      "Vinculación no identificada.")
                if run["status"] != "running":
                    break
                check(time.monotonic() < deadline, "Tiempo agotado.")
                time.sleep(1)
                runs = request("runs?" + urlencode(dict(dir=str(path))))["runs"]
                run = next(r for r in runs if r["id"] == task)
            check(run["status"] == "done" and not run.get("error"), "Vinculación incompleta.")
            check(any(s.get("path") == str(path) for s in request("sites")), "Registro sin confirmar.")
            completed.append(name)
        except Exception:
            raise ValueError(f"{name}: comprueba la vinculación en Lerd. Vinculados: {len(completed)}. "
                             "Se conservan los archivos y las bases ya importadas.") from None
    return completed
