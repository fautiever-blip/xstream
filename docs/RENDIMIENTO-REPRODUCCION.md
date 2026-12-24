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

- La API empieza a preparar la lista de directo o a detectar las pistas de TV tras autorizar la reproducción. Se admiten hasta 12 preparaciones simultáneas. Cada entrega vuelve a verificar cuenta, dispositivo, suscripción y permiso parental cuando corresponde.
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
