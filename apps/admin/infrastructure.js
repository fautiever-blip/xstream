import { list, task, approval, reason, start, channels, platforms } from './model.js'

const nodes = ['Edge / Proxy', 'API', 'Media / Transcoder', 'Database', 'Cache', 'Worker / Cron']
const inventory = nodes.map((role, i) => [
  ['edge-mx', 'api-mx', 'media-co', 'db-mx', 'cache-es', 'jobs-mx'][i],
  role,
  [32, 46, 82, 21, 54, 38][i] + ' %',
  [58, 62, 74, 45, 51, 30][i] + ' %',
  [26, 41, 68, 43, 37, 21][i] + ' %',
  i === 2 ? 'Saturado' : 'Activo',
  '0,3 / 4 GB',
  '84 / 682 Mbps',
  'BBR · 0,02 %',
  '0,7 / 0,3 %',
  '1,28',
  '1.450',
  '58 °C',
  'Sin retraso',
  '100',
])
const services = [
  'xstream-platform-edge',
  'xstream-platform-api-v04',
  'xstream.service',
  'xstream-catalog-refresh.timer',
  'xstream-thumbs.service',
  'xstream-platform-cert-renew.timer',
  'fail2ban',
  'xstream-input.service',
]
const config = [
  'RATE_LIMIT|Entero|120|v5|Activo',
  'SESSION_TTL|Segundos|1800|v3|Activo',
  'GRANT_TTL|Segundos|900|v4|Activo',
  'ROKU_TTL|Segundos|2592000|v2|Activo',
  'TRANSCODE_WORKERS|Entero|4|v3|Activo',
  'CACHE_LIMIT_GB|Entero|120|v6|Activo',
  'CORS|URL|https://app.example.com|v5|Activo',
  'MAINTENANCE|Fecha|2027-01-03T03:00|v2|Programado',
  'TRIAL_DAYS|Entero|14|v1|Activo',
]
const edit = approval('Proponer cambio', 'Activo', { Valor: '', Desde: start })
edit.apply = (r) => {
  r[3] = 'v' + (Number(r[3].slice(1)) + 1)
}
const restore = approval('Restaurar versión', 'Restaurado', { 'Versión anterior': ['v1', 'v2', 'v3'] })
const rules = {
  Señal: [
    'Latencia',
    '5xx',
    'Disco',
    'Caducidad TLS',
    'Fallo de catálogo',
    'Fallo de verify-host',
    'Aciertos de caché',
  ],
  Operador: ['Mayor que', 'Menor que', 'Igual a'],
  Umbral: 85,
  'Duración (min)': 5,
  'Segunda condición': ['Ninguna', '5xx > 2 %', 'Latencia > 500 ms'],
  Canal: channels,
}
const alerts = list(
  'Reglas y notificaciones',
  'Señal|Operador|Umbral|Canal|Estado',
  [
    'Disco|Mayor que|85|Slack|Activo',
    'Caducidad TLS|Menor que|14|Telegram|Activo',
    '5xx|Mayor que|2|PagerDuty|Activo',
  ],
  { create: task('Nueva alerta', rules), actions: [task('Editar regla', rules)] },
)
const events = ['API', 'Media Backend', 'Caddy', 'FFmpeg', 'Cliente'].map((s, i) => [
  '10:2' + (4 - i),
  s,
  ['504 · Timeout', 'Failover CDN', 'GET /live', 'Stall · 3,1 s', 'MEDIA_ERR_NETWORK'][i],
  'req-73' + (i < 3 ? 4 : 5),
  'S-20' + (i < 3 ? 1 : 2),
  '084' + (i < 3 ? 2 : 3),
])
const incident = {
  Incidencia: '',
  Prioridad: ['P0', 'P1', 'P2'],
  Responsable: '',
  Canal: channels,
  'Publicar en página de estado': false,
}
const versions = platforms.map((s, i) => [
  s,
  ['0.7.2', '0.7.1', '1.2.1', '1.1', '1.0', '1.3', '1.3', '1.5', '0.8'][i],
  96 - i * 4 + ' %',
  '0,' + (i + 1) + ' %',
  i === 4 ? 'En prueba' : 'Activo',
])
const switchFlag = {
  Función: ['HEVC', 'Precarga', 'EPG', 'Mantenimiento'],
  Plataforma: platforms,
  País: 'MX',
  Versión: '0.7.2',
  'Usuarios o QA': 'QA-TV',
  'Despliegue (%)': 10,
}

export const infrastructure = {
  nodos: {
    metrics: [
      ['Nodos', '6', 'stack', '3 regiones'],
      ['Disponibilidad', '99,98 %', 'check-circle', 'Últimas 24 h', 'good'],
      ['Salida', '6,4 Gbps', 'broadcast', '+ 8 % en 1 h'],
      ['Réplicas', '2/2', 'cube', 'Sin retraso', 'good'],
    ],
    panes: {
      Flota: list(
        'Capacidad y salud',
        'Nodo|Rol|CPU|RAM|Disco|Estado|Swap|RX / TX|TCP y pérdida|IOWait / Steal|Carga|IOPS|GPU|Réplica|Peso',
        inventory,
        {
          filters: ['Rol', 'Estado'],
          hide: ['Swap', 'RX / TX', 'TCP y pérdida', 'IOWait / Steal', 'Carga', 'IOPS', 'GPU', 'Réplica', 'Peso'],
          actions: [
            task('Drenar nodo', { 'Conservar sesiones activas': true, ...reason }, 'Drenando'),
            task('Reincorporar', { Peso: 100 }, 'Activo'),
          ],
          related: ['cdn-manager', 'origenes-media', 'logs-incidentes'],
        },
      ),
      Servicios: list(
        'Unidades systemd',
        'Servicio|Actividad|RAM|Reinicio|Estado',
        services.map((s, i) => [s, 12 + i + ' días', 60 + i * 32 + ' MB', 14 - i + ' dic', 'Activo']),
        { related: ['logs-incidentes'] },
      ),
    },
  },
  'cdn-manager': {
    panes: {
      Tráfico: list(
        'Distribución por proveedor',
        'Proveedor|PoP|Peso|Aciertos|Salida|4xx / 5xx|Latencia|Relevos|Estado',
        [
          'Cloudflare|MEX|60|96 %|3,8 Gbps|0,2 / 0,01 %|28 ms|2|Activo',
          'Media A|BOG|30|89 %|1,9 Gbps|0,4 / 1,20 %|176 ms|17|Degradado',
          'Media B|MAD|10|94 %|0,7 Gbps|0,1 / 0,02 %|42 ms|1|Respaldo',
        ],
        {
          filters: ['PoP'],
          actions: [
            approval('Ajustar tráfico', null, {
              Peso: 50,
              'Failover automático': true,
              Dominio: 'media.example.com',
              Tipo: ['Live', 'VOD', 'Ambos'],
            }),
            approval('Purgar caché', null, { Alcance: ['URL', 'Etiqueta'], Destino: '' }),
          ],
          related: ['nodos', 'origenes-media'],
        },
      ),
      Cloudflare: list(
        'Protección del perímetro',
        'Zona|TLS|WAF|Rangos IP|Caché|Estado',
        ['ogcorps.com|Strict|Activo|nftables + Caddyfile|3600 s|Sincronizado'],
        {
          actions: [
            approval('Cambiar reglas', 'Sincronizado', {
              'SSL Strict': true,
              'Activar WAF': true,
              'Sincronizar rangos IP': true,
              'TTL (s)': 3600,
            }),
          ],
        },
      ),
      Enrutamiento: list(
        'Orígenes y solicitudes paralelas',
        'Variable|Valor|Unidad',
        [
          'XSTREAM_CDN_DOMAINS|media.example.com|Dominio',
          'XSTREAM_HTTP_LIVE_HOSTS|live.example.com|Host',
          'XSTREAM_HTTP_VOD_HOSTS|vod.example.com|Host',
          'SILENCE|2|s',
          'MAX_TRIES|3|Intentos',
          'MAX_CONNECTIONS|500|Conexiones',
        ],
        { actions: [approval('Cambiar parámetro', null, { Valor: '' })] },
      ),
    },
  },
  'origenes-media': {
    metrics: [
      ['Semillas activas', '18/20', 'cube', '2 en espera'],
      ['PortalCore', '142 ms', 'speedometer', 'p95 · 15 min'],
      ['Caché de vídeo', '1,3 GB', 'stack', 'De 120 GB'],
      ['FFmpeg', '4/6', 'film-strip', '2 trabajos en cola'],
    ],
    panes: {
      Semillas: list(
        'Pool de semillas anónimas',
        'Alias|Cantidad|Último refresco|Reintento|Estado',
        ['Pool A|18|10:24|—|Activo', 'aaa100027|1|10:22|02:18|En espera', 'aaa100083|1|10:21|01:07|En espera'],
        { actions: [task('Actualizar pool', {}, 'En revisión')], related: ['cdn-manager', 'logs-incidentes'] },
      ),
      PortalCore: list(
        'Latencia por endpoint',
        'Endpoint|p50|p95|Error|Estado',
        [
          'resolve|62 ms|142 ms|0,2 %|Activo',
          'live.signal|93 ms|215 ms|1,3 %|Degradado',
          'portal.routing|12 ms|43 ms|0 %|Activo',
        ],
        { chart: [91, 112, 86, 152, 119, 185, 142] },
      ),
      'Cachés y colas': list(
        'Ocupación de recursos',
        'Recurso|Uso|Tope|Unidad|Aciertos',
        [
          'segcache|1.3|120|GB|94 %',
          'thumbs|1.4|2|GB|98 %',
          'VOD RAM|816|1024|Segmentos|92 %',
          'Live RAM|178|256|Segmentos|87 %',
          'FFmpeg _hi|3|4|Workers|—',
          'FFmpeg _lo|1|2|Workers|—',
          'inflight_media|34|500|Solicitudes|—',
          'RESOLVE_CONCURRENCY|15|32|Tareas|—',
        ],
        {
          bars: ['Uso', 'Tope'],
          actions: [{ ...approval('Purga selectiva', null, { Prefijo: '' }), when: (r) => !r[4].includes('—') }],
        },
      ),
    },
  },
  configuracion: {
    panes: {
      Parámetros: list('Configuración versionada', 'Parámetro|Tipo|Valor|Versión|Estado', config, {
        filters: ['Tipo'],
        actions: [edit, restore],
        related: ['equipo', 'backups-releases'],
        note: 'Cada cambio pasa por validación de tipo y revisión de un segundo operador.',
      }),
      Historial: list(
        'Versiones anteriores',
        'Variable|Versión|Anterior|Nuevo|Autor',
        ['CACHE_LIMIT_GB|v6|100|120|Infraestructura', 'SESSION_TTL|v3|900|1800|Seguridad'],
        { actions: [restore] },
      ),
    },
  },
  'backups-releases': {
    panes: {
      Copias: list(
        'Calendario de respaldo cifrado',
        'Contenido|Frecuencia|Destino|Última copia|Restauración|Estado',
        [
          'Base de datos|Diaria · 02:00|R2|26 dic|25 dic · 4 min|Verificado',
          'Configuración|Semanal · lunes|B2|21 dic|21 dic · 1 min|Verificado',
          'Catálogo|Diaria · 04:00|S3|26 dic|Pendiente|Pendiente',
        ],
        {
          create: task('Programar copia', {
            Contenido: ['Base de datos', 'Configuración', 'Catálogo'],
            Frecuencia: ['Diaria', 'Semanal', 'Mensual'],
            Hora: 'time:02:00',
            Destino: ['S3', 'B2', 'R2'],
            'Cifrado externo': true,
            'Probar restauración': true,
          }),
          actions: [
            task('Probar restauración', { Destino: ['Entorno aislado', 'Staging'] }, 'Verificado'),
            approval('Restaurar copia', 'Restaurada', { Destino: ['Staging', 'Producción'] }),
          ],
        },
      ),
      Despliegues: list(
        'Versiones desplegadas',
        'Release|Servicio|Fecha|Migraciones|Estado',
        ['r248|API|26 dic|12 / 12|Activo', 'r247|Media|24 dic|8 / 8|Activo', 'r246|API|21 dic|11 / 11|Anterior'],
        {
          actions: [
            approval('Revertir despliegue', 'Revertido', { 'Verificar copia': true, 'Validar migraciones': true }),
          ],
          related: ['versiones', 'logs-incidentes'],
        },
      ),
    },
  },
  'logs-incidentes': {
    panes: {
      Registros: list('Eventos correlacionados', 'Hora|Servicio|Mensaje|request_id|session_id|user_id', events, {
        filters: ['Servicio', 'request_id', 'session_id'],
        related: ['calidad', 'estado'],
      }),
      Incidencias: list(
        'Guardia de operaciones',
        'Incidencia|Prioridad|Responsable|Canal|Estado',
        ['Fallo de señal · BOG|P1|Sin asignar|PagerDuty|Abierta', 'Demora de inicio|P2|Luz Vidal|Slack|En curso'],
        {
          create: task('Abrir incidente', incident, 'Abierta'),
          actions: [
            task('Asignar guardia', { Responsable: '', Canal: channels }, 'En curso'),
            task('Publicar actualización', { Mensaje: 'textarea:', 'Página pública': true }, 'Publicado'),
            task('Resolver', { Postmortem: 'textarea:', Medidas: 'textarea:' }, 'Resuelto'),
          ],
          history: true,
        },
      ),
      Alertas: alerts,
    },
  },
  versiones: {
    panes: {
      Distribución: list('Builds y adopción', 'Plataforma|Versión|Adopción|Fallos|Estado', versions, {
        create: task(
          'Registrar build',
          { Plataforma: platforms, Versión: '', Archivo: 'file:', 'SHA-256': '', Notas: 'textarea:' },
          'En prueba',
        ),
        actions: [
          approval('Actualizar clientes', 'Activo', {
            Mínima: '0.7',
            Recomendada: '0.7.2',
            'Forzar actualización': true,
            Mantenimiento: 'Ventana de actualización',
            Tienda: 'url:https://example.com/app',
          }),
        ],
      }),
      Funciones: list(
        'Activación gradual',
        'Función|Plataforma|País|Versión|Despliegue (%)|Estado',
        ['HEVC|Roku|MX|0.7.2|35|Activo', 'EPG|Android TV|CO|0.7.1|10|Activo'],
        {
          create: task('Nueva función', switchFlag),
          actions: [task('Segmentar', switchFlag, 'Activo'), task('Desactivar ahora', reason, 'Inactivo')],
          history: true,
        },
      ),
    },
  },
  estado: {
    panes: {
      Infraestructura: list(
        'Estado por subsistema',
        'Recurso|Medición|Objetivo|Estado',
        [
          'API|98 ms|200 ms|Activo',
          'Media|1,2 s|2 s|Activo',
          'FFmpeg|4 / 6|6|Activo',
          'CDN principal|176 ms|100 ms|Degradado',
          'CDN alterno|42 ms|100 ms|Activo',
          'Semillas|18 / 20|16|Activo',
          'Cloudflare|96 %|90 %|Activo',
          'TLS|5 días|14 días|Por vencer',
        ],
        { related: ['nodos', 'cdn-manager', 'origenes-media', 'logs-incidentes'] },
      ),
      Umbrales: alerts,
    },
  },
}
