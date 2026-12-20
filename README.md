# Lerd Backup

Back up a [Lerd](https://lerd.sh) project or an entire local workspace, then restore one project or all of them into a new directory. Use the dashboard or the CLI. The dashboard follows Lerd's language for Spanish and uses English otherwise. Switch languages with the selector in the header. Some command output and diagnostics are in Spanish.

[Guía en español](DOCS.md) · [License](LICENSE) · [Tests](https://github.com/contratacionmalaga/lerd-plugin-backup/actions)

![Lerd Backup dashboard](docs/panel.png)

## Install

Requires Lerd 2.x, Python 3.11+ with PyYAML, GnuPG and Podman on the host. Install **Restic 0.17+** for incremental backups. On Windows, install dependencies inside the WSL distribution running Lerd. On macOS, ensure the Python interpreter on the dashboard's PATH can import `yaml`. For example, check with `python3 -c "import yaml"`.

Open **Plugins → Install from a folder or git** and enter this repository's URL. Or run:

```sh
lerd plugin install https://github.com/contratacionmalaga/lerd-plugin-backup.git
lerd plugin list
```

Reload the dashboard and open **Backup**. This is a standalone community plugin. Installations from a Git URL are independent of the official catalog. Lerd copies the source into its plugins directory and will not replace an existing plugin. If upgrading a custom installation, retain a copy of the previous plugin and its private settings first. Stop active jobs before switching versions.

## First backup

1. Check the detected sites, services and database names. Review missing databases before proceeding. Pause writes for a consistent result across files and separate SQL transactions.
2. Select a destination outside the projects. The dashboard defaults to `~/Backups`. Full backups use GnuPG symmetric encryption with AES-256. Keep a strong, unique passphrase somewhere separate.
3. **Verify and restore** reads the complete archive. Select a new restore directory. By default SQL dumps, settings and optional volumes are extracted under `.lerd-backup/<site>`. Linking sites, provisioning users and starting workers remain separate steps.
4. Only import SQL from trusted sources on a compatible local service. SQL runs with elevated database privileges. Existing databases and external data folders are refused. A failed operation can leave new databases or directories partially populated. Check them before retrying.

```sh
lerd backup:plan
lerd backup:project demo --out ~/Backups
lerd backup:all --testing --out ~/Backups
lerd backup:verify ~/Backups/example.tar.gz.gpg
lerd backup:restore ~/Backups/example.tar.gz.gpg --site demo --to ~/restored
```

Replace the example paths with your actual backup. Add `--import-db` to create and import SQL databases. Use `--service NAME` only with a destination of the same engine and authentication mode. `--activate-data` installs supported external data into absent paths. `--allow-missing` explicitly accepts missing SQL databases for this backup. `--key-file` takes a private single-line passphrase file outside projects. Legacy 1.x MariaDB archives remain readable.

## Storage and automation

**Full** creates one portable `.tar.gz.gpg`. **Incremental** streams an uncompressed tar through [Restic](https://restic.readthedocs.io/en/stable/040_backup.html). Every run reads the files and dumps SQL again. Restic deduplicates stored blocks across snapshots. Each small `.lerd-snapshot` marker points to a version inside the adjacent encrypted `lerd-restic/` repository. Transfer both together. Use the same passphrase for that repository. Losing the repository makes the markers unusable.

```sh
lerd backup:all --incremental --out ~/Backups
lerd backup:verify ~/Backups/example.lerd-snapshot
lerd backup:restore ~/Backups/example.lerd-snapshot --to ~/recovered
```

Use **Storage and schedule** to set the default folder, format and frequency. Select an existing folder for unattended jobs. Scheduling defaults to **off**. To enable it, allow scheduled runs in Lerd and explicitly consent to storing a dedicated passphrase **in plaintext** in the plugin's private `preferences.json` (mode 0600). Processes running as your account can read it. Disable scheduling and save to remove the stored password from preferences. Keep a separate recovery copy of the passphrase.

While Lerd is running, its scheduler checks every 15 minutes. Intervals are measured from configuration or the last launch. Jobs do not silently skip missing databases. The dashboard reports the latest operation. No automatic deletion or retention policy is applied. Plan for free space in the destination and in the plugin data directory for plaintext temporary SQL and external snapshots.

## Database discovery

The inventory reads the local Lerd site registry and simple assignments from `.env` and `.env.lerd_override`. It accepts `DB_DATABASE`, named `DB_*_DATABASE` connections and matching hosts. Supported hosts are `lerd-<service>` or a local port published by exactly one Lerd Podman service. Check the inventory when using interpolated variables, connection URLs, secret managers, custom frameworks or databases outside the project. Set explicit mappings for those cases.

| Engine | Local service requirements |
| --- | --- |
| MariaDB | `mariadb` and `mariadb-dump`. Local root socket by default. Choose container authentication for password-based images. |
| MySQL | `mysql` and `mysqldump`, root password from the container environment. |
| PostgreSQL | `psql`, `pg_dump` and the container's PostgreSQL account. Logical dumps omit ownership and grants. Provision required roles, locales and extensions separately. |
| SQLite | Local .sqlite, .sqlite3 and .db files are read with the SQLite backup API. |

The default data folder is `~/.local/share/lerd/plugin-data/backup` under the standard XDG layout. An optional `config.json` overrides the **entire** SQL list of a site. An empty list means no SQL databases. Use the service name without the `lerd-` prefix.

```json
{
  "sites": {
    "demo": {
      "databases": [
        {"service":"mariadb","engine":"mariadb","database":"demo","auth":"container"},
        {"service":"postgres","engine":"postgres","database":"analytics"}
      ]
    }
  }
}
```

For custom service names, specify `engine`. Use `auth: "socket"` for passwordless local root sockets or `"container"` to use the container environment. Only standard local images with the required clients and permissions are supported. External servers, raw database volumes, remote object storage and Redis data are outside the SQL adapters.

## What travels with a project

Local code, uncommitted changes, local Git metadata, installed dependencies, uploads, environment files, project settings, registry metadata, detected service definitions and domain overrides may contain **secrets**. Protect both the archive and the decrypted restore destination. External symlinks are recorded and skipped. Container images, externally managed Git directories, TLS authorities and external secret stores must be provisioned separately.

Optional legacy profiles handle a site named `openship` with local PGlite under `~/.openship`, and `rustrak` with a rootless Linux Podman volume. Close OpenShip first. Rustrak activation assumes container UID/GID 65532 and Linux user namespaces. Set `"extra": null` for the site to disable this behavior. Generic sites do not require these profiles. Platform support covers Linux and Windows via WSL, with macOS support for the portable paths. Native Windows and macOS-specific Podman volume layouts are not included.

## Development

Run `python3 -m unittest discover -s tests -v`. The Restic test requires the optional binary. SQL integration tests require a pre-pulled image and explicit `TEST_ENGINE` and `TEST_IMAGE` variables. They use an isolated ephemeral Podman container without network access. The GitHub Actions matrix covers Linux, macOS, MariaDB, MySQL and PostgreSQL. See [the workflow](.github/workflows/test.yml) for exact versions and current results.

Released under the [MIT license](LICENSE).
