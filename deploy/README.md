# Despliegue de Xstream en paralelo

El backend anterior conserva el puerto local 80 y sus datos. FastAPI v1 escucha en 127.0.0.1:8090 y lee el mismo SQLite de catálogo. La base del panel y las claves de dispositivos están en `/var/lib/xstream-platform`. Los archivos de una versión se sirven desde el enlace `/opt/xstream-platform/current`.

El proxy recibe el HTTP externo mediante una única regla de redirección de 80 a 8088. Reenvía las rutas históricas de catálogo, sesiones y segmentos al backend original. Los recursos de la PWA histórica siguen disponibles para clientes con caché anterior. En 8443 el proxy presenta un certificado válido para el dominio. Allí se sirven el panel y las operaciones que reciben claves. La PWA pública usa la configuración `VITE_XSTREAM_SECURE_ORIGIN=https://ogcorps.com:8443` y `VITE_XSTREAM_LEGACY_PLAYBACK=true` para conservar el acceso de los clientes existentes.

La renovación usa Certbot con el directorio web `/opt/xstream-platform/current/apps/pwa/dist`. Un temporizador instala el nuevo certificado y recarga Caddy mediante un socket Unix. La clave privada del certificado y `/etc/xstream-platform/platform.env` se mantienen fuera del repositorio.

## Reversión

En el VPS, `sudo systemctl disable --now xstream-platform-routing` quita la redirección y devuelve el dominio al backend anterior. Su servicio se mantiene iniciado en todo momento. Es posible reactivar el proxy con `sudo systemctl enable --now xstream-platform-routing` después de verificar que `http://127.0.0.1:8088/api/v1/health` responde 200.

## Panel

Abre [Administración de Xstream](https://ogcorps.com:8443/admin/). Obtén la clave en una terminal privada con `ssh xstream "sed -n 's/^XSTREAM_ADMIN_TOKEN=//p' /etc/xstream-platform/platform.env"`. El panel conserva la clave en memoria mientras está abierto. Para activar GA4 configura `XSTREAM_GA4_PROPERTY_ID` y `GOOGLE_APPLICATION_CREDENTIALS` en el mismo archivo del entorno y permite al usuario del servicio leer el JSON fuera del repositorio.
