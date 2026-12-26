# Backup for Lerd 1.8.0

Create an encrypted backup of one registered project or all your sites. Verify the archive and recover one or more projects into a new directory. This is a community plugin under the [MIT license](LICENSE).

[Guía en español](DOCS.md) · [Release 1.8.0](https://github.com/contratacionmalaga/lerd-plugin-backup/releases/tag/v1.8.0)

![Backup dashboard with sample sites and the incremental option enabled](docs/panel.png)

## Two verified backups for one application

Choose one project with a complete MariaDB inventory. The dashboard defaults to two independent, full GnuPG archives using one passphrase and a shared batch identifier. The code archive includes the site tree, configuration and ignored files, including secrets. The database archive contains one SQL dump per selected database and minimal metadata. There are no PHP runtime or MariaDB server images. Incremental snapshots and backups with missing databases cannot use this mode. The existing combined workflow remains available.

Each archive is read back from disk through authenticated decryption, checked for required entries and compared against the in-memory SHA-256 digests of the files read during creation. Empty dumps and changes to the planned SQL selection abort the operation. The verified source archive remains available if the database export fails. Quiesce writes for cross-database consistency. Verification is separate from testing a real database import.

Use a format 5 capable build on both machines. Transfer the two matching files ending in `-codigo.tar.gz.gpg` and `-mariadb.tar.gz.gpg`. Restore independently to new folders. For a full recovery, import the database archive into a compatible local MariaDB service, then restore the application and check its connection settings before linking.

## Restore through Lerd

After verification, select a project, choose a **new** directory inside restores and enable only the actions you want. The options start off. Review the exact list, use trusted backups and keep the original encrypted file.

1. For a MariaDB-only selection, the target list includes absent versions of the official MariaDB preset available to Lerd. An exact match can be selected automatically. Choose another version manually if necessary. Reviewing a new service asks Lerd for its image and download size. Confirm installation separately. The plugin checks the preset again before asking Lerd to install it. Lerd may provision resources for already linked sites. The plugin rechecks SQL targets after installation. An error can leave the new service installed.
2. SQL import asks for a separate confirmation and refuses occupied database names. If a target service has a different name, check your connection settings in Lerd before linking. No account or grant is inferred from a dump.
3. **Link projects in Lerd after restoring** asks Lerd to run its link wizard with consent. The wizard can run project-defined commands, build a custom PHP runtime from a trusted project recipe, download dependencies and start services. Check the code before approving. The plugin checks known site names and domains before installing or importing. Linking starts after files and any chosen imports are complete. A failed link preserves restored files, completed imports and any earlier links. Check Sites before retrying. Linked projects use their permanent location under restores. Keep plugin data while they are linked. The plugin can back them up again.
4. Capturing or replaying private container images, administrative credentials, grants or undeclared service volumes is outside the scope of this release. The wizard cannot reproduce a missing custom image from archived image bytes.

### Additional API operations and network access

With the local token the backend uses GET `/api/services/presets` for MariaDB options, GET `/api/image-estimate?preset=mariadb&version=…` for the chosen version, POST `/api/services/presets/mariadb?version=…` for an approved installation, POST `/api/runs` with kind `link` and a restored directory, and GET `/api/runs?dir=…` and `/api/sites` to check the result. Preset completion requires a successful terminal event and an active SQL target. Installation uses the official [MariaDB preset](https://github.com/lerd-env/services/blob/main/services/mariadb.yaml), restricted to the versioned Docker Hub image `docker.io/library/mariadb:<numeric tag>`. The plugin does not ship a service. Lerd may contact Docker Hub for the size estimate or image and may contact project-defined registries and destinations when linking. Approve only projects whose network activity you trust. No plugin token is sent to those destinations by Backup.

## Requirements

Use Lerd 2.0.2 or later with the dashboard API running, Python 3.11+ and GnuPG on Linux or macOS. On Windows, install dependencies inside the WSL distribution running Lerd. Restic 0.17+ is optional for incremental backups. Lerd handles its own database services.

Download `lerd-plugin-backup-1.8.0.tar.gz` from the [release](https://github.com/contratacionmalaga/lerd-plugin-backup/releases/tag/v1.8.0). Extract the archive on Linux or WSL with executable permissions intact. Select the `backup` directory containing `plugin.yaml` in **Plugins → Install from a folder or git**. Confirm that both computers show **Backup 1.8.0**. The default branch and catalog may offer older versions.

When upgrading from 1.2.0, retain earlier files and passwords. The new version uses private storage. Copy old archives into `copies/` to recover them. Review schedules and opt in again. No old archive is moved and no previous schedule is activated automatically.

## What it adds to Lerd

- One dashboard page in English and Spanish with local assets. The language selector overrides the dashboard language. Some diagnostics and CLI messages are in Spanish.
- Six commands, `backup:plan`, `backup:project`, `backup:all`, `backup:verify`, `backup:portable` and `backup:restore`.
- Six loopback-only plugin endpoints. GET `state` and `status` show settings, sites, recent files and job progress. POST `plan`, `browse`, `run` and `settings` preview a selection, browse or reveal plugin storage, start a job and save preferences.
- An optional Lerd schedule named `automatic`. It checks every 15 minutes while Lerd runs. It is off by default and requires both Lerd approval and a saved interval with explicit password storage consent.
- No hooks, MCP tools, scripts injected into sites, notifications, services, container images or framework definitions.

## What it reads

- The local Lerd API supplies sites, services and database inventory. The plugin keeps selected site metadata including names, paths, domains, runtime versions and service names. It discards unrelated response fields. It does not open Lerd's internal registry, global configuration or container volumes.
- The plugin saves custom site Nginx server and location snippets and supported service tuning overrides returned by Lerd. They remain files for manual review. It does not collect the underlying global service definitions. Legacy `config.json` site database lists in plugin data override automatic detection, including an explicit empty list. User-supplied authentication commands and volume profiles are ignored.
- A backup reads the selected site trees, including uncommitted and ignored files, Git metadata, dependencies, uploads, project settings and `.env*` files. These can contain secrets. It parses database names, hosts, ports and connection types in `.env` and `.env.lerd_override` to discover local connections, including secondary databases. The override takes precedence. It does not execute those files or expand variables. Project symlink targets are recorded without following them.
- SQLite files with a recognized header and a `.db`, `.sqlite` or `.sqlite3` suffix use SQLite's online backup API and a consistency check. SQL export uses the Lerd-provided executable and `db:export` with an explicit service, database and private output path. MySQL, MariaDB and PostgreSQL support depends on what the installed Lerd service can export. Only services reported active are eligible. On older versions, custom services may have no database listing. The preview flags them for checking at export time and cannot enumerate their test databases. Failed or empty exports abort the job.
- The plugin reads its own state, preferences, backup files and local Restic repository. A CLI key file must be private and inside the plugin's `keys/` folder. GnuPG uses a separate home. Use a dedicated backup passphrase.

## What it changes

The dashboard displays the full paths. All filesystem output stays under `LERD_PLUGIN_DATA`, the private directory Lerd assigns to Backup. The plugin requires this variable. It rejects paths outside the designated subdirectories, parent traversal and symlinks in destination paths.

| Location under plugin data | Contents |
| --- | --- |
| `copies/` | Encrypted `.tar.gz.gpg` archives or incremental `.lerd-snapshot` markers beside a local `lerd-restic/` repository. Names and marker metadata are visible. |
| `restores/` | A new directory per restore, containing decrypted project files and `.lerd-backup/<site>/` metadata and SQL dumps. Existing targets are refused. |
| `catalog-preferences.json` | Destination, scope, format, interval and last scheduled start. With separate consent, a scheduled backup passphrase is stored **in plaintext**, mode 0600. Saving with scheduling disabled removes it from these preferences. |
| Other private files | Job status, locks, GnuPG state and temporary staging files including plaintext SQL and SQLite snapshots. Interrupted jobs may leave temporary data. |

With **Restore SQL databases automatically** enabled and confirmed, Lerd creates new local databases and executes the recovered dumps. This is disabled by default. Lerd handles optional linking. Backup never edits global configuration or activates volumes. Original projects stay in place. SQLite may maintain its usual shared-memory sidecar inside a selected project during a read. Absolute symlinks and links containing parent references are skipped during recovery. Review recorded links in `.lerd-backup/links.json` before recreating any you need.

## Network and credentials

For a completed encrypted archive under `copies/`, the plugin checks local availability with authenticated HEAD `/api/plugin-files/backup?path=...`. If Lerd responds with an attachment, **Download backup** asks the dashboard to download it on click. Only the relative path goes to the bridge. **Open folder** remains available for earlier hosts including 2.0.2. The backend sends GET requests to `/api/sites`, `/api/services`, `/api/databases`, `/api/sites/<domain>/nginx` and `/api/services/<service>/config` on Lerd's loopback address. On an explicit button click, POST `/api/open-folder` sends Lerd a directory under plugin storage to open in the local file manager. The caller can only select the backups folder or the most recent successful result. Optional SQL restore sends the chosen database names and dump streams to the same Lerd instance through POST `/api/databases/<service>/create` and `/api/databases/<service>/import`. Only local Lerd API requests use the supplied `X-Lerd-Plugin-Token` header. The client bypasses proxy settings and refuses redirects. The token is not logged, saved, passed to GnuPG, Restic or the export command, or included in backups. Lerd handles connections to its own local SQL services. Backup talks only to Lerd on loopback. See the separate network effects of approved Lerd actions above.

## Back up and move a project

1. Open **Create backup**. Check the detected sites and databases, especially custom framework connections. Stop project writes if you need consistency between files and databases. Resolve missing databases or explicitly accept the listed omissions for a manual backup.
2. Choose a subfolder under `copies/` and a strong passphrase of at least 12 characters. Full backups use GnuPG AES-256. Incremental snapshots share the repository passphrase and reuse matching blocks.
3. Choose **Verify and restore**. Verification reads the entire backup and checks its structure and integrity. It cannot guarantee that an application starts or a SQL dump will import successfully.
4. To change computers, copy the encrypted archive yourself to the destination plugin's `copies/` folder. For a Restic snapshot, create a portable file as described below, or transfer all markers and the complete `lerd-restic/` directory together. Keep the password separate. Use only trusted backups.
5. Verify the copy on the destination, select a site or all sites and choose a new folder under `restores/`. If you skipped linking, review the configuration and move the projects to your workspace before linking them yourself. SQL dumps remain available under `.lerd-backup/<site>/sql/` whether you import them automatically or manually. SQLite files are already in the project.

The reader accepts formats 1–5. For a full 1.7.0 archive, it checks image digests and account record counts in memory. It does not install or extract those private payloads. Keep the original encrypted archive. Provision credentials separately and prepare services if the official preset is unavailable. Legacy external data remains staged as files. The catalog edition has separate job state and schedule preferences.

## Moving one snapshot to another machine

A full GnuPG backup is already portable. For an incremental backup, verify a `.lerd-snapshot` marker in **Verify and restore**, then select **Create portable backup**. This includes **all projects in the snapshot**, regardless of any site selected for restore. The plugin streams Restic's snapshot through gzip and GnuPG into a temporary file under `copies/`, using the same passphrase. It decrypts and checks the result before publishing a standalone `portable-*.tar.gz.gpg`. Make room for one full encrypted archive. The original repository stays in place.

![Portable snapshot export and legacy volume warning in the Spanish dashboard](docs/portable.png)

Click **Open folder** and copy the resulting file to the external drive in the file manager. At the destination, **Open backups folder** shows where to place the file before verification. When the operating system cannot open the folder, the page displays the path.

**External volumes** from legacy backups stay under `.lerd-backup/<project>/<kind>/` in the new restore directory. Verification checks for the expected nonempty marker file. This does not certify application compatibility or database health. **Show extracted data** opens the metadata directory. Services remain unchanged.

## Automatic SQL recovery

After verification, select **Restore SQL databases automatically** for a trusted backup. Check each destination shown in the confirmation dialog. Choose the original services or one compatible active target. The API must list the service and its databases, declare SQL dumps and support both creation and import. A service shown under Services alone is insufficient. If those capabilities are missing the dashboard offers file recovery and retains the dumps for manual use. A custom service may need its official family preset available in Lerd before database operations work.

Backup verifies the encrypted archive again and checks the whole selected set for conflicts before creating any databases. It requests a new database for each distinct destination, skips duplicate references to a shared source and stops on a refused creation, transfer failure or partial import report. If Lerd reports only the removal of source DEFINER clauses, Backup displays their count and continues. Review the destination privileges for affected views, triggers, routines and events. Other skipped statements and import errors stop the job. There is no automatic drop, fresh import or retry. SQL is executable and may perform privileged operations in the service. Only import dumps you trust. A failure can leave completed or partially populated databases. Keep the recovered files and inspect the server before retrying.

Backup does not write to arbitrary external drives, capture external OpenShip or Rustrak volumes, or reactivate those volumes. Previous volume backups can be extracted for manual recovery. Copy archives with your file manager. The [Lerd download bridge](https://github.com/lerd-env/lerd/pull/3168) lets the browser choose the destination on supported versions. Activating a service volume requires host support for that service ([Lerd #3147](https://github.com/lerd-env/lerd/issues/3147)).

## Command examples

```sh
lerd backup:plan
lerd backup:project shop --out work
lerd backup:all --incremental
lerd backup:portable all-EXAMPLE.lerd-snapshot
lerd backup:verify work/shop-EXAMPLE.tar.gz.gpg
lerd backup:restore work/shop-EXAMPLE.tar.gz.gpg --site shop --to recovered
```

Pass `--import-db` to the restore command only to authorize execution of trusted SQL. Use `--service` with that flag to select one compatible target. Replace the example filename with the name printed after creation. Relative backup paths start under `copies/` and restore paths under `restores/`. Interactive commands prompt for the passphrase. Use `--key-file` only with a private file under `keys/`. To run the test suite with generated projects and a local Lerd API and export test double, use `python3 -B -m unittest discover -s tests -v`.
