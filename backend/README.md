# backend/ · API resolutora de contenido (Xuper/Magis)

API FastAPI que **resuelve y sirve el contenido** (VOD y TV en vivo) contra el
portal Magis/Xuper (`api/portalCore`, CDN Ranger/DCS). Es el origen local de HLS
que consumen la PWA y los clientes de TV. Corre en el VPS como `xstream.service`
(puerto 80, `/opt/xstream`). La otra API (cuentas/dispositivos de las apps) es
`services/api` de este monorepo.

## Endpoints

| Ruta | Descripción |
|---|---|
| `GET /api/health` · `GET /api/status` | Estado, catálogo, sesiones, VIP |
| `GET /api/vod?q=&type=&sort=&limit=&offset=` | Catálogo SQLite (FTS). `type=adult` sirve la tabla `adult_titles` |
| `GET /api/vod/{contentId}` · `/api/vod/{contentId}/similar` | Ficha y recomendaciones |
| `GET /api/catalogo` · `/api/catalog/genres` · `/api/catalog/actors` | Catálogo curado y facetas |
| `GET /api/live?q=&limit=&offset=` | Canales en vivo (1.084, incluida la categoría 18+) |
| `GET /api/live/{channelCode}` | Ficha de canal |
| `GET|POST /api/live/play/{channelCode}` | **Resuelve el directo** (`v4/startPlayLive` + firma `sign_o3`) → HLS |
| `GET /live_proxy/{sid}.m3u8` | Playlist HLS del directo (refetch en vivo, segmentos reescritos) |
| `GET /live_proxy/{sid}/{seg}` | Segmento TS del directo (proxy con Range) |
| `GET /live_proxy/{sid}.ts` | 400: el directo del CDN es HLS por segmentos, no TS continuo |
| `GET|POST /api/play/{contentId}` | Resolución VOD 720p directa (1080p opcional con emulador) |
| `GET /hls/{sid}.m3u8` · `/hls_h264/{sid}.m3u8` · `/seg*/...` | HLS HEVC/H.264 y segmentos VOD |
| `GET /api/stream/{sid}.ts` | Proxy TS VOD con Range |

## TV en vivo (protocolo replicado)

1. `v4/startPlayLive {channelCode, columnId:0, type:"1"}` → `liveAddressList`
   (`playCode` + `license`).
2. `v14/getSlbInfo` con `liveCodeList=[channelCode]` → `cdn_list` `tag="live"`
   con `sign_type=cfl` (los `sign_type=cs` rechazan clientes externos).
3. `GET http://<main_addr>/live/<playCode>.m3u8` con
   `Content-Auth` firmado **sign_o3** (MD5 de `token=…&sign2_method=sign_o3&
   instance=0&start_moment=<ms>` + SALT fijo) y `Content-License`.
4. El CDN responde HLS con segmentos TS; `live_proxy` reescribe los segmentos a
   rutas locales y **re-firma en cada fetch** (el edge invalida señales antes
   de su `expired` y responde 401/403/409 → el proxy re-resuelve solo).

Ver: `app/live_resolver.py` (flujo), `vendor/portal_live.py` (firma sign_o3),
`vendor/portal_client.py` (protocolo PortalCore 3DES + semillas anónimas).

## Contenido adulto

- **Directo**: la categoría 18+ (44 canales) entra en `data/live_channels.json`
  con `scripts/refresh_live.py` (sin VIP, semillas anónimas).
- **VOD**: `scripts/crawl_adult.py` vuelca la columna `masnew_adult`
  (39 subcolumnas) a la tabla `adult_titles` de `data/catalog.db`; se sirve con
  `/api/vod?type=adult` y reproduce por `/api/play/<contentId>` (licencias
  `tag=free`).

## Scripts

```bash
/opt/xstream/venv/bin/python scripts/refresh_live.py   # refresca live_channels.json
/opt/xstream/venv/bin/python scripts/crawl_adult.py    # refresca adult_titles en catalog.db
```

Ambos usan el pool público de semillas anónimas (`vendor/seeds_cache.json` →
GitHub XUPER-HYDRA); no requieren cuenta ni emulador.

## Despliegue

`xstream.service` (systemd) ejecuta `uvicorn app.main:app` sobre `/opt/xstream`
con `XSTREAM_DATA_DIR=/opt/xstream/data` y puerto 80. Variables de entorno con
prefijo `XSTREAM_` (ver `app/config.py`). Los secretos (VIP) viven en
`data/private/` y **no se versionan**: en este repo las credenciales por defecto
de `vendor/portal_client.py` están vacías a propósito.

## Seguridad

- No subir `data/` (catálogo, sesiones, `private/vip_session.json`).
- Las licencias/tokens del CDN son temporales; las sesiones se re-resuelven.
- El contenido pertenece al proveedor (Magis); uso local/interoperabilidad.
