# Lerd Backup 1.7.0

Versión estable para instalación local en Lerd 2. Conserva el nombre de plugin `backup`. El paquete se distribuye con licencia MIT. Es una entrega local independiente del catálogo.

## Cambios para el traslado entre equipos

- Al recuperar un proyecto, puedes crear cuentas locales en lugar de usar root. Si una conexión activa carece de credenciales, el plugin puede completarla cuando identifica sin ambigüedad la base MariaDB y su servicio.
- Cada cuenta nueva parte de solo lectura. El selector **Lectura y escritura** añade INSERT, UPDATE y DELETE. El resumen de confirmación muestra las bases afectadas.
- Los permisos de cuentas importadas conservan su alcance. Puedes adaptar las cuentas asociadas a la subred original a la nueva subred privada de Lerd.
- Las copias completas permiten incluir las imágenes de MariaDB y las capas de PHP-FPM personalizado. La restauración comprueba la identidad de la imagen al vincular el proyecto.
- La comprobación de conexiones utiliza PHP y devuelve un resultado por conexión sin mostrar las contraseñas.

## Antes de restaurar

Guarda la clave por separado, verifica el archivo y elige una carpeta nueva. Revisa los permisos de las cuentas importadas y concede escritura solo donde sea necesaria. Si la aplicación depende de migraciones, planifica esos cambios con una cuenta adecuada.

Usa el Containerfile.lerd que generó la imagen personalizada y la misma arquitectura de Podman. Si Lerd reconstruye una imagen distinta, el plugin avisa tras intentar la vinculación. Los archivos, servicios, bases o sitios ya creados pueden permanecer. Revisa el destino antes de reintentar.

Consulta [la guía del dashboard](DOCS.md) para la instalación y las limitaciones. La validación de esta entrega se centra en WSL, Lerd 2.0.2, MariaDB 13.1.2 y PHP 8.5 personalizado.
