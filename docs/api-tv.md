> Documento histórico. Para las cuentas, los clientes y la instalación actual consulta [Xstream 0.4](../docs/TV-04.md).

# Integración para PWA y TV

Usa el mismo origen HTTPS para JSON y HLS. Apunta todos los clientes a `/api/v1`. Los identificadores `contentId` son opacos. Los adaptadores de cada TV se ocupan únicamente del mando, el reproductor nativo y el almacenamiento local de la clave.

| Operación | Ruta |
| --- | --- |
| Disponibilidad | GET /api/v1/health |
| Catálogo paginado | GET /api/v1/catalog |
| Géneros y reparto | GET /api/v1/catalog/facets |
| Destacados | GET /api/v1/catalog/featured |
| Ficha | GET /api/v1/catalog/{id} |
| Canales por páginas | GET /api/v1/live |
| Sesión de reproducción | POST /api/v1/playback/{id} |
| Actividad y primer fotograma | POST /api/v1/events |
| Arranque, parones y errores de la web (con sesión web) | POST /api/v1/events/web |

El catálogo acepta `q`, `type` (`movie`, `teleplay` o `all`), `genre`, `actor`, `sort`, `limit` hasta 120 y `offset`. Carga 24 títulos inicialmente. Las carátulas se cargan al entrar en pantalla, según el SDK de cada televisor. Usa `total` para determinar si quedan páginas. El catálogo y sus fichas reflejan títulos ocultos. Los destacados se devuelven por separado.

Vincula cada dispositivo en el panel con el usuario y la plataforma correspondientes. Guarda la clave que aparece una vez y envía `Authorization: Bearer <clave>` para reproducción y eventos. Un 401 indica una clave inválida, un dispositivo revocado o una suscripción inactiva.

Envía `{"quality":"720","episode":1,"retry":false}` para iniciar reproducción. Usa `hlsH264` como URL relativa al origen en dispositivos sin soporte HEVC. Usa `hls` si el dispositivo y el perfil de vídeo lo admiten. Reserva 1080p para dispositivos validados y permite volver a 720p. Registra `play_request`, `first_frame` con `startup_ms`, `play_error` y `play_end` desde el cliente, y un `heartbeat` por minuto mientras esté activo. Un 429 pide reducir la frecuencia de eventos.

La PWA conserva sus preferencias en el dispositivo. Las apps nativas y su validación en hardware se incorporan de forma incremental en el mismo repositorio. Roku es el primer cliente previsto.
