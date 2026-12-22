'use strict';
const english = {
  "Sustituir root por cuentas locales": "Replace root with local accounts",
  "Completar automáticamente las conexiones incompletas": "Automatically complete incomplete connections",
  "Permisos de las cuentas nuevas": "New account permissions",
  "Solo lectura permite SELECT. La escritura añade INSERT, UPDATE y DELETE. Los permisos de las cuentas importadas se conservan.": "Read only allows SELECT. Write access adds INSERT, UPDATE and DELETE. Imported accounts retain their permissions.",
  "Conexión incompleta": "Incomplete connection",
  "Sustitución de root": "Root replacement",
  "Permisos": "Permissions",
  "Lectura y escritura": "Read and write",
  "Conexiones incompletas": "Incomplete connections",
  "Revisión manual": "Manual review",
  "Cuentas locales creadas": "Local accounts created",
  "Se completarán las conexiones locales sin credenciales.": "Local connections with missing credentials will be completed.",
  "Quedan conexiones incompletas sin resolver.": "Some incomplete connections will remain unresolved.",
  "Revisa los archivos de entorno activos.": "Review the active environment files.",
  "La selección no corresponde a las cuentas nuevas de esta restauración": "The selection does not match the new accounts for this restore",
  "Selección de permisos no válida": "Invalid permission selection",
  "Incluir PHP personalizado, su base y capas intermedias":"Include custom PHP, its base and intermediate layers","Instalar las imágenes de PHP personalizado":"Install custom PHP images","Usar la subred de destino para las cuentas de la red original":"Map accounts on the original network to the destination network","Sustituir root por una cuenta local de lectura por base":"Replace root with a local read-only account per database","Solo se editarán .env y .env.lerd_override en los proyectos recuperados.":"Only .env and .env.lerd_override in restored projects will be edited.","Permitir también INSERT, UPDATE y DELETE en las bases marcadas":"Also allow INSERT, UPDATE and DELETE on checked databases","Comprobar conexiones MariaDB desde PHP al terminar":"Check MariaDB connections from PHP after restoring","Subred de Lerd":"Lerd subnet","No disponible":"Unavailable","Revisar":"Review","PHP personalizado":"Custom PHP","Se cargarán las imágenes PHP incluidas.":"Bundled PHP images will be loaded.","Se crearán cuentas por base y se actualizarán los archivos de entorno recuperados.":"Per-database accounts will be created and the restored environment files updated.","Escritura autorizada":"Write access allowed","Solo lectura":"Read only","Cuentas nuevas para sustituir root":"New accounts replacing root","Archivos restaurados. Revisa las conexiones pendientes.":"Files restored. Review the outstanding connections.","Conexión no comprobada":"Connection not checked","Se conserva root":"Root kept","Revisa la imagen PHP":"Check the PHP image","Conexiones MariaDB":"MariaDB connections","Activa SQL y usa el servicio original para gestionar las conexiones.":"Enable SQL and use the original service to manage connections.","Conexiones root detectadas":"Root connections detected","Probar desde PHP":"Test from PHP",
  'Revisa las conexiones de aplicación que usan root. El servicio nuevo utiliza una contraseña administrativa diferente.':'Review application connections that use root. The new service uses a different administrative password.',
  "Traslado de MariaDB":"Move MariaDB","Incluir imagen de MariaDB":"Include MariaDB image","Incluir usuarios y permisos de las bases seleccionadas":"Include users and privileges of selected databases","Solo en copias completas. Guarda las credenciales de aplicación cifradas. Excluye root, cuentas del sistema, roles y permisos globales.":"Full backups only. Application credentials are encrypted. Excludes root, system accounts, roles and global privileges.","Instalar la imagen y crear el servicio MariaDB":"Install image and create MariaDB service","Restaurar usuarios nuevos y sus permisos":"Restore new users and their grants","Vincular automáticamente los proyectos en Lerd":"Automatically link projects in Lerd","Activa SQL para instalar MariaDB o sus usuarios. Revisa los accesos root y la subred del equipo nuevo.":"Enable SQL to install MariaDB or its users. Check root access and the new network subnet.","Solo vincula proyectos de confianza. Lerd puede construir contenedores e iniciar servicios.":"Only link trusted projects. Lerd may build containers and start services.","Se crearán servicios MariaDB locales.":"Local MariaDB services will be created.","Se crearán usuarios y se concederán permisos.":"New accounts will receive database privileges.","Lerd vinculará los proyectos seleccionados.":"Lerd will link the selected projects.","Usuarios de aplicación":"Application users","Imágenes":"Images","Esta operación requiere confiar en el código y las imágenes de la copia.":"Only proceed if you trust the code and images in this backup.",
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
  'Error de Podman o del motor SQL. Comprueba el servicio y sus permisos. Si importabas, revisa las bases creadas.':'Check Podman, the SQL service and permissions. If importing, inspect the new databases.',
  'Error de Podman o del motor SQL.':'Check Podman and the SQL service.',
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
  'Carpeta local o unidad de Windows en WSL. Se creará si no existe.':'Choose a local folder or Windows drive on WSL. Missing folders will be created.',
  'Contraseña de la copia':'Backup passphrase', 'Repetir contraseña':'Confirm passphrase',
  'Guarda la contraseña por separado. La necesitarás para recuperar los archivos.':'Keep the passphrase separately. You will need it to recover your files.',
  'Crear copia cifrada':'Create encrypted backup', 'Archivo de copia':'Backup file', 'Copias recientes':'Recent backups',
  'Ruta del archivo .gpg':'Path to .gpg file', 'Verificar copia':'Verify backup',
  'La verificación comprueba la integridad y muestra los proyectos incluidos. Usa Explorar para buscar copias en otra unidad.':'Verify the archive to check integrity and list projects. Browse to find backups on another drive.',
  'Restauración':'Restore', 'Selecciona un archivo y verifica la copia para habilitar estas opciones.':'Select and verify a backup to enable these options.',
  'Proyecto de la copia':'Archived project', 'Carpeta local nueva':'New local folder',
  'La carpeta debe estar libre. Se guardarán los archivos y la configuración sin sustituir proyectos.':'Choose a folder that does not exist. Existing projects stay untouched.',
  'Crear e importar bases SQL nuevas':'Create and import new SQL databases',
  'Servicio SQL de destino':'Destination SQL service',
  'Instalar los datos externos de OpenShip o Rustrak':'Install OpenShip or Rustrak external data',
  'Revisar restauración':'Review restore', 'Elegir carpeta':'Choose folder','Cerrar':'Close','Subir':'Up','Ir':'Go',
  'Confirmar restauración':'Confirm restore',
  'Restaura solo copias de confianza. Si la importación falla, pueden quedar bases nuevas parcialmente importadas.':'Only restore trusted archives. Failed imports may leave partially populated new databases.',
  'Cancelar':'Cancel', 'Restaurar ahora':'Restore now', 'Mínimo 12 caracteres':'At least 12 characters',
  'Selecciona una copia':'Select a backup', 'Usar el servicio original':'Use original service',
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
  'Se importará el SQL en ':'Import SQL into ', 'los servicios originales':'the original services',
  'No se importará SQL. ':'SQL will not be imported. ', 'Se instalarán los datos externos.':'External data will be installed.',
  'No se activarán volúmenes externos.':'External volumes will not be activated.',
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
  'Cierra OpenShip antes de copiar su base embebida.':'Close OpenShip before backing up its embedded database.'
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
