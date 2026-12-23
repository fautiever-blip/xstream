# Xstream · Administración

El panel se sirve desde `/admin/`. Los fragmentos de URL abren cada sección después de validar la clave. El buscador se abre con Ctrl K o ⌘ K. Escape cierra el buscador, el menú móvil o el diálogo activo.

## Alcance de la interfaz

Inicio, Analytics, Usuarios, Dispositivos, Catálogo, Películas, Series y Animados mantienen sus consultas y operaciones originales. El inicio distingue el acceso al estudio con la indicación «Vista previa». El resto de las vistas muestra datos de ejemplo. Cambiar de sección descarta las modificaciones de la demostración. Los formularios de prueba no escriben en la API ni en el almacenamiento del navegador.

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
