# Arranque de TV y películas

## Qué se midió

Se comparó la revisión `0e409e8` con una copia aislada de la API y después se comprobó el despliegue. Se usó el backend real del VPS con una cuenta de prueba en SQLite temporal. La prueba solicita autorización, descarga las listas HLS y un segmento de vídeo completo y comprueba con FFmpeg que se decodifica un fotograma. En directo se toma el tercer segmento desde el final y en películas el primero. Las solicitudes cruzan un túnel SSH desde un ordenador cliente. El vídeo queda en memoria.

Estas mediciones incluyen el transporte del túnel y la apertura de FFmpeg. Excluyen el CDN público entre el cliente y Xstream, el búfer propio del televisor y la espera de audio separado. No equivalen a medir desde el mando hasta la pantalla. Las pruebas con clientes Roku, Android TV y web se hicieron a través de sus rutas de API. El servidor no tiene una muestra reciente suficiente de tiempos del reproductor para estimar un percentil 95 representativo.

## Resultados

En una prueba inicial un canal sin sesión preparada tardó 25,30 s. La solicitud de reproducción consumió 22,83 s antes de recibir la primera lista. No había medidas por etapa en esa ejecución. No se pudo atribuir la espera a una llamada concreta ni demostrar que haya desaparecido.

En la comparación del prototipo se hicieron tres rondas con dos canales y dos películas por versión. Las medianas se expresan en milisegundos. En directo cambian el contenido y los bytes de los segmentos entre rondas.

| Paso | Anterior | Prototipo |
| --- | ---: | ---: |
| Listas de directo | 484 | 172 |
| Listas de películas con audio | 453 | 344 |
| Total de directo hasta decodificar vídeo | 1750 | 1766 |
| Total de películas hasta decodificar vídeo | 1117 | 1048 |

La mejora de las listas no garantiza una mejora equivalente en el tiempo total. Una descarga de 3,86 MB llegó a tardar 8,41 s durante la prueba aislada.

Con el código desplegado y el mismo método de medida se obtuvieron estos resultados individuales. Los contenidos de las dos filas son diferentes.

| Estado inicial | Dos canales | Tres películas |
| --- | --- | --- |
| Con sesiones y segmentos de películas preparados | 2,16 y 1,70 s | 1,24, 1,23 y 1,23 s |
| Sin sesión preparada | 2,80 y 2,74 s | 6,27, 6,27 y 6,38 s |

En las tres películas nuevas, la mediana del tiempo de resolución fue de 1,03 s. Descargar el primer segmento al VPS tomó 77 ms y convertirlo a H.264 tomó 3,23 s de mediana, incluida la cola. En una prueba posterior con los mismos tres originales HEVC, recuperar el segmento y decodificar un fotograma en el VPS tomó 290, 322 y 364 ms. Esta última prueba parte de sesiones resueltas, no incluye la red del cliente y no habilita HEVC en las aplicaciones.

## Cambios y controles

- La API empieza a preparar la lista de directo o a detectar las pistas de TV tras autorizar la reproducción. Se admiten hasta 12 preparaciones simultáneas. Cada entrega comprueba la credencial que abrió el vídeo. La consulta de cuenta, dispositivo, suscripción y permiso parental se reutiliza hasta 15 segundos (`GRANT_SECONDS`) y se descarta en cuanto la API cambia un permiso. Un vencimiento por fecha o un cambio hecho en SQLite desde otro proceso puede tardar ese plazo en aplicarse.
- Los límites de peticiones frecuentes (reproducción, precarga, sondeo del QR y canales favoritos) se cuentan en la memoria del proceso y se ponen a cero al reiniciar la API. Los de acceso, claves, PIN y altas se guardan también en SQLite. SQLite admite un solo escritor a la vez. No calcular un hash de clave ni esperar a la red dentro de una transacción, porque detiene a quien necesite escribir, incluido el inicio de un vídeo.
- El backend aprovecha una sola vez la lista obtenida al resolver el canal, durante menos de un segundo. La lista pasa por las mismas validaciones de origen y reescritura de segmentos. No se guarda en la sesión en disco.
- La unidad de la API configura `XSTREAM_DIRECT_LIVE=1`. El reproductor recibe la lista de segmentos en la primera URL. Para volver a la lista maestra intermedia se puede poner el valor a 0 y reiniciar la API. Las películas conservan sus pistas de audio.
- La conversión de películas da prioridad al segmento cero y después prepara los siguientes. Se mantienen resolución, códec de salida, calidad y perfiles de audio. En las muestras, cambiar al ajuste ultrafast aumentó los bytes del primer segmento entre 82 % y 125 %.
- El endpoint interno protegido `/api/metrics` registra latencias en milisegundos por fase, sin títulos, usuarios ni direcciones de medios. Revisar `live.signal`, `portal.routing`, `live.playlist`, `vod.start`, `vod.probe`, `vod.index`, `vod.first.download` y `vod.first.encode`. Los contadores se reinician con el proceso.

## Tamaño del catálogo

La base SQLite del VPS ocupa 198.246.400 bytes y el archivo de canales 1.226.478 bytes. Juntos son 199,47 MB decimales, sin contar diarios de SQLite, imágenes externas ni vídeo. La base fuente local ocupa 201.109.504 bytes y es otra representación del catálogo. Los recuentos de ambas coinciden.

| Contenido | Cantidad |
| --- | ---: |
| Películas generales | 32.877 |
| Películas restringidas | 382 |
| Series | 22.147 |
| Títulos únicos | 55.406 |
| Episodios indicados | 475.570 |
| Canales generales | 1.040 |
| Canales restringidos | 44 |

Se tomó `updateCount` y, cuando faltaba o era cero, `volumnCount`. Cinco series carecen de ambos recuentos positivos. No se verificó la reproducción de cada episodio. Los datos de las fichas no incluyen peso completo por vídeo.

Como estimación de orden de magnitud en 720p, 40 películas promediaron 1,160 GB y 17 episodios de 11 series promediaron 0,500 GB según los índices de medios. Extrapolar a 33.259 películas y 475.570 episodios da unos 276,6 TB decimales. Es una muestra pequeña de títulos solicitados, no aleatoria. No se debe usar como inventario para contratar capacidad. Excluye otros formatos, duplicados entre calidades y grabaciones de directo. La caché H.264 observada era de 5,82 GB. Para un total exacto hace falta un inventario de tamaños por archivo, episodio y variante, con identificadores que permitan evitar duplicados.

## Siguiente prueba recomendada

Medir desde la pulsación del mando hasta el primer fotograma visible, separando sesiones nuevas y ya preparadas, plataforma, calidad y reintentos. En Roku falta enviar la duración con el evento actual y en Android TV falta registrar el primer fotograma. Probar HEVC directo solo cuando el televisor confirme compatibilidad con el formato y las pistas. Conservar H.264 como alternativa y verificar idioma, sincronización, reanudación, PIN y revocación. Para los canales de mayor bitrate conviene comparar una variante inicial más ligera, si el proveedor la ofrece, con la actual. Una meta razonable para evaluar la mejora es el porcentaje de arranques en menos de tres segundos por plataforma.

## Medición tras HEVC directo y precarga inteligente (TV 0.7, rev. e8f80c2)

Con `hevc` directo (`/api/v1/media/{grant}/master.m3u8`), respaldo automático H.264 (`/hls_h264/{grant}.m3u8`), caché en RAM de segmentos raw/en vivo y pistas demuxadas (`v` y `a0..aN`), precarga inteligente (`/api/v1/preload`, `/api/v1/tv/preload`, `0401`/`0502`/`0201`), ajuste fast-start en HLS/ExoPlayer y telemetría `startup_ms` en `first_frame` (Roku `0.7` y Android TV `0.7`), se verificaron las siguientes métricas reales sobre el VPS desplegado (`ogcorps.com`, con cuenta/dispositivo temporales eliminados al cierre):

- **Backend interno (`/api/metrics`):** razón de acierto de caché `hitRatio = 0,92` (`69` aciertos, `6` fallos), `live.segment.hits = 34`, medianas `resolve = 627,4 ms`, `vod.start = 238,6 ms`, `vod.first.download = 53,6 ms`, `live.signal = 177,9 ms`, `live.prefetch = 93,4 ms`.
- **Flujo Roku 0.7 (cliente dispositivo TLS HTTPS directo al edge del VPS con decodificación real de primer fotograma FFmpeg):**
  - Canales en vivo (`H.264` 1280×720): `NICKELODEON HD` frío `2,48 s`; `24 HORAS HD` con `tv/preload` `1,83 s`; `3ABN LATINO HD` con `tv/preload` `1,59 s`.
  - Películas HEVC directas (`hevc`, `CODECS="hvc1.1.6.L93.B0,mp4a.40.2"`): sin precarga `1,81 s`; con vista `0401` `1,58 s`; con `tv/preload` `2,41 s`, `2,80 s` y `2,17 s` (5 de 5 bajo `3 s`).
- **Android TV 0.7 (`emulator-5554`, `OMX.google.hevc.decoder`, eventos reales `first_frame` en `state.sqlite` sobre `https://ogcorps.com` público):**
  - Película HEVC directa (`A Love Story`): `startup_ms = 2.816 ms` (`2,82 s`).
  - Canal en vivo (`live_cyx_DCCFFB2CC9211F50B`): `startup_ms = 2.959 ms` (`2,96 s`).
  - Nota física: el televisor Roku `192.168.0.20` (`40" Hisense Roku TV`) tiene habilitado el modo desarrollador (`401 Digest Auth` en el instalador web y `403` en ECP), por lo que requiere carga manual de `Xstream-Roku-0.7.zip` con la clave de desarrollador del propietario.
  - **Web y PWA (`https://ogcorps.com` en Chrome con MSE HEVC activo y Service Worker activo):**
    - Canales en vivo (`#/tv`): `NICKELODEON HD` `2,35 s` (`2.348 ms` `startupMs`), `24 HORAS HD` con precarga al pasar el cursor `1,81 s` (`1.812 ms`). Un canal con origen temporalmente caído (`UNIVERSAL REALITY HD`, `503`) conmutó automáticamente a su alternativa (`3,17 s` del intento alterno).
    - Películas HEVC directas (`720p · HEVC directo`): con precarga al abrir ficha `Breathing Room` `2,44 s` (`2.443 ms`) y `Baby's Day Out` `1,90 s` en prueba previa al último ajuste (`3,95 s` bajo congestión transatlántica puntual de `1,87 MB`); en ruta pública vía nodo VPN/Cloudflare `YUL` se observaron estrangulamientos externos de `34–582 KB/s` y cierres abruptos de red ajenos al servidor.

## Actualización de catálogo diario, pósters CDN y Android TV `0.7.1`

- **Ordenación por novedades y reparación de pósters:** Se añadió `backend/scripts/refresh_catalog.py` junto con `xstream-catalog-refresh.timer` (`systemd`, ejecución diaria con ventana aleatoria de 15 min) para fusionar novedades desde PortalCore (`v3/filterByContent` `76177`/`76178`), recalcular `updated_num` a partir de fechas reales (`updateTime`/`releaseTime`), normalizar los `246.155` enlaces `/public/images/...` del catálogo general (`55.095` títulos: `32.912` películas y `22.183` series), `adult_titles`, `live_channels.json` (`1.084` canales) y `apps/pwa/src/selection.json` hacia el espejo verificado `cftpbe.39114gi1.com`, y priorizar siempre títulos con póster resuelto tanto en la base SQLite (`updated_num = 0` si falta) como en `services/api/xstream/tv.py` (incluyendo la cuadrícula `0501` de Series por recientes).
- **Resolución anónima estable (`backend/app/resolver.py`):** Recorrido espaciado del pool de semillas anónimas y enfriamiento de 30 min para códigos `aaa100027` y `aaa100083`, logrando `16/16` resoluciones exitosas en `523–1.121 ms` sobre los estrenos más recientes.
- **Android TV `0.7.1` (`versionCode 8`):** Unifica peticiones de API, pósters (`Cache` en disco de 48 MiB) y reproducción HLS (`OkHttpDataSource.Factory` en Media3 1.6.1) sobre un cliente `OkHttpClient` con HTTP/2 compartido y activa la precarga al enfocar tarjetas (`0401` / `0502`).
  - Verificación visual en `emulator-5554`: `13/13` tarjetas con póster cargado en `Inicio`, `13/13` en `Películas`, `13/13` en `Series`, `7/7` en `Quizás te guste` y `7/7` logos en `TV en vivo`, mostrando estrenos de diciembre de 2026 sin tarjetas en blanco.
  - Arranques reales (`first_frame` `startup_ms` en `state.sqlite` con `OMX.google.hevc.decoder`): `2.028 ms`, `2.208 ms`, `2.331 ms` y `2.694 ms` en películas HEVC directas (`3.698 ms` en un título con descarga fría de segmento origen), y `1.788 ms` en canal en vivo (`NICKELODEON HD`).

## Miniaturas para TV y Roku `0.7.2`

Medido en un Hisense Roku TV de 720p: la aplicación dispone de 50 MB para texturas y cada arte de 1920 × 1080 ocupa 8 MB. Inicio descargaba 17,6 MB en 13 imágenes y 4 no llegaban a verse. En Series fallaban 10 de 13.

- **Roku:** `image()` fija `loadWidth` y `loadHeight` antes de `uri` en las imágenes remotas. La memoria depende de la tarjeta y no del original.
- **API:** `services/api/xstream/thumbs.py` guarda JPEG de 218, 336, 436, 672, 840 y 1280 px de ancho. `Screen.picture` usa la miniatura si el archivo existe. Si falta, entrega el original y la encarga a un hilo de fondo, de modo que ninguna pantalla espera.
- **Ruta pública:** `GET /api/v1/img/<versión>/<ancho>/<uuid>.jpg` solo lee del disco. No descarga nada ni acepta direcciones o medidas ajenas a la lista. Se sirve con `immutable`; para cambiar tamaños o calidad hay que subir `VERSION`.
- **Novedades:** `xstream-thumbs.service` se ejecuta con prioridad mínima al terminar el refresco diario. Prepara las portadas de cada sección, 1.500 títulos recientes con todas las medidas y 6.000 con carátula. El resto del catálogo se crea la primera vez que aparece en un televisor.
- **Disco:** `/var/lib/xstream-platform/thumbs`, con un límite de 2 GB (`XSTREAM_THUMBS_MAX_MB`). Al superarlo se borran las más antiguas.
- **Web:** la PWA pide estas mismas copias con `srcset` (218 y 436 para las carátulas; 672, 840 y 1280 para la primera imagen de la galería). Si falta una, el navegador recibe un 404 sin caché y carga el original. La medida de 436 es solo para la web: `Screen.picture` sigue eligiendo 218 para las tarjetas de TV.
- **Alcance:** Roku y Android TV, incluidas las versiones ya instaladas, y la PWA. Los logos de canales siguen con el original.

Instalación: copia `services/api/xstream`, `deploy/xstream-thumbs.service` y `deploy/xstream-catalog-refresh.service`, ejecuta `systemctl daemon-reload`, reinicia `xstream-platform-api-v04` e inicia `xstream-thumbs` una vez. Para revertir, restaura `tv.py` y `main.py`; las miniaturas pueden quedarse en el disco.
