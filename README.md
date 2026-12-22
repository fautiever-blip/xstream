# Xstream

Monorepo para la PWA, el panel y los clientes de TV de Xstream. La PWA y los nuevos clientes comparten la API `/api/v1`. El servicio de reproducción que ya funciona en el VPS sigue como origen local de HLS y TV en vivo.

| Carpeta | Contenido |
| --- | --- |
| `apps/pwa` | PWA existente, especificación de marca y referencias de pantallas |
| `apps/roku` | Cliente SceneGraph, referencia visual y recursos de la UI Roku |
| `apps/android-tv` | Android TV, controles DPAD y Media3 |
| `apps/admin` | Panel para catálogo, usuarios, suscripciones, dispositivos y actividad |
| `services/api` | FastAPI, acceso al catálogo existente, cuentas y telemetría en SQLite |
| `packages/brand` | Logotipos, símbolo, fuentes y licencias del panel |

## Ejecutar en desarrollo

Requiere Node 22 y Python 3.11. En la raíz ejecuta `npm ci`. En `services/api` instala `python -m pip install -r requirements.txt`. Define el catálogo y la clave de administración en el entorno del proceso.

| Variable | Uso |
| --- | --- |
| `XSTREAM_CATALOG_DB` | Ruta al catálogo SQLite existente. Predeterminado `data/catalog.db` |
| `XSTREAM_STATE_DB` | Archivo persistente para usuarios, suscripciones y actividad. Predeterminado `data/admin.sqlite` |
| `XSTREAM_ADMIN_TOKEN` | Clave aleatoria de al menos 32 caracteres. Genérala con `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `XSTREAM_LEGACY_ORIGIN` | Origen de reproducción y TV. Predeterminado `http://127.0.0.1:8081` |
| `XSTREAM_GA4_PROPERTY_ID` | Identificador numérico de la propiedad GA4 |
| `GOOGLE_APPLICATION_CREDENTIALS` | Ruta al JSON de la cuenta de servicio, guardado fuera del repositorio |

Inicia `python -m uvicorn xstream.main:app --host 127.0.0.1 --port 8090` desde `services/api`. Para usar sesiones en el navegador, sirve la PWA y la API en el mismo origen HTTPS. Configura `XSTREAM_PWA_ORIGIN` con el origen de ese despliegue. El panel reside en `/admin/`.

## Clientes y publicación

Consulta el [contrato vigente de TV, sesiones y dispositivos](docs/TV-04.md), la [instalación en Roku](apps/roku/README.md) y la [compilación de Android TV](apps/android-tv/README.md). El registro en la PWA requiere activación y un plan del administrador. La cámara de la PWA escanea el código de cada televisor. El navegador no necesita introducir claves del panel.

Publica `apps/pwa/dist` en la raíz de HTTPS. La aplicación usa `/api/v1` y el manifiesto protegido `/hls_h264/`. Conserva el origen de medios solo en la red privada. El proxy debe bloquear las rutas antiguas de vídeo. Revisa `deploy/Caddyfile` y `deploy/xstream-platform-api-v04.service`.

El arte del catálogo se suministra por separado en `apps/pwa/public/art`. No añadas datos de usuarios, archivos de entorno, credenciales ni material privado al repositorio.

## Google Analytics

Activa Google Analytics Data API y concede permiso de lectura a la cuenta de servicio en la propiedad GA4. El panel consulta `runRealtimeReport` en el servidor, limita una consulta por propiedad a cada 30 segundos y muestra usuarios y eventos de los últimos 30 minutos. Sigue siendo necesario instrumentar los clientes que deban enviar eventos a GA4. Los heartbeats y las métricas locales funcionan por separado y cuentan dispositivos activos durante los últimos dos minutos.

Consulta el [contrato de clientes](docs/api-tv.md) y la [guía de marca publicada](https://ogcorps.com/#/marca).

## Verificación

```text
npm test
npm run build
cd services/api
python -m unittest discover -s tests
```

## Seguimiento

Consulta la [memoria](docs/MEMORIA.md), el [plan](docs/PLAN.md) y la [instalación en Roku](apps/roku/README.md).
