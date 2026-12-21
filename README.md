# Xstream

Monorepo privado para la PWA, el panel y los clientes de TV de Xstream. La PWA y los nuevos clientes comparten la API `/api/v1`. El servicio de reproducción que ya funciona en el VPS sigue como origen local de HLS y TV en vivo.

| Carpeta | Contenido |
| --- | --- |
| `apps/pwa` | PWA existente, especificación de marca y referencias de pantallas |
| `apps/roku` | Cliente SceneGraph, referencia visual y recursos de la UI Roku |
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

Inicia `python -m uvicorn xstream.main:app --host 127.0.0.1 --port 8090` desde `services/api`. El panel queda en `http://127.0.0.1:8090/admin/` y OpenAPI en `/docs`. Inicia la PWA con `npm run dev --workspace xstream -- --host 127.0.0.1`. Vite envía `/api/v1/` a 8090 y las rutas anteriores al origen configurado mediante `XSTREAM_PROXY` (8081 por defecto). `VITE_XSTREAM_V1=false` permite compilar el cliente con las rutas anteriores durante una reversión.

Para reproducir en la PWA, crea un usuario en el panel, activa su suscripción y vincula un dispositivo de plataforma PWA. Guarda la clave que muestra el panel en **Mi cuenta**. Las suscripciones son permisos domésticos con vencimiento opcional. Admiten revocar acceso y se gestionan manualmente.

Los carteles y fotogramas de terceros se suministran por separado en `apps/pwa/public/art` con los archivos permitidos de la instalación existente. El repositorio incluye los recursos de identidad, las licencias de fuentes y las referencias editoriales. La caché inicial incluye el arte principal cuando está disponible y carga las demás imágenes y la biblioteca HLS bajo demanda.

## Publicar en la red doméstica

Sirve `apps/pwa/dist` en la raíz de un origen HTTPS privado. Envía `/api/v1/`, `/admin/` y `/brand-assets/` a 8090. Envía las rutas de medios `/hls/`, `/hls_h264/`, `/seg/`, `/seg_h264/` y los endpoints anteriores que use la PWA al servicio de origen. Conserva Range y los tipos MIME de los medios. Separa `/sw.js` de la caché del proxy y excluye el panel, la API y las sesiones de vídeo de cachés compartidas. Conserva el límite de espera de 95 segundos para reproducción.

El control por usuario se aplica al inicio de sesión de reproducción en la API v1. El origen y sus rutas HLS anteriores están diseñados para una red privada. Limita el acceso mediante LAN o VPN. Antes de una publicación pública se requiere autorización por sesión también en listas y segmentos, además de protección de los endpoints anteriores.

## Google Analytics

Activa Google Analytics Data API y concede permiso de lectura a la cuenta de servicio en la propiedad GA4. El panel consulta `runRealtimeReport` en el servidor, limita una consulta por propiedad a cada 30 segundos y muestra usuarios y eventos de los últimos 30 minutos. Sigue siendo necesario instrumentar los clientes que deban enviar eventos a GA4. Los heartbeats y las métricas locales funcionan por separado y cuentan dispositivos activos durante los últimos dos minutos.

Consulta el [contrato de clientes](docs/api-tv.md) y la [guía de marca publicada](https://ogcorps.com/#/marca).

## Verificación

```text
npm test
npm run build
cd services/api
python -m unittest discover -s tests -p test_platform.py
```

## Seguimiento

Consulta la [memoria](docs/MEMORIA.md), el [plan](docs/PLAN.md) y la [instalación en Roku](apps/roku/README.md).
