# Backup de Lerd para Linux, WSL y macOS

Crea un archivo cifrado con uno o todos los proyectos registrados. Permite extraer un proyecto de una copia conjunta. La restauración necesita una carpeta nueva. Solo importa bases de datos si se lo pides.

## Uso desde el dashboard

Abre **Backup** en la barra lateral de Lerd. Si acabas de instalar el plugin, recarga el dashboard. Puedes completar todas las operaciones desde esta página. El panel utiliza los mismos archivos cifrados que los comandos.

### Crear una copia

1. En **Crear copia**, selecciona todos los proyectos o uno. Despliega cada nombre para revisar el contenido. Puedes incluir las bases de pruebas.
2. Si falta una base declarada, revisa el aviso. Para omitirla marca la casilla de aceptación. Si está en uso, cierra OpenShip antes de continuar.
3. En **Guardar en**, elige una carpeta mediante **Explorar** o escribe la ruta completa en Linux o macOS o Windows. El destino inicial es `~/Backups`. Para crear una carpeta nueva puedes añadir el nombre a la ruta.
4. Introduce dos veces una contraseña larga y pulsa **Crear copia cifrada**. Guárdala por separado. El formulario manual no la guarda en disco.
5. Puedes cambiar de página y volver. El último trabajo muestra la fase, el tiempo transcurrido y la ruta final de la copia. Mantén Lerd y Linux o macOS en ejecución.

### Verificar y restaurar

1. Abre **Verificar y restaurar**. Elige una de las últimas cinco copias encontradas en las carpetas predeterminadas, pulsa **Explorar** para elegir un archivo .gpg o usa **Abrir copia** al finalizar un backup.
2. Introduce la contraseña y pulsa **Verificar copia**. La comprobación recorre el archivo completo. Si vuelves al panel más tarde puede ser necesario volver a introducir la contraseña.
3. Selecciona todos los proyectos archivados o uno. Elige una carpeta **nueva** de Linux o macOS fuera de tus proyectos. El selector propone una subcarpeta con la fecha.
4. Activa la importación de SQL o la instalación de volúmenes externos solo si quieres ponerlos en uso y los destinos están libres. Sin marcar estas opciones se recuperan los archivos, incluidos los volcados y volúmenes en `.lerd-backup`.
5. Pulsa **Revisar restauración**. Comprueba el destino y los servicios y pulsa **Restaurar ahora**. Vincula los sitios y revisa la configuración antes de arrancarlos.

![Creación de una copia desde el panel](docs/panel.png)

El panel ejecuta una operación a la vez y muestra su estado en este equipo. Usa copias de confianza y un dispositivo autorizado. El selector permite acceder a tu carpeta personal y a las unidades de Windows montadas en WSL. Las acciones del panel requieren conexión local al dashboard.

## Almacenamiento y programación

En **Almacenamiento y programación** elige la carpeta predeterminada. Las rutas pueden estar en tu directorio de usuario o en una unidad de Windows montada bajo /mnt. Para la restauración elige una carpeta nueva dentro del directorio de usuario.

Las copias completas usan GnuPG. Para copias incrementales instala Restic 0.17 o superior y marca la opción incremental. Cada ejecución lee el contenido completo, pero Restic reutiliza bloques ya guardados. La carpeta `lerd-restic` y los ficheros `.lerd-snapshot` deben viajar juntos. Elige una contraseña única para cada repositorio y usa la misma para todas sus versiones. Para llevar un único archivo a otro equipo, elige una copia completa.

Para programar, elige una carpeta que ya exista, los proyectos y el intervalo. El guardado de la contraseña **sin cifrar** en el archivo privado `preferences.json` (permisos 0600) requiere tu consentimiento. Usa una clave exclusiva y protege el equipo. Lerd debe autorizar también la programación. La tarea comprueba cada 15 minutos si toca iniciar la copia. La primera se ejecuta tras el intervalo elegido. Si faltan bases de datos no se omiten automáticamente. Si desactivas la programación y guardas, se quita la contraseña de la configuración. Las copias anteriores se conservan.

## Referencia para la terminal

### Antes de copiar

Ejecuta los comandos en Linux o macOS. Necesitas Lerd 2, Podman, Python 3.11 o posterior con PyYAML y GnuPG. En esta instalación el registro está en `~/.local/share/lerd/sites.yaml`. Para SQL se necesita Podman y un servicio de MariaDB, MySQL o PostgreSQL con sus clientes de consola. MariaDB usa por defecto el socket local. MySQL y PostgreSQL usan las credenciales del contenedor.

```bash
lerd backup:plan
lerd backup:plan shop --testing
```

Comprueba las bases y los directorios. Detén tareas de escritura y cierra OpenShip antes de copiarlo. El plugin respeta el bloqueo de PGlite. Cada volcado SQL tiene su propia transacción. No hay un instante común garantizado entre bases, archivos y tablas no transaccionales.

Reserva espacio para el archivo final y, en el sistema de archivos de Linux o macOS, para el mayor volcado SQL sin comprimir y la copia temporal de OpenShip. Los temporales privados pueden contener datos en claro y se eliminan al terminar normalmente o ante errores controlados. En caso de apagado forzado revisa la carpeta de datos del plugin y los archivos `.part`.

## Crear

```bash
lerd backup:project demo --out ~/Backups
lerd backup:project demo --incremental --out ~/Backups
lerd backup:project shop --allow-missing --out ~/Backups
lerd backup:all --allow-missing --out ~/Backups
```

Usa `--allow-missing` únicamente si has revisado los avisos y aceptas omitir **todas** las bases declaradas que no existen. El inventario guarda esos avisos. Si falla la lectura del catálogo o un volcado, la operación falla incluso con esa opción. Añade `--testing` para incorporar las bases existentes con sufijo `_testing`.

Por defecto se guarda en `~/.local/share/lerd/plugin-data/backup/copies`. Al terminar se imprime la ruta exacta. La contraseña debe tener al menos 12 caracteres. Usa una frase larga y única y guárdala por separado. Sin ella no se puede recuperar la copia. Todos los comandos salvo `plan` aceptan `--key-file /ruta/privada`, un archivo de una sola línea con permisos 600 fuera de los proyectos y de la carpeta de copias.

## Comprobar y restaurar

Sustituye la ruta de ejemplo por el archivo recibido. En el equipo del trabajo primero instala el plugin. Elige una de las variantes de restauración y usa siempre un destino nuevo en el sistema de archivos Linux.

```bash
copia="$HOME/Backups/archivo.tar.gz.gpg"
lerd backup:verify "$copia"
lerd backup:restore "$copia" --to ~/recuperado
lerd backup:restore "$copia" --site demo --to ~/solo-demo
```

`verify` comprueba el cifrado, la integridad del archivo y las entradas esperadas. Acepta `--site nombre`. No ejecuta SQL. Restaura únicamente archivos propios y de confianza. Una copia puede contener código, scripts de Git, credenciales y SQL que se ejecutará con permisos administrativos si lo importas.

La carpeta de destino contiene `<proyecto>/` y `.lerd-backup/<proyecto>/`. Esta última incluye `inventory.json`, `site.json`, SQL y, cuando existen, configuraciones de servicios, Nginx y volúmenes externos. Protege la carpeta restaurada porque está descifrada.

### Importar en el equipo de destino

Prepara el servicio SQL del mismo motor y comprueba que las bases de destino no existen. Para usar otro servicio local añade `--service nombre`. Revisa las variables del proyecto si cambia el host, el puerto o el usuario.

```bash
lerd backup:restore "$copia" --site demo --to ~/trabajo --import-db
lerd backup:restore "$copia" --to ~/todos --import-db --activate-data
```

- `--import-db` crea las bases con el juego de caracteres y la intercalación originales e importa las tablas, vistas, disparadores, rutinas y eventos que devuelve MariaDB. No crea usuarios ni permisos. Revisa las cuentas de los definidores de vistas y rutinas en el equipo de destino.
- `--activate-data` instala los datos externos de OpenShip en `~/.openship` y de Rustrak en `~/.local/share/lerd/data/rustrak` con UID y GID 65532 en el espacio de Podman. Solo se admite si las rutas están libres. Hazlo antes de arrancar esos servicios en un equipo nuevo.
- Si la importación falla se conservan los archivos recuperados. Una base recién creada puede quedar parcialmente importada. El plugin no borra bases ni ejecuta una reversión global.
- Revisa `site.json`, los dominios, las versiones de PHP y Node, los archivos de entorno y las rutas absolutas. Reproduce los servicios y ajustes de Nginx necesarios en Lerd. Entra en cada carpeta restaurada y ejecuta `lerd link` cuando proceda. El plugin no cambia el registro global, ni instala imágenes privadas, ni ejecuta comandos de los proyectos. Comprueba el funcionamiento antes de reactivar los trabajadores.
- En una segunda transferencia utiliza otra carpeta y un servicio con bases libres si necesitas importar datos. Las copias no fusionan ediciones simultáneas.

## Alcance

Incluye archivos ocultos, código sin commit, `.git` local, dependencias presentes, `storage`, archivos de entorno, definiciones locales de Lerd, configuraciones de servicios detectados y archivos de Nginx por dominio. Conserva los permisos Linux básicos. Los enlaces a destinos externos se anotan en `.lerd-backup/links.json` y se omiten al restaurar. El enlace Laravel `public/storage` se adapta al proyecto. No se incluyen sockets, datos externos de worktrees, claves del sistema, imágenes de contenedores, permisos del servidor SQL, Redis ni proveedores de secretos externos.

Para los sitios llamados `rustrak` y `openship` se usan las rutas anteriores. Rustrak utiliza la API de copia de SQLite, incluida la base del complemento web-traffic. OpenShip copia su directorio local bajo bloqueo y omite caché, logs, puertos y bloqueos temporales. Las bases SQLite locales con extensión .db, .sqlite o .sqlite3 se copian mediante la API de SQLite.

El descubrimiento de bases SQL reconoce variables simples `DB_DATABASE` y `DB_*_DATABASE` en `.env` y `.env.lerd_override`, con host `lerd-...` o puerto local publicado. Revisa el plan en proyectos con URL, variables interpoladas o configuraciones personalizadas. Para sustituir la lista completa de un proyecto crea `~/.local/share/lerd/plugin-data/backup/config.json`. Usa una lista vacía solo para sitios sin SQL.

```json
{"sites":{"demo":{"databases":[{"service":"mariadb","database":"demo"}]}}}
```

## Instalar en otro equipo

Copia el paquete del plugin y el archivo cifrado por un medio autorizado. No incluyas la contraseña junto con el archivo. Desde la carpeta donde esté el paquete ejecuta en Linux o macOS con Lerd instalado.

```bash
destino=$(mktemp -d)
tar -xzf lerd-backup-1.2.0.tar.gz -C "$destino"
lerd plugin install "$destino/backup"
lerd plugin list
```

El servicio y su imagen deben estar disponibles en el equipo de destino para importar SQL. El paquete del plugin solo contiene código y documentación.
