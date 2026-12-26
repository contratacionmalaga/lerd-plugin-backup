# Backup para Lerd · 1.8.0

## Llevar una aplicación a otro equipo

1. En **Crear copia**, selecciona un solo proyecto y comprueba la lista de bases. Para un proyecto con todas sus bases MariaDB disponibles se activa **Separar código fuente y bases de datos MariaDB**. Quedan fuera los proyectos ajenos. El modo de dos archivos requiere una copia completa, sin omisiones ni incrementales.
2. Detén las escrituras mientras se realiza la copia si necesitas que los datos y el código reflejen el mismo momento. Elige una carpeta y una contraseña larga y exclusiva. Pulsa **Crear y verificar las dos copias**.
3. Espera a ver **Verificada** en las dos filas. El primer archivo contiene la carpeta del proyecto, incluidos cambios sin confirmar en Git, configuración, archivos ignorados, dependencias locales y archivos .env que pueden contener secretos. El segundo contiene un volcado SQL por base y un inventario. No contiene archivos del proyecto, imágenes de PHP ni el servidor MariaDB. El plugin conserva el primer archivo verificado si la segunda operación falla.
4. Abre la carpeta. Copia los archivos terminados en `-codigo.tar.gz.gpg` y `-mariadb.tar.gz.gpg` que tengan el mismo identificador. Guarda la contraseña por separado. Ambos archivos utilizan el formato 5 y requieren una versión de Backup que lo admita en destino.
5. En el otro equipo utiliza el mismo plugin. Coloca los dos archivos dentro de `copies` y elige **Verificar y restaurar** para cada uno. Puedes recuperar cualquiera de los dos sin el otro. Si quieres ambos, importa primero el de MariaDB en un servicio compatible y disponible. Usa una carpeta nueva para cada recuperación. Las bases existentes no se reemplazan. Para recuperar únicamente los volcados, deja desactivada la importación.
6. Recupera el de código y revisa sus conexiones antes de arrancarlo. La máquina de destino proporciona su propio PHP y su propio MariaDB.

**Qué significa Verificada**. El plugin vuelve a abrir y descifrar cada archivo guardado y contrasta la suma SHA-256 de los archivos y volcados con la calculada al leerlos. Comprueba el inventario antes de exportar, rechaza volcados vacíos y solo da por terminada la pareja si ambos archivos se verifican. La comprobación no ejecuta el SQL ni prueba el arranque de la aplicación. Para confirmar que las bases funcionan, ensaya una importación en un destino vacío.

## Restauración asistida desde el panel

1. Verifica la copia. Selecciona los proyectos y una carpeta nueva en `restores`.
2. Activa la restauración SQL si quieres importar los volcados. Para una selección exclusiva de MariaDB, el desplegable ofrece también versiones disponibles de la definición oficial que todavía no estén instaladas. Si falta esa definición, consúltala en Servicios. El panel solo propone de forma automática una versión nueva si coincide exactamente con el nombre de origen.
3. Al revisar la instalación, Lerd puede consultar Docker Hub para mostrar la imagen y el tamaño aproximado. Autoriza por separado la instalación y la ejecución del SQL. Lerd podría preparar bases de otros sitios ya vinculados. Se vuelve a comprobar que las bases de destino estén libres antes de importar. Si falla la operación, revisa Servicios antes de repetirla. Puede quedar un servicio instalado o alguna base nueva incompleta.
4. Si cambia el nombre del servicio, recupera los archivos e importa las bases sin vincular. Comprueba en Lerd las conexiones, los usuarios y los permisos antes de usar el proyecto.
5. Con **Vincular proyectos en Lerd al finalizar**, el asistente de Lerd puede ejecutar comandos del proyecto, descargar dependencias, construir imágenes a partir de sus archivos e iniciar servicios. Confirma únicamente código de confianza. La carpeta de recuperación se convierte en la ubicación permanente del proyecto. Conserva los datos del plugin mientras esté vinculado.
6. Si una vinculación falla, se conservan los archivos, las bases importadas y los proyectos ya vinculados. Revisa Sitios antes de reintentar. No vuelvas a importar una base que ya existe.

Si Lerd retira cláusulas DEFINER al importar objetos MariaDB, el panel muestra cuántas. Revisa la identidad y los privilegios de ejecución de vistas, eventos, rutinas y disparadores en destino. Si el servidor comunica errores, omite instrucciones o devuelve otro aviso de importación incompleta, la restauración se detiene.

## Preparación

Necesitas Lerd 2.0.2 o posterior con su API local activa, Python 3.11 o posterior y GnuPG. Para copias incrementales instala también Restic 0.17 o posterior. En Windows, instala las herramientas en la distribución WSL de Lerd.

Descarga el paquete `lerd-plugin-backup-1.8.0.tar.gz` de la [versión 1.8.0](https://github.com/contratacionmalaga/lerd-plugin-backup/releases/tag/v1.8.0). Extrae la carpeta `backup` en Linux o WSL conservando los permisos y elige la que contiene `plugin.yaml` en **Plugins → Install from a folder or git**. Verifica que el panel muestre **Backup 1.8.0** en ambos equipos. El catálogo y la rama principal pueden ofrecer otra versión.

Si vienes de la versión 1.2.0, conserva tus archivos anteriores y la contraseña. Esta versión guarda las copias en la carpeta privada `copies` indicada en el panel. Para recuperar un archivo anterior compatible, cópialo allí. Revisa las preferencias y vuelve a autorizar las tareas programadas que necesites. La actualización no traslada las copias ni activa horarios anteriores.

## Crear una copia

1. Selecciona un proyecto o todos. Despliega los nombres para revisar las bases. Si Lerd no puede enumerar las de un servicio personalizado, el panel lo indica y la exportación comprueba si están disponibles. Si falla, la copia se cancela. Para las bases que figuren como ausentes puedes aceptar expresamente su omisión en una copia manual.
2. Detén las escrituras si necesitas coherencia entre los archivos y las distintas bases. La copia incluye archivos ignorados por Git, cambios locales, configuración y archivos `.env*`. El plugin lee `.env` y `.env.lerd_override` para detectar conexiones locales. Si existe `config.json` en los datos del plugin, se respetan las listas de bases por proyecto. Se guardan también los ajustes de Nginx y los de servicios que Lerd ofrece por API. SQLite se copia dentro del proyecto y Lerd exporta las bases SQL compatibles.
3. En **Guardar en**, elige la carpeta `copies` o una subcarpeta. La ruta completa aparece en el panel. Elige una contraseña exclusiva de al menos 12 caracteres y guárdala por separado.
4. Pulsa **Crear copia cifrada** y verifica el resultado en **Verificar y restaurar**. La verificación comprueba la integridad del archivo. Conviene ensayar también la recuperación del proyecto.

## Trasladar la copia a otro equipo

- Las copias completas ya son portátiles. Para trasladar una instantánea de Restic, abre **Verificar y restaurar**, selecciona el archivo `.lerd-snapshot`, verifícalo y pulsa **Crear copia portátil**. Se incluyen **todos los proyectos de la instantánea**, aunque hayas elegido uno para restaurar.
- Deja espacio para un archivo completo. El plugin conserva el repositorio y genera un único `portable-*.tar.gz.gpg` con la misma contraseña. Comprueba el resultado antes de publicarlo en `copies/`. Desde la terminal puedes usar `lerd backup:portable nombre.lerd-snapshot`.
- Si aparece **Descargar copia**, pulsa el botón y elige el destino en el navegador. El botón requiere el [puente de descarga de Lerd](https://github.com/lerd-env/lerd/pull/3168). En Lerd 2.0.2 usa el explorador.
- Pulsa **Abrir carpeta** y usa el explorador para copiar el archivo cifrado a la unidad externa. Si prefieres llevar todo el historial, copia los marcadores y la carpeta `lerd-restic` completa. Para abrir las copias del otro equipo, usa **Abrir carpeta de copias**. Si Lerd no puede abrir el explorador, el panel te mostrará la ruta.
- Instala el plugin en el otro ordenador. Abre **Backup** y usa el explorador del sistema para colocar los archivos en la carpeta `copies` indicada en el panel.
- Pulsa **Verificar y restaurar**, selecciona el archivo y verifica la copia. Elige los proyectos y una carpeta nueva dentro de `restores`. Si quieres importar las bases, activa **Restaurar las bases SQL automáticamente**. Selecciona los servicios originales u otro compatible. Pulsa **Revisar restauración**, revisa cada destino y confirma que confías en el SQL.
- Los archivos recuperados quedan descifrados. Si omitiste la vinculación automática, revisa los proyectos antes de moverlos y vincularlos en Lerd. Si no has elegido la importación automática, puedes importar los volcados de confianza desde `.lerd-backup/<proyecto>/sql/` usando Lerd. Los archivos SQLite ya están en el proyecto. Revisa los enlaces omitidos en `.lerd-backup/links.json`. Los datos externos de copias antiguas se extraen sin activar volúmenes.

## Abrir copias de la 1.7.0

El lector admite los formatos 1 a 5. Recupera código, configuración, SQLite y volcados SQL. Comprueba los resúmenes SHA-256 de las imágenes y el número de cuentas sin extraer ni activar esos componentes. Conserva el archivo cifrado. Para importar SQL, prepara previamente un servicio compatible. Este flujo no instala imágenes archivadas, usuarios, permisos ni volúmenes físicos externos.

## Restauración automática de bases

La opción aparece si hay SQL y un servicio compatible o una versión de MariaDB que Lerd pueda instalar. Un servicio personalizado puede necesitar la definición oficial de su familia en Lerd. Si solo aparece en Servicios, se pueden recuperar los archivos y los volcados sin ejecutar SQL.

La restauración comprueba toda la selección antes de crear bases. Si un nombre está ocupado, se detiene. Si falla una importación, conserva los archivos y avisa de que pueden quedar bases nuevas incompletas. Revisa el resultado en Lerd antes de reintentar. Los volcados pueden ejecutar instrucciones con privilegios del motor. Importa únicamente copias de confianza.

Desde la terminal, `--import-db` autoriza la importación en `lerd backup:restore`. Puedes añadir `--service` para indicar un servicio compatible. Por defecto solo se extraen archivos.

## Volúmenes de copias anteriores

Al verificar copias antiguas de OpenShip o Rustrak se comprueba que el archivo esencial del volumen exista y no esté vacío. Esto no garantiza que la aplicación pueda abrir sus datos. Tras la restauración, **Ver datos extraídos** abre la carpeta `.lerd-backup` del destino. Los volúmenes quedan sin activar. Revisa también los ajustes de los servicios y de Nginx antes de aplicarlos manualmente.

La escritura automática en una unidad externa y la captura o activación de volúmenes ajenos requieren que Lerd incorpore estas funciones. Puedes seguir las propuestas de [transferencias a unidades externas](https://github.com/lerd-env/lerd/issues/3146) y [recuperación de volúmenes](https://github.com/lerd-env/lerd/issues/3147).

## Programación y privacidad

En **Almacenamiento y programación**, elige una carpeta existente, la frecuencia y el proyecto. Debes autorizar el horario en Lerd y aceptar que la contraseña quede **sin cifrar** en un archivo privado con permisos 0600. Se comprueba cada 15 minutos mientras Lerd está activo. Elige **Desactivada** y guarda para eliminar la contraseña de los ajustes de esta edición.

El plugin usa la API local de Lerd y su exportador. Solo envía los volcados a la API de Lerd con autorización expresa para restaurarlos. No modifica la configuración global de Lerd ni envía datos a terceros. Consulta el [inventario de permisos y archivos](README.md) para conocer los comandos, las rutas y los datos temporales que maneja.
