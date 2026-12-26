import { list, task, approval, reason, start, end, territory, platforms, plan } from './model.js'
import { esc, movies, scene, box, detail, link, field, select, cards, line, label } from './ui.js'

const types = ['Película', 'Serie', 'Animado']
const states = [
  'Publicado',
  'Oculto',
  'Borrador',
  'Programado',
  'Licencia vencida',
  'Sin póster',
  'Error de stream',
]
const data = Object.entries(movies).map(([id, title], i) => [
  title,
  'XS-' + id,
  types[[4, 14, 16, 22].includes(+id) ? 1 : +id >= 18 ? 2 : 0],
  [2024, 2022, 2014, 2023, 2023, 2016, 2008, 2021, 2017, 2024, 2024, 2010][i],
  i === 4 ? 'Sin póster' : states[i % 7],
  8700 - i * 370,
  i === 6 ? '4,8 %' : '0,1 %',
  i === 4 ? 'Vencida' : 'Vigente',
  i % 2 ? 'EE. UU.' : 'España',
  i % 2 ? 'Español' : 'Inglés',
  i % 2 ? '13+' : '16+',
  'Atlas Films',
  i % 2 ? 'ES · EN' : 'ES',
  '8,' + (i % 9),
  [4, 14, 16, 22].includes(+id) ? 16 : 0,
])
const publish = {
  ...task('Publicar', {}, 'Publicado'),
  check: (r) => (r && r[7] === 'Vencida' ? 'Renueva primero la licencia.' : ''),
}
const catalog = (type) => ({
  panes: {
    Inventario: list(
      'Inventario de títulos',
      'Título|ID|Tipo|Año|Estado|Vistas 30 d|Errores|Licencia|País|Audio|Edad|Proveedor|Subtítulos|Puntuación|Episodios',
      data,
      {
        scope: (r) => !type || r[2] === type,
        filters: ['Estado', 'Año', 'País', 'Audio', 'Edad', 'Proveedor', 'Subtítulos'],
        covers: true,
        hide: ['País', 'Audio', 'Edad', 'Proveedor', 'Subtítulos', 'Puntuación', 'Episodios'],
        bulk: [
          publish,
          task('Ocultar', {}, 'Oculto'),
          task('Etiquetar', { Colección: '', Etiqueta: '' }),
          task('Refrescar', { Metadatos: true, Miniaturas: true }),
          task('Probar stream', {}, 'En revisión'),
        ],
        detail: (r) => link('editor/' + r[1], 'Editar título'),
        related: ['catalogo-qc', 'subida', 'edades'],
      },
    ),
    Novedades: list(
      'Sincronización diaria',
      'Fecha|Títulos|Episodios|Duplicados|Estado',
      ['26 dic|14|32|3|Completado', '25 dic|18|21|2|Completado'],
      {
        actions: [task('Sincronizar', { Optimizar: true, 'Conservar edición manual': true }, 'En cola')],
        related: ['catalogo-qc'],
        history: true,
      },
    ),
  },
})
const selected = () => data.find((r) => r[1] === location.hash.split('/')[1]) || data[5]
const locale = ['es-419', 'es-ES', 'en', 'pt-BR']
const metadata = {
  Título: '',
  Sinopsis: 'textarea:',
  Reparto: '',
  Dirección: '',
  Géneros: '',
  Etiquetas: '',
  Idioma: locale,
  TMDB: '',
  IMDb: '',
  EIDR: '',
  ISAN: '',
  'Proteger al sincronizar': true,
}
const multi = {
  Plataforma: ['Todas', ...platforms],
  País: territory,
  Idioma: locale,
  Perfil: ['Adulto', 'Infantil'],
  Suscripción: ['Visitante', 'Trial', ...plan],
  Desde: start,
  Hasta: end,
}
const rails = {
  Fila: '',
  Tipo: ['Manual', 'Regla dinámica', 'Seguir viendo', 'Porque viste', 'Top 10', 'Patrocinada'],
  Regla: 'Año 2026 · Acción · Nota > 7,5',
  ...multi,
}
const drm = {
  KID: '',
  Protección: ['Widevine L1', 'Widevine L3', 'FairPlay', 'PlayReady'],
  Destino: ['CDN', 'S3', 'R2'],
}
const tv = {
  Canal: '',
  Categoría: ['Cine', 'Series', 'Deportes', 'Noticias', 'Familia'],
  Posición: 1,
  Logo: 'url:https://example.com/logo',
  Principal: 'url:https://example.com/live',
  Respaldo: 'url:https://example.com/backup',
  'Failover automático': true,
  Restringido: false,
}
const featured = () => location.hash.startsWith('#editor')?selected():data[0]
const featureArt = () => {
  const id=Number(featured()[1].split('-')[1])
  return [5,16,22].includes(id)?'/admin/art/'+id+'.webp':scene(id)
}
const preview = () =>
  box(
    'Vista previa',
    select(
      'Dispositivo',
      ['Roku · 1920 × 1080', 'Android TV · 1920 × 1080', 'PWA · escritorio', 'PWA · móvil'],
      'id="x-device"',
    ) +
      `<div class="x-device"><div class="spotlight" style="--image:url('${featureArt()}')"><div><small>Xstream</small><h2>${esc(featured()[0])}</h2></div></div>${cards([0, 1, 14, 18, 35, 4])}</div>`,
  )
const versions = list(
  'Versiones editoriales',
  'Versión|Autor|Fecha|Estado',
  ['v6|Nora Gil|26 dic|Borrador', 'v5|Luz Vidal|21 dic|Publicado', 'v4|Luz Vidal|14 dic|Archivado'],
  { actions: [task('Recuperar versión', reason, 'Restaurado')], history: true },
)
const calendar = list(
  'Agenda operativa',
  'Evento|Fecha|Tipo|Responsable|Estado',
  [
    'Flow|2026-12-28|Estreno|Editorial|Sin subtítulos',
    'Invierno|2026-12-30|Portada|Marketing|Programado',
    'Copa|2027-01-02|PPV|Operaciones|Programado',
    'Base de datos|2027-01-04|Mantenimiento|Infraestructura|Programado',
  ],
  {
    filters: ['Tipo', 'Estado'],
    create: task(
      'Programar evento',
      {
        Evento: '',
        Fecha: 'date:2026-12-28',
        Tipo: ['Estreno', 'Portada', 'Licencia', 'PPV', 'Campaña', 'Mantenimiento', 'Versión'],
        Responsable: '',
        Sincronización: ['iCal', 'Google Calendar', 'Slack'],
      },
      'Programado',
    ),
    actions: [
      task(
        'Revisar requisitos',
        { Póster: true, Subtítulos: true, 'Audio español': true, Licencia: true, Responsable: '' },
        'Verificado',
      ),
    ],
  },
)
const month = () =>
  box(
    'Calendario mensual',
    field('Mes', '2026-12', 'month', 'id="x-month"') + '<div id="month-grid">' + monthGrid('2026-12') + '</div>',
  )
function monthGrid(v) {
  const [year, m] = v.split('-').map(Number)
  const days = new Date(year, m, 0).getDate(),
    offset = (new Date(year, m - 1, 1).getDay() + 6) % 7
  const events = calendar.rows.filter((r) => r[1].startsWith(v + '-'))
  return (
    `<div class="x-month">${['L', 'M', 'X', 'J', 'V', 'S', 'D'].map((day) => '<time>' + day + '</time>').join('')}${'<span></span>'.repeat(offset)}${Array.from({ length: days }, (_, i) => `<time class="${events.some((r) => +r[1].slice(-2) === i + 1) ? 'event' : ''}">${i + 1}</time>`).join('')}</div>` +
    events.map((r) => line(esc(r[1]), detail(esc(r[0]), esc(r[3])), label(esc(r[4])))).join('')
  )
}
document.addEventListener('change', ({ target }) => {
  if (target.id === 'x-month' && target.value)
    document.querySelector('#month-grid').innerHTML = monthGrid(target.value)
  if (target.id === 'x-device') document.querySelector('.x-device').dataset.layout = target.selectedIndex
})
const license = {
  Titular: '',
  Ventana: ['SVOD', 'AVOD', 'TVOD', 'PVOD', 'Catch-up', 'Live'],
  Exclusiva: false,
  Permitidos: 'MX, CO',
  Excluidos: 'ES',
  Desde: start,
  Hasta: end,
  Zona: ['UTC', 'Local'],
  'Retirar y revocar al vencer': true,
  'Avisos (días)': '60, 30, 15, 7',
  Dispositivo: platforms,
  DRM: ['L1 sobre 720p', 'L3'],
  Audio: locale,
  Subtítulos: locale,
  Descargas: 3,
  Acuerdo: ['Tarifa fija', 'Mínimo garantizado', 'Por minutos'],
  'PDF firmado': 'file:',
}

export const editorial = {
  catalogo: catalog(),
  peliculas: catalog('Película'),
  series: catalog('Serie'),
  animados: catalog('Animado'),
  editor: {
    context: () => selected()[1],
    panes: () => ({
      Metadatos: list(
        'Edición protegida',
        'Título|ID|Tipo|Año|Estado|Vistas 30 d|Errores|Licencia|País|Audio|Edad|Proveedor|Subtítulos|Puntuación|Episodios',
        [selected()],
        {
          covers: true,
          hide: [
            'Vistas 30 d',
            'Errores',
            'País',
            'Audio',
            'Edad',
            'Proveedor',
            'Subtítulos',
            'Puntuación',
            'Episodios',
          ],
          actions: [
            task('Editar ficha', metadata, 'Borrador'),
            task('Enviar a QC', {}, 'En QC'),
            task('Aprobar', {}, 'Aprobado'),
            task('Programar', { Desde: start }, 'Programado'),
            publish,
            task('Archivar', reason, 'Archivado'),
          ],
          related: ['catalogo-qc', 'licencias'],
        },
      ),
      Episodios: list(
        'Marcadores de reproducción',
        'Temporada|Episodio|Intro|Fin|Resumen|Créditos',
        ['1|1|00:30|01:12|00:15|42:06', '1|2|00:45|01:27|00:19|46:20'],
        {
          actions: [task('Editar tiempos', { Intro: '00:30', Fin: '01:12', Resumen: '00:15', Créditos: '42:06' })],
        },
      ),
      Arte: list(
        'Paquete gráfico',
        'Formato|Tamaño|Peso|Estado',
        [
          'Póster 2:3|1200 × 1800|320 KB|Verificado',
          'Fondo 16:9|1920 × 1080|740 KB|Verificado',
          'Logo PNG / SVG|840 × 200|84 KB|Verificado',
          'Cuadrado|1024 × 1024|260 KB|Verificado',
          'Hero móvil|1080 × 1920|960 KB|Pendiente',
          'Hero TV|3840 × 2160|1,9 MB|Verificado',
        ],
        {
          actions: [
            task('Reemplazar', { Imagen: 'file:', Idioma: locale, 'Regenerar miniaturas': true }, 'En revisión'),
          ],
        },
      ),
      'Vista previa': { view: preview },
      Historial: versions,
    }),
  },
  subida: {
    panes: {
      Ingesta: list(
        'Fuentes y validación ffprobe',
        'Fuente|Códec|Bitrate|FPS|Color|Audio|Estado',
        ['Dune.mkv|HEVC|28 Mbps|24|HDR10|5.1|Verificado', 'Flow.mov|H.264|18 Mbps|25|SDR|2.0|Pendiente'],
        {
          create: task(
            'Importar',
            {
              Fuente: '',
              Método: ['S3', 'R2', 'MinIO', 'TUS', 'URL', 'SFTP', 'Carpeta vigilada', 'Proveedor'],
              'Reanudar por partes': true,
            },
            'En cola',
          ),
          actions: [task('Validar formato', {}, 'Verificado')],
        },
      ),
      Codificación: list(
        'Escalera ABR y empaquetado',
        'Perfil|Códec|Salida|Audio|Subtítulos|Estado',
        ['2160p', '1080p', '720p', '480p', '360p'].map((p) => [
          p,
          'HEVC',
          'HLS + DASH',
          'es-419',
          'WebVTT',
          'Activo',
        ]),
        {
          actions: [
            task('Configurar', {
              Códec: ['H.264', 'HEVC', 'AV1'],
              Salida: ['HLS + DASH', 'HLS', 'DASH CMAF'],
              Audio: locale,
              Subtítulos: ['WebVTT', 'TTML', 'CEA-608'],
              'Sincronizar audio': true,
              'Miniaturas de avance': true,
            }),
            task('Asociar DRM', drm, 'Protegido'),
          ],
        },
      ),
      Trabajos: list(
        'Cola de FFmpeg',
        'Trabajo|Worker|Prioridad|Tiempo restante|Tamaño|Estado',
        ['J-17|GPU 01|Alta|8 min|13 GB|En curso', 'J-18|CPU 03|Media|—|5 GB|Fallido'],
        {
          detail: (r) =>
            detail('Registro FFmpeg', r[5] === 'Fallido' ? 'Audio inválido · pista 2' : 'Codificación en curso'),
          actions: [
            task('Reintentar', { Prioridad: ['Alta', 'Media', 'Baja'] }, 'En cola'),
            task('Publicar en CDN', drm, 'Publicado'),
          ],
          related: ['origenes-media'],
        },
      ),
    },
  },
  licencias: {
    panes: {
      Contratos: list(
        'Ventanas de exhibición',
        'Titular|Ventana|Permitidos|Hasta|Acuerdo|Estado',
        [
          'Atlas Films|SVOD|MX, CO|2026-12-31|Por minutos|Por vencer',
          'Prisma|Live|CO|2027-02-15|Tarifa fija|Activo',
        ],
        {
          create: task('Nuevo contrato', license),
          actions: [task('Renovar', license, 'Vigente'), approval('Retirar y revocar', 'Retirado')],
          related: ['geopoliticas', 'royalties', 'legal-contratos'],
        },
      ),
    },
  },
  portada: {
    panes: {
      Carruseles: list(
        'Filas por audiencia',
        'Fila|Tipo|Plataforma|País|Perfil|Estado',
        ['Estrenos|Regla dinámica|PWA|México|Adulto|Publicado', 'Familia|Manual|Roku|España|Infantil|Borrador'],
        {
          create: task('Añadir fila', rails, 'Borrador'),
          actions: [task('Editar segmento', rails), task('Programar', { Desde: start, Hasta: end }, 'Programado')],
        },
      ),
      'Vista previa': { view: preview },
      Historial: versions,
    },
  },
  calendario: { panes: { Mes: { view: month }, Agenda: calendar } },
  canales: {
    panes: {
      Señales: list(
        'Sondas de reproducción',
        'Canal|Categoría|Posición|Bitrate|Resolución|Audio|HTTP|Latencia|Estado',
        [
          'X Cine|Cine|1|5 Mbps|1080p|Sí|200|92 ms|Activo',
          'X Series|Series|2|4 Mbps|1080p|Sí|200|185 ms|Lento',
          'X Noticias|Noticias|3|0 Mbps|720p|No|504|2100 ms|Congelado',
        ],
        {
          filters: ['Categoría', 'Estado'],
          create: task('Nueva señal', tv),
          actions: [task('Editar señales', tv), task('Ocultar', {}, 'Oculto'), task('Publicar', {}, 'Publicado')],
          detail: (r) =>
            `<img class="landscape" alt="Fotograma de ejemplo" src="${scene(r[0] === 'X Cine' ? 0 : 14)}">`,
        },
      ),
      Programación: list(
        'Guía, derechos y playout FAST',
        'Canal|EPG|Proveedor|Huecos|Estado',
        ['X Cine|XC-1|XMLTV|0 min|Activo', 'X Series|XS-2|Gracenote|30 min|Revisar'],
        {
          actions: [
            task('Mapear EPG', {
              EPG: '',
              Proveedor: ['XMLTV', 'Gracenote', 'Proveedor'],
              'Catch-up': true,
              Timeshift: true,
              'Start-over': true,
              'Cloud DVR': false,
            }),
            task('Programar blackout', { País: territory, Desde: start, Hasta: end }, 'Programado'),
            task('Playout FAST', { Título: Object.values(movies), Desde: start, 'Marcador SCTE-35': true }),
          ],
        },
      ),
    },
  },
  edades: {
    panes: {
      Equivalencias: list(
        'Clasificación territorial',
        'Edad|MPA / TV-PG|RTC|ICAA|DJCTQ|INCAA|PEGI',
        [
          'TP|G|AA|A|L|ATP|3',
          '7+|PG|A|7|10|ATP|7',
          '13+|PG-13|B|12|12|13|12',
          '16+|TV-14|B15|16|16|16|16',
          '18+|R|C|18|18|18|18',
        ],
        {
          actions: [
            task('Descriptores', {
              Violencia: false,
              Lenguaje: false,
              Sexo: false,
              Drogas: false,
              'Luces estroboscópicas': false,
            }),
          ],
        },
      ),
      Restringido: list(
        'Protección de menores',
        'Catálogo|Cantidad|PIN|Estado',
        [
          'Títulos restringidos|382|Obligatorio|Protegido',
          'Canales restringidos|44|Obligatorio|Protegido',
          'Sin clasificar|8|Obligatorio|Bloqueado',
        ],
        {
          actions: [
            task('Política de PIN', {
              Intentos: 5,
              'Espera (min)': 15,
              'Sesión privada (min)': 30,
              'Verificación COPPA': true,
              'Bloquear sin clasificación': true,
            }),
          ],
        },
      ),
    },
  },
}
