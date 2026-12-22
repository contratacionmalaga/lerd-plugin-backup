"""Opt-in migration of local MariaDB connections and custom PHP-FPM images."""
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import tempfile

import yaml

import transfer as t
from transfer import require

ENV = (".env", ".env.lerd_override")
KEY = re.compile(r"^([ \t]*(?:export[ \t]+)?)(DB_[A-Z0-9_]+)[ \t]*=(.*)$")
PREFIX = re.compile(r"DB_(?:[A-Z0-9_]+_)?")
WRITE = "SELECT, INSERT, UPDATE, DELETE"


MAX_ENV = 4*1024*1024
PREVIEW_FILES = (*ENV, ".lerd.yaml", ".lerd.local.yaml")


def parse(root, archived=None):
    files, values, ambiguous = {}, {}, set()
    for name in ENV:
        path = root/name
        if archived is None:
            require(not path.is_symlink(), "No se admiten enlaces en los archivos de entorno activos")
            if not path.exists():
                continue
            require(path.is_file() and path.stat().st_size <= MAX_ENV, "Archivo de entorno no válido")
            raw = path.read_bytes()
        else:
            if name not in archived:
                continue
            raw = archived[name]
            require(raw is not None, "Archivo de entorno no válido")
        lines = raw.decode("utf-8").splitlines(keepends=True)
        files[path] = lines
        seen = set()
        for line in lines:
            m = KEY.fullmatch(line.rstrip("\r\n"))
            if not m:
                continue
            key, value = m[2], m[3].strip()
            if key in seen:
                ambiguous.add(key)
            seen.add(key)
            token = re.fullmatch(r'''(?:"([^"\\]*)"|'([^']*)'|([^#\s"']*))(?:\s*#.*)?''', value)
            if not token or "$" in value or "\x00" in value:
                ambiguous.add(key)
                continue
            values[key] = next(v for v in token.groups() if v is not None)
    return files, values, ambiguous


def bindings(root, plan, archived=None):
    files, env, uncertain = parse(root, archived)
    managed = {(s, db) for s,dbs in t.databases(plan).items() for db in dbs}
    result = []
    provider = bool(plan.get("site", {}).get("env_provider"))
    for name in (".lerd.yaml", ".lerd.local.yaml"):
        if archived is not None:
            data = archived.get(name, b"")
        else:
            path = root/name
            if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_size>MAX_ENV)):
                provider = True
                continue
            data = path.read_bytes() if path.exists() else b""
        try:
            config = yaml.safe_load(data) if data is not None else None
            if data is None or (config and (not isinstance(config,dict) or config.get("env_provider"))):
                provider = True
        except (yaml.YAMLError, RecursionError, ValueError):
            provider = True
    for key, db in env.items():
        if not key.endswith("_DATABASE") or not PREFIX.fullmatch(key[:-8]):
            continue
        prefix = key[:-8]
        candidates = {svc for svc,base in managed if base==db}
        if not candidates:
            continue
        host = env.get(prefix+"HOST") or env.get("DB_HOST", "")
        if host and (not host.startswith("lerd-") or host[5:] not in candidates):
            continue  # Do not redirect external or unrelated connections.
        svc = host[5:] if host else ""
        if not host and len(candidates)==1:
            svc = next(iter(candidates))
        relevant = {prefix+k for k in ("USERNAME","PASSWORD","USER","DATABASE","URL","SOCKET","PORT","HOST","CONNECTION")}
        relevant.update({"DB_URL","DB_SOCKET","DB_CONNECTION"})
        if not env.get(prefix+"HOST"):
            relevant.add("DB_HOST")
        if not env.get(prefix+"PORT"):
            relevant.add("DB_PORT")
        field = "USER" if prefix+"USER" in env else "USERNAME"
        user = env.get(prefix+field, "")
        port = env.get(prefix+"PORT") or env.get("DB_PORT") or "3306"
        driver = env.get(prefix+"CONNECTION") or env.get("DB_CONNECTION","")
        bad = (bool(uncertain & relevant) or not svc or provider or port!="3306"
               or driver.lower() in ("sqlite","pgsql","postgres","postgresql","sqlsrv")
               or (not host and driver not in ("","mysql","mariadb"))
               or any(env.get(p+k) for p in (prefix,"DB_") for k in ("URL","SOCKET"))
               or (prefix+"USER" in env and prefix+"USERNAME" in env)
               or (not user and bool(env.get(prefix+"PASSWORD"))))
        incomplete = not user and not bad and (root/".env") in files
        if not host and user:
            bad = True
        result.append(dict(prefix=prefix,service=svc,database=db,admin=user.lower()=="root",
                           field=field,incomplete=incomplete,unsupported=bad or not (user or incomplete)))
    return files,env,result


def describe(root, plan, archived=None):
    plan.pop("envWarning",None)
    plan["connections"] = []
    if not any(i.get("engine","mariadb")=="mariadb" for i in plan["sql"]):
        return
    try:
        _,_,items = bindings(root,plan,archived)
        plan["connections"] = items
    except (ValueError,OSError):
        plan["envWarning"] = True


def network():
    records = json.loads(t.podman("network","inspect","lerd"))
    require(len(records)==1 and records[0]["name"]=="lerd", "No se identifica la red local de Lerd")
    nets = [ipaddress.ip_network(x["subnet"]) for x in records[0]["subnets"] if ":" not in x["subnet"]]
    require(len(nets)==1 and nets[0].is_private and not nets[0].is_loopback and 8<=nets[0].prefixlen<=30,
            "Se necesita una única subred IPv4 privada de Lerd")
    return str(nets[0])


def available_network():
    try:
        return network()
    except (ValueError, KeyError, TypeError, OSError, IndexError):
        return ""


def mask(net):
    n = ipaddress.IPv4Network(net)
    return f"{n.network_address}/{n.netmask}"


def remap(users, plans, current):
    updated = {}
    for svc, group in users.items():
        networks = {p.get("originNet") for p in plans.values() if svc in p.get("_accounts",{})}
        require(len(networks)==1 and None not in networks, "Falta la subred de origen. Crea una copia nueva con usuarios.")
        source = ipaddress.IPv4Network(networks.pop())
        dest = updated[svc] = {}
        for (user,host),record in group.items():
            newhost = host
            if "/" in host and ipaddress.IPv4Network(host)==source:
                newhost = mask(current)
            require((user,newhost) not in dest, "La adaptación combinaría dos cuentas. Revisa las subredes.")
            dest[user,newhost] = dict(record,host=newhost)
    return updated


def set_values(lines, edits, add):
    data = []
    seen = set()
    for line in lines:
        m = KEY.fullmatch(line.rstrip("\r\n"))
        if m and m[2] in edits:
            key = m[2]
            require(key not in seen, "Clave duplicada en el entorno de destino")
            seen.add(key)
            line = m[1]+key+"="+edits[key]+line[len(line.rstrip("\r\n")):]
        data.append(line)
    tail = [k+"="+v for k,v in edits.items() if k not in seen and k in add]
    if tail:
        if data and not data[-1].endswith("\n"):
            data.append("\n")
        data.extend(x+"\n" for x in tail)
    return "".join(data).encode()


def plan_replacements(target,plans,current,write,*,repair=False,replace_root=True):
    changes, accounts = {}, {}
    used = set()
    for name,plan in plans.items():
        if not t.databases(plan):
            continue
        files,_,items = bindings(target/name,plan)
        edits = {}
        for item in items:
            if not ((replace_root and item["admin"]) or (repair and item["incomplete"])):
                continue
            require(not item["unsupported"], "Conexión root ambigua. Revisa las claves, URL y el puerto.")
            prefix,svc,db = (item[k] for k in ("prefix","service","database"))
            key = name+"/"+svc+"/"+db
            if key in write:
                used.add(key)
            if key not in accounts:
                accounts[key] = dict(user="lerd_app_"+secrets.token_hex(8), password=secrets.token_hex(32),
                                     host=mask(current), db=t.dbname(db), service=svc, write=key in write)
            account = accounts[key]
            edits[prefix+item["field"]] = account["user"]
            edits[prefix+"PASSWORD"] = account["password"]
            edits[prefix+"HOST"] = "lerd-"+svc
            edits[prefix+"DATABASE"] = db
            edits[prefix+"PORT"] = "3306"
        if edits:
            base = target/name/".env"
            require(base in files, "Falta el .env activo del proyecto restaurado")
            for path,lines in files.items():
                # Keep the effective connection together in any override already defining it.
                local = {m[2] for line in lines if (m:=KEY.fullmatch(line.rstrip("\r\n")))}
                keys = set(edits) if path==base else {k for k in edits if k in local}
                if keys:
                    changes[path] = set_values(lines,edits,keys)
    require(accounts and used==set(write), "La selección no corresponde a las cuentas nuevas de esta restauración")
    return accounts, changes


def create_replacements(accounts,changes,servers):
    created = []
    pending = {}
    originals = {}
    replaced = []
    try:
        for path,content in changes.items():
            require(not path.is_symlink() and path.is_file(), "El entorno ha cambiado durante la restauración")
            originals[path] = path.read_bytes()
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as fd:
                pending[path] = Path(fd.name)
                fd.write(content)
        for a in accounts.values():
            server = servers[a["service"]]
            user = "'"+a["user"]+"'@'"+a["host"]+"'"
            db = a["db"].replace("_","\\_")
            rights = WRITE if a["write"] else "SELECT"
            t.client(server, f"""CREATE USER {user} IDENTIFIED BY '{a["password"]}';""")
            created.append((server,user))
            t.client(server, f"GRANT {rights} ON \x60{db}\x60.* TO {user};")
        for path,tmp in pending.items():
            require(path.read_bytes()==originals[path], "El archivo de entorno se ha modificado")
            os.replace(tmp,path)
            replaced.append(path)
    except Exception:
        for path in replaced:
            path.write_bytes(originals[path])
        for server,user in created:
            try:
                t.client(server,"DROP USER "+user+";")
            except Exception:
                pass
        raise
    finally:
        for tmp in pending.values():
            tmp.unlink(missing_ok=True)


def options(args):
    modes = any(getattr(args,x,False) for x in ("adapt","replace_root","repair","probe"))
    if modes:
        require(args.import_db and not args.service, "Usa los nombres de servicio originales y activa la importación SQL")
        require(not args.adapt or args.accounts, "Activa la restauración de cuentas para adaptar las subredes")
    if getattr(args,"adapt",False) or getattr(args,"replace_root",False) or getattr(args,"repair",False):
        current = network()
        require(current==args.network, "La subred cambió. Vuelve a verificar la copia.")
        return current
    return None


def php_tag(version):
    require(isinstance(version,str) and re.fullmatch(r"[78]\.[0-9]",version),"Versión PHP no válida")
    return "localhost/lerd-php"+version.replace(".","")+"-fpm:local"


def custom_tag(name):
    require(re.fullmatch(r"[a-z0-9][a-z0-9_.-]*",name),"Nombre de sitio no válido para PHP")
    return "localhost/lerd-custom-"+name+":local"


def inspect_image(ref):
    return t.podman("image","inspect","--format","{{.Id}}",ref)


def export_php(name,plan,work,images):
    version = plan["site"].get("php_version")
    base = inspect_image(php_tag(version))
    final = inspect_image(custom_tag(name))
    t.image_path(base)
    t.image_path(final)
    chain = [final]
    while chain[-1]!=base:
        parent = t.podman("image","inspect","--format","{{.Parent}}",chain[-1])
        require(parent and parent not in chain and len(chain)<128,
                "Falta la imagen base de PHP o una capa intermedia. Reconstruye el PHP personalizado antes de copiar.")
        t.image_path(parent)
        chain.append(parent)
    path = work/(final+".tar")
    if final not in images:
        print("Guardando PHP de",name,flush=True)
        t.podman("save","--format","docker-archive","-m","-o",str(path),*reversed(chain))
        images[final]=dict(id=final,kind="php",version=version,chain=chain,
                           arch=t.podman("image","inspect","--format","{{.Architecture}}",final),
                           sha256=t.digest_file(path))
    meta = images[final]
    require(meta.get("chain")==chain and meta["version"]==version,"Conflicto de imágenes PHP")
    t.check_tar(path,meta)
    plan["phpBundle"]=meta


def php_meta(meta,site):
    chain=meta["chain"]
    require(isinstance(chain,list) and 1<=len(chain)<=128 and len(set(chain))==len(chain)
            and meta["kind"]=="php" and meta["id"]==chain[0]
            and meta["version"]==site.get("php_version") and site.get("runtime")=="fpm-custom"
            and re.fullmatch("[a-z0-9_]+",meta["arch"]) and re.fullmatch("[0-9a-f]{64}",meta["sha256"]),
            "Metadatos PHP no válidos")
    php_tag(meta["version"])
    for layer in chain:
        t.image_path(layer)


def install_php(plans,work):
    tags, bundles = {}, {}
    for name,p in plans.items():
        if "phpBundle" not in p:
            continue
        meta=p["phpBundle"]
        php_meta(meta,p["site"])
        require(t.podman("info","--format","{{.Host.Arch}}")==meta["arch"],"Arquitectura PHP incompatible")
        for tag,identity in [(php_tag(meta["version"]),meta["chain"][-1]),(custom_tag(name),meta["id"])]:
            require(tags.setdefault(tag,identity)==identity,"Se requieren dos versiones distintas de la misma imagen PHP")
            if t.podman("image","exists",tag,optional=True) is not None:
                require(inspect_image(tag)==identity,"Ya existe otra imagen PHP para "+tag)
        path=work/(meta["id"]+".tar")
        t.check_tar(path,meta)
        bundles[path]=meta
    require(bundles,"Esta selección no contiene imágenes PHP")
    for path,meta in bundles.items():
        print("Instalando PHP",meta["version"],flush=True)
        t.podman("load","-i",str(path))
        for layer in meta["chain"]:
            require(inspect_image(layer)==layer,"Falta una capa de PHP tras cargar la imagen")
    for tag,identity in tags.items():
        if t.podman("image","exists",tag,optional=True) is None:
            t.podman("tag",identity,tag)
        require(inspect_image(tag)==identity,"Conflicto de etiquetas de PHP")


# Use fixed PHP, never any PHP from a recovered project. Credentials travel through stdin.
PDO = r"""
$rows=json_decode(stream_get_contents(STDIN), true, 32, JSON_THROW_ON_ERROR);
$out=[];
foreach ($rows as $item) {
    try {
        $pdo=new PDO("mysql:host=lerd-".$item["service"].";port=3306;dbname=".$item["database"],
          $item["user"], $item["password"], [PDO::ATTR_TIMEOUT=>4, PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION]);
        $out[]=$pdo->query("SELECT 1")->fetchColumn()==1 ? "OK" : "ERROR";
    } catch (Throwable $e) { $out[]="SQL-".(int)($e->errorInfo[1]??$e->getCode()); }
}
echo json_encode($out);
"""


def probe(target,plans):
    report=[]
    for name,plan in plans.items():
        if not t.databases(plan):
            continue
        _,env,items = bindings(target/name,plan)
        rows,labels=[],[]
        for item in items:
            pre=item["prefix"]
            label=name+" / "+item["database"]+" / "+pre[:-1]
            if item["unsupported"] or item["admin"] or item["incomplete"]:
                report.append([label,"ROOT" if item["admin"] else "SKIP"])
                continue
            rows.append(dict(service=item["service"],database=item["database"],
                             user=env[pre+item["field"]],password=env.get(pre+"PASSWORD","")))
            labels.append(label)
        if not rows:
            continue
        site=plan["site"]
        try:
            image = custom_tag(name) if site.get("runtime")=="fpm-custom" else php_tag(site.get("php_version"))
            res=sp.run(["podman","run","--rm","--pull=never","--read-only","--network","lerd","--entrypoint","php",
                        "-i",image,"-d","display_errors=0","-d","log_errors=0","-r",PDO],
                       input=json.dumps(rows).encode(),capture_output=True,timeout=30+6*len(rows))
            outcomes=json.loads(res.stdout)
            require(res.returncode==0 and isinstance(outcomes,list) and len(outcomes)==len(rows)
                    and all(isinstance(s,str) and re.fullmatch(r"OK|ERROR|SQL-[0-9]{1,6}",s) for s in outcomes),
                    "Respuesta PHP no válida")
        except (ValueError,OSError,sp.TimeoutExpired):
            outcomes=["PHP"]*len(rows)
        report.extend([label,status] for label,status in zip(labels,outcomes))
    return report
