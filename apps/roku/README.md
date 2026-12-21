# Xstream para Roku

Primer cliente SceneGraph para el catálogo compartido de Xstream. La lista usa páginas de 24, con películas y series. Usa el logotipo de Xstream, Sora y la paleta de la guía. La vista de series reproduce el episodio 1 en esta versión.

- Catálogo HTTPS `https://ogcorps.com/api/v1/catalog`
- Vinculación, reproducción y actividad con la API segura en `https://ogcorps.com:8443`
- Reproducción HLS H.264 a 720p, con las listas y segmentos que entrega el servicio existente

Crea un dispositivo Roku para un usuario con suscripción activa en el panel. Pulsa ✱ en el mando, abre **Vincular este Roku** e introduce la clave del dispositivo. El paquete no incluye claves.

Para prueba en un televisor, activa el modo desarrollador e instala el ZIP en el **Development Application Installer** del Roku. El ZIP debe tener `manifest`, `components`, `source`, `images` y `fonts` en su raíz. [Guía oficial de Roku](https://developer.roku.com/dev/docs/dev-tools).

Controles de catálogo con el mando:

- Arriba y abajo recorren la lista.
- Izquierda y derecha alternan películas y series.
- OK reproduce o selecciona la página siguiente.
- Atrás vuelve al catálogo desde el vídeo.
- ✱ abre la vinculación del dispositivo.
