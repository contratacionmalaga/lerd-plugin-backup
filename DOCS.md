# Backup para Lerd · Edición del catálogo 1.3.0

Crea copias cifradas de todos los proyectos o de uno y recupera solo los que necesites. La edición del catálogo guarda los archivos dentro de la carpeta de datos que Lerd asigna al plugin. La versión independiente 1.2.0 y esta edición comparten el nombre `backup`. Si cambias de edición, termina primero las tareas, desactiva la programación y conserva tus copias y ajustes.

## Preparación

Necesitas Lerd 2.0 o posterior con su API local activa, Python 3.11 o posterior y GnuPG. Para copias incrementales instala también Restic 0.17 o posterior. En Windows, instala las herramientas en la distribución WSL de Lerd.

Mientras se revisa el catálogo, descarga la [rama catalog](https://github.com/contratacionmalaga/lerd-plugin-backup/tree/catalog) y descomprime el ZIP. En el dashboard, ve a **Plugins → Instalar desde una carpeta o Git** y selecciona la carpeta que contiene `plugin.yaml`. Recarga el dashboard y abre **Backup**.

## Crear una copia

1. Selecciona un proyecto o todos. Despliega los nombres para revisar las bases. Si Lerd no puede enumerar las de un servicio personalizado, el panel lo indica y la exportación comprueba si están disponibles. Si falla, la copia se cancela. Para las bases que figuren como ausentes puedes aceptar expresamente su omisión en una copia manual.
2. Detén las escrituras si necesitas coherencia entre los archivos y las distintas bases. La copia incluye archivos ignorados por Git, cambios locales, configuración y archivos `.env*`. El plugin lee `.env` y `.env.lerd_override` para detectar conexiones locales. SQLite se copia dentro del proyecto y Lerd exporta las bases SQL compatibles.
3. En **Guardar en**, elige la carpeta `copies` o una subcarpeta. La ruta completa aparece en el panel. Elige una contraseña exclusiva de al menos 12 caracteres y guárdala por separado.
4. Pulsa **Crear copia cifrada** y verifica el resultado en **Verificar y restaurar**. La verificación comprueba la integridad del archivo. Conviene ensayar también la recuperación del proyecto.

## Trasladar la copia a otro equipo

- Para una copia completa, traslada el archivo `.tar.gz.gpg`. Para una incremental, lleva los archivos `.lerd-snapshot` junto a toda su carpeta `lerd-restic`. Conserva la misma contraseña para las versiones del repositorio.
- Instala el plugin en el otro ordenador. Abre **Backup** y usa el explorador del sistema para colocar los archivos en la carpeta `copies` indicada en el panel.
- Pulsa **Verificar y restaurar**, selecciona el archivo y verifica la copia. Elige los proyectos y una carpeta nueva dentro de `restores`. Pulsa **Revisar restauración** y confirma.
- Los archivos recuperados quedan descifrados. Revisa los proyectos antes de moverlos a tu zona de trabajo y vincularlos en Lerd. Importa los volcados de confianza desde `.lerd-backup/<proyecto>/sql/` usando Lerd. Los archivos SQLite ya están en el proyecto. Revisa los enlaces omitidos en `.lerd-backup/links.json`. Los datos externos de copias antiguas se extraen sin activar volúmenes.

## Programación y privacidad

En **Almacenamiento y programación**, elige una carpeta existente, la frecuencia y el proyecto. Debes autorizar el horario en Lerd y aceptar que la contraseña quede **sin cifrar** en un archivo privado con permisos 0600. Se comprueba cada 15 minutos mientras Lerd está activo. Elige **Desactivada** y guarda para eliminar la contraseña de los ajustes de esta edición.

El plugin usa la API local de Lerd y su exportador. No modifica la configuración global de Lerd, no ejecuta SQL restaurado y no envía datos a terceros. Consulta el [inventario de permisos y archivos](README.md) para conocer los comandos, las rutas y los datos temporales que maneja.
