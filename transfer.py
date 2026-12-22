"""Opt-in workstation transfer. No credentials in the plan, job report, argv or logs."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess as sp
import tarfile
import tempfile
import time

import yaml
from engines import dbname, Server

PRIVATE = ".lerd-backup/.transfer/"
SYSTEM = {"root", "mysql", "mysql.sys", "mysql.session", "mysql.infoschema", "mariadb.sys",
          "mariadb", "healthcheck", "debian-sys-maint", "public"}
RIGHTS = set("ALTER|ALTER ROUTINE|CREATE|CREATE ROUTINE|CREATE TEMPORARY TABLES|CREATE VIEW|DELETE|"
             "DELETE HISTORY|DROP|EVENT|EXECUTE|INDEX|INSERT|LOCK TABLES|REFERENCES|SELECT|"
             "SHOW CREATE ROUTINE|SHOW VIEW|TRIGGER|UPDATE".split("|"))


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def service_name(name):
    require(isinstance(name, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name),
            "Nombre de servicio no compatible con el traslado")
    return name


def uses_admin(root):
    for filename in (".env", ".env.lerd_override"):
        f = root/filename
        if f.is_file() and not f.is_symlink() and re.search(
                r"""(?im)^\s*(?:export[ \t]+)?DB_(?:[A-Z0-9_]+_)?(?:USERNAME|USER)\s*=\s*['"]?root['"]?[ \t]*(?:#.*)?$""",
                f.read_text(errors="replace")):
            return True
    return False


def databases(plan):
    result = {}
    for item in plan["sql"]:
        if item.get("engine", "mariadb") == "mariadb":
            result.setdefault(service_name(item["service"]), set()).add(dbname(item["database"]))
    return result


def client(server, sql):
    # The query and the response can contain authentication data. Never pass either to logging.
    args = server.command("mariadb", "--protocol=socket", "-uroot", "--binary-mode",
                          "--local-infile=0", "-NBr", stdin=True)
    p = sp.run(args, input=sql.encode(), capture_output=True, timeout=60)
    require(p.returncode == 0, "No se pudieron leer o aplicar las cuentas MariaDB. Revisa el acceso y los conflictos.")
    return p.stdout.decode().splitlines()


def validate(row, allowed):
    user, host, digest, grants = (row[k] for k in ("user", "host", "digest", "grants"))
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", user) and user.lower() not in SYSTEM
            and re.fullmatch(r"[a-zA-Z0-9_.:%/-]{1,255}", host)
            and re.fullmatch(r"\*[A-Fa-f0-9]{40}", digest) and isinstance(grants, dict) and grants,
            "Cuenta MariaDB reservada o no compatible")
    for db, privileges in grants.items():
        require(dbname(db) in allowed and isinstance(privileges, list) and privileges
                and set(privileges) <= RIGHTS, "Permisos fuera de las bases seleccionadas")
    return (user, host)


def export_accounts(server, selected):
    # Schema privileges only. Never copy global grants, roles, system accounts or the mysql database.
    users = {}
    rows = client(server, """SELECT GRANTEE,TABLE_SCHEMA,PRIVILEGE_TYPE
        FROM information_schema.SCHEMA_PRIVILEGES ORDER BY GRANTEE,TABLE_SCHEMA,PRIVILEGE_TYPE;""")
    for line in rows:
        account, schema, privilege = line.split("\t")
        db = schema.replace("\\_", "_")
        if db not in selected:
            continue
        match = re.fullmatch(r"'([A-Za-z0-9_.-]{1,80})'@'([a-zA-Z0-9_.:%/-]{1,255})'", account)
        require(match, "Usuario o host de MariaDB sin soporte")
        user, host = match.groups()
        if user.lower() in SYSTEM:
            continue
        if account not in users:
            # Do not silently drop TLS requirements, account locks, restrictions or secondary authentication.
            auth = client(server, f"""SELECT u.authentication_string FROM mysql.user u
                JOIN mysql.global_priv g USING (User,Host)
                WHERE u.User='{user}' AND u.Host='{host}' AND u.plugin='mysql_native_password'
                AND u.is_role='N' AND u.ssl_type='' AND u.password_expired='N'
                AND u.max_questions=0 AND u.max_updates=0 AND u.max_connections=0 AND u.max_user_connections=0
                AND COALESCE(JSON_VALUE(g.Priv,'$.account_locked'),0)=0
                AND COALESCE(JSON_LENGTH(JSON_EXTRACT(g.Priv,'$.auth_or')),0)=0;""")
            require(len(auth) == 1, "Cuenta con autenticación o restricciones no compatibles. Desmarca Usuarios para continuar.")
            users[account] = dict(user=user, host=host, digest=auth[0], grants={})
        users[account]["grants"].setdefault(db, []).append(privilege)
    for row in users.values():
        validate(row, selected)
    return list(users.values())


def combine(groups):
    combined = {}
    for records, allowed in groups:
        for record in records:
            key = validate(record, allowed)
            if key in combined:
                other = combined[key]
                require(other["digest"] == record["digest"], "Cuentas incompatibles en la copia")
                for db, rights in record["grants"].items():
                    require(other["grants"].setdefault(db, rights) == rights, "Permisos incompatibles en la copia")
            else:
                combined[key] = dict(record, grants=dict(record["grants"]))
    return combined


def check_users(server, users):
    existing = {s.casefold() for s in client(server, "SELECT CONCAT(User,'@',Host) FROM mysql.user;")}
    for user, host in users:
        require((user+"@"+host).casefold() not in existing,
                "Una cuenta MariaDB ya existe. Se conserva sin modificar. Revisa el destino o desmarca Usuarios.")


def apply_users(server, users):
    for (user, host), row in users.items():
        # No IF NOT EXISTS: a concurrent create must stop before granting anything.
        account = f"'{user}'@'{host}'"
        sql = [f"CREATE USER {account} IDENTIFIED BY PASSWORD '{row['digest']}';"]
        for db, rights in row["grants"].items():
            schema = db.replace("_", "\\_")
            sql.append(f"GRANT {', '.join(rights)} ON `{schema}`.* TO {account};")
        client(server, "\n".join(sql))


def lerd(*args, cwd=None, cached=False):
    binary = os.environ.get("LERD_BIN") or shutil.which("lerd") or str(Path.home()/".local/bin/lerd")
    env = {k:v for k,v in os.environ.items() if not k.startswith("LERD_")}
    if cached:
        env.update(BUILDAH_FORMAT="docker", BUILDAH_LAYERS="true")
    p = sp.run([binary, *args], env=env, stdin=sp.DEVNULL, capture_output=True, cwd=cwd)
    require(p.returncode == 0, "Lerd no pudo completar " + " ".join(args[:2]) +
            (f" en {cwd.name}" if cwd else "") + ". Revisa el dashboard. Puede haber cambios parciales.")


def podman(*args, optional=False):
    p = sp.run(["podman", *args], stdin=sp.DEVNULL, capture_output=True, text=True)
    if optional and p.returncode == 1:
        return None
    require(p.returncode == 0, "No se pudo completar la operación de Podman: " + args[0])
    return p.stdout.strip()


def digest_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def image_path(identity):
    require(re.fullmatch("[0-9a-f]{64}", identity), "Identificador de imagen no válido")
    return PRIVATE + identity + ".tar"


def account_path(project, service):
    return PRIVATE + project + "/" + service_name(service) + ".json"


def check_image(meta):
    image_path(meta["id"])
    require(re.fullmatch("[0-9a-f]{64}", meta["sha256"]) and
            re.fullmatch("[a-z0-9_]+", meta["arch"]) and
            type(meta["port"]) is int and 1024 <= meta["port"] <= 65535, "Metadatos de imagen no válidos")


def save_image(service, work, config, images):
    identity = podman("container", "inspect", "--format", "{{.Image}}", "lerd-"+service)
    image_path(identity)
    definition = config/"services"/(service+".yaml")
    require(definition.is_file() and not definition.is_symlink(),
            "Falta la definición local de MariaDB para " + service)
    data = yaml.safe_load(definition.read_text())
    ports = data.get("ports", [])
    port = re.fullmatch(r"(?:127\.0\.0\.1:)?(\d{1,5}):3306(?:/tcp)?", str(ports[0])) if len(ports)==1 else None
    require(port and data.get("data_dir")=="/var/lib/mysql" and data.get("name")==service,
            "El traslado requiere MariaDB con un solo puerto y datos en /var/lib/mysql")
    if identity not in images:
        print("Guardando imagen de", service, flush=True)
        arch = podman("image", "inspect", "--format", "{{.Architecture}}", identity)
        path = work/(identity+".tar")
        # Save by ID, never by tag. No tag in the archive may replace an existing image.
        podman("save", "--format", "docker-archive", "-o", str(path), identity)
        images[identity] = dict(id=identity, arch=arch, sha256=digest_file(path))
    meta = dict(images[identity], port=int(port[1]))
    check_image(meta)
    check_tar(work/(identity+".tar"), meta)
    return meta


def prepare(plans, args, work, config):
    accounts, images, services = {}, {}, {}
    import portable
    if not (getattr(args, "images", False) or getattr(args, "accounts", False) or getattr(args,"php_images",False)):
        return accounts, images
    require(not getattr(args, "incremental", False), "El traslado de MariaDB requiere una copia completa")
    origin = portable.available_network() if args.accounts else ""
    for name, plan in plans.items():
        if getattr(args,"php_images",False) and plan["site"].get("runtime")=="fpm-custom":
            portable.export_php(name,plan,work,images)
        if not (args.images or args.accounts):
            continue
        for service, selected in databases(plan).items():
            info = plan.setdefault("transfer", {}).setdefault(service, {})
            if args.images:
                if service not in services:
                    services[service] = save_image(service, work, config, images)
                info["image"] = services[service]
            if args.accounts:
                item = next(i for i in plan["sql"] if i["service"] == service)
                rows = export_accounts(Server(service, "mariadb", item.get("auth")), selected)
                if origin:
                    plan["originNet"]=origin
                info["accounts"] = len(rows)
                accounts[account_path(name, service)] = rows
    if args.images or args.accounts:
        require(any(p.get("transfer") for p in plans.values()), "La selección no contiene bases MariaDB")
    if getattr(args,"php_images",False):
        require(any(p.get("phpBundle") for p in plans.values()),"No hay sitios con PHP personalizado")
    return accounts, images


def members(plans):
    import portable
    result = {}
    for name, plan in plans.items():
        if "phpBundle" in plan:
            meta=plan["phpBundle"]
            portable.php_meta(meta,plan["site"])
            key=image_path(meta["id"])
            require(result.setdefault(key,meta)==meta,"Imágenes PHP incompatibles")
        for service, info in plan.get("transfer", {}).items():
            require(service in databases(plan), "Servicio ajeno al proyecto")
            if "image" in info:
                meta = info["image"]
                check_image(meta)
                key = image_path(meta["id"])
                require("kind" not in meta and "kind" not in result.setdefault(key,meta) and result[key]["sha256"] == meta["sha256"], "Imágenes incompatibles")
            if "accounts" in info:
                require(type(info["accounts"]) is int and info["accounts"] >= 0, "Recuento de usuarios inválido")
                result[account_path(name, service)] = (plan, service)
    return result


def receive(tar, member, spec, stage, restore):
    require(member.isfile(), "Contenido de traslado no válido")
    f = tar.extractfile(member)
    if isinstance(spec, tuple):
        plan, service = spec
        require(member.size < 8*1024**2, "Usuarios no válidos")
        records = json.load(f)
        require(isinstance(records, list) and len(records)==plan["transfer"][service]["accounts"],
                "Lista de cuentas incompleta")
        allowed = databases(plan)[service]
        for record in records:
            validate(record, allowed)
        if restore and getattr(restore, "accounts", False):
            plan.setdefault("_accounts", {})[service] = records
    else:
        if restore and getattr(restore, "php_images" if spec.get("kind")=="php" else "images", False):
            path = stage.parent/(spec["id"]+".tar")
            with path.open("xb") as dest:
                shutil.copyfileobj(f, dest, 1024*1024)
            digest = digest_file(path)
        else:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        require(digest == spec["sha256"], "La imagen guardada no coincide con su suma de verificación")


def check_tar(path, meta):
    with tarfile.open(path, "r:") as tar:
        seen = set()
        for item in tar:
            outer = item.isfile() and re.fullmatch(r"(?:[a-f0-9]{64}\.(?:json|tar)|manifest\.json|repositories)", item.name)
            legacy = re.fullmatch(r"[a-f0-9]{64}/(?:VERSION|json)", item.name) and item.isfile()
            layer = (re.fullmatch(r"[a-f0-9]{64}/layer\.tar", item.name) and item.issym()
                     and re.fullmatch(r"\.\./[a-f0-9]{64}\.tar", item.linkname))
            require(item.name not in seen and (outer or legacy or layer), "Estructura de imagen no compatible")
            seen.add(item.name)
        require("manifest.json" in seen and tar.getmember("manifest.json").size < 1048576,
                "Falta el manifiesto de imagen")
        docs = json.load(tar.extractfile("manifest.json"))
        expected = set(meta.get("chain",[meta["id"]]))
        require(isinstance(docs,list) and len(docs)==len(expected) and
                {doc["Config"] for doc in docs}=={item+".json" for item in expected},
                "Manifiesto de imagen no válido")
        for doc in docs:
            require(not doc.get("RepoTags") and set(doc["Layers"])<=seen and
                    all(re.fullmatch(r"[a-f0-9]{64}\.tar",v) for v in doc["Layers"]),
                    "La imagen contiene etiquetas o capas no válidas")
            require(hashlib.file_digest(tar.extractfile(doc["Config"]), "sha256").hexdigest()+".json"==doc["Config"],
                    "La configuración no coincide con la imagen")
        if "repositories" in seen:
            require(tar.getmember("repositories").size < 100 and not json.load(tar.extractfile("repositories")),
                    "La imagen intenta registrar etiquetas")
        if "chain" in meta:
            require(meta["id"]==meta["chain"][0], "La imagen final debe encabezar la cadena de PHP")
            by_id={doc["Config"][:-5]:doc for doc in docs}
            docs=[by_id[identity] for identity in meta["chain"]]
            for child,parent in zip(docs,docs[1:]):
                layers=parent["Layers"]
                require(layers and child["Layers"][:len(layers)]==layers,
                        "La imagen PHP no deriva de las capas de la base declarada")
        require(hashlib.file_digest(tar.extractfile(docs[0]["Config"]), "sha256").hexdigest() == meta["id"],
                "La configuración no coincide con la imagen")


def service_config(name, meta, image):
    # Generate a restricted definition. Never execute commands or mount paths from a recovered service YAML.
    prefix = 'export MYSQL_PWD="$MARIADB_ROOT_PASSWORD"; '
    cli = prefix + "mariadb --protocol=socket -uroot "
    query = cli + """-sN -e "SELECT s.SCHEMA_NAME,COALESCE(SUM(t.DATA_LENGTH+t.INDEX_LENGTH),0) FROM information_schema.SCHEMATA s LEFT JOIN information_schema.TABLES t ON t.TABLE_SCHEMA=s.SCHEMA_NAME WHERE s.SCHEMA_NAME NOT IN ('information_schema','performance_schema','mysql','sys') GROUP BY s.SCHEMA_NAME" """
    actions = {
        "create": cli + "-e 'CREATE DATABASE IF NOT EXISTS \x60{{name}}\x60;'",
        "export": {"exec": prefix + "mariadb-dump --protocol=socket -uroot --single-transaction --routines --events --triggers '{{name}}'"},
        "import": {"exec": cli + "--binary-mode --local-infile=0 '{{name}}'", "destructive": True},
    }
    return dict(name=name, image=image, data_dir="/var/lib/mysql", family="mariadb", env_role="mysql",
                ports=[f"127.0.0.1:{meta['port']}:3306"],
                environment={"MARIADB_ROOT_PASSWORD": secrets.token_hex(24), "MARIADB_ROOT_HOST": "localhost"},
                introspect={"list_databases":query, "entities":[dict(kind="databases", format="sql",
                            list=query, columns=[dict(key="size", label="Size", format="bytes")], actions=actions)]})


def prepare_server(name, meta, path, config, data):
    service_name(name)
    check_image(meta)
    require(podman("info", "--format", "{{.Host.Arch}}") == meta["arch"],
            "La arquitectura del equipo no coincide con la imagen de MariaDB")
    require(not os.path.lexists(config/"services"/(name+".yaml")) and
            not os.path.lexists(data/"data"/name) and
            podman("container", "exists", "lerd-"+name, optional=True) is None,
            f"El servicio {name} o sus datos ya existen. Desmarca la instalación de la imagen para reutilizarlo.")
    with socket.socket() as test:
        try:
            test.bind(("127.0.0.1", meta["port"]))
        except OSError:
            raise ValueError(f"El puerto {meta['port']} está ocupado. No se modificará el servicio existente.") from None
    check_tar(path, meta)


def install_server(name, meta, path):
    print("Preparando MariaDB", name, flush=True)
    identity = meta["id"]
    tag = "localhost/lerd-backup-"+name+":"+identity[:16]
    if podman("image", "exists", identity, optional=True) is None:
        podman("load", "-i", str(path))
    require(podman("image", "inspect", "--format", "{{.Id}}", identity)==identity,
            "No se pudo verificar la imagen de MariaDB")
    if podman("image", "exists", tag, optional=True) is None:
        podman("tag", identity, tag)
    require(podman("image", "inspect", "--format", "{{.Id}}", tag)==identity,
            "La etiqueta de imagen ya está ocupada")
    with tempfile.TemporaryDirectory() as work:
        definition = Path(work)/(name+".yaml")
        definition.write_text(yaml.safe_dump(service_config(name, meta, tag)))
        definition.chmod(0o600)
        lerd("service", "add", str(definition))
    lerd("service", "start", name)
    server = Server(name, "mariadb", "container")
    for _ in range(60):
        try:
            if client(server, "SELECT @@skip_networking;")==["0"]:
                return
        except ValueError:
            pass
        time.sleep(2)
    raise ValueError("MariaDB aún no acepta conexiones. Revisa Servicios antes de volver a importar.")


def preflight_links(target, plans, registry):
    names, paths, domains = set(), set(), set()
    for site in registry:
        names.add(site["name"].casefold())
        paths.add(Path(site["path"]).resolve())
        domains.update(d.lower().split(".")[0] for d in site.get("domains", []))
    for name, plan in plans.items():
        path = target/name
        require(path.is_dir() and not path.is_symlink() and path.resolve().parent==target.resolve(),
                "Carpeta de sitio no válida")
        require(name.casefold() not in names and path.resolve() not in paths, f"El sitio {name} ya está vinculado")
        claimed = set(plan["site"].get("domains", [])) | {name}
        for filename in (".lerd.yaml", ".lerd.local.yaml"):
            f = path/filename
            if f.exists():
                require(f.is_file() and not f.is_symlink(), "Configuración de proyecto no válida")
                config = yaml.safe_load(f.read_text()) or {}
                claimed.update(config.get("domains") or [])
        labels = {d.lower().split(".")[0] for d in claimed}
        require(not labels & domains, f"Conflicto de dominio al vincular {name}")
        domains.update(labels)
        names.add(name.casefold())


def link_sites(target, plans, registered, cached=False):
    for name in plans:
        print("Vinculando", name, flush=True)
        path = target/name
        preflight_links(target, {name:plans[name]}, registered())
        # No --yes, no setup, migrations or command approval.
        if cached and plans[name].get("phpBundle"):
            lerd("link",cwd=path,cached=True)
            actual=podman("container","inspect","--format","{{.Image}} {{.State.Running}}","lerd-cfpm-"+name)
            require(actual==plans[name]["phpBundle"]["id"]+" true","PHP no está activo con la imagen esperada en "+name)
        else:
            lerd("link", cwd=path)
        require(any(Path(s["path"]).resolve()==path.resolve() for s in registered()),
                f"Lerd no ha confirmado la vinculación de {name}")


def provision(target, plans, args, work, config, data, registered, current=None):
    import portable
    if getattr(args, "link_sites", False):
        preflight_links(target, plans, registered())
    if getattr(args,"php_images",False):
        portable.install_php(plans,work)
    images, groups = {}, {}
    if not (getattr(args, "images", False) or getattr(args, "accounts", False)):
        return images, groups
    require(args.import_db, "Selecciona la importación SQL para restaurar MariaDB")
    require(not (args.images and args.service), "La instalación de imágenes requiere el nombre de servicio original")
    for plan in plans.values():
        for svc, selected in databases(plan).items():
            meta = plan.get("transfer", {}).get(svc, {})
            if args.images:
                require("image" in meta and images.setdefault(svc, meta["image"])==meta["image"],
                        "Falta una imagen compatible en la copia")
            if args.accounts:
                require("accounts" in meta and svc in plan.get("_accounts", {}),
                        "Faltan los permisos MariaDB para el proyecto")
                groups.setdefault(args.service or svc, []).append((plan["_accounts"][svc], selected))
    require(images or groups, "No hay datos de traslado para esta selección")
    users = {service:combine(rows) for service,rows in groups.items()}
    if getattr(args,"adapt",False):
        users=portable.remap(users,plans,current)
    require(len({m["port"] for m in images.values()})==len(images), "Conflicto de puertos MariaDB")
    for name, meta in images.items():
        prepare_server(name, meta, work/(meta["id"]+".tar"), config, data)
    for name, meta in images.items():
        install_server(name, meta, work/(meta["id"]+".tar"))
    return images, users
