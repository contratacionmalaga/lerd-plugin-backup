"""Validate optional private payloads without installing or extracting them."""
import hashlib
import json
import re

from boundaries import check, ident

PRIVATE = ".lerd-backup/.transfer/"
HEX = re.compile(r"[a-f0-9]{64}")


def private_members(manifest):
    version = manifest["format"]
    check(type(version) is int and version in (1, 2, 3, 4, 5), "Formato incompatible")
    expected = {}

    def image(meta):
        digest, identity = meta["sha256"], meta["id"]
        check(HEX.fullmatch(identity) and HEX.fullmatch(digest), "Imagen no válida")
        path = PRIVATE + identity + ".tar"
        check(expected.setdefault(path, digest) == digest, "Imágenes incompatibles")

    for name, plan in manifest["projects"].items():
        ident(name)
        if version == 5:
            kind = plan.get("component")
            check(len(manifest["projects"]) == 1 and kind in ("codigo", "mariadb")
                  and plan["site"]["name"] == name and not plan.get("extra")
                  and not plan.get("missing") and "transfer" not in plan
                  and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{12}", plan.get("batch", ""))
                  and isinstance(plan["sql"], list) and bool(plan["sql"]) == (kind == "mariadb")
                  and all(row.get("engine") == "mariadb" for row in plan["sql"]),
                  "Contenido de la copia separada no válido.")
        else:
            check("component" not in plan, "Formato de copia incorrecto.")
        check("_accounts" not in plan and (version >= 3 or "transfer" not in plan)
              and (version == 4 or "phpBundle" not in plan), "Metadatos incompatibles")
        if "phpBundle" in plan:
            image(plan["phpBundle"])
        for service, meta in plan.get("transfer", {}).items():
            ident(service)
            check(any(db["service"] == service for db in plan["sql"]), "Servicio ajeno al proyecto")
            if "image" in meta:
                image(meta["image"])
            if "accounts" in meta:
                count = meta["accounts"]
                check(type(count) is int and count >= 0, "Número de cuentas no válido")
                expected[PRIVATE + name + "/" + service + ".json"] = count
    return expected


def check_member(tar, member, expected):
    check(member.isfile() and member.name in expected, "Entrada de traslado inesperada")
    spec = expected[member.name]
    with tar.extractfile(member) as stream:
        if isinstance(spec, int):
            check(0 < member.size < 8 * 1024**2, "Archivo de cuentas no válido")
            rows = json.load(stream)
            check(isinstance(rows, list) and len(rows) == spec and all(isinstance(r, dict) for r in rows),
                  "Lista de cuentas incompleta")
        else:
            check(member.size > 0 and hashlib.file_digest(stream, "sha256").hexdigest() == spec,
                  "La imagen guardada no coincide con su suma de verificación")
