# Xstream · Administración

El panel se sirve desde `/admin/`. Los fragmentos de URL abren cada sección después de validar la clave. El buscador se abre con Ctrl K o ⌘ K. Escape cierra el buscador, el menú móvil o el diálogo activo.

## Alcance de la interfaz

Inicio, Analytics, Usuarios, Dispositivos, Catálogo, Películas, Series y Animados mantienen sus consultas y operaciones originales tras el acceso con clave. Registro de cambios (`#cambios`) muestra quién cambió qué, con los valores anteriores y nuevos, y no aparece en la demostración. Soporte (`#soporte`) recoge los reportes y comentarios de la web y las teles, y la respuesta le llega al cliente en sus avisos. Calidad de vídeo (`#calidad`) mide lo que tardó en verse cada reproducción y qué títulos fallaron y de quién fue el fallo, en las teles y en la web, en 24 horas, 7 o 30 días, y lista los canales que el proveedor no emite ahora. En Usuarios, cada cuenta con acceso a la web enseña su correo y permite crear un enlace de recuperación. Sesiones en vivo (`#sesiones`) enseña quién ha pedido vídeo en el último minuto y las sesiones abiertas de la web, que se pueden cerrar. En la demostración esas tres rutas conservan sus datos ficticios. Desde la pantalla de acceso, «Explorar panel de demostración» abre `/admin/?demo#inicio` con las 54 rutas y sus datos ficticios. El modo de demostración no requiere credenciales, no inicia la sincronización y no utiliza la API. Las fichas, formularios y aprobaciones de las tablas mantienen cambios en memoria al navegar. Recargar reinicia la demostración. Los controles de los resúmenes originales conservan su comportamiento de vista previa.

El menú de perfil permite recorrer 13 roles de ejemplo, cambiar la zona horaria de nuevos registros, alternar el idioma de navegación o mostrar el aviso de Producción. Los permisos, las aprobaciones y el enmascaramiento son simulaciones de interfaz. El contenido y los formularios se presentan en español.

El botón de verificación 2FA en el acceso muestra un diálogo independiente de la autenticación. La verificación de ejemplo nunca inicia una sesión. Los archivos de vídeo que se seleccionan solo se representan en la interfaz. El PIN, DRM, los cobros, la emisión, los permisos, las licencias, las actualizaciones, las campañas y la privacidad del servicio permanecen intactos.

## Identidad y tamaños

- El logotipo horizontal conserva su proporción. Mide 145 px en el acceso, 133 px en la barra lateral y 108 px en la cabecera móvil. Los títulos usan Sora y los controles y datos usan DM Sans con cifras tabulares.
- Fondo #09090B, superficie #19191E, segundo nivel #2B2B32 y selección #370E1B. Se usan #D60836 para las acciones y #FF365D para el progreso y el estado seleccionado. El texto principal es #FAFAFC y el auxiliar #B6B6C1.
- El sprite de Xstream usa Phosphor en variantes duo, solid y depth. Los iconos de navegación miden 21 px y las ilustraciones de estado 46 px. Los estados conservan su texto además del color.
- A 1280 px la barra lateral ocupa 248 px. El área útil crece hasta 1740 px con separación de 16 a 26 px. Hasta 900 px se abre un menú superpuesto. A 390 px se usan márgenes de 16 px. Las tablas y la guía conservan desplazamiento horizontal independiente.
- Las imágenes de muestra proceden del kit de Xstream. Las tarjetas verticales usan 2∶3, los banners 16∶9 y las sesiones 2,25∶1. El panel conserva su propia copia de los recursos gráficos para que el despliegue sea independiente de las aplicaciones.

## Mapa de pantallas

| Ruta | Composición e interacciones |
| --- | --- |
| Acceso y #equipo | Acceso dividido 45/55, verificación de ejemplo, miembros, matriz de permisos y registro cronológico |
| #cliente | Ficha lateral, plan y tarjeta. Pestañas de sesiones, pagos, equipos e historial |
| #planes | Tres planes comparables, precio mensual en USD, calidad, simultaneidad y prueba |
| #pagos | Resumen, facturas, reintentos, devolución y cupones |
| #sesiones | Fotogramas con progreso y tiempo. Confirmación de corte simulado |
| #soporte | Bandeja y conversación en dos columnas, comentarios de ejemplo desde TV y web |
| #editor | Póster al 27 %, ficha, temporadas, episodios, imágenes, tráiler e idiomas |
| #subida | Archivo maestro, formatos de salida, audio, subtítulos, DRM y cola |
| #licencias | Titular, territorios, vigencia, aviso y retirada programada de ejemplo |
| #portada | Banner, miniaturas, orden de filas, audiencia y fechas |
| #canales | Parrilla horaria UTC y edición de señal, guía y programa |
| #edades | Edad máxima, opciones de PIN y vista previa filtrada de carátulas |
| #negocio | Ingreso recurrente, altas, bajas, conversión y desglose por plan |
| #calidad | Arranque, errores y cortes, separados por dispositivo o país |
| #campanas | Segmentación, calendario de envío y previsualización del mensaje |
| #versiones | Versión mínima, actualización obligatoria y porcentaje de activación |
| #pruebas | Comparación A/B de banners y configuración de recomendaciones |
| #estado | Servicios, caché por nodo, avisos y umbral de latencia |
| #privacidad | Exportación, confirmación de borrado y revisión de avisos de derechos |
| #calendario | Selector semanal y agenda de cambios editoriales, estrenos y vencimientos |

## Recorridos de demostración

Las rutas de esta tabla se abren después de `/admin/?demo`. Cada fila de datos abre su ficha. Las pestañas del nivel superior admiten enlaces directos.

| Área | Recorrido |
| --- | --- |
| Clientes | `#usuarios/aprobaciones` permite elegir altas de PWA y aprobarlas en lote. Desde `#usuarios`, abrir una fila lleva a `#cliente/0842` u otra cuenta con sus operaciones y diagnóstico. |
| Ventas | `#vendedores` → `#atribucion-ventas` → `#comisiones`. Crear un vendedor, asignarle una campaña y descargar el QR de ejemplo. El enlace utiliza example.com. Las licencias corporativas están en `#b2b-partners`. |
| Finanzas | `#conciliacion` → `#contabilidad/cierre-mensual` → `#equipo/doble-aprobacion`. Registrar una diferencia, solicitar el cierre y simular la revisión. `#impuestos`, `#royalties` y `#costos-margen` separan las reglas fiscales, los pagos a titulares y la rentabilidad. |
| Legal | `#legal-contratos` → `#compliance` → `#geopoliticas`. Consultar versiones, excepciones de retención y cobertura. Los expedientes DSAR y DMCA están en `#privacidad`. |
| Seguridad | `#seguridad-soc`, `#antipirateria`, `#antifraude` y `#secretos-certs` muestran eventos, políticas de protección, revisión de riesgo e inventario por alias. |
| Infraestructura | `#nodos` → `#cdn-manager` → `#origenes-media`. Revisar estado, tráfico y colas. `#configuracion`, `#backups-releases` y `#logs-incidentes` reúnen cambios, recuperación y guardias. |
| Editorial | `#catalogo` → ficha → `#editor/XS-14` → `#catalogo-qc`. Revisar vigencia, recursos y errores por popularidad antes de programar un estreno. |
| Crecimiento y datos | `#monetizacion-avanzada` reúne TVOD, PPV, anuncios y retención. `#reportes-bi` permite definir reportes y `#integraciones` revisar conexiones y reintentar entregas ficticias. |

Las exportaciones CSV y SVG se generan localmente. La opción PDF abre el diálogo de impresión del navegador. La generación QR utiliza qrcode-generator 2.0.4, de Kazuhiko Arase, distribuido en `qr.js` bajo la licencia MIT incluida en `QR-LICENSE.txt`.
