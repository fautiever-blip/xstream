import { list, task, reason, start, end, plan } from './model.js'
const issues = [
  'Sin póster',
  'Metadatos incompletos',
  'Posible duplicado',
  'Episodio sin señal',
  'Audio desfasado',
  'Subtítulos desfasados',
]
const metrics = [
  'Ingresos recurrentes',
  'Horas vistas',
  'Retención D30',
  'Errores de inicio',
  'Regalías',
  'Licencias por vencer',
]
const report = {
  Informe: '',
  Métrica: metrics,
  Dimensión: ['País', 'Plan', 'Título', 'Plataforma'],
  Desde: start,
  Hasta: end,
  Frecuencia: ['Una vez', 'Cada lunes', 'Fin de mes'],
  Destino: ['Dirección', 'Finanzas', 'Legal'],
  Formato: ['CSV', 'PDF'],
}
const providers = [
  'Stripe',
  'MercadoPago',
  'Cloudflare',
  'GA4',
  'Firebase',
  'OneSignal',
  'SMTP',
  'WhatsApp',
  'Zendesk',
  'Slack',
  'Telegram',
  'TMDB',
]
const webhook = {
  Nombre: '',
  Destino: 'url:https://example.com/events',
  Evento: ['payment.success', 'trial.started', 'account.created', 'license.expired'],
  'Firma HMAC': true,
  'Alias de clave': 'hook-demo',
  Reintentos: 3,
}
export const extensions = {
  'catalogo-qc': {
    metrics: [
      ['Títulos', '55.099', 'film-strip', 'Inventario de ejemplo'],
      ['Canales', '1.084', 'broadcast', 'Última revisión · 10:20'],
      ['Incidencias', '6', 'warning-circle', '2 de alta prioridad', 'warn'],
      ['Cobertura', '99,8 %', 'seal-check', 'Escaneo diario', 'good'],
    ],
    panes: {
      Remediación: list(
        'Cola por popularidad',
        'Título|Hallazgo|Vistas|Prioridad|Estado',
        ['Dune: Parte dos', 'Arcane', 'Flow', 'The Last of Us', 'Dark', 'Stranger Things'].map((s, i) => [
          s,
          issues[i],
          8700 - i * 1290,
          i < 2 ? 'Alta' : 'Media',
          'Pendiente',
        ]),
        {
          filters: ['Hallazgo', 'Prioridad', 'Estado'],
          covers: true,
          actions: [
            task('Asignar revisión', { Responsable: ['Editorial', 'Media', 'Traducción'] }, 'En revisión'),
            task('Validar corrección', { Evidencia: '' }, 'Resuelto'),
          ],
          related: ['editor', 'subida', 'catalogo'],
        },
      ),
      Escáner: list(
        'Revisiones de catálogo',
        'Proceso|Alcance|Frecuencia|Novedades|Estado',
        [
          'catalog_review|Duplicados|Diaria|14 títulos|Completado',
          'catalog-refresh|Catálogo completo|Diaria|32 episodios|Completado',
          'thumbs|Carátulas|Cada hora|5 imágenes|En curso',
        ],
        {
          create: task(
            'Iniciar revisión',
            {
              Proceso: ['catalog_review', 'catalog-refresh', 'thumbs', 'Optimizar catalog.db'],
              Alcance: ['Catálogo completo', 'Canales', ...issues],
              Frecuencia: ['Una vez', 'Diaria', 'Cada hora'],
            },
            'En cola',
          ),
          history: true,
        },
      ),
    },
  },
  'monetizacion-avanzada': {
    panes: {
      'TVOD y eventos': list(
        'Venta, alquiler y pago por evento',
        'Contenido|Modelo|Precio USD|Ventana|Estado',
        [
          'Dune: Parte dos|Alquiler|4.99|48 h|Activo',
          'Flow|Compra|12.99|Ilimitada|Activo',
          'Final regional|PPV|9.99|30 dic|Programado',
        ],
        {
          covers: true,
          create: task('Nueva oferta', {
            Contenido: '',
            Modelo: ['Alquiler', 'Compra', 'PPV'],
            'Precio USD': 4.99,
            Ventana: '48 h',
            Desde: start,
            Hasta: end,
          }),
          actions: [task('Programar', { Desde: start, Hasta: end }, 'Programado')],
          related: ['licencias', 'planes'],
        },
      ),
      Publicidad: list(
        'Inventario AVOD y SSAI',
        'Anunciante|Formato|Ubicación|Anuncios por bloque|Frecuencia|Estado',
        ['Cine Centro|VAST|Pre-roll|2|3 por hora|Activo', 'Atlas|VMAP|Mid-roll|3|2 por hora|Programado'],
        {
          create: task('Crear bloque', {
            Anunciante: '',
            Formato: ['VAST', 'VMAP'],
            URL: 'url:',
            Ubicación: ['Pre-roll', 'Mid-roll', 'Post-roll'],
            'Anuncios por bloque': 2,
            Frecuencia: '3 por hora',
            Plan: plan,
            SSAI: true,
          }),
          actions: [task('Pausar', reason, 'Pausado')],
        },
      ),
      Retención: list(
        'Encuesta de salida y ofertas',
        'Motivo|Oferta|Duración|Descuento (%)|Estado',
        ['Precio|Descuento|2 meses|25|Activo', 'Poco uso|Pausa|1 mes|0|Activo'],
        {
          create: task('Nuevo flujo', {
            Motivo: '',
            Oferta: ['Descuento', 'Pausa', 'Cancelar'],
            Duración: ['1 mes', '2 meses', '3 meses'],
            'Descuento (%)': 15,
          }),
          actions: [task('Simular salida', { Respuesta: ['Aceptar oferta', 'Continuar cancelación'] }, 'Probado')],
        },
      ),
    },
  },
  'reportes-bi': {
    panes: {
      Informes: list(
        'Reportes personalizados',
        'Informe|Métrica|Dimensión|Frecuencia|Destino|Formato|Estado',
        [
          'Resumen semanal|Ingresos recurrentes|Plan|Cada lunes|Dirección|PDF|Programado',
          'Cierre|Regalías|Título|Fin de mes|Finanzas|CSV|Programado',
          'Vigencias|Licencias por vencer|País|Cada lunes|Legal|CSV|Programado',
        ],
        {
          create: task('Crear reporte', report, 'Programado'),
          actions: [task('Editar programación', report, 'Programado'), task('Pausar', reason, 'Pausado')],
          report: true,
        },
      ),
      Métricas: list(
        'Definiciones certificadas',
        'Métrica|Fuente|Responsable|Estado',
        metrics.map((m, i) => [
          m,
          i === 0 ? 'Libro mayor' : i < 4 ? 'Telemetría' : 'Contratos',
          i === 0 ? 'Finanzas' : i < 4 ? 'Datos' : 'Legal',
          'Certificada',
        ]),
      ),
      Conectores: list(
        'Fuentes de solo lectura',
        'Conector|Acceso|Último refresco|Estado',
        ['BigQuery', 'Looker', 'Power BI', 'Metabase', 'ClickHouse'].map((s, i) => [
          s,
          'Solo lectura',
          i === 3 ? '—' : '10:12',
          i === 3 ? 'Pendiente' : 'Conectado',
        ]),
        { actions: [task('Probar lectura', {}, 'Verificado')], related: ['integraciones'] },
      ),
    },
  },
  integraciones: {
    panes: {
      Servicios: list(
        'Conexiones externas',
        'Proveedor|Categoría|Latencia|Última prueba|Estado',
        providers.map((p, i) => [
          p,
          [
            'Cobros',
            'Cobros',
            'CDN',
            'Analytics',
            'Push',
            'Push',
            'Correo',
            'Soporte',
            'Soporte',
            'Alertas',
            'Alertas',
            'Catálogo',
          ][i],
          38 + i * 12 + ' ms',
          '10:2' + (i % 10),
          i === 6 ? 'Degradado' : i === 8 ? 'Pendiente' : 'Conectado',
        ]),
        {
          filters: ['Categoría', 'Estado'],
          actions: [
            task('Conectar', { 'Alias de credencial': '', Entorno: ['Staging', 'Producción'] }, 'Conectado'),
            task('Probar conexión', {}, 'Verificado'),
          ],
          related: ['secretos-certs'],
        },
      ),
      Webhooks: list(
        'Eventos salientes',
        'Nombre|Destino|Evento|Reintentos|Estado',
        [
          'Cobros|https://example.com/pay|payment.success|3|Activo',
          'CRM|https://example.com/trial|trial.started|2|Activo',
        ],
        {
          create: task('Nuevo webhook', webhook),
          actions: [task('Configurar', webhook), task('Probar evento', {}, 'Verificado')],
          note: 'Firma HMAC mediante un alias. Las pruebas no envían datos a los destinos.',
        },
      ),
      Entregas: list(
        'Historial de entregas',
        'ID|Evento|HTTP|Intentos|Estado',
        ['EV-108|payment.success|200|1|Entregado', 'EV-107|trial.started|503|2|Fallido'],
        {
          actions: [
            {
              ...task('Reintentar', {}, 'Entregado'),
              when: (r) => r[4] === 'Fallido',
              apply: (r) => {
                r[2] = '200'
                r[3]++
              },
            },
          ],
          history: true,
        },
      ),
    },
  },
}
