# Xstream 0.7 para Roku

La aplicación usa SceneGraph y BrightScript. La escena dibuja los controles a 1920 × 1080. Roku escala ese plano a HD. Las fuentes y los iconos se empaquetan con la aplicación. La configuración de servidor es `https://ogcorps.com`.

## Compilar

En la raíz del repositorio ejecuta `npm ci`. Desde `apps/roku`, ejecuta `npx --no-install bsc`. El archivo de salida queda un nivel por encima de la raíz del repositorio, con el nombre `Xstream-Roku-0.7.zip`. Verifica que contiene `manifest`, `fonts`, `images`, `source` y `components`. Usa el [instalador de desarrollo de Roku](https://developer.roku.com/dev/docs/developer-setup) para cargarlo.

## Utilizar el mando

- Elige un perfil local al iniciar. El avatar y ✱ abren el menú de cuenta y ayuda. El código de prueba 123456, los informes a soporte, los avisos y la desconexión por límite de pantallas son simulaciones.
- Desde la primera tarjeta, ← entra en el menú y ↑ en la cabecera. ↑ y ↓ cambian la sección de catálogo directamente. El color vino distingue la sección y el marco blanco identifica el destino de OK.
- En la guía, ↑ y ↓ recorren la lista en bucle, OK sintoniza, → abre el reporte y ✱ cambia el favorito. Durante un directo, ↑ cambia al canal siguiente y ↓ al anterior. OK abre la guía. Atrás regresa a la guía sin recorrer los canales vistos.
- Abre **Mi cuenta → Vincular TV**. Escanea la imagen desde la PWA o la cámara del celular y confirma el nombre del dispositivo en el dominio de Xstream. El código caduca en cinco minutos. Atrás cancela.
- OK entra en la ficha. Play desde la portada solicita el vídeo directamente. El acceso depende de una cuenta activa con suscripción y un dispositivo vinculado.
- En películas y series, Play alterna pausa, avance y retroceso saltan diez segundos. ↑ enfoca la barra, ↓ oculta los controles y ✱ abre las opciones. Atrás sale del vídeo.
- Los capítulos proceden del recuento del catálogo y se agrupan de nueve en nueve. Las fichas sin correspondencia de temporada conservan la numeración del proveedor.
- Cerrar sesión revoca la clave del televisor. Desde la PWA se puede desconectar cualquier televisor de la misma cuenta.

El servidor entrega HEVC directo cuando el dispositivo Roku declara soporte mediante `roDeviceInfo.CanDecodeVideo` y cambia automáticamente a H.264 720p cuando hace falta. La aplicación precarga el título enfocado (`/api/v1/tv/preload`) y el siguiente episodio antes de pulsar OK/Play, e informa `startup_ms` en `first_frame`. Las preferencias de idioma dependen de las pistas presentes. La guía reproduce las señales disponibles del origen. Consulta [directos, PIN y pistas](../../docs/TV-05.md). No hay compras ni canje de cupones.

Consulta la [guía del mando, canales y suscripciones de TV 0.6](../../docs/TV-06.md).
