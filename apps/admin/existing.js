import {
  esc,
  icon,
  box,
  line,
  row,
  avatar,
  detail,
  label,
  link,
  notice,
  tiles,
  scene,
  movies,
  timeline,
  split,
} from './ui.js'
import {
  list,
  task,
  approval,
  reason,
  territory,
  platforms,
  start,
  end,
  plan,
  gateways,
  cadence,
  session,
  clients,
  clientColumns,
  allowed,
} from './model.js'
import { editorial } from './editorial.js'
import { insights } from './insights.js'
import { commercial, finance, sellers } from './commercial.js'
import { governance } from './governance.js'
import { infrastructure } from './infrastructure.js'

const teamHome = {
  Comercial: 'vendedores',
  Vendedor: 'vendedores',
  Infraestructura: 'nodos',
  Seguridad: 'seguridad-soc',
  Finanzas: 'contabilidad',
  Legal: 'legal-contratos',
  Editorial: 'catalogo-qc',
  Marketing: 'campanas',
  Soporte: 'soporte',
  Analista: 'analytics',
  Auditor: 'equipo',
}
const alerts = [
  ['usuarios/aprobaciones', 'Altas por aprobar', '2 solicitudes de PWA', 'user-plus'],
  ['logs-incidentes/incidencias', 'P1 · Señal degradada', 'Bogotá · Sin asignar', 'warning-circle'],
  ['licencias', 'Licencias por vencer', 'Dos títulos en menos de 7 días', 'seal-check'],
  ['pagos', 'Cobros fallidos', 'Un reintento pendiente', 'credit-card'],
  ['privacidad/solicitudes-dsar', 'Derechos de usuario', 'Solicitud con 2 días restantes', 'lock'],
  ['soporte', 'Soporte', 'Un caso escalado a nivel 2', 'lifebuoy'],
]
const home = () => {
  const role = session.role
  const route = teamHome[role]
  const boards = { ...commercial, ...finance, ...governance, ...infrastructure, ...editorial, ...existing }
  const metrics = boards[route]?.metrics
  const quick = Object.keys(boards)
    .filter((k) => k !== 'inicio' && allowed(k))
    .slice(0, 5)
  const shortcuts = route ? quick : ['sesiones', 'usuarios', 'vendedores', 'reportes-bi']
  return (
    (metrics
      ? tiles(typeof metrics === 'function' ? metrics() : metrics)
      : route
        ? ''
        : tiles([
            ['Viendo ahora', '1.284', 'broadcast', '816 VOD · 468 en vivo'],
            ['Salida', '6,4 Gbps', 'share-network', '+ 8 % vs. ayer', 'good'],
            ['Errores', '0,42 %', 'warning-circle', '− 0,12 puntos', 'good'],
            role === 'Dirección'
              ? ['MRR', '$18.420', 'bank', 'Churn · 2,4 %']
              : ['Ingresos de hoy', '$824', 'bank', '+ 6 % vs. ayer', 'good'],
          ])) +
    split(
      `<div class="spotlight" style="--image:url('${scene(0)}')"><div><small>${icon('film-slate')} Xstream · ${role}</small>
       <h2>${route ? 'Mi espacio de trabajo' : 'Portada de Xstream'}</h2>${link(route || (allowed('portada') ? 'portada' : 'negocio'), route ? 'Abrir ' + role : allowed('portada') ? 'Editar portada' : 'Ver negocio')}</div></div>`,
      box(
        'Por atender',
        alerts
          .filter(([k]) => allowed(k))
          .slice(0, 3)
          .map(
            ([k, title, subtitle, g]) =>
              `<a class="x-alert" href="#${k}">${icon(g)}${detail(title, subtitle)}${icon('caret-right')}</a>`,
          )
          .join('') || notice('Tu equipo está al día.'),
      ),
      'balanced',
    ) +
    `<div class="shortcuts">${shortcuts.map((k) => link(k, routeTitles[k] || k.charAt(0).toUpperCase() + k.slice(1), 'arrow-right')).join('')}</div>` +
    (!route || role === 'Infraestructura'
      ? box(
          'Salud de los servicios',
          `<div class="x-status">${['API', 'Backend Media', 'FFmpeg', 'CDN principal', 'CDN alterno', 'Semillas', 'Cloudflare', 'TLS', ...(role === 'Infraestructura' ? [] : ['Pasarelas'])].map((s, i) => `<span class="${[3, 7].includes(i) ? 'warn' : ''}">${s} · ${i === 3 ? 'Lento' : i === 7 ? '5 días' : 'OK'}</span>`).join('')}</div>`,
          link('estado', 'Ver estado'),
        )
      : '') +
    (!route
      ? box(
          'Actividad del día',
          line('32 altas · 4 bajas · 16 pruebas', 'Ingresos hace 7 días · $735'),
          link('analytics', 'Analytics'),
        )
      : '')
  )
}
let routeTitles = {}
export function setTitles(map) {
  routeTitles = map
}
const subscription = {
  Plan: plan,
  Ciclo: cadence,
  'Renovación automática': true,
  'Gracia (días)': 3,
  'Vencimiento UTC': end,
}
const activate = task('Activar', { Plan: plan }, 'Activo')
const suspend = task('Suspender', reason, 'Suspendido')
const courtesy = task('Extender', { Días: 3, ...reason }, 'Activo')
courtesy.check = (_, v) => (session.role === 'Soporte' && +v.Días > 7 ? 'Soporte puede extender hasta 7 días.' : '')
courtesy.apply = (r, v) => {
  const d = new Date(r[5])
  if (!Number.isNaN(+d)) {
    d.setUTCDate(d.getUTCDate() + Number(v.Días))
    r[5] = d.toISOString().slice(0, 10)
  }
}
const accountActions = [
  activate,
  suspend,
  courtesy,
  task('Notificar', { Mensaje: 'textarea:' }),
  task('Segmentar', { Segmento: '' }),
  approval('Fusionar', null, { 'Cuenta principal': '' }),
]
const people = {
  avatar: true,
  hide: clientColumns.split('|').slice(8),
  filters: ['Estado', 'Plan', 'País', 'Vencimiento', 'Pago'],
  open: (r) => 'cliente/' + r[1],
}
const customer = () => clients.find((r) => r[1] === (location.hash.split('/')[1] || '0842')) || clients[0]
const households = new WeakMap()
const sessionIds = ['S-201', 'S-202', 'S-203', 'S-204']
const devices = clients.map((r, i) => [
  'TV-' + (710 + i),
  r[0],
  platforms[i],
  '0.7.' + (i % 3),
  [1, 4, 15, 46, 62, 95, 121, 30][i],
  i === 5 ? 'Revocado' : i === 1 ? 'Por vencer' : 'Activo',
  r[13],
  r[5],
  ['Ultra', 'Bravia', 'Chrome', 'Tizen'][i % 4],
  '1080p · HEVC',
  r[11],
  r[3],
  i < 3 ? 'Actual' : 'Obsoleta',
])
const revoke = task('Desvincular', reason, 'Revocado')
const streams = sessionIds.map((s, i) => [
  s,
  clients[i][0],
  movies[[0, 14, 2, 18][i]],
  clients[i][3],
  i === 1 ? 'Respaldo' : 'Principal',
  i === 1 ? 'Viaje imposible' : i === 2 ? 'Exceso de pantallas' : 'Activo',
  platforms[i],
  clients[i][11],
  'Principal',
  'AS64500 · Fibra',
  'HEVC · 1080p · 5 Mbps',
  1200 + i * 70 + ' ms',
  i,
  i === 1 ? 'Sí' : 'No',
])
const stop = task(
  'Cortar reproducción',
  { Alcance: ['Reproducción', 'Sesión completa', 'Todas las pantallas'], ...reason },
  'Detenido',
)
const kill = task('Cerrar sesiones y revocar dispositivos', reason)
kill.apply = (r) => {
  for (const d of devices) if (d[1] === r[0]) d[5] = 'Revocado'
  for (const s of streams) if (s[1] === r[0]) s[5] = 'Detenido'
}
const client = () => {
  const c = customer(),
    name = esc(c[0]),
    masked = session.role === 'Soporte'
  const related = streams.filter((s) => s[1] === c[0])
  const linked = table => ({
    ...table, create: null, filters: [], detail: null, scope:r=>r[1]===c[0],
  })
  if (!households.has(c)) households.set(c, [
    ['Principal','18+','Español','Sesión activa','Activo'],
    ['Infantil','7+','Español','Bloqueada','Activo'],
  ])
  const acc = list('Gestión de la cuenta', clientColumns, [c], {
    ...people,
    open: null,
    filters: [],
    actions: [
      task('Cambiar plan', { ...subscription, Prorratear: true }),
      task('Pausar', reason, 'Pausado'),
      activate,
      courtesy,
      task('Restablecer acceso', {
        Medio: ['Correo de verificación', 'Enlace de contraseña', 'PIN parental', 'Revocar sesión privada'],
      }),
      kill,
      task('Añadir nota', { Equipo: ['Soporte', 'Ventas', 'Legal'], Nota: 'textarea:' }),
      task('Ver como cliente', { ...reason, 'Duración (min)': ['5', '10', '15'] }),
    ],
    history: true,
  })
  return {
    Ficha: {
      view: () =>
        split(
          box(
            '',
            line(avatar(c[0]), detail(name, '#' + esc(c[1]) + ' · ' + esc(c[3])), label(esc(c[4]), 'info')) +
              `<div class="membership">${icon('crown')}<h2>Plan ${esc(c[2])}</h2><small>Vence el ${esc(c[5])}</small></div>` +
              row(
                icon('envelope'),
                detail(masked ? '•••••@example.com' : esc(c[9]), 'Correo verificado · ' + esc(c[10])),
              ) +
              row(icon('user-circle'), detail(esc(c[7]), 'QR · ' + esc(c[12]))) +
              row(icon('shield-check'), detail('Identidad verificada', 'Riesgo bajo · UTC−6')) +
              link('usuarios', 'Volver a usuarios'),
          ),
          box(
            'Actividad del hogar',
            related.map((s) => row(icon('play'), detail(esc(s[2]), esc(s[0])), label(s[5], 'info'))).join('') +
              row(
                icon('devices'),
                detail(esc(devices.find((d) => d[1] === c[0])?.[0] || 'Sin dispositivos'), 'Perfil principal'),
              ) +
              row(icon('receipt'), detail(esc(c[6]), 'Último método de pago')) +
              link('cliente/'+c[1]+'/diagnostico', 'Diagnóstico de vídeo'),
          ) +
            box(
              'Historial',
              timeline([
                ['Hoy', 'Sesión en PWA', 'Perfil principal'],
                ['18 dic', 'Suscripción', esc(c[2])],
                ['Registro', 'Alta de cuenta', esc(c[13])],
              ]),
            ),
          'reverse',
        ),
    },
    Operaciones: acc,
    Sesiones: linked(existing.sesiones.panes.Telemetría),
    Pagos: {...linked(existing.pagos.panes.Cobros), actions:[rec]},
    Dispositivos: linked(existing.dispositivos.panes.Equipos),
    Perfiles: list(
      'Control parental y preferencias',
      'Perfil|Edad|Audio|Área privada|Estado',
      households.get(c),
      {
        actions: [
          task('Revocar área privada', { 'Área privada': ['Bloqueada'] }),
          task('Preferencias', { Audio: ['Español', 'Inglés'], Subtítulos: true, 'Reproducción automática': true }),
        ],
      },
    ),
    Diagnóstico: list(
      'Últimos 50 eventos · ' + name,
      'Hora|Evento|Duración|IP|ISP|Códec',
      Array.from({ length: 50 }, (_, i) => [
        '10:' + String(59 - i),
        ['play', 'stall', 'fallback', '502', 'resume'][i % 5],
        i * 2 + 35 + ' ms',
        c[11],
        'AS64500',
        i % 2 ? 'HEVC' : 'H.264',
      ]),
      { filters: ['Evento'], related: ['calidad', 'sesiones'] },
    ),
  }
}
const rec = task('Reembolsar', { Tipo: ['Total', 'Parcial'], 'Importe USD': 12.99, ...reason }, 'Reembolsada')
rec.check = (r, v) => {
  const amount=Number(v['Importe USD'])
  if (session.role==='Soporte' && amount>15) return 'Para importes superiores a USD 15, deriva el caso a Finanzas.'
  if (v.Tipo==='Total' && amount!==Number(r[3])) return 'Elige Parcial si vas a devolver solo una parte.'
  return amount<=0 || amount>Number(r[3]) ? 'El reembolso debe estar dentro del importe cobrado.' : ''
}
rec.when = (r) => r[4] === 'Pagada'
const coupons = {
  Código: '',
  Tipo: ['Cupón', 'Tarjeta física', 'Tarjeta digital', 'Voucher'],
  Plan: plan,
  País: territory,
  Vendedor: 'Ana Ruiz',
  Cantidad: 100,
  'Solo nuevos': true,
  'Límite por usuario': 1,
  'PIN de un uso': true,
  Hasta: end,
}
const assignment = {
  Prioridad: ['P1', 'P2', 'P3', 'P4'],
  Equipo: ['Técnico TV', 'Facturación', 'Contenido', 'Legal'],
  Agente: '',
  Estado: ['Nuevo', 'Abierto', 'Pendiente cliente', 'Escalado Tier 2', 'Resuelto', 'Cerrado'],
}
const tickets = list(
  'Bandeja multicanal',
  'Ticket|Cliente|Canal|Prioridad|Equipo|SLA|Estado',
  ['TV', 'PWA', 'Email', 'Chat', 'WhatsApp', 'Formulario web'].map((s, i) => [
    'TK-' + (838 - i),
    clients[i][0],
    s,
    'P' + ((i % 4) + 1),
    assignment.Equipo[i % 4],
    i === 0 ? 'Vencido' : 12 + i * 6 + ' min',
    assignment.Estado[i],
  ]),
  {
    filters: ['Estado', 'Canal', 'Prioridad', 'Equipo'],
    history: true,
    detail: (r) => {
      const c = clients.find((c) => c[0] === r[1])
      return c
        ? box(
            'Contexto técnico',
            detail(esc(c[2]) + ' · ' + esc(c[6]), 'Roku · 0.7.2 · AS64500 · Error 502 · Resolución en 2 h') +
              link('cliente/' + c[1], 'Ver ficha'),
          )
        : ''
    },
    actions: [
      task('Asignar', assignment),
      task(
        'Responder',
        { Macro: ['Reiniciar dispositivo', 'Revisar cobro', 'Sin plantilla'], Mensaje: 'textarea:' },
        'Pendiente cliente',
      ),
      task('Nota interna', { Nota: 'textarea:' }),
      task('Adjuntar evidencia', { Archivo: 'file:' }),
      task('Agrupar', { Incidente: '' }, 'Escalado Tier 2'),
      task('Cerrar', { Encuesta: ['CSAT', 'NPS'] }, 'Cerrado'),
    ],
  },
)
const approvals = [
  task('Aprobar', { Plan: plan, Vendedor: sellers }, 'Activo'),
  task('Rechazar', reason, 'Suspendido'),
]
const reach = {
  Acceso: ['480p', '720p', '1080p', '4K HDR'],
  Códec: ['H.264', 'HEVC', 'AV1'],
  Audio: ['Estéreo', '5.1', 'Atmos'],
  Pantallas: 2,
  Equipos: 5,
  Perfiles: 4,
  Descargas: 3,
  'TV en vivo': true,
  Deportes: true,
  Adultos: false,
  PPV: true,
  Anuncios: false,
}
const price = {
  Plan: plan,
  País: territory,
  Moneda: ['USD', 'MXN', 'COP', 'EUR'],
  Precio: 12.99,
  Ciclo: cadence,
  Impuestos: ['Incluidos', 'Excluidos'],
  Pasarela: gateways,
  'ID de producto': '',
  Aplicación: ['Solo nuevas altas', 'Todos con preaviso'],
  Desde: start,
}
export const existing = {
  ...insights,
  ...editorial,
  inicio: { panes: { Inicio: { view: home } } },
  usuarios: {
    panes: {
      Clientes: list('Usuarios y suscripciones', clientColumns, clients, {
        ...people,
        bulk: accountActions,
        create: task(
          'Nuevo usuario',
          {
            Cliente: '',
            Usuario: '',
            Correo: 'email:',
            País: territory,
            ...subscription,
            Pago: gateways,
          },
          'Pendiente',
        ),
        related: ['vendedores', 'planes'],
      }),
      Aprobaciones: list('Registros pendientes de PWA', clientColumns, clients, {
        ...people,
        filters: ['Plan', 'País'],
        open: null,
        scope: (r) => r[4] === 'Pendiente',
        bulk: approvals,
        actions: approvals,
      }),
    },
  },
  cliente: { replace: true, context: () => customer()[1], panes: client },
  dispositivos: {
    panes: {
      Equipos: list(
        'Equipos vinculados',
        'Equipo|Cliente|Plataforma|Versión|Días sin uso|Estado|Vinculado|Expira|Modelo|Resolución|IP|País|Software',
        devices,
        {
          filters: ['Plataforma', 'Estado', 'Software', 'Días sin uso'],
          hide: ['Vinculado', 'Expira', 'Modelo', 'Resolución', 'IP', 'País', 'Software'],
          bulk: [revoke],
          detail: (r) => link('cliente/' + clients.find((c) => c[0] === r[1])?.[1], 'Abrir ficha'),
          actions: [
            revoke,
            task('Rotar token', { Expira: end }, 'Activo'),
            task('Enviar comando', { Orden: ['Limpiar caché', 'Recargar configuración', 'Habilitar diagnóstico'] }),
            task('Bloquear equipo', reason, 'Baneado'),
          ],
        },
      ),
      'Vínculos QR': list(
        'Historial de Roku',
        'Código|Cuenta|Emitido|Estado',
        ['RO-18|0842|10:23|Activo', 'RO-19|0845|09:20|Caducado'],
        { actions: [task('Revocar', reason, 'Revocado')] },
      ),
      Hogares: list(
        'Hogar principal',
        'Cuenta|IP|ASN|Límite|Estado',
        ['0842|192.0.2.20|64500|5|Activo', '0843|192.0.2.21|64501|2|Revisar'],
        { actions: [task('Definir hogar', { IP: '', ASN: 64500, Límite: 5 }, 'Activo')] },
      ),
    },
  },
  sesiones: {
    panes: {
      Telemetría: list(
        'Concurrencia y alertas',
        'Sesión|Cliente|Título|País|CDN|Estado|Plataforma|IP|Perfil|ISP|Calidad|Arranque|Cortes|Failover',
        streams,
        {
          filters: ['País', 'CDN', 'Estado', 'Título'],
          hide: ['Plataforma', 'IP', 'Perfil', 'ISP', 'Calidad', 'Arranque', 'Cortes', 'Failover'],
          actions: [stop],
          related: ['calidad', 'antipirateria'],
        },
      ),
    },
  },
  soporte: {
    panes: {
      Bandeja: tickets,
      Desempeño: list('Métricas de soporte', 'Agente|Tickets|Primera respuesta|Resolución|Motivo|CSAT', [
        'Luz Vidal|52|8 min|1,2 h|Canales|94 %',
        'Nora Gil|36|12 min|2,1 h|Cobros|92 %',
      ]),
    },
  },
  planes: {
    panes: {
      Prestaciones: list(
        'Permisos por plan',
        'Plan|Acceso|Códec|Audio|Pantallas|Equipos|Perfiles|Descargas',
        [
          'Individual|720p|H.264|Estéreo|1|2|1|0',
          'Casa|1080p|HEVC|5.1|2|5|4|3',
          'Premium|4K HDR|AV1|Atmos|4|8|6|10',
        ],
        { actions: [task('Editar prestaciones', reach)] },
      ),
      Tarifas: list(
        'Precios regionales',
        'Plan|País|Moneda|Precio|Ciclo|Pasarela|Estado',
        ['Casa|México|MXN|232|Mensual|Stripe|Activo', 'Individual|Colombia|COP|35000|Mensual|MercadoPago|Activo'],
        {
          create: approval('Nueva tarifa', 'Programado', price),
          actions: [approval('Cambiar precio', 'Programado', price)],
        },
      ),
      Complementos: list(
        'Pruebas y complementos',
        'Producto|Plan|Prueba (días)|Control|Estado',
        ['Miembro extra|Casa|7|Dispositivo|Activo', 'Deportes|Premium|14|Tarjeta|Activo'],
        {
          create: task('Nuevo complemento', {
            Producto: ['Miembro extra', 'Deportes', 'Canales premium', '4K'],
            Plan: plan,
            'Prueba (días)': 7,
            Control: ['IP', 'Dispositivo', 'Tarjeta'],
            Prorrateo: true,
          }),
        },
      ),
    },
  },
  pagos: {
    panes: {
      Cobros: list(
        'Pagos y reembolsos',
        'Factura|Cliente|Pasarela|Importe USD|Estado',
        [
          'XS-1048|Sofía Torres|Stripe|12.99|Pagada',
          'XS-1047|Nicolás Vera|MercadoPago|7.99|Fallida',
          'XS-1046|Elena Pardo|PayPal|16.99|Reembolsada',
          'XS-1045|Mateo Ruiz|Roku Pay|12.99|Pagada',
          'XS-1044|Elena Pardo|PayPal|16.99|Pagada',
        ],
        {
          filters: ['Estado', 'Pasarela'],
          create: task(
            'Registrar cobro',
            { Factura: '', Cliente: '', Pasarela: gateways, 'Importe USD': 12.99, Comprobante: 'file:' },
            'Pagada',
          ),
          actions: [rec, task('Emitir nota de crédito', reason, 'Rectificada')],
          related: ['conciliacion', 'impuestos'],
        },
      ),
      Recuperación: list(
        'Reintentos de cobro',
        'Regla|Días|Aviso|Gracia|Estado',
        ['Reintento inteligente|1, 3, 7|Email|10|Activo'],
        {
          actions: [
            task('Configurar', {
              Días: '1, 3, 7',
              Aviso: ['Email', 'Push', 'Ambos'],
              Gracia: 10,
              'Avisar antes y después': true,
              'Suspender al vencer': true,
            }),
          ],
        },
      ),
      Disputas: list(
        'Contracargos',
        'Caso|Factura|Límite|Evidencia|Estado',
        ['CB-51|XS-1046|30 dic|IP, acceso, reproducción, términos|Pendiente'],
        {
          actions: [task('Presentar evidencia', { Adjunto: 'file:', 'Bloquear por fraude': true }, 'En revisión')],
        },
      ),
      Vales: list(
        'Cupones y tarjetas',
        'Código|Tipo|Plan|Cantidad|Canjes|ROI|Estado',
        ['CINE10|Cupón|Casa|100|78|2,4×|Activo'],
        { create: task('Generar lote', coupons), actions: [task('Desactivar', reason, 'Inactivo')] },
      ),
    },
  },
}
