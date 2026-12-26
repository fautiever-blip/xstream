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

Abre [Administración de Xstream](https://admin.ogcorps.com/). Cloudflare Access pide primero un código que envía al correo autorizado; después el panel pide su clave. Usa una credencial de administración desde el almacén seguro de la organización. El panel conserva la clave en memoria mientras está abierto. Para activar GA4 configura `XSTREAM_GA4_PROPERTY_ID` y `GOOGLE_APPLICATION_CREDENTIALS` en el mismo archivo del entorno y permite al usuario del servicio leer el JSON fuera del repositorio.

`https://ogcorps.com/admin/` responde 404: el dominio principal no sirve ni el panel ni su API.

Para montarlo en otro servidor o dominio:

1. En Cloudflare One crea una aplicación de Access para `admin.<dominio>` completa, con una política Allow que solo incluya los correos autorizados. Créala antes que el DNS.
2. Genera la clave en el servidor (`/etc/xstream-edge/tls/admin.key`, root y permisos 600) y con su CSR pide un certificado en SSL/TLS → Origin Server. Guárdalo como `admin.pem` en la misma carpeta. Solo Cloudflare confía en él; caduca en diciembre de 2041.
3. Añade una Configuration Rule con SSL Strict para ese nombre y una redirección de HTTP a HTTPS.
4. En `/etc/xstream-platform/platform.env` pon `XSTREAM_ACCESS_TEAM` (`equipo.cloudflareaccess.com`) y `XSTREAM_ACCESS_AUD` (AUD tag de la aplicación), y `XSTREAM_ADMIN_ORIGIN` (`https://admin.<dominio>`), sin la que el panel podría leer pero no guardar. Reinicia la API y el borde. Con las dos de Access, la API verifica por su cuenta la firma en cada petición de administración. Si falta una de ellas, no arranca.
5. Crea el registro DNS `admin` con el proxy activado.

Para autorizar o quitar a una persona, edita la política «Administradores de Xstream» en Access. Si Cloudflare Access no está disponible, entra por SSH con `ssh -N -L 127.0.0.1:18094:127.0.0.1:8094 xstream` y abre `http://127.0.0.1:18094/admin/`: esa vía solo pide la clave del panel.

«Registro de cambios» enseña cada cambio hecho desde el panel: quién, cuándo y los valores de antes y después. Quién es el correo que confirma Access. Por el túnel SSH no hay correo y así consta. Se guarda en la tabla `admin_changes` de la base de cuentas, junto con el propio cambio, y entra en la copia diaria. No se puede editar ni borrar desde la API. No incluye lecturas, intentos fallidos ni cambios hechos fuera del panel; las entradas al panel se ven en Cloudflare, en Zero Trust → Insights & Logs → Logs.

«Soporte» reúne lo que envían los clientes con «Reportar problema» y «Ayuda y comentarios» en la web, y con «Reportar un problema» en la Ayuda de las teles. Las teles instaladas no necesitan actualizarse: esa pantalla la dibuja la API, que añade el último título que abrió cada una (nunca el del área privada). La respuesta llega como aviso en la web y en la tele.

## Cuentas y correos

El registro, la recuperación y el cambio de correo envían un código con [Resend](https://resend.com). En `/etc/xstream-platform/accounts.env`:

- `XSTREAM_RESEND_KEY`: clave con permiso solo de envío para el dominio. Sin ella no se puede crear ni recuperar una cuenta por correo; entrar, sí.
- `XSTREAM_MAIL_FROM`: remitente, por defecto `Xstream <cuentas@ogcorps.com>`. El dominio debe estar verificado en Resend con sus registros DNS.
- `XSTREAM_MAIL_DAILY`: correos al día, por defecto 95. El plan gratuito de Resend admite 100.
- `XSTREAM_TRIAL_DAYS`: días de prueba de una cuenta nueva, por defecto 7. El enlace del flyer sigue dando 30.

Una cuenta existe solo después de confirmar el correo. Un código vale 15 minutos, cinco intentos y únicamente en el navegador que lo pidió. Cambiar o recuperar la contraseña cierra las sesiones y desvincula las teles. A quien no pueda usar su correo se le da un enlace de un solo uso desde Usuarios, que también quita la verificación en dos pasos. Los envíos fallidos salen en el registro del servicio como `[mail]`, sin la dirección.

## Versión 0.2

La API ampliada escucha en loopback en 8091 bajo `xstream-platform-api-v02`. El proxy la usa para PWA y administración. La versión anterior en 8090 puede conservarse para revertir la actualización.

Comprueba `https://ogcorps.com/api/v1/runtime`: debe devolver `https://ogcorps.com` como `authOrigin`. Si hay que revertir Cloudflare, deshabilita solo las reglas de Xstream en su panel y comprueba que 8443 sigue disponible. Mantén la excepción ACME para renovar el certificado.

Para usar la clave corta de administración desde este equipo, abre un túnel con `ssh -N -L 127.0.0.1:18090:127.0.0.1:8091 xstream` y visita `http://127.0.0.1:18090/admin/`. La clave larga sigue funcionando en el panel HTTPS. La instalación inicial puede provisionar el primer usuario mediante las variables `XSTREAM_BOOTSTRAP_USERNAME` y `XSTREAM_BOOTSTRAP_PASSWORD`. La API guarda un hash de la clave de usuario en SQLite y se puede quitar la contraseña inicial del archivo de entorno después de comprobar la cuenta.
