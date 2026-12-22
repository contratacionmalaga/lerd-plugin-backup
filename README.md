# Lerd Backup 1.7.0

Stable release for local installation on Lerd 2. Tested on WSL with Lerd 2.0.2. See [release notes](CHANGELOG.md). See [the dashboard guide](DOCS.md) for installation, permissions and limitations. The dashboard is available in English and Spanish. The plugin uses Podman and the local Lerd CLI to restore selected SQL accounts, provision a local MariaDB service, import custom PHP-FPM images and link recovered sites. The dashboard can replace root and complete unambiguous local connections missing credentials in restored working copies. Choose read-only (default) or read/write access per new database account. Imported grants remain unchanged. Keep backups private. Use a separate profile to rehearse restores before a migration.

## Tests

Run python3 -m unittest discover -s tests from this directory. The optional SQL test uses a disposable offline Podman container when TEST_ENGINE and TEST_IMAGE are set. Only use images you trust.
