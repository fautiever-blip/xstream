import { icon, field, esc, select, link, notice, detail, row } from './ui.js'
import { allowed, demo, roles, session, stamp } from './model.js'
import { renderBoard, mountBoard, searchEntries } from './workspace.js'
import { dialog, previews } from './preview.js'

const groups = {
  General: [
    ['inicio', 'Inicio', 'house'],
    ['analytics', 'Analytics', 'chart-line-up'],
    ['negocio', 'Negocio', 'bank'],
    // La demostración no usa la API y tiene su propia auditoría en Equipo.
    ...(demo ? [] : [['cambios', 'Registro de cambios', 'clock-counter-clockwise']]),
  ],
  Gestión: [
    ['usuarios', 'Usuarios', 'users'],
    ['cliente', 'Ficha de cliente', 'identification-card'],
    ['planes', 'Planes y precios', 'crown'],
    ['pagos', 'Pagos', 'receipt'],
    ['dispositivos', 'Dispositivos', 'devices'],
    ['sesiones', 'Sesiones en vivo', 'broadcast'],
    ['soporte', 'Soporte', 'lifebuoy'],
  ],
  Contenido: [
    ['catalogo', 'Catálogo', 'squares-four'],
    ['peliculas', 'Películas', 'film-slate'],
    ['series', 'Series', 'film-strip'],
    ['animados', 'Animados', 'lightning'],
    ['editor', 'Editor de títulos', 'pencil-simple'],
    ['subida', 'Subida de vídeo', 'stack-plus'],
    ['licencias', 'Licencias', 'seal-check'],
    ['portada', 'Editor de portada', 'monitor-play'],
    ['calendario', 'Calendario editorial', 'calendar-check'],
    ['canales', 'Canales y EPG', 'television-simple'],
    ['edades', 'Clasificación por edades', 'baby'],
    ['catalogo-qc', 'Calidad de catálogo', 'seal-check'],
  ],
  Crecimiento: [
    ['campanas', 'Campañas', 'bell'],
    ['pruebas', 'Pruebas A/B', 'shuffle'],
    ['monetizacion-avanzada', 'Monetización', 'currency-dollar'],
  ],
  Comercial: [
    ['vendedores', 'Vendedores', 'users'],
    ['atribucion-ventas', 'Atribución y QR', 'share-network'],
    ['comisiones', 'Comisiones', 'wallet'],
    ['b2b-partners', 'Cuentas B2B', 'identification-card'],
  ],
  Finanzas: [
    ['contabilidad', 'Contabilidad', 'bank'],
    ['conciliacion', 'Conciliación', 'arrows-down-up'],
    ['impuestos', 'Impuestos', 'receipt'],
    ['royalties', 'Regalías', 'seal-check'],
    ['costos-margen', 'Costos y margen', 'chart-line-up'],
  ],
  Legal: [
    ['legal-contratos', 'Contratos y términos', 'newspaper'],
    ['compliance', 'Cumplimiento', 'shield-check'],
    ['geopoliticas', 'Políticas territoriales', 'globe'],
    ['privacidad', 'Privacidad', 'lock'],
  ],
  Seguridad: [
    ['seguridad-soc', 'Seguridad SOC', 'shield-check'],
    ['antipirateria', 'Antipiratería', 'fingerprint'],
    ['antifraude', 'Antifraude', 'warning-circle'],
    ['secretos-certs', 'Claves y certificados', 'key'],
  ],
  Infraestructura: [
    ['nodos', 'Nodos', 'stack'],
    ['cdn-manager', 'Multi-CDN', 'share-network'],
    ['origenes-media', 'Orígenes de vídeo', 'broadcast'],
    ['configuracion', 'Configuración', 'sliders-horizontal'],
    ['backups-releases', 'Copias y despliegues', 'clock-counter-clockwise'],
    ['logs-incidentes', 'Logs e incidentes', 'lifebuoy'],
  ],
  Sistema: [
    ['calidad', 'Calidad de vídeo', 'speedometer'],
    ['versiones', 'Versiones de apps', 'cube'],
    ['estado', 'Servidores y CDN', 'stack'],
    ['equipo', 'Equipo y acceso', 'shield-check'],
    ['reportes-bi', 'Reportes BI', 'chart-line-up'],
    ['integraciones', 'Integraciones', 'cube'],
  ],
}
export const sections = Object.fromEntries(
  Object.values(groups)
    .flat()
    .map(([id, title]) => [id, title]),
)
const english = {
  inicio: 'Home',
  analytics: 'Analytics',
  negocio: 'Business',
  usuarios: 'Users',
  cliente: 'Customer profile',
  planes: 'Plans and pricing',
  pagos: 'Payments',
  dispositivos: 'Devices',
  sesiones: 'Live sessions',
  soporte: 'Support',
  catalogo: 'Catalog',
  peliculas: 'Movies',
  series: 'Series',
  animados: 'Animation',
  editor: 'Title editor',
  subida: 'Video upload',
  licencias: 'Licenses',
  portada: 'Home editor',
  calendario: 'Editorial calendar',
  canales: 'Channels and EPG',
  edades: 'Age ratings',
  'catalogo-qc': 'Catalog quality',
  campanas: 'Campaigns',
  pruebas: 'A/B tests',
  'monetizacion-avanzada': 'Monetization',
  vendedores: 'Sellers',
  'atribucion-ventas': 'Attribution and QR',
  comisiones: 'Commissions',
  'b2b-partners': 'B2B partners',
  contabilidad: 'Accounting',
  conciliacion: 'Reconciliation',
  impuestos: 'Taxes',
  royalties: 'Royalties',
  'costos-margen': 'Costs and margins',
  'legal-contratos': 'Contracts and terms',
  compliance: 'Compliance',
  geopoliticas: 'Territorial policies',
  privacidad: 'Privacy',
  'seguridad-soc': 'Security center',
  antipirateria: 'Anti-piracy',
  antifraude: 'Fraud prevention',
  'secretos-certs': 'Keys and certificates',
  nodos: 'Nodes',
  'cdn-manager': 'Multi-CDN',
  'origenes-media': 'Media origins',
  configuracion: 'Configuration',
  'backups-releases': 'Backups and releases',
  'logs-incidentes': 'Logs and incidents',
  calidad: 'Video quality',
  versiones: 'App versions',
  estado: 'Servers and CDN',
  equipo: 'Team and access',
  'reportes-bi': 'BI reports',
  integraciones: 'Integrations',
  Gestión: 'Management',
  Contenido: 'Content',
  Crecimiento: 'Growth',
  Comercial: 'Sales',
  Finanzas: 'Finance',
  Seguridad: 'Security',
  Infraestructura: 'Infrastructure',
  Sistema: 'System',
}
const translate = (id, fallback) => (session.language === 'English' ? english[id] || fallback : fallback)
const $ = (selector) => document.querySelector(selector)
const normalize = (text) =>
  text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
const navLink = ([id, title, glyph]) =>
  `<a href="#${id}" data-tab="${id}">${icon(glyph)}${translate(id, title)}</a>`
function menu(open) {
  $('#panel').classList.toggle('open', open)
  $('#menu').setAttribute('aria-expanded', open)
  $('.workspace').inert = open
  if (open) $('#close-menu').focus()
}
function find() {
  const entries = searchEntries()
  dialog(
    'Buscar en Xstream',
    field(
      'Secciones y registros de ejemplo',
      '',
      'search',
      'id="query" placeholder="Cliente, factura, título, canal, ticket, log…" autocomplete="off"',
    ) +
      `<div class="results">${Object.values(groups)
        .flat()
        .filter(([k]) => allowed(k))
        .map(navLink)
        .join('')}<div id="matches"></div><p hidden>Sin resultados</p></div>`,
  )
  $('#query').focus()
  $('#query').oninput = (event) => {
    const term = normalize(event.target.value.trim())
    for (const a of document.querySelectorAll('.results > a')) a.hidden = !normalize(a.textContent).includes(term)
    $('#matches').innerHTML = term
      ? entries
          .filter(([, s]) => normalize(s).includes(term))
          .slice(0, 20)
          .map(([path, s, k]) => `<a href="#${esc(path)}">${detail(sections[k], esc(s.slice(0, 90)))}</a>`)
          .join('')
      : ''
    $('.results p').hidden = !!$('.results a:not([hidden])')
  }
  $('#modal form').onsubmit = (e) => {
    e.preventDefault()
    $('.results a:not([hidden])')?.click()
  }
  $('.results').onclick = (e) => {
    if (e.target.closest('a')) $('#modal').close()
  }
}
function renderNav() {
  $('nav').innerHTML = Object.entries(groups)
    .map(([group, items]) => {
      const visible = items.filter(([k]) => allowed(k))
      return visible.length ? `<div><h3>${translate(group, group)}</h3>${visible.map(navLink).join('')}</div>` : ''
    })
    .join('')
}
export function setupNav(redraw) {
  renderNav()
  $('#environment').hidden = !demo
  $('#profile').onclick = $('#environment').onclick = () => preferences(redraw)
  $('#alerts').onclick = () => alerts()
  $('#modal').addEventListener('click', (e) => {
    if (e.target.closest('a')) $('#modal').close()
  })
  $('#menu').onclick = () => menu(true)
  $('#scrim').onclick = $('#close-menu').onclick = () => {
    menu(false)
    $('#menu').focus()
  }
  $('nav').onclick = (e) => {
    if (e.target.closest('a')) menu(false)
  }
  $('#find').onclick = find
  matchMedia('(max-width: 900px)').addEventListener('change', () => menu(false))
  document.addEventListener('keydown', (e) => {
    if ($('#panel').hidden || $('#modal').open) return
    if (e.key === 'Escape' && $('#panel').classList.contains('open')) $('#close-menu').click()
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault()
      menu(false)
      find()
    }
  })
}
export function navigate(tab) {
  menu(false)
  $('#modal').close()
  const preview =
    demo ||
    Object.hasOwn(previews, tab) ||
    ![
      'inicio', 'analytics', 'cambios', 'usuarios', 'dispositivos', 'catalogo', 'peliculas', 'series', 'animados',
    ].includes(tab)
  $('#preview').innerHTML = preview ? renderBoard(tab, previews[tab], sections) : ''
  if (preview) mountBoard()
  $('.preview').hidden = !preview
  $('#sync').hidden = preview
  for (const a of document.querySelectorAll('#preview a[href^="#"]')) if (!allowed(a.hash.slice(1))) a.hidden = true
  const group = Object.keys(groups).find((group) => groups[group].some(([id]) => id === tab))
  $('#group').textContent = translate(group, group)
  $('#view-title').textContent = translate(tab, sections[tab])
  document.title = $('#view-title').textContent + ' · Xstream'
  for (const a of document.querySelectorAll('nav a')) {
    if (a.dataset.tab === tab) {
      a.setAttribute('aria-current', 'page')
      a.querySelector('use').setAttribute(
        'href',
        a.querySelector('use').getAttribute('href').replace('-duo', '-solid'),
      )
      a.scrollIntoView({ block: 'nearest' })
    } else {
      a.removeAttribute('aria-current')
      a.querySelector('use').setAttribute(
        'href',
        a.querySelector('use').getAttribute('href').replace('-solid', '-duo'),
      )
    }
  }
  window.scrollTo(0, 0)
  $('#view-title').focus({ preventScroll: true })
  return preview
}

const messages = [
  ['logs-incidentes/incidencias', 'P1 · Señal degradada', 'Bogotá · Sin asignar'],
  ['licencias', 'Dos licencias vencen esta semana', 'Revisar ventanas de exhibición'],
  ['pagos', 'Cobro fallido · XS-1047', 'Revisar calendario de reintentos'],
  ['privacidad/solicitudes-dsar', 'Solicitud DP-026', 'Quedan dos días para responder'],
  ['soporte', 'Ticket escalado', 'Reproducción · Android TV'],
]
function alerts() {
  const items = messages.filter(([path]) => allowed(path))
  dialog(
    'Notificaciones',
    notice('Actividad de ejemplo · ' + stamp()) +
      (items.map(([path, title, text]) => row(detail(title, text), link(path, 'Revisar'))).join('') ||
        '<p>Sin avisos pendientes para tu equipo.</p>'),
  )
  $('#alerts').classList.add('read')
}
function preferences(redraw) {
  if (!demo)
    return dialog(
      'Equipo y acceso',
      link('equipo', 'Miembros y permisos') +
        link('cambios', 'Registro de cambios') +
        '<a class="demo-link" href="?demo#inicio">Explorar roles en la demostración</a>',
    )
  const choice = (title, k, options) =>
    select(title, [session[k], ...options.filter((x) => x !== session[k])], `name="${k}"`)
  dialog(
    'Preferencias de la demo',
    choice('Ver como', 'role', Object.keys(roles)) +
      choice('Entorno', 'env', ['Staging', 'Producción']) +
      choice('Zona horaria', 'zone', ['UTC', 'Local']) +
      choice('Idioma de navegación', 'language', ['Español', 'English']) +
      notice('El rol y el entorno solo afectan la vista previa.') +
      (allowed('equipo') ? link('equipo', 'Equipo y acceso') : ''),
    'Aplicar',
    () => {
      Object.assign(session, Object.fromEntries(new FormData($('#modal form'))))
      $('#environment').textContent = session.env
      $('#danger').hidden = session.env !== 'Producción'
      const en = session.language === 'English'
      $('.crumb').firstChild.textContent = en ? 'Administration ' : 'Administración '
      $('#find span:not([data-icon])').textContent = en ? 'Search' : 'Buscar'
      $('#logout').lastChild.textContent = en ? 'Exit demo' : 'Salir de la demo'
      renderNav()
      if (!allowed(location.hash.slice(1))) location.hash = 'inicio'
      else redraw()
    },
  )
}
