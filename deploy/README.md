> Documento histórico. Para las cuentas, los clientes y la instalación actual consulta [Xstream 0.4](../docs/TV-04.md).

# Despliegue de Xstream en paralelo

La configuración actual se documenta en [Protección del servicio](security/README.md). El backend de vídeo escucha en 127.0.0.1:80 y la API v04 en 127.0.0.1:8094. Caddy sirve el sitio y reenvía las solicitudes autorizadas. El temporizador de Certbot ejecuta `install-certificate` tras renovar el certificado.

## Reversión

Conservar la redirección pública, el firewall y los enlaces a la interfaz local. Restaurar juntos los archivos de la versión estable y sus unidades compatibles, validar el proxy y comprobar la salud por HTTPS y la reproducción autenticada. Desactivar el enrutamiento público interrumpiría el servicio.

## Copias de la base de cuentas

`xstream-state-backup.timer` guarda cada día a las 03:50 una copia comprobada de `state.sqlite` en `/var/backups/xstream`, con la API en marcha. Quedan las últimas 30 y la primera de cada mes durante un año. Solo root puede leerlas: contienen usuarios, suscripciones y claves cifradas con hash.

```
python3 -I /opt/xstream-platform/current/deploy/state_backup.py list
python3 -I /opt/xstream-platform/current/deploy/state_backup.py restore state-AAAAMMDDTHHMMSSZ.sqlite.gz
```

Restaurar comprueba la copia, para la API un momento y aparta la base actual en `antes-de-restaurar-…` dentro de la misma carpeta. `systemctl start xstream-state-backup` hace una copia en el momento. Para activarla en un servidor nuevo, crea `/var/backups/xstream` con permisos 700, instala el servicio y el temporizador y ejecuta `systemctl enable --now xstream-state-backup.timer`.

Para tener otra copia fuera del servidor, ejecuta en un PC con Windows y acceso SSH `deploy/descargar-copias.ps1 -Programar`. Cada día a las 22:15 baja a `%USERPROFILE%\xstream-copias` las que falten, o al encender el PC si estaba apagado. Avisa si la más reciente tiene más de tres días. El resultado queda en `registro.txt`. Para usar una de ellas, súbela con `scp` a `/var/backups/xstream` y restáurala como las demás.

## Panel

Abre [Administración de Xstream](https://ogcorps.com/admin/). Usa una credencial de administración desde el almacén seguro de la organización. El panel conserva la clave en memoria mientras está abierto. Para activar GA4 configura `XSTREAM_GA4_PROPERTY_ID` y `GOOGLE_APPLICATION_CREDENTIALS` en el mismo archivo del entorno y permite al usuario del servicio leer el JSON fuera del repositorio.

## Versión 0.2

La API ampliada escucha en loopback en 8091 bajo `xstream-platform-api-v02`. El proxy la usa para PWA y administración. La versión anterior en 8090 puede conservarse para revertir la actualización.

Comprueba `https://ogcorps.com/api/v1/runtime`: debe devolver `https://ogcorps.com` como `authOrigin`. Si hay que revertir Cloudflare, deshabilita solo las reglas de Xstream en su panel y comprueba que 8443 sigue disponible. Mantén la excepción ACME para renovar el certificado.

Para usar la clave corta de administración desde este equipo, abre un túnel con `ssh -N -L 127.0.0.1:18090:127.0.0.1:8091 xstream` y visita `http://127.0.0.1:18090/admin/`. La clave larga sigue funcionando en el panel HTTPS. La instalación inicial puede provisionar el primer usuario mediante las variables `XSTREAM_BOOTSTRAP_USERNAME` y `XSTREAM_BOOTSTRAP_PASSWORD`. La API guarda un hash de la clave de usuario en SQLite y se puede quitar la contraseña inicial del archivo de entorno después de comprobar la cuenta.
