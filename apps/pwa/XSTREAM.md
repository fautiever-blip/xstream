# Xstream · Especificación de marca y producto

Versión 1.2 · Español · PWA móvil y escritorio

## Ejecutar y verificar

Se utilizó Node 22.24 con npm. El proyecto incluye TypeScript, React, Vite y hls.js.

```powershell
npm ci
npm run dev
npm run build
npm run preview -- --port 4173
```

La vista de desarrollo se sirve en [localhost:5173](http://localhost:5173/). La [vista de producción](http://localhost:4173/) incorpora el service worker. Ejecuta cada servidor en su propia terminal. En otra terminal, `npm test` verifica los recursos de marca y la selección editorial. Con la vista previa activa, `npm test -- http://localhost:4173` comprueba además las respuestas HTTP de todos los archivos incluidos en la caché.

En desarrollo y vista previa, Vite dirige `/api/`, `/hls_h264/` y `/seg_h264/` al servidor local de [API_SPEC.md](API_SPEC.md). Para cambiar el destino usa `$env:XSTREAM_PROXY='http://127.0.0.1:8077'` antes de arrancar Vite. La variable de compilación opcional `VITE_API_BASE` permite usar directamente otro origen HTTPS que admita CORS para JSON, listas y segmentos. El valor por defecto es el mismo origen de la aplicación.

Para publicar, servir la compilación de `dist` en la raíz de un dominio HTTPS y configurar un proxy autenticado para esas rutas. Permitir POST y GET, conservar el tipo de medio, las cabeceras Range y un tiempo de espera de al menos 95 s. La API local carece de autenticación. Mantener privado el puerto 8077 y excluir de registros y cachés las respuestas de sesión. El perfil local de Xstream no protege el servidor.

## Dirección de marca

Xstream se escribe con X mayúscula y el resto en minúsculas. El símbolo son dos cortes diagonales con un cruce abierto. La franja inclinada de las cabeceras de colección repite el ángulo. Usar un tono directo y cercano, con verbos breves para las acciones. Los nombres de títulos, el reparto y las opciones de reproducción tienen prioridad sobre los mensajes promocionales.

- [Símbolo](public/symbol.svg) con caja 56 × 48. Reservar un cuarto de su altura por lado. Mínimo de 20 px en la interfaz y 16 px en favicon.
- [Logotipo sobre negro](public/logo.svg) y [versión para fondo claro](public/logo-light.svg) con trazados editables. Mantener proporción, sin sombras ni contornos. Mínimo recomendado de 108 px. La cabecera y el pie usan este mismo archivo. Su texto es Outfit 720 con espaciado de −0,055 em convertido en trazados, de modo que el navegador no descarga esa fuente.
- Iconos de instalación de 192 y 512 px con margen para máscaras y PNG de 180 px para iOS. El avatar es una ilustración SVG propia con cuatro colores.
- La [guía visual](http://localhost:5173/#/marca) permite descargar los tres archivos de marca y elegir una de las variantes de cada icono. La galería agrupa 109 motivos de navegación, TV, reproducción, descubrimiento, dispositivos, identidad, pagos, soporte y estados. Se ofrecen 327 SVG en `public/icons/{duo,solid,depth}`. La variante de relieve simula volumen mediante una segunda silueta vectorial desplazada. No contiene geometría 3D interactiva.
- El sprite de interfaz se genera con `npm run icons` sobre Phosphor, con opacidad secundaria de 45 %. Los controles de dirección, cierre, suma, confirmación, éxito y error tienen trazos específicos en `src/ui.tsx`. La X del cargador se dibuja por tramos. El logotipo vectorizado se regenera mediante `python scripts/wordmark.py` con fontTools y Brotli.
- Licencias incluidas para [Phosphor](public/PHOSPHOR-LICENSE.txt), [Outfit](public/outfit-LICENSE.txt), [Sora](public/sora-LICENSE.txt) y [DM Sans](public/dm-sans-LICENSE.txt). Las ilustraciones de cine conservan sus derechos originales. La selección local usa fichas y fotogramas de Xuper, carátulas de Xuper, TMDB y MetaHub y [arte de portada de Dune](https://www.zastavki.com/pictures/originals/2023/Movies_Character_Paul_Atreides_new_film_Dune__Part_Two_166542_.jpg). Confirmar permisos de distribución de carteles, imágenes y contenido antes de la publicación comercial.

## Paleta y contraste

Ratios calculados con luminancia relativa sRGB sobre los colores planos indicados. El objetivo de texto normal es 4,5 a 1. Para la interfaz sobre fotografía se aplican máscaras negras de lectura a la izquierda y en los extremos, con la intensidad ajustada por encuadre. Revisar cada nueva toma antes de sustituir la portada.

| Rol | Valor | Combinación de lectura | Contraste |
| --- | --- | --- | --- |
| Fondo | #09090B | Texto #FAFAFC | 19,09 a 1 |
| Superficie | #19191E | Texto #FAFAFC | 16,80 a 1 |
| Texto de apoyo | #B6B6C1 | Sobre superficie | 8,71 a 1 |
| Vino | #93052B | Blanco sobre vino | 9,14 a 1 |
| Acción | #D60836 | Blanco sobre botón | 5,32 a 1 |
| Acento | #FF365D | Sobre superficie | 4,95 a 1 |
| Positivo | #51DDA7 | Sobre superficie | 10,22 a 1 |
| Negativo | #FF7485 | Sobre superficie | 6,75 a 1 |
| Advertencia | #FFCA62 | Sobre superficie | 11,57 a 1 |
| Información | #7ABEFF | Sobre superficie | 8,87 a 1 |

Usar el vino para masas oscuras y selección, el rojo para la acción principal y el acento para texto activo en oscuro. Acompañar cada estado con icono y mensaje. La estrella de puntuación es dorada. Enfocar controles con línea blanca interior de 2 px. El aviso de éxito aparece en una región de estado y los fallos de catálogo en una alerta.

## Escala y distribución

Las medidas son píxeles CSS. Las referencias son [VIEWPORTS](divice/VIEWPORTS.md) y [la matriz Apple](divice/DEVICE-MATRIX-APPLE.md). Las resoluciones físicas sirven para elegir recursos, no para el ancho de las columnas. Las áreas de seguridad se leen de `env(safe-area-inset-*)`. Probar horizontal y vertical al añadir dispositivos.

| Ancho | Referencia | Pósteres por fila en cuadrícula | Pósteres en carrusel | Separación |
| --- | --- | --- | --- | --- |
| 320–479 | SE 320 × 568 y 375 × 667, mini 360 × 780, iPhone 390 × 844 y 428 × 926 | 2 | 2,38 | 12 |
| 480–767 | Móvil horizontal compacto | 3 | 3,45 | 14 |
| 768–1023 | iPad mini 768, Air 820 y Pro 834 | 4 | 4 | 16 |
| 1024–1199 | Tableta horizontal y portátil | 5 | 5 | 16 |
| 1200–1535 | Escritorio 1280 | 6 | 6 | 16–21 |
| 1536 o más | Pantalla grande | 6 | 6 | Hasta 26 |

- Contenedor centrado con 5 % lateral y máximo de 1680. La anchura de cada columna es el espacio disponible menos los huecos, dividido por el número de columnas. El carrusel móvil deja entrever la siguiente portada.
- Cabecera fija de 60 en móvil, 72 en tableta y 76–104 en escritorio más el área segura superior. Bajo 1024, barra inferior de 66 más el margen del indicador de inicio. La barra inferior deja espacio al pie y al aviso flotante.
- Sora variable para titulares. H1 de 32–56 con peso 650, H2 de 22–34 con peso 600. DM Sans variable en cuerpo, datos y botones. Cuerpo de 13–20 según bloque, altura de línea de 1,55 a 1,72. Entradas móviles de 16. Botones de 48 a 54 de alto con iconos de 22. Área mínima de 44 × 44 para acciones móviles principales.
- Portada de 505–624 de alto en móvil con 69 svh como objetivo y fotografía en el 80 % superior. Desde 1024, altura de 42,5 vw limitada a 520–830. Composición lateral, encuadre individual para evitar los títulos impresos en cada banner y título de Dune entre 290 y 526 en pantallas amplias. El carrusel avanza por gesto de 55 px, puntos o flechas. Se mantiene estable mientras se lee.
- Carátulas en proporción 262 × 370 con radio 6, nombre en una línea y datos secundarios debajo. Filas separadas 32 en móvil y 42 en tableta y escritorio. Entrada de 280 ms y zoom de 1,055 en puntero. Tarjeta completa para abrir la ficha. El acceso rápido a Mi lista aparece con puntero o teclado.
- Las páginas interiores dejan 24–38 tras la cabecera. Filtros en dos columnas móviles y una línea desde 1024. Campo de 48 mínimo. Cuadrícula con 24 de separación vertical.
- Las fichas con imagen horizontal usan una galería 16:9. Las series o películas sin foto horizontal usan un cartel de 55 vw y máximo 260 en móvil. A partir de 768, cartel de hasta 370 y ficha lateral. Vídeo 16:9 con límite de 70 svh. Las pistas se presentan debajo del vídeo. Episodios en botones de 74 mínimo dentro de una zona de hasta 260 de alto.
- Modal nativo centrado, máximo 460 de ancho, 92 vw y 85 dvh, radio cero, fondo oscurecido, borde superior de 3, relleno de 20–26. Cierre por Escape, clic exterior o X. Confirmación separada para borrar historial.
- Toast rectangular a 18 del borde o de la navegación inferior. Máximo 94 vw. Texto de 14, icono de 22 y cierre de 44. Entrada de 200 ms y retirada a los 2900 ms. El mensaje más reciente reemplaza al anterior.

## Pantallas y datos

| Ruta | Comportamiento |
| --- | --- |
| `#/` | Tres destacados manuales, tendencias, series y acceso a TV. Seguir viendo solo aparece con progreso local. |
| `#/catalogo` | Selección editorial inicial y páginas de Xuper sin duplicar identificadores. Recientes, puntuación y nombre consultan el orden del servidor. |
| `#/buscar` | Enfoque del buscador, pausa de 320 ms y cancelación de solicitudes anteriores. La URL conserva la consulta, el tipo, género, mínimo y orden. |
| `#/coleccion/:nombre` | Selecciones editoriales acotadas y filtrables. Las tendencias son una selección manual, sin analítica en tiempo real. |
| `#/tv` | GET /api/live hasta 5000 canales en una sola respuesta, búsqueda local y lotes de 36. Favoritos, filtro de disponibilidad y canales con señal al principio de la guía. |
| `#/tv/:channelCode` | Reproductor HLS para canales disponibles, cambio de señal, calidad y vuelta al directo. |
| `#/titulo/:id` | GET /api/vod/{id}, sinopsis, dirección, reparto, géneros, episodios publicados y nueve recomendaciones por afinidad. Se ocultan campos vacíos. |
| `#/ver/:id/:episodio` | POST /api/play/{id}, HLS H.264 nativo o hls.js bajo demanda. HD predeterminado, Full HD opcional para películas y 720p para elegir episodios. |
| `#/lista` | Títulos guardados con búsqueda, filtros y orden local. |
| `#/cuenta` | Nombre, avatar, calidad, idioma preferido, subtítulos e historial del dispositivo. El servidor de referencia no ofrece autenticación de usuarios ni cobros. |
| `#/marca` | Guía de color, tipografías, logotipos e iconografía descargable. |

### Perfiles, ayuda y navegación

La apertura de la aplicación en Inicio muestra el selector de perfiles. Los enlaces directos conservan su destino. El avatar abre `#/perfiles` y desde allí se llega a `#/ayuda`. Los nombres, avatares, géneros e idiomas se guardan en el navegador. La lista, el historial y la suscripción siguen asociados a la cuenta.

La bienvenida de tres pasos se muestra tras el registro en `#/bienvenida/registro`. El registro en `#/registro` confirma el correo con un código antes de crear la cuenta. `#/recuperar` cambia la contraseña con otro código, o con el enlace que da el panel. `#/seguridad` reúne el correo, la contraseña, la verificación en dos pasos y las sesiones abiertas. En Ayuda se pueden recorrer el diagnóstico, las dos variantes de actualización, el mantenimiento y el límite de pantallas. Los avisos son vistas previas. Los reportes de títulos y canales, los envíos a soporte, la recuperación y las desconexiones por límite de pantallas se simulan en el dispositivo.

← y → cambian directamente entre secciones de la barra de navegación. La guía amplía los resultados al desplazarse y ↑ o ↓ pasan del primer canal al último y viceversa. Durante la reproducción en vivo, ↑ cambia al siguiente y ↓ al anterior. Esc o Atrás regresan a la guía sin apilar los cambios de canal.

### Imágenes de películas

La selección de 47 títulos utiliza identificadores del servidor local y copias de respaldo en `public/art`. Los textos editoriales de `src/catalog.ts` completan sinopsis vacías. La galería y las tarjetas comparten las reglas de [artwork.ts](src/artwork.ts) para `posterList`.

| fileType | Resolución habitual | Uso en Xstream |
| --- | --- | --- |
| `icon` | 262 × 370 | Carátula vertical en catálogo, búsqueda, colecciones, recomendaciones, Mi lista y Seguir viendo. La carga es diferida. |
| `poster` | 1920 × 1080 | Banner de portada y cartel horizontal en la galería. |
| `stage` | 1920 × 1080 | Escenas en la ficha de película y alternativa a un banner ausente. Cada URL distinta ocupa una posición. |

Las carátulas y la primera imagen de la galería se piden con `srcset` en las medidas JPEG que guarda la API: 218 y 436 de ancho para las carátulas, y 672, 840 y 1280 para la imagen horizontal. El navegador elige según el hueco y la densidad de la pantalla. Si la API aún no tiene la copia de un título, se carga el original. El reproductor de películas usa como cartel la última imagen que se ha visto del título, que ya está descargada. Si se entra directamente, pide la copia de 1280 de la primera escena, y si no existe se queda sin cartel para no retrasar el vídeo. Los anchos de [artwork.ts](src/artwork.ts) deben existir en `services/api/xstream/thumbs.py`, y `npm test` lo comprueba.

Se utiliza el tipo de archivo porque el campo `size` del servidor puede indicar 100 × 100 para un fotograma horizontal. Las tarjetas evitan descargar fondos HD. Si el servidor de carátulas falla, se intenta la copia local de la selección editorial, después el logo si existe y finalmente el nombre con el símbolo de Xstream. La galería omite fotos fallidas y se sustituye por la carátula si se agotan las opciones.

La ficha muestra primero las escenas y al final el banner. Solo se solicita la imagen activa. La vista 16:9 se puede ampliar para ver el encuadre completo, cambiar con las flechas, deslizar 50 px en horizontal y cerrar con Escape o la X. Los controles tienen una superficie de 44 × 44 y se sitúan a 12 px del borde en móvil y a 18 px desde 768 de ancho. A partir de 1024 la imagen queda a la derecha de la ficha, igual que el vídeo.

Las 33 películas de la selección inicial tienen 33 carátulas, 33 banners y 111 referencias a escenas. `npm run artwork` actualiza esas referencias desde la API de Xuper y convierte los tres banners de inicio a WebP para la caché de instalación. El comando requiere que estén disponibles el servidor de catálogo y los tres banners. Solo se guardan referencias HTTPS públicas sin parámetros de sesión. Las demás películas se resuelven en tiempo de navegación con los datos del catálogo y de cada ficha.

GET /api/vod envía q, type, sort, limit y offset. Las páginas normales solicitan 36 fichas. Género y nota se filtran en cliente por lotes de 120 y se informa del alcance de los resultados. Cargar más amplía la búsqueda. Los cambios de consulta cancelan la petición anterior. Los datos de las colecciones locales pueden diferir de la disponibilidad actual del servidor.

El reproductor ofrece los controles nativos del dispositivo y las pistas que comunica el manifiesto HLS. No se generan traducciones. Para series se solicita una sesión nueva al seleccionar episodio dado que el servidor reutiliza el identificador del título. Se limita la lista a 2000 botones por seguridad ante metadatos inflados. El progreso se actualiza aproximadamente cada seis segundos y al pausar o salir. Al llegar a los últimos cinco segundos se retira el título de Seguir viendo.

## Reproductor y desplegables

Desde 1024 px el reproductor comparte fila con la información. La ficha va a la izquierda con un 31,5 % del ancho y mínimo de 300 px. El espacio intermedio varía de 28 a 64 px. El vídeo ocupa el resto a la derecha con las opciones debajo. En móvil y tabletas de menos de 1024 px se muestra primero el vídeo, luego los controles y finalmente la ficha. Los episodios y sugerencias conservan el ancho completo.

Los filtros, las preferencias de cuenta, la galería y los reproductores usan `src/Select.tsx`. Botón de 46–50 px, opciones de 44 px, lista de hasta 320 px y mínimo de 210 px de ancho cuando el espacio disponible lo permite. La lista se abre encima o debajo según la posición del control y reserva la barra inferior en móvil. El foco permanece en el botón. Flechas, Inicio, Fin, búsqueda al escribir, Enter y espacio permiten elegir una opción. Escape, Tab o un clic exterior cierran el menú. Los campos con una sola opción se muestran inactivos. Los controles de vídeo propios de cada sistema, como los de pantalla completa, se mantienen.

## Integración de televisión en vivo

La web y la PWA comparten la guía y el reproductor en `#/tv`. La guía `GET /api/live?limit=5000` entrega de una vez todos los canales con su `channelKey` y excluye los restringidos. El servidor la guarda ya comprimida y la renueva cuando tiene más de un minuto. Al elegir un canal, [el reproductor](src/LivePlayer.tsx) solicita `POST /api/v1/tv/playback/live/{channelKey}` con la cookie de sesión de la cuenta. El servidor exige un plan activo y entrega una URL HLS temporal del mismo origen. Las listas y los segmentos se validan en cada petición y dejan de funcionar al cerrar sesión. El servicio de caché de la PWA no guarda estas rutas.

[El adaptador](src/live.ts) da prioridad a la reproducción autenticada. El archivo público [live-sources.json](public/live-sources.json) se distribuye vacío. No incluir en él credenciales, licencias ni enlaces firmados. La etiqueta En vivo identifica un canal que se puede solicitar. La disponibilidad depende de la emisora. El reproductor comprueba la señal al abrir el canal y permite reintentar si la conexión falla. Los canales que el proveedor no emite llegan con `off`: salen al final con Sin señal, los botones de cambiar de canal los saltan y abrir uno contesta enseguida, sin reintentos. Safari utiliza HLS nativo cuando está disponible y gestiona la calidad automáticamente. En navegadores de escritorio compatibles se usa hls.js con adaptación automática y selección de las resoluciones presentes en el manifiesto. El servidor de origen debe admitir CORS para el manifiesto, las listas secundarias y los segmentos. El botón Volver al directo se activa al pausar o acumular más de 12 segundos de retraso. El directo no se escribe en el historial de películas.

## PWA y estados de interfaz

El documento exterior permanece inmóvil, el contenido se desplaza dentro de main y las filas tienen desplazamiento horizontal propio. Se desactiva la selección general, el arrastre, el menú de pulsación prolongada en enlaces y la propagación del rebote donde el navegador lo permite. Los campos de edición admiten selección. La referencia de viewports solicita limitar el zoom, una restricción que puede afectar a personas con baja visión y que algunos navegadores ignoran. Las animaciones se desactivan con prefers-reduced-motion.

La instalación en iPhone se realiza desde Compartir y Añadir a pantalla de inicio en Safari sobre HTTPS. El modo standalone usa el manifiesto, iconos de máscara, color de tema y ajuste de pantalla al área segura. La caché versionada se genera durante la compilación con una lista cerrada de HTML, JS, CSS, fuentes y arte local. El motor de vídeo y las letras del latín extendido se guardan la primera vez que se usan. No incluye llamadas API, vídeos, segmentos, descargas individuales de iconos ni imágenes remotas. El historial, los canales favoritos, la lista y preferencias residen en localStorage con prefijo xs.1. No se sincronizan entre dispositivos.

| Caso | Respuesta visible y recuperación |
| --- | --- |
| Solicitud en curso | Doce tarjetas de carga o X animada en la ficha y el reproductor. |
| Sin resultados | Orientación para cambiar criterios y limpiar filtros. Si quedan páginas, opción de cargar más. |
| Error de red o tiempo agotado | Mensaje de conexión y reintento. Se conservan los elementos visibles o la selección local si procede. Espera de catálogo de 14 s. |
| Copia guardada sin actualizar | Inicio, catálogo, guía de TV y ficha muestran lo último cargado con un aviso. Reintentar espera al servidor y conserva la copia si vuelve a fallar. |
| Progreso sin guardar | Un solo aviso al segundo envío fallido seguido. No se repite hasta que el progreso vuelva a guardarse. |
| 404 | Disponibilidad del título y reintento. Los carteles tienen sustitución independiente. |
| 500 al reproducir | Aviso de sesión fallida y acción para renovar. El cambio a 720p está disponible cuando falla Full HD. |
| 502 o error HLS fatal | Aviso de señal interrumpida y reintento con force=1. El cliente no muestra direcciones firmadas ni errores internos. |
| Full HD | Aviso de preparación de hasta 70 s. La petición se cancela a los 95 s. Depende del emulador de Xuper. |
| Audio único o sin subtítulos | Selector inactivo y etiqueta de disponibilidad. |
| Almacenamiento o instalación de caché fallidos | Aviso temporal. La navegación en línea puede continuar. |

## Validación

Se probaron en navegador los viewports CSS de 390 y 1280, la búsqueda de Dune por tipo, la consulta de canales, navegación, guardado, persistencia, eliminación, aviso, confirmación, estados vacíos y reproducción HLS a 720p. La matriz de tamaños anterior es una guía de diseño. Quedan por validar en hardware físico la instalación en iOS, el reproductor nativo de Safari, los gestos del sistema y el comportamiento con recortes de pantalla reales. En las pruebas locales se verificó vídeo de Canal Once a 1080p y adaptación de DW hasta 720p, además de cambio de canal, menú de calidad y navegación por teclado. La opción de 1080p para películas depende del emulador y no se utilizó en esta prueba.
