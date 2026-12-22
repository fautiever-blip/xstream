> Documento histórico. Para las cuentas, los clientes y la instalación actual consulta [Xstream 0.4](../docs/TV-04.md).

# Memoria de Xstream

## Instalación y arquitectura

- El proyecto vive en un monorepo privado con clientes PWA y Roku, panel web y API FastAPI.
- El VPS mantiene el backend original en el puerto 80. La API v1 consulta su catálogo SQLite y delega la sesión HLS al backend original. La versión del panel y la API se puede activar en paralelo.
- El catálogo del Roku usa la URL pública raíz. La aplicación abre en Inicio con películas y usa la misma plantilla para Películas, Series, Animados y el resto de secciones disponibles.
- En `apps/roku/ui-tokens.json` se guarda la referencia entregada para geometría, tipografía y color. El cliente usa los recursos de marca originales y los pósteres que entrega el catálogo.
- Las fichas de TV incluyen arte, metadatos, acciones, recomendaciones de la página y selector de episodios cuando la ficha tiene el recuento. El reproductor pide HLS H.264 de 720p y usa los controles nativos del Roku durante el vídeo.
- El panel expone Inicio, Analytics, Usuarios, Dispositivos, Catálogo, Películas, Series y Animados. El catálogo tiene paginación del servidor, título, género, reparto y orden. Las altas de la PWA quedan pendientes hasta que el administrador active el usuario y su suscripción.
- La PWA permite registrarse, iniciar sesión y autorizar el QR del Roku desde el iPhone. El QR caduca y se canjea una vez por una clave exclusiva del dispositivo. Las contraseñas y claves quedan fuera de Git.
- La contraseña corta de administración funciona únicamente desde un túnel SSH de loopback. El panel público conserva su clave larga para separar las cuentas domésticas del acceso administrativo.

- Cloudflare valida el certificado de origen para `ogcorps.com` y redirige HTTP a HTTPS con excepción para ACME. Cuentas y QR usan el dominio principal.

- El Hisense ejecuta el paquete Xstream 0.2.0 (compilación 0.2.2). El instalador informó éxito, se comprobó la carga del catálogo y el iPhone vinculó el dispositivo. El QR entra por `/vincular/<código>` para evitar que una PWA en caché lo mande a Inicio.

- Reproducción HLS de Baby’s Day Out verificada en el Hisense desde el dominio principal. La telemetría del Roku registró el primer fotograma en 2,93 s y el origen sirvió los segmentos siguientes. El proveedor devolvió errores intermitentes en los primeros intentos y aceptó la solicitud posterior.

## Por comprobar

- Validar GA4 con una propiedad real. Actividad y eventos locales quedan disponibles sin configurar GA4.
- Incorporar en Roku la guía de TV en vivo, filtros avanzados y sincronización de favoritos entre dispositivos.
