# Backup 1.7.0 para Lerd

Versión estable de instalación local, validada en WSL con Lerd 2.0.2. Requiere Lerd 2, Podman, Python 3.11 o posterior con PyYAML y GnuPG. En Windows, usa la misma distribución WSL de Lerd. El plugin conserva el nombre backup. Si ya tienes una versión instalada, guarda su carpeta y sus ajustes antes de cambiar de versión. Ensaya la restauración en otro perfil o equipo.

## Instalación desde el dashboard

1. Extrae el paquete del plugin y localiza la carpeta **backup** que contiene plugin.yaml. Mantén las carpetas bin y ui y los permisos de ejecución.
2. En **Plugins → Install from a folder or git**, elige esa carpeta. En WSL, por ejemplo, C:\Lerd-traslado\backup corresponde a /mnt/c/Lerd-traslado/backup.
3. Recarga el dashboard y comprueba que indica **1.7.0**. Utiliza la misma versión para crear y restaurar el archivo. No necesitas activar las tareas programadas.

## En el equipo de origen

1. En **Backup → Crear copia**, elige uno o todos los proyectos. Revisa las bases y los avisos. Detén las tareas que modifican datos durante la copia y mantén MariaDB en marcha.
2. Desmarca **Incremental con Restic** y activa las opciones de traslado que necesites.
   - **Incluir imagen de MariaDB** guarda la imagen del servidor local.
   - **Incluir usuarios y permisos de las bases seleccionadas** guarda las cuentas de aplicación compatibles y la subred IPv4 de Lerd, si se puede identificar.
   - **Incluir PHP personalizado, su base y capas intermedias** incluye las imágenes locales de los sitios fpm-custom. El plugin comprueba la cadena hacia la imagen base de PHP y evita repetir una misma imagen final.
3. Elige almacenamiento autorizado con espacio para el archivo y para los temporales. Las imágenes y los volcados requieren espacio adicional sin comprimir. Usa una clave exclusiva y guárdala por separado.
4. Pulsa **Crear copia cifrada** y **Verificar copia**. Despliega cada proyecto para comprobar los servicios, las cuentas y las conexiones administrativas detectadas. Lleva el archivo .tar.gz.gpg y el plugin al destino. No publiques la copia ni sus datos.

## En el equipo de destino

1. Prepara Lerd y su red, las dependencias de servicio y la versión de PHP correspondiente. Abre **Backup → Verificar y restaurar**. Elige un archivo propio de confianza, introduce su contraseña y verifica. Elige los proyectos y una carpeta de usuario nueva.
2. Activa **Instalar las imágenes de PHP personalizado** si las necesitas. Activa **Crear e importar bases SQL nuevas** y deja vacío el nombre del servicio para mantener las conexiones locales. Si el servicio MariaDB aún no existe, activa la instalación de su imagen. Si ya existe, debe ser compatible y estar en marcha, con las bases de destino libres.
3. Activa **Restaurar usuarios nuevos y sus permisos**. Si las dos redes difieren, comprueba los rangos y marca **Usar la subred de destino para las cuentas de la red original**. Solo se trasladan los permisos cuyo rango coincide exactamente con la red de origen. Se conserva el resto de ámbitos, incluidos los comodines que ya existieran. Revisa especialmente si la red de destino es más amplia. Los conflictos entre cuentas detienen el proceso.
4. Activa **Sustituir root por cuentas locales** para retirar el acceso administrativo de las conexiones locales compatibles. Si faltan credenciales, activa **Completar automáticamente las conexiones incompletas**. Las dos opciones funcionan por separado. La verificación vuelve a leer los archivos activos incluidos en la copia, también si se creó con 1.7.0-dev.1.
5. En **Permisos de las cuentas nuevas**, revisa cada proyecto, servicio y base. **Solo lectura** concede SELECT. **Lectura y escritura** añade INSERT, UPDATE y DELETE. Los permisos de las cuentas de aplicación importadas se conservan. Ninguna cuenta generada recibe permisos globales, de administración ni de cambios de estructura.
6. Activa **Vincular automáticamente los proyectos en Lerd** y **Comprobar conexiones MariaDB desde PHP al terminar**. Revisa la lista de permisos en la confirmación y pulsa **Restaurar ahora**.
7. Comprueba los resultados por conexión. OK indica que PHP pudo abrir esa base y ejecutar SELECT 1. Revisa los errores, las conexiones omitidas y los avisos de imagen PHP antes de activar colas o tareas.

## Cómo se completa una conexión

Para una clave como DB_REPORTS_DATABASE sin usuario ni contraseña utilizable, el plugin comprueba que la base MariaDB esté en la copia y corresponda al servidor local indicado por DB_REPORTS_HOST o DB_HOST. Si falta el servidor, se exige una única correspondencia en el inventario de la copia. Genera credenciales nuevas limitadas a la subred de Lerd en destino y completa el host, el puerto 3306 y los datos de acceso en el entorno recuperado. Las conexiones seleccionadas de un mismo proyecto, servicio y base comparten la cuenta y sus permisos.

Una contraseña existente sin usuario, una URL, un proveedor de secretos, una interpolación, un servicio ambiguo o un puerto incompatible requieren revisión manual. No se copian secretos desde otros perfiles. Si desactivas la importación SQL o cambias el servicio de destino, la reparación se desactiva y las selecciones de escritura se descartan.

## Alcance y protección de datos

- Todas las opciones nuevas son voluntarias. La sustitución edita exclusivamente las conexiones locales compatibles de .env y .env.lerd_override en la carpeta recién recuperada. Se mantienen los archivos de producción, pruebas y otras variantes, que pueden seguir conteniendo credenciales anteriores. El servidor nuevo genera su propia contraseña administrativa. El plugin no habilita root remoto.
- Se reconocen claves simples DB_DATABASE y DB_*_DATABASE con host lerd-<servicio> en el puerto interno 3306, usuario y contraseña. La detección se limita a MariaDB y a las bases incluidas. Las URL, interpolaciones, variables duplicadas, conexiones externas, secretos suministrados por terceros y algunos formatos personalizados necesitan revisión manual. Si una aplicación usa configuración en caché, comprueba que realmente lee los valores recuperados.
- La adaptación necesita una red IPv4 privada de Lerd identificable. En copias antiguas sin metadatos de red, crea un respaldo nuevo para disponer de la opción. La comprobación de conectividad utiliza PDO dentro de una imagen PHP local con un programa fijo. No ejecuta la aplicación ni prueba todas sus operaciones. Las claves viajan por una tubería local y los resultados muestran únicamente identificadores de conexión y estados.
- Las imágenes PHP requieren la misma arquitectura de Podman y una cadena local completa hasta la base estándar de Lerd. El plugin valida el archivo y sus imágenes antes de cargarlas. Rechaza etiquetas existentes que apuntan a otra imagen. Conserva el Containerfile.lerd que corresponde a la imagen. Si Lerd la reconstruye al vincular y cambia su identidad, el plugin notifica el fallo. La reconstrucción puede requerir Internet. Los ajustes generales de Lerd, Mailpit y los demás servicios adicionales se preparan aparte.
- Se mantienen los formatos anteriores de Backup 1.2 y 1.6. Una copia que incorpora PHP personalizado usa el formato 4. La inclusión de imágenes y cuentas se ofrece en copias completas manuales. Las copias programadas e incrementales conservan el funcionamiento previo.
- El archivo contiene código, datos, imágenes y material de autenticación. Trátalo como información sensible incluso cifrado. Protege la carpeta restaurada. Si una migración falla puede dejar bases, imágenes, cuentas o sitios creados parcialmente. Revisa el último trabajo y el destino antes de reintentar. No hay reversión global.
- Esta versión utiliza Podman y el ejecutable de Lerd directamente. La distribución local es independiente del catálogo de Lerd. Consulta las [notas de la versión](CHANGELOG.md).
