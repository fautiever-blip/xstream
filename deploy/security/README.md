# Protección del servicio Xstream

La API de la plataforma y el backend de vídeo son servicios diferentes. Las unidades de este directorio corresponden a Ubuntu 24.04 con Caddy y la redirección de tráfico de [public-routing](../public-routing). El servicio de vídeo debe conservar el puerto local 80 porque lo utilizan Caddy y las versiones instaladas de la API.

## Acceso y red

- Instalar `00-xstream-keys.conf` en `/etc/ssh/sshd_config.d/` antes de los ficheros de cloud-init. Verificar una segunda sesión independiente por clave pública antes de cerrar la primera. Comprobar `sshd -t` y la configuración efectiva con `sshd -T`. La contraseña local de emergencia no se modifica.
- Instalar Fail2ban con el soporte de Python para systemd. Usar `xstream-sshd.local` en `/etc/fail2ban/jail.d/`. El bloqueo usa nftables.
- La tabla independiente de `/etc/xstream-input.nft` aplica una política de entrada restrictiva a IPv4 e IPv6. En esta máquina el tráfico web de eth0 pasa por NAT desde 80 y 443 a 8088 y 8443. La regla comprueba el puerto original. No abrir directamente los puertos internos. La unidad `xstream-input.service` no vacía reglas ajenas. Preparar una reversión temporizada antes de ajustar la red y cancelarla tras verificar una conexión SSH nueva y el tráfico web.

## Red y memoria del sistema

- Instalar [99-xstream-net.conf](../99-xstream-net.conf) en `/etc/sysctl.d/` y aplicarlo con `sysctl --system`. Activa BBR con `fq` y evita que TCP vuelva a arrancar lento tras la pausa entre segmentos. Acelera el tramo del servidor a Cloudflare, no el de Cloudflare al usuario. `fq` se asigna a eth0 al arrancar; para activarlo sin reiniciar, ejecutar `tc qdisc replace dev eth0 root fq`. Solo las conexiones nuevas usan BBR.
- Crear un archivo de intercambio de 4 GB como margen ante picos de memoria: `fallocate -l 4G /swapfile`, `chmod 600 /swapfile`, `mkswap /swapfile`, `swapon /swapfile` y la línea `/swapfile none swap sw 0 0` en `/etc/fstab`. Instalar [99-xstream-swap.conf](../99-xstream-swap.conf) en `/etc/sysctl.d/` para usar antes la RAM. El kernel de la máquina no incluye `zram`.

## Backend de vídeo

- Entorno aislado en `/opt/xstream/venv-sec` con [las dependencias fijadas](../../backend/requirements.txt). Mantener código y entorno bajo propiedad de root. El usuario de sistema `xstream` sin shell solo necesita escritura persistente en `data/private`, `data/sessions` y `data/segcache`, de su propiedad y con modo 0700. Verificar la lectura del catálogo y sus ficheros auxiliares de SQLite.
- La unidad base es [xstream.service](../xstream.service), con las rutas, los procesos de conversión y el tamaño de la caché de segmentos. No activarla nunca sin `xstream-hardening.conf`. Por sí sola se ejecuta como root, escucha en todas las interfaces y no exige la clave de origen.
- Instalar `xstream.socket` en `/etc/systemd/system/` y `xstream-hardening.conf` como `/etc/systemd/system/xstream.service.d/90-security.conf`. El socket local se entrega mediante el descriptor 3. No se requieren capacidades de red en el proceso. Probar el servicio con datos aislados en otro puerto local antes del cambio.
- Mantener `/etc/xstream/` con modo 0700 y sus archivos con modo 0600, propiedad de root. El archivo `media.env` define `XSTREAM_CDN_DOMAINS` con los dominios de medios autorizados y `XSTREAM_LIVE_SEGMENT_HOSTS` con los nombres exactos de servidores adicionales de segmentos, separados por comas. Un servidor adicional también debe estar incluido en los dominios autorizados. Si cambia el proveedor, revisar la lista antes de ampliar permisos. El archivo `provider.json` se entrega mediante LoadCredential. Puede contener un objeto vacío cuando no hay credenciales de proveedor.
- La reproducción de TV requiere un proceso de resolución por instancia. Los identificadores temporales de segmento viven en la memoria del proceso y caducan tras 180 segundos. Solo se emiten para rutas del canal incluidas en la lista. Cada conexión de medios comprueba el destino numérico y rechaza redes no públicas. Las redirecciones y las respuestas comprimidas del CDN se rechazan. El portal valida certificados TLS. Algunas señales de medios del proveedor siguen utilizando HTTP.

## API y proxy

- Crear una clave aleatoria de 32 bytes en hexadecimal en `/etc/xstream/origin.key`, modo 0600 y propietario root. Las dos unidades de systemd la cargan con `LoadCredential`. Al rotarla reiniciar ambas. La API v04 usa su propio entorno, escucha en 127.0.0.1:8094 y solo acepta cabeceras de proxy del bucle local. Mantener desactivadas v02 y v03. El usuario ubuntu requiere contraseña para sudo.
- La prueba de 30 días para cuentas nuevas se activa con [45-flyer.conf](../xstream-platform-api-v04.service.d/45-flyer.conf), que se instala en `/etc/systemd/system/xstream-platform-api-v04.service.d/`. Lee `/etc/xstream-platform/flyer.env`, propiedad de root y modo 0600, donde `XSTREAM_FLYER_SHA256` contiene la huella SHA-256 del código del enlace promocional. Si falta, el registro con código responde 410 y el registro normal sigue igual. No versionar el código ni su huella.
- Usar Caddy 2.11.9 en la ruta de la unidad del proxy tras verificar las sumas de la distribución. Crear el usuario de sistema y grupo `xstream-edge` sin shell. Instalar el certificado con `install-certificate` desde el directorio de Certbot. El script valida ambos archivos y reinicia el proxy para renovar las credenciales de systemd. La clave queda en `/etc/xstream-edge/tls`, fuera del directorio de la API. Revisar los rangos de [Cloudflare](https://www.cloudflare.com/ips/) cuando cambien. El proxy y la API limitan las solicitudes a 1 MiB.
- El transporte usa HTTPS salvo para hosts HTTP exactos de `XSTREAM_HTTP_LIVE_HOSTS` y `XSTREAM_HTTP_VOD_HOSTS` en `media.env`. Usar únicamente excepciones verificadas dentro de los dominios autorizados. Retirarlas cuando el proveedor sirva los medios con TLS válido. Un fallo de TLS nunca activa HTTP automáticamente.
- Las vinculaciones Roku duran 30 días desde la emisión o la primera migración. El vencimiento exige un nuevo QR. Desvincular el televisor en la cuenta, cerrar sesión o cambiar la contraseña invalida el token antes de esa fecha. El servidor verifica la autorización en cada segmento. Android TV conserva su política anterior.

## Verificación

Ejecutar `python -m unittest discover -s tests` desde `backend` con sus dependencias y desde `services/api` con las de la plataforma. Los casos de seguridad del backend simulan los destinos y no necesitan datos privados. En el VPS, ejecutar `bash deploy/security/verify-host.sh` como root desde una conexión SSH. Verificar también la guía pública, un segmento de directo y uno de película con una sesión de prueba. Las comprobaciones de configuración no sustituyen esa prueba de reproducción.
