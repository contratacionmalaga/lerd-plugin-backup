"""Local SQL adapters for Lerd's Podman services."""
import re
import subprocess as sp

ENGINES = ("mariadb", "mysql", "postgres")
SYSTEM = {"information_schema", "performance_schema", "mysql", "sys", "postgres", "template0", "template1"}


def dbname(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}", name)
            or name.lower() in SYSTEM):
        raise ValueError(f"Invalid or reserved database name: {name!r}")
    return name


def engine_for(service, configured=None):
    if configured in ENGINES:
        return configured
    if configured is None:
        for engine in ENGINES:
            if service == engine or service.startswith(engine + "-"):
                return engine
    raise ValueError(f"Set databases[].engine in config.json for {service}: mysql, mariadb or postgres")


# Only static shell code. Credentials stay in the container. SQL is a separate argument.
_MY = ('export MYSQL_PWD="${MYSQL_ROOT_PASSWORD:-${MARIADB_ROOT_PASSWORD:-}}"; '
       'client=$1; shift; '
       'for socket in "$MYSQL_UNIX_PORT" /var/run/mysqld/mysqld.sock /var/lib/mysql/mysql.sock /tmp/mysql.sock; do '
       'if [ -S "$socket" ]; then exec "$client" --socket="$socket" "$@"; fi; done; '
       'exec "$client" "$@"')
_PG = ('export PGPASSWORD="${POSTGRES_PASSWORD:-}"; export PGUSER="${POSTGRES_USER:-postgres}"; '
       'unset PGHOST PGHOSTADDR PGSERVICE; exec "$@"')


class Server:
    def __init__(self, service, engine, auth=None):
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", service):
            raise ValueError("Invalid service name")
        self.container = "lerd-" + service
        self.engine = engine_for(service, engine)
        self.pg = self.engine == "postgres"
        self.auth = auth or ("socket" if self.engine == "mariadb" else "container")
        if self.auth not in ("socket", "container") or (self.pg and self.auth != "container"):
            raise ValueError("Invalid database authentication mode")

    def command(self, *args, stdin=False):
        cmd = ["podman", "exec"]
        if stdin:
            cmd.append("-i")
        cmd.append(self.container)
        if self.auth == "container":
            cmd.extend(["sh", "-c", _PG if self.pg else _MY, "lerd-backup"])
        return [*cmd, *args]

    def query(self, sql):
        if self.pg:
            args = ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-F", "\t", "-d", "postgres", "-c", sql]
        else:
            args = [self.engine, "--protocol=socket", "-uroot", "-NB", "-e", sql]
        return sp.run(self.command(*args), check=True, stdout=sp.PIPE, text=True).stdout.splitlines()

    def catalog(self):
        if self.pg:
            rows = self.query("SELECT datname,pg_encoding_to_char(encoding),datcollate "
                              "FROM pg_database WHERE NOT datistemplate")
        else:
            rows = self.query("SELECT SCHEMA_NAME,DEFAULT_CHARACTER_SET_NAME,"
                              "DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA")
        return {r.split("\t")[0]: r.split("\t")[1:] for r in rows}

    def dump(self, name, output):
        dbname(name)
        if self.pg:
            args = ["pg_dump", "--no-owner", "--no-privileges", "--format=plain", "--dbname", name]
        else:
            binary = "mariadb-dump" if self.engine == "mariadb" else "mysqldump"
            args = [binary, "--protocol=socket", "-uroot", "--single-transaction", "--quick",
                    "--skip-lock-tables", "--hex-blob", "--routines", "--events", "--triggers",
                    "--no-tablespaces"]
            if self.engine == "mysql":
                args.append("--set-gtid-purged=OFF")
            args.append(name)
        sp.run(self.command(*args), stdout=output, check=True)

    def restore(self, item, path):
        name = dbname(item["database"])
        charset, collation = item["charset"], item["collation"]
        if not re.fullmatch(r"[A-Za-z0-9_]+", charset):
            raise ValueError("Invalid character set")
        if self.pg:
            if len(name) > 63:
                raise ValueError("PostgreSQL database names must fit in 63 bytes")
            statement = f"""CREATE DATABASE "{name}" TEMPLATE template0 ENCODING '{charset}'"""
            args = ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", name]
        else:
            if not re.fullmatch(r"[A-Za-z0-9_]+", collation):
                raise ValueError("Invalid collation")
            statement = f"CREATE DATABASE `{name}` CHARACTER SET {charset} COLLATE {collation}"
            args = [self.engine, "--protocol=socket", "-uroot", "--binary-mode", "--local-infile=0", name]
        with path.open("rb") as f:
            # A concurrent create must fail before we send any SQL from the dump.
            self.query(statement)
            sp.run(self.command(*args, stdin=True), stdin=f, check=True)
