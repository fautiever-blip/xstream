import { list, task, approval, reason, territory, plan, platforms, start, end } from './model.js'
import { esc, box, grid, select, field, progress, tiles, line, link, cards, split, label, timeline } from './ui.js'

const dimensions = {
  Plataforma: platforms,
  Versión: ['0.7.2', '0.7.1', '1.2.1'],
  País: territory,
  Región: ['Norte', 'Centro', 'Sur'],
  Ciudad: ['CDMX', 'Bogotá', 'Madrid'],
  'ISP / ASN': ['Fibra · AS64500', 'Cable · AS64501'],
  Contenido: ['Película', 'Serie', 'Animado', 'Live TV', 'Adultos'],
  Códec: ['HEVC', 'H.264'],
  Plan: plan,
}
const periods = ['15 min', '1 hora', '24 horas', '7 días', '30 días', '90 días', '12 meses', 'Personalizado']
function breakdown(dimension) {
  return dimensions[dimension]
    .slice(0, 6)
    .map((s, i) => progress(s, [38, 24, 17, 11, 6, 4][i] + ' %', [38, 24, 17, 11, 6, 4][i]))
    .join('')
}
function numbers() {
  const selector = document.querySelector('#period')
  const dates = document.querySelectorAll('.x-range input')
  const custom = dates.length ? Math.max(1, (dates[1].valueAsNumber - dates[0].valueAsNumber) / 86400000 + 1) : 7
  const factor = [0.015, 0.05, 1, 7, 30, 90, 365, custom][selector?.selectedIndex ?? 0] || 1
  const delta = ['+ 8,2 %', '+ 4,8 %', '+ 9,4 %', '+ 16,5 %'][
    document.querySelector('#compare')?.selectedIndex || 0
  ]
  return tiles([
    ['Horas vistas', Math.round(4582 * factor).toLocaleString('es-MX'), 'clock-counter-clockwise', delta, 'good'],
    ['Concurrencia', '1.284', 'broadcast', 'Media · 864'],
    ['Sesión media', '42 min', 'play', '2,4 por usuario'],
    ['Finalización', '76,4 %', 'seal-check', '+ 3,1 puntos', 'good'],
  ])
}
const audience = () =>
  box(
    'Audiencia',
    grid(
      select('Intervalo', periods, 'id="period"'),
      select(
        'Comparar con',
        ['Periodo anterior', 'Semana anterior', 'Mes anterior', 'Año anterior'],
        'id="compare"',
      ),
    ) +
      '<div class="form-grid x-range" hidden>' +
      field('Desde', '2026-12-01', 'date') +
      field('Hasta', '2026-12-26', 'date') +
      '</div>',
  ) +
  '<div id="x-numbers">' +
  numbers() +
  '</div>' +
  split(
    box(
      'Usuarios activos',
      progress('Diarios · DAU', '3.284', 28) +
        progress('Semanales · WAU', '7.214', 61) +
        progress('Mensuales · MAU', '11.720', 100) +
        line('DAU / MAU', label('28 %', 'good')),
      link('reportes-bi', 'Reportes BI'),
    ),
    box(
      'Distribución',
      select('Desglosar por', Object.keys(dimensions), 'id="dimension"') +
        '<div id="x-breakdown" class="stack">' +
        breakdown('Plataforma') +
        '</div>',
    ),
    'balanced',
  )
const signals = ['Historial', 'Finalización', 'Favoritos', 'Tendencias', 'Similitud']
const journey = {
  Nombre: '',
  Canal: [
    'Bandeja in-app',
    'Web Push',
    'FCM',
    'APNs',
    'SES',
    'Resend',
    'Postmark',
    'SMS',
    'WhatsApp',
    'Banner TV',
    'Modal PWA',
  ],
  Disparador: [
    'Trial vence en 3 días',
    'Cobro fallido · días 1, 3 y 7',
    'Inactividad · 14 días',
    'Nuevo episodio',
    'Registro QR abandonado',
  ],
  Segmento: plan,
  'Límite semanal': 2,
  'Solo con consentimiento': true,
  'Respetar bajas': true,
  Desde: start,
  Hasta: end,
}
const experiment = {
  Nombre: '',
  Tipo: ['Póster', 'Orden de filas', 'Precios', 'Prueba', 'Onboarding', 'Reproductor'],
  Variantes: 2,
  Asignación: ['Usuario', 'Dispositivo'],
  'Muestra (%)': 50,
  'Límite de bajas (%)': 3,
  'Errores máximos (%)': 1,
}
const audienceData = list(
  'Adquisición y consumo',
  'Título|Tipo|Horas|Inicios|Finalización|Primera vista',
  [
    'Dune: Parte dos|Película|4056|2700|81 %|214',
    'Arcane|Serie|3120|5300|78 %|190',
    'X Cine|Live TV|2830|3520|64 %|142',
  ],
  {
    filters: ['Tipo'],
    covers: true,
    pdf: true,
    chart: [61, 92, 118, 135, 177, 190, 215],
    chartTitle: 'Espectadores por hora',
    detail: () =>
      box(
        'Permanencia por minuto',
        [100, 94, 82, 71, 63, 58].map((n, i) => progress('Minuto ' + i, n + ' %', n)).join(''),
      ),
  },
)
const revenue = list(
  'Distribución del ingreso',
  'Plan|Ciclo|País|Pasarela|Origen|Moneda|Cambio|USD|Conversión',
  [
    'Casa|Mensual|México|Stripe|QR Flyer|MXN|18,10|6400|28 %',
    'Premium|Anual|España|Apple IAP|Orgánico|EUR|0,95|4180|32 %',
    'Individual|Trimestral|Colombia|Google Play|Vendedor|COP|4200|3290|21 %',
    'Casa|Mensual|México|Roku Pay|Campaña|MXN|18,10|4550|25 %',
  ],
  { filters: ['Plan', 'Ciclo', 'País', 'Pasarela', 'Origen'], related: ['contabilidad', 'costos-margen'] },
)
const perf = list(
  'Calidad de inicio y reproducción',
  'Modo|Inicio|Códec|p50|p95|p99|Rebuffer|Cortes/h|Duración|VSF|VPF|Fallback|Bitrate|Cambios/h',
  [
    'VOD|Frío|HEVC|1,1 s|2,4 s|3,8 s|0,8 %|0,5|1,1 s|0,2 %|0,1 %|2 %|5 Mbps|1,5',
    'Live|Precarga|H.264|0,8 s|1,6 s|2,9 s|0,6 %|0,4|0,9 s|0,3 %|0,2 %|0 %|3 Mbps|1,2',
    'Live|Frío|HEVC|1,4 s|2,7 s|4,2 s|1,2 %|0,8|1,4 s|0,6 %|0,4 %|4 %|6 Mbps|1,8',
  ],
  {
    filters: ['Modo', 'Inicio', 'Códec'],
    detail: () =>
      box(
        'Resolución',
        ['480p', '720p', '1080p', '4K']
          .map((k, i) => progress(k, [5, 25, 54, 16][i] + ' %', [5, 25, 54, 16][i]))
          .join(''),
      ),
  },
)
export const insights = {
  analytics: {
    panes: {
      Audiencia: { view: audience },
      Contenido: audienceData,
      Cohortes: list(
        'Retención por mes de alta',
        'Cohorte|D1|D7|D30|M3|M6',
        ['Abril|92 %|85 %|74 %|61 %|54 %', 'Mayo|90 %|81 %|71 %|60 %|52 %', 'Junio|93 %|88 %|78 %|67 %|58 %'],
        { pdf: true },
      ),
      Conversión: list(
        'De la visita a la renovación',
        'Canal|Visita|Registro|Activación|Primer vídeo|Pago|Renovación',
        ['QR Flyer|8310|5520|3485|2420|1420|912', 'Web|6190|4620|2342|2090|985|650'],
        { funnel: 1, pdf: true },
      ),
      'Sin resultados': list(
        'Búsquedas sin coincidencias',
        'Término|País|Consultas|Usuarios',
        ['Cine de autor|México|385|293', 'Fútbol local|Colombia|241|186'],
        { related: ['catalogo'] },
      ),
    },
  },
  negocio: {
    panes: {
      Ingresos: revenue,
      Indicadores: list('Economía de la suscripción', 'Métrica|Diciembre|Noviembre|Detalle', [
        'MRR|$18.420|$16.990|Ingreso mensual',
        'ARR|$221.040|$203.880|Anualizado',
        'MRR neto nuevo|$1.430|$3.080|+1840 altas +340 expansión −250 contracción −500 bajas',
        'ARPU|$9,2|$8,7|Por usuario',
        'ARPPU|$12,1|$11,9|Por cuenta de pago',
        'LTV|$116|$112|Valor de vida',
        'CAC|$29|$31|Adquisición',
        'LTV / CAC|4×|3,6×|Retorno',
        'Recuperación|3,2 meses|3,6 meses|Inversión inicial',
        'Margen bruto|65 %|61 %|Costos e impuestos descontados',
      ]),
      Bajas: list('Abandono por cohorte', 'Origen|Voluntario|Involuntario|Recuperado|Retención', [
        'Orgánico|1,2 %|0,7 %|78 %|92 %',
        'QR Flyer|1,5 %|1,1 %|72 %|88 %',
        'Vendedor|1,8 %|0,4 %|84 %|90 %',
        'Campaña|1,6 %|1,3 %|64 %|82 %',
      ]),
      Proyección: list('Próximas renovaciones', 'Horizonte|Renovaciones|Bruto|Cupones|Neto', [
        '30 días|1380|$17.400|$675|$16.725',
        '60 días|2800|$35.640|$980|$34.660',
        '90 días|4220|$53.425|$1340|$52.085',
      ]),
    },
  },
  calidad: {
    panes: {
      Telemetría: perf,
      Diagnóstico: list(
        'Sesiones con errores',
        'Sesión|Código|País|Ciudad|ISP / ASN|PoP|Plataforma|Versión|Modelo|Título',
        ['502', '503', '504', 'DECODER', 'MEDIA_ERR_NETWORK'].map((s, i) => [
          'S-20' + (i + 1),
          s,
          i % 2 ? 'Colombia' : 'México',
          i % 2 ? 'Bogotá' : 'CDMX',
          'Fibra · AS64500',
          i % 2 ? 'BOG' : 'MEX',
          platforms[i],
          '0.7.2',
          i % 2 ? 'Bravia' : 'Ultra',
          i % 2 ? 'X Cine' : 'Dune',
        ]),
        {
          filters: ['País', 'Ciudad', 'ISP / ASN', 'PoP', 'Plataforma', 'Versión', 'Modelo', 'Título'],
          detail: (r) =>
            timeline([
              ['0 ms', 'Solicitud', esc(r[0])],
              ['210 ms', 'Resolución', 'Media A'],
              ['1230 ms', 'Primer fotograma', 'HEVC'],
              ['4,2 s', r[1], 'Cambio a respaldo'],
            ]),
        },
      ),
      Pipeline: list(
        'Latencia por etapa',
        'Etapa|p50|p95|p99',
        [
          'resolve',
          'vod.start',
          'vod.probe',
          'vod.index',
          'vod.first.download',
          'vod.first.encode',
          'live.signal',
          'portal.routing',
        ].map((p, i) => [p, 12 + i * 8 + ' ms', 83 + i * 17 + ' ms', 151 + i * 21 + ' ms']),
        {
          chart: [92, 98, 104, 182, 148, 131, 105],
          chartTitle: 'Latencia p95 · ms',
          related: ['nodos', 'origenes-media'],
        },
      ),
    },
  },
  campanas: {
    panes: {
      Automatizaciones: list(
        'Recorridos de comunicación',
        'Nombre|Canal|Disparador|Límite semanal|Estado',
        ['Primer pago|Email|Trial vence en 3 días|2|Activo', 'Regreso|FCM|Inactividad · 14 días|1|Programado'],
        {
          create: approval('Crear campaña', 'Programado', journey),
          actions: [task('Pausar', reason, 'Pausado')],
          related: ['atribucion-ventas'],
        },
      ),
      Conversión: list('Rendimiento de campañas', 'Campaña|Entrega|Apertura|Clic|Conversión', [
        'CINE10|98 %|42 %|18 %|7,2 %',
        'PREMIERE|94 %|33 %|14 %|6,1 %',
      ]),
    },
  },
  pruebas: {
    panes: {
      Experimentos: list(
        'Resultados y significancia',
        'Nombre|Tipo|Variantes|p-value|IC 95 %|SRM|Estado',
        [
          'Hero principal|Póster|2|0,021|+2 a +6 %|0,4 %|Activo',
          'Precarga|Reproductor|3|0,125|−1 a +3 %|1,1 %|En revisión',
        ],
        {
          create: task('Crear experimento', experiment, 'Borrador'),
          actions: [task('Iniciar prueba', experiment, 'Activo'), task('Finalizar', reason, 'Finalizado')],
        },
      ),
      Recomendaciones: list(
        'Pesos del motor',
        'Señal|Peso (%)|Estado',
        signals.map((s, i) => [s, [35, 25, 18, 12, 10][i], 'Activo']),
        {
          actions: [
            task('Ajustar señal', {
              'Peso (%)': 20,
              'Priorizar estrenos': true,
              'Fijar título': 'Flow',
              Excluir: 'Dark',
              'Diversidad editorial': true,
            }),
          ],
        },
      ),
      Simulador: {
        view: () =>
          box(
            'Recomendaciones por cuenta',
            select('ID de usuario', ['0842', '0843', '0844'], 'id="x-recommend"') +
              '<div id="x-suggestions">' +
              cards([14, 4, 18, 0, 35, 1]) +
              '</div>',
          ),
      },
    },
  },
}
document.addEventListener('change', ({ target }) => {
  if (target.id === 'dimension') document.querySelector('#x-breakdown').innerHTML = breakdown(target.value)
  if (target.closest('.x-range') || ['period', 'compare'].includes(target.id)) {
    document.querySelector('.x-range').hidden = document.querySelector('#period').value !== 'Personalizado'
    document.querySelector('#x-numbers').innerHTML = numbers()
  }
  if (target.id === 'x-recommend')
    document.querySelector('#x-suggestions').innerHTML = cards(
      [
        [14, 4, 18, 0, 35, 1],
        [2, 16, 5, 1, 4, 0],
        [44, 30, 35, 18, 0, 14],
      ][target.selectedIndex],
    )
})
