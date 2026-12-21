# Matriz de dispositivos — AfterBio

**Estado:** perfiles semilla ampliados; inventario de todas las generaciones todavía en curso. No representa una validación completa de todos los modelos.
**Fuentes consultadas:** especificaciones oficiales y perfiles web externos, 25-11-2026.
**Propósito:** mantener un catálogo verificable de equipos y planear pruebas de diseño adaptable. No define breakpoints CSS por nombre de modelo.

Guía visual y reglas: [Design.md](Design.md). Checklist por pantalla: [UI-REDESIGN-CHECKLIST.md](UI-REDESIGN-CHECKLIST.md). Catálogos: [Apple](DEVICE-MATRIX-APPLE.md) · [Samsung](DEVICE-MATRIX-SAMSUNG.md) · [Xiaomi/Redmi/POCO](DEVICE-MATRIX-XIAOMI.md).

## Cómo leer la matriz

- **Resolución física** se registra en orientación vertical como ancho × alto; no equivale al viewport CSS del navegador.
- **Viewport CSS y DPR de referencia** pueden consultarse en perfiles web por modelo; en Android no suelen publicarse en fichas oficiales. Se anotan como referencia externa, no como medición propia.
- **Viewport observado, área segura y teclado** se registran además desde el dispositivo/emulador y navegador usados en la prueba. Navegador, barras, zoom/tamaño del sistema, orientación y estado plegado pueden cambiar el área disponible.
- Para la captura del navegador, anotar el ancho/alto del viewport de layout (`innerWidth` × `innerHeight`) y `devicePixelRatio`; registrar aparte el viewport visual/teclado cuando afecte al flujo.
- **No listado** significa que la base consultada no ofrece el dato; **pendiente de medición** significa que no existe observación local. Ninguno prueba compatibilidad.
- Una fila puede representar un modelo específico o una familia de perfil similar, pero solo se agrupan modelos tras comprobar viewport, DPR, sistema/navegador y comportamiento.

## Perfiles de referencia con fuente enlazada

| Fabricante / modelo | Año | Resolución física | Viewport CSS | DPR | Estado / observación | Fuentes |
|---|---:|---:|---|---|---|---|
| Apple iPhone 6 | 2014 | 750 × 1334 | 375 × 667 | 2 | Perfil web externo; Apple también publica puntos lógicos para modelos antiguos | [Apple Support](https://support.apple.com/en-ie/111954), [perfil](https://www.webmobilefirst.com/en/devices/apple-iphone-6/) |
| Apple iPhone 18 Pro Max | 2026 | 1320 × 2868 | 440 × 956 | 3 | Perfil web externo; validar Safari real y orientación horizontal | [Apple Support](https://support.apple.com/es-la/148591), [base de perfiles](https://www.webmobilefirst.com/devices/brands/apple/) |
| Apple iPad (A16) | 2025 | 1640 × 2360 | 820 × 1180 | 2 | Perfil web externo; probar vertical, horizontal y multitarea/ventana | [Apple Support](https://support.apple.com/en-us/122240), [base de perfiles](https://www.webmobilefirst.com/devices/brands/apple/) |
| Samsung Galaxy S26 | 2026 | 1080 × 2340 | No listado | No listado | No extrapolar el perfil del S26 Ultra; medir este modelo/variante | [Samsung Newsroom](https://news.samsung.com/us/samsung-unveils-galaxy-s26-series-most-intuitive-galaxy-ai-phone-yet/), [base Samsung](https://www.webmobilefirst.com/devices/brands/samsung/) |
| Samsung Galaxy Tab S10 FE | 2025 | 1440 × 2304 | Pendiente de medición | Pendiente | Tablet Android; falta confirmar perfiles de ventana y navegador | [Samsung Business Report](https://images.samsung.com/is/content/samsung/assets/global/ir/docs/2026_1Q_Interim_Report.pdf) |
| Xiaomi REDMI Note 17 | 2026 | 1080 × 2396 | 393 × 871 | 2.75 | Perfil externo; validar región/modelo y navegador | [Xiaomi Specs](https://www.mi.com/global/product/redmi-note-17/specs/), [base Xiaomi](https://www.webmobilefirst.com/devices/brands/xiaomi/) |

## Cobertura por completar

| Familia | Alcance requerido | Qué falta registrar |
|---|---|---|
| Apple iPhone | iPhone 6 hasta la generación vigente, incluyendo tamaños Plus, Pro y Pro Max | Comparar todas las variantes restantes con catálogo Apple; Safari real y variantes de escala/ventana |
| Apple iPad | Modelos mini, estándar, Air y Pro; tamaños y generaciones disponibles | Modelos/generaciones faltantes; modos de ventana/multitarea, orientaciones y viewport observado |
| Samsung Galaxy | Modelos comercializados desde aproximadamente 2015 hasta los vigentes; series S, Note, A, J y plegables según disponibilidad | Los perfiles de terceros cubren 2015–2026 parcialmente; faltan muchos SKU/tablets, contraste OEM y pruebas de plegables cerrados/abiertos |
| Xiaomi / Redmi / POCO | Modelos desde Redmi 6A (interpretación probable de “Redmi A6”) hasta los vigentes, incluidos submodelos y variantes regionales | Perfiles externos disponibles desde 2019, pero no cubren Redmi 6A ni años intermedios; faltan generaciones y variantes |

El catálogo de terceros cubre perfiles representativos, no todos los modelos vendidos por región. Apple iPhone 6–18 tiene una lista más amplia; Samsung y Xiaomi/Redmi/POCO siguen parciales, y Redmi 6A, tablets Android y variantes regionales tienen huecos. Completar fichas de modelo y resolución física con la fuente OEM; evitar duplicar filas solo por almacenamiento o color.

## Disponibilidad de medición local

- Comprobado el 25-11-2026: ADB está instalado, pero no había teléfono Android conectado y el comando de Android Emulator no estaba disponible en PATH.
- Sí existen perfiles de internet. Apple publica resolución nativa, puntos UIKit y escalas para los modelos incluidos en su tabla oficial; una base externa aporta perfiles CSS/DPR por modelo Apple, Samsung y Xiaomi. Android explica viewport y densidad, pero no ofrece una tabla oficial universal para cada modelo.
- Los perfiles web permiten preparar cobertura y pruebas emuladas, pero no equivalen a una medición local del navegador. No se ha medido Safari/iOS en este equipo.
- La resolución física se puede documentar desde especificaciones oficiales; el viewport se registra en el navegador/dispositivo de prueba, junto con orientación, zoom/tamaño de pantalla del sistema y versión del navegador.

## Registro de pruebas visuales

Añadir una fila por combinación probada de modelo/variante, sistema y navegador. Una prueba en emulador se identifica como tal y no se presenta como prueba en hardware físico.

| Fecha | Modelo / variante | Hardware o emulador | Sistema / navegador | Viewport CSS (ancho × alto) | DPR | Orientación / ventana | Área segura | Flujo / pantalla | Resultado / incidencia |
|---|---|---|---|---|---:|---|---|---|---|
| — | — | — | — | — | — | — | — | Aún no hay pruebas registradas | — |

## Reglas para elegir cobertura de pruebas

1. Cubrir los modelos extremos y cada perfil de viewport/DPR distinto; incluir equipos de gama baja/media/alta, tablets y plegables cuando estén en el alcance de la pantalla modificada.
2. Revisar tamaños intermedios con diseño fluido y pruebas de viewport, no solo tres anchos elegidos. Un modelo físico concreto no justifica por sí mismo un breakpoint.
3. Registrar orientación, zoom, texto grande, áreas seguras y teclado en flujos afectados. Para entradas, verificar el comportamiento de zoom de Safari/iOS y Chrome/Android.
4. Crear una excepción CSS por modelo solo tras reproducir un defecto específico y documentar el modelo, navegador, viewport, causa y solución comprobada.
5. Actualizar fuentes y modelos vigentes al inicio de una nueva ronda de diseño; no reemplazar medidas observadas por cifras estimadas.

## Fuentes oficiales de catálogo

- [Apple — identificar modelos de iPhone](https://support.apple.com/en-us/108044)
- [Apple — comparar iPhone](https://www.apple.com/iphone/compare/)
- [Apple — comparar iPad](https://www.apple.com/ipad/compare/)
- [Samsung — catálogo de móviles](https://www.samsung.com/global/mobile/)
- [Xiaomi — catálogo global](https://www.mi.com/global/product-list/)


## Fuentes de viewport y densidad

- [Apple Developer — resolución nativa, puntos UIKit y escalas](https://developer.apple.com/library/archive/documentation/DeviceInformation/Reference/iOSDeviceCompatibility/Displays/Displays.html)
- [Android Developers — WebView, CSS px y viewport](https://developer.android.com/develop/ui/views/layout/webapps/targeting)
- [Android Developers — DisplayMetrics y densidad](https://developer.android.com/reference/android/util/DisplayMetrics.html)
- Base externa Mobile FIRST: [Apple](https://www.webmobilefirst.com/devices/brands/apple/), [Samsung](https://www.webmobilefirst.com/devices/brands/samsung/) y [Xiaomi](https://www.webmobilefirst.com/devices/brands/xiaomi/). Cobertura parcial; revisar discrepancias y fecha antes de usar cada perfil.
