> Documento histórico. Para las cuentas, los clientes y la instalación actual consulta [Xstream 0.4](../docs/TV-04.md).

# Despliegue de Xstream en paralelo

La configuración actual se documenta en [Protección del servicio](security/README.md). El backend de vídeo escucha en 127.0.0.1:80 y la API v04 en 127.0.0.1:8094. Caddy sirve el sitio y reenvía las solicitudes autorizadas. El temporizador de Certbot ejecuta `install-certificate` tras renovar el certificado.

## Reversión

Conservar la redirección pública, el firewall y los enlaces a la interfaz local. Restaurar juntos los archivos de la versión estable y sus unidades compatibles, validar el proxy y comprobar la salud por HTTPS y la reproducción autenticada. Desactivar el enrutamiento público interrumpiría el servicio.

## Panel

Abre [Administración de Xstream](https://ogcorps.com/admin/). Usa una credencial de administración desde el almacén seguro de la organización. El panel conserva la clave en memoria mientras está abierto. Para activar GA4 configura `XSTREAM_GA4_PROPERTY_ID` y `GOOGLE_APPLICATION_CREDENTIALS` en el mismo archivo del entorno y permite al usuario del servicio leer el JSON fuera del repositorio.

## Versión 0.2

La API ampliada escucha en loopback en 8091 bajo `xstream-platform-api-v02`. El proxy la usa para PWA y administración. La versión anterior en 8090 puede conservarse para revertir la actualización.

Comprueba `https://ogcorps.com/api/v1/runtime`: debe devolver `https://ogcorps.com` como `authOrigin`. Si hay que revertir Cloudflare, deshabilita solo las reglas de Xstream en su panel y comprueba que 8443 sigue disponible. Mantén la excepción ACME para renovar el certificado.

Para usar la clave corta de administración desde este equipo, abre un túnel con `ssh -N -L 127.0.0.1:18090:127.0.0.1:8091 xstream` y visita `http://127.0.0.1:18090/admin/`. La clave larga sigue funcionando en el panel HTTPS. La instalación inicial puede provisionar el primer usuario mediante las variables `XSTREAM_BOOTSTRAP_USERNAME` y `XSTREAM_BOOTSTRAP_PASSWORD`. La API guarda un hash de la clave de usuario en SQLite y se puede quitar la contraseña inicial del archivo de entorno después de comprobar la cuenta.
