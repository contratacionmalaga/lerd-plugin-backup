'use strict';
const english = {
  ' · Cláusulas DEFINER de origen retiradas por Lerd: ':' · Source DEFINER clauses removed by Lerd: ',
  "Código fuente": "Source code",
  "Bases de datos MariaDB": "MariaDB databases",
  "Verificada": "Verified",
  "Sin verificar": "Unverified",
  "Pendiente": "Pending",
  "Verificando…": "Verifying…",
  "Preparando…": "Preparing…",
  " archivos": " files",
  " bases": " databases",
  "Solo bases de datos MariaDB": "MariaDB databases only",
  "Crear y verificar las dos copias": "Create and verify both backups",
  "Las dos copias son completas e independientes.": "Both backups are complete and independent.",
  "Separar código fuente y bases de datos MariaDB": "Separate source code and MariaDB databases",
  "Dos archivos cifrados con la misma contraseña. El primero incluye el proyecto y su configuración. El segundo contiene un volcado SQL por base. Se vuelven a leer y verificar antes de guardarlos.": "Two encrypted files with the same passphrase. The first includes the project and its configuration. The second contains one SQL dump per database. Both are read back and verified before saving.",
  "Código y MariaDB verificados por separado.": "Source code and MariaDB verified separately.",
  "Verificando el archivo cifrado…": "Verifying the encrypted archive…",
  "Preparando la copia…": "Preparing backup…",
  "Las bases han cambiado. Revisa la selección.": "The database list changed. Review your selection.",
  'Al revisar, Lerd puede consultar el registro de imágenes para estimar la descarga. La instalación requiere tu confirmación.':'When reviewing, Lerd may check the image registry for the download size. Installation requires your confirmation.',
  'Elige una versión oficial de MariaDB para instalarla o recupera solo los archivos.':'Select an official MariaDB version to install or recover files only.',
  "Vincular proyectos en Lerd al finalizar": "Link projects in Lerd after restoring",
  "Lerd usará la carpeta restaurada como ubicación permanente. No borres los datos del plugin mientras estos proyectos estén vinculados.": "The restore folder will be the permanent site location. Keep plugin data while these sites are linked.",
  "Autorizo a Lerd a descargar la imagen si hace falta, instalar MariaDB e iniciar el servicio. Puede preparar bases para proyectos ya vinculados.": "I authorize Lerd to download the image if needed, install MariaDB and start the service. It may provision databases for previously linked projects.",
  "Confío en el código y la configuración. Al vincular, Lerd puede ejecutar comandos del proyecto, descargar imágenes e iniciar servicios.": "I trust this code and configuration. Linking may run project commands, download images and start services.",
  "El destino SQL es distinto del original. Revisa las conexiones en Lerd tras recuperar los archivos.": "The SQL target has changed. Check the connections in Lerd after recovery.",
  "El servicio ha cambiado. Revisa las conexiones antes de vincular el proyecto.": "The service has changed. Review connections before linking the project.",
  "Imagen local": "Local image",
  "Tamaño de descarga desconocido": "Download size unknown",
  "Instalar MariaDB ": "Install MariaDB ",
  " · Vinculados: ": " · Linked: ",
  "Revisa la versión de MariaDB.": "Review the MariaDB version.",
  'Descargar copia':'Download backup',
  'La copia contiene imágenes o cuentas que no se instalan. Conserva el archivo cifrado para el traslado completo.':'Images or accounts in this backup remain uninstalled. Keep the encrypted archive for a full transfer.',
  'Descarga no disponible. Abre la carpeta para copiar el archivo.':'Download unavailable. Open the folder to copy the file.',
  'Archivos y bases restaurados. Volúmenes sin activar.':'Files and databases restored. Volumes remain inactive.',
  'Archivos restaurados. Volúmenes sin activar.':'Files restored. Volumes remain inactive.',
  'Abrir carpeta':'Open folder',
  'Abrir carpeta de copias':'Open backups folder',
  'Copia el archivo .gpg a tu unidad externa desde el explorador. Guarda la contraseña por separado.':'Use the file manager to copy the .gpg file to your external drive. Keep the passphrase separate.',
  'Volúmenes extraídos sin activar':'Volumes extracted, inactive',
  'Los volúmenes de los servicios siguen intactos. Revisa los datos antes de recuperarlos con la aplicación de destino.':'Service volumes are unchanged. Review the files before recovering them in the destination application.',
  'Ver datos extraídos':'Show extracted data',
  'La copia incluye los archivos del proyecto y las bases indicadas. Los volúmenes externos quedan fuera.':'Includes project files and listed databases. External volumes are excluded.',
  'Trasladar la instantánea':'Transfer snapshot',
  'Crea un único archivo .gpg con todos los proyectos de esta instantánea y la misma contraseña. Necesitarás espacio para una copia completa.':'Create a single .gpg file with every project in this snapshot and the same passphrase. You need enough space for a full backup.',
  'Crear copia portátil':'Create portable backup',
  'Los volúmenes se extraerán a .lerd-backup sin activar servicios.':'Volumes will be extracted under .lerd-backup without activating services.',
  'Copia portátil':'Portable backup',
  'Copia portátil verificada':'Portable backup verified',
  'Preparando y verificando la copia portátil…':'Preparing and verifying portable backup…',
  'Abre esta carpeta manualmente. ':'Open this folder manually. ',
  'Volumen externo no reconocido.':'Unrecognized external volume.',
  'Falta un archivo esencial del volumen.':'A required volume file is missing.',
  'Restaurar las bases SQL automáticamente':'Restore SQL databases automatically',
  'Servicio SQL de destino':'Destination SQL service',
  'Lerd ejecutará los volcados SQL. Si falla la importación, pueden quedar bases nuevas incompletas.':'Lerd will run the SQL dumps. Failed imports can leave new databases partially populated.',
  'Confío en el origen y en el contenido SQL de esta copia.':'I trust the source and SQL contents of this backup.',
  'Lerd no ofrece servicios SQL activos con creación e importación. Los volcados se extraerán a .lerd-backup.':'Lerd has no active SQL service with create and import support. Dumps will be saved in .lerd-backup.',
  'Solo se crearán bases nuevas. Si alguna ya existe, se cancelará la restauración.':'Only new databases will be created. Restore stops if a database already exists.',
  'Servicios originales':'Original services',
  'El servicio original no está disponible. Elige otro compatible o desactiva la importación.':'Original service unavailable. Choose a compatible target or disable SQL import.',
  'Se crearán e importarán estas bases en Lerd.':'Lerd will create and import these databases.',
  'Se extraerán los archivos sin ejecutar SQL.':'Files will be restored without running SQL.',
  'Archivos y bases restaurados':'Files and databases restored',
  'No se admiten enlaces simbólicos.':'Symbolic links are not allowed.',
  'Ruta fuera de los datos del plugin.':'Path outside the plugin storage area.',
  'Lerd no pudo exportar la base de datos. Comprueba el servicio y sus permisos.':'Lerd could not export the database. Check the service and permissions.',
  'Lerd comprobará estas bases al exportar. Si falla, se cancelará la copia. ':'Lerd will check these databases during export. If it fails, the backup will be cancelled. ',
  'Restaura solo copias de confianza. No se modificarán los servicios.':'Only restore trusted backups. Services will remain unchanged.',
  'Los volcados SQL se guardarán en .lerd-backup para importarlos desde Lerd.':'SQL dumps will be saved in .lerd-backup for manual import in Lerd.',
  'Elige una carpeta nueva dentro de restores. Se conservarán los proyectos originales.':'Choose a new folder under restores. Existing projects stay untouched.',
  'Para recuperar una copia de otro equipo, colócala en la carpeta copies del plugin.':'To recover a backup from another computer, place it in the plugin’s copies folder.',
  'Elige la carpeta copies del plugin o una subcarpeta. Se creará si no existe.':'Choose the plugin’s copies folder or a subfolder. Missing folders will be created.',
  'Idioma':'Language','La contraseña debe tener 12 caracteres.':'Use at least 12 characters.',
  'La clave debe ser un archivo privado en Linux (chmod 600).':'The key must be a private file (chmod 600).',
  'Elige una carpeta de trabajo visible.':'Choose a visible working folder.',
  'Elige un destino fuera de los sitios y sus datos.':'Choose a destination outside projects and their data.',
  'No se pudo completar la operación. Revisa el archivo, la configuración y los servicios locales.':'Check the archive, configuration and local services.',
  'No se pudo completar la operación.':'Operation failed.',
  'Se requiere POST.':'POST required.',
  'Selecciona un archivo .gpg o .lerd-snapshot.':'Select a .gpg or .lerd-snapshot file.',
  'El destino debe ser una carpeta.':'The destination must be a folder.',
  'Introduce una contraseña de 12 caracteres como mínimo.':'Enter a passphrase of at least 12 characters.',
  'Ya hay una operación en curso.':'An operation is already in progress.',
  'No es una copia de este plugin':'Not a Lerd Backup archive',
  'Almacenamiento y programación':'Storage and schedule','Almacenamiento':'Storage',
  'Carpeta predeterminada':'Default folder','Usar copias incrementales por defecto':'Use incremental backups by default',
  'Restic guarda los bloques nuevos en lerd-restic. Conserva la carpeta y los archivos .lerd-snapshot juntos. Usa la misma contraseña para todas las versiones del repositorio.':'Restic stores new blocks in lerd-restic. Keep the directory and .lerd-snapshot files together. Use the same passphrase for all versions in one repository.',
  'Programación':'Schedule','Frecuencia':'Frequency','Desactivada':'Off','Cada hora':'Hourly','Cada 6 horas':'Every 6 hours','Cada 12 horas':'Every 12 hours','Cada día':'Daily','Cada semana':'Weekly',
  'Autorizo guardar la contraseña sin cifrar en un archivo privado de mi usuario (0600) para las tareas automáticas.':'Allow scheduled jobs to store my passphrase unencrypted in a private file (0600) in my account.',
  'La carpeta debe existir. Autoriza también la programación en Plugins de Lerd. Se comprueba cada 15 minutos mientras Lerd está activo. Al desactivar y guardar se elimina la clave de la configuración.':'Choose an existing folder. Also allow scheduling in Lerd Plugins. Lerd checks every 15 minutes while running. Turn scheduling off and save to remove the stored passphrase.',
  'Guardar ajustes':'Save settings','Ajustes guardados':'Settings saved','Incremental con Restic':'Incremental with Restic',
  'Archivo .gpg o .lerd-snapshot':'File (.gpg or .lerd-snapshot)','Instala Restic 0.17 o superior para habilitar las copias incrementales.':'Install Restic 0.17 or newer to enable incremental backups.',
  'Conserva el archivo .lerd-snapshot junto a la carpeta lerd-restic.':'Keep the .lerd-snapshot file next to the lerd-restic directory.',
  'Carpeta de almacenamiento':'Storage folder','Sin copias en esta carpeta.':'No backups in this folder.',
  'Último inicio':'Last start','Datos nuevos':'New data',
  'Copia completa en un archivo .gpg':'Full backup in one .gpg file',
  'Proyectos de Lerd':'Lerd projects',
  'Código, configuración y bases de datos de tus proyectos.':'Back up project files, configuration and databases.',
  'Actualizar':'Refresh', 'Crear copia':'Create backup', 'Verificar y restaurar':'Verify and restore',
  'Abrir copia':'Open backup', 'Origen':'Source', 'Consultando…':'Loading…',
  'Proyecto':'Project', 'Todos los proyectos':'All projects',
  'Incluir bases de pruebas (_testing)':'Include test databases (_testing)',
  'Contenido de la copia':'Backup contents', 'No disponible en el servidor':'Missing on server',
  'Continuar sin las bases indicadas':'Continue without the listed databases',
  'Destino y cifrado':'Destination and encryption', 'Guardar en':'Save to', 'Explorar':'Browse',
  'Contraseña de la copia':'Backup passphrase', 'Repetir contraseña':'Confirm passphrase',
  'Guarda la contraseña por separado. La necesitarás para recuperar los archivos.':'Keep the passphrase separately. You will need it to recover your files.',
  'Crear copia cifrada':'Create encrypted backup', 'Archivo de copia':'Backup file', 'Copias recientes':'Recent backups',
  'Ruta del archivo .gpg':'Path to .gpg file', 'Verificar copia':'Verify backup',
  'Restauración':'Restore', 'Selecciona un archivo y verifica la copia para habilitar estas opciones.':'Select and verify a backup to enable these options.',
  'Proyecto de la copia':'Archived project', 'Carpeta local nueva':'New local folder',
  'Revisar restauración':'Review restore', 'Elegir carpeta':'Choose folder','Cerrar':'Close','Subir':'Up','Ir':'Go',
  'Confirmar restauración':'Confirm restore',
  'Cancelar':'Cancel', 'Restaurar ahora':'Restore now', 'Mínimo 12 caracteres':'At least 12 characters',
  'Operación en curso':'Operation in progress', 'Ruta de la carpeta':'Folder path', 'Operación':'Operation',
  'Archivos':'Files', 'Código y configuración':'Code and configuration', ' · Datos externos':' · External data',
  'Ausentes: ':'Missing: ', 'Los datos se extraen a .lerd-backup. ':'Data is extracted to .lerd-backup. ',
  'Solo se activarán los destinos seleccionados que estén libres.':'Only missing destinations can be activated.',
  'No se modificará ningún servicio.':'No services will be modified.',
  'Leyendo inventario…':'Reading inventory…', 'Sin inventario':'Inventory unavailable',
  '1 proyecto':'1 project', ' proyectos':' projects', '0 proyectos':'0 projects',
  'Creación de copia':'Backup', 'Verificación':'Verification', 'En curso':'In progress',
  'Completada':'Completed', 'No completada':'Failed', ' · Bases omitidas: ':' · Skipped databases: ',
  'Puedes cambiar de pantalla.':'You can leave this page.', 'Sin conexión con Lerd. Reintentando…':'Reconnecting to Lerd…',
  'Elegir':'Choose', 'No hay sitios registrados.':'No sites registered.',
  'Las contraseñas no coinciden.':'Passphrases do not match.', 'Escribe una carpeta de destino nueva.':'Enter a new destination folder.',
  'Se recuperará el contenido de ':'Restore ', 'todos los proyectos':'all projects', ' en':' into',
  'Verifica el archivo seleccionado.':'Verify the selected file.', 'Cargando…':'Loading…', 'Carpeta ›':'Folder ›',
  'No hay copias .gpg aquí.':'No .gpg files here.', 'Carpeta sin subcarpetas.':'No subfolders.',
  'Seleccionar copia':'Choose backup', 'Guardar copias en':'Save backups in', 'Carpeta para la restauración':'Restore destination',
  'Inicio':'Home', 'Copias CLI':'CLI backups', 'Copia cifrada creada':'Encrypted backup created',
  'Copia verificada':'Backup verified', 'Restauración completada':'Restore complete',
  'Preparando la operación…':'Preparing…', 'Consultando bases de datos…':'Checking databases…',
  'Descifrando y verificando…':'Decrypting and verifying…',
  'El destino ya existe. Escribe el nombre de una carpeta nueva.':'Destination already exists. Enter a new folder name.',
  'No se pudo procesar la copia. Comprueba la contraseña y la integridad del archivo.':'Check your passphrase and the integrity of the archive.',
  'No se encuentra la carpeta.':'Folder not found.',
};
const localeParams = new URLSearchParams(location.search);
const language = localeParams.get('backupLang') || localeParams.get('lang') || navigator.language;
const spanish = language.toLowerCase().startsWith('es');
const selector = document.getElementById('language');
selector.value = spanish ? 'es' : 'en';
selector.onchange = () => {
  localeParams.set('backupLang', selector.value);
  location.replace(location.pathname + '?' + localeParams.toString());
};
const messages = {'Guardando ':'Saving ', 'Exportando ':'Exporting ', 'Importando en ':'Importing into ',
  'Archivos restaurados: ':'Restored files: ', 'Verificado: ':'Verified: ', 'Datos instalados: ':'Data installed: '};
function tr(value) {
  if (spanish || typeof value !== 'string') return value;
  if (Object.hasOwn(english,value)) return english[value];
  for (const [prefix,replacement] of Object.entries(messages)) {
    if (value.startsWith(prefix)) return replacement + value.slice(prefix.length);
  }
  return value;
}
if (!spanish) {
  document.documentElement.lang = 'en';
  document.title = 'Lerd Backup';
  const walker = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const value = node.data.trim();
    if (value) node.data = node.data.replace(value, tr(value));
  }
  for (const attr of ['placeholder','aria-label']) {
    for (const node of document.querySelectorAll('['+attr+']')) node.setAttribute(attr,tr(node.getAttribute(attr)));
  }
}
