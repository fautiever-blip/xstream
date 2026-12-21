# Xstream para Roku

La versión 0.2 usa el diseño adjunto de Xstream. Empieza en Inicio y ofrece Películas, Series, Animados, Infantil, Mi lista y Ajustes. El catálogo usa `https://ogcorps.com/api/v1/catalog` y carga páginas de 13 títulos. La ficha usa los artes del catálogo y controla HLS H.264 de 720p con el reproductor nativo.

## Instalar y probar

1. Abre el instalador del Roku en modo desarrollador e inicia sesión como `rokudev`.
2. Carga el ZIP con el manifiesto y las carpetas de SceneGraph en la raíz. [Instalador de Roku](https://developer.roku.com/dev/docs/developer-setup).
3. En Xstream pulsa ✱ o abre Ajustes. Escanea el QR con la cámara del iPhone, entra a la PWA y acepta la vinculación. Prueba una película y un episodio.
4. En el catálogo usa las flechas para mover el foco, OK para abrir la ficha y avance/retroceso rápido para recorrer páginas. Durante el vídeo, usa los controles nativos y pulsa Atrás para volver.

El Roku pregunta al dominio principal por el origen seguro para autenticación. Mientras Cloudflare llegue al VPS por HTTP en el dominio principal, se usa HTTPS en 8443 para el QR y las solicitudes con clave. El catálogo y las listas y segmentos HLS siguen en el dominio principal.
