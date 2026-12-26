// Quién está viendo algo y sesiones abiertas de la web. Los datos vienen de la API y se escapan aquí.
import { box, detail, esc, icon, label, link, row } from './ui.js'
import { platforms, when } from './support.js'

const relative = new Intl.RelativeTimeFormat('es', { numeric: 'auto' })
function ago(ts) {
  const seconds = Math.max(0, Date.now() / 1000 - ts)
  if (seconds < 3600) return relative.format(-Math.round(seconds / 60), 'minute')
  return seconds < 86400 ? relative.format(-Math.round(seconds / 3600), 'hour') : relative.format(-Math.round(seconds / 86400), 'day')
}
const facts = (...parts) => esc(parts.filter(Boolean).join(' · '))
const close = (id) => `<button type="button" class="secondary" data-session="${esc(id)}">Cerrar sesión</button>`

const viewer = (w) => row(
  icon(w.live ? 'television-simple' : 'film-strip'),
  detail(facts(w.title ?? 'Sin título', w.episode && 'Episodio ' + w.episode),
    facts(w.user, platforms[w.platform] ?? w.platform, w.device, w.codec === 'hevc' ? 'HEVC' : 'H.264', 'lo abrió ' + ago(w.since))),
  w.live ? label('En vivo', 'live') : '',
  w.session ? close(w.session) : link('dispositivos', 'Dispositivos'),
)

const browser = (s, watching) => row(
  icon(/iPhone|iPad|Android/.test(s.agent) ? 'device-mobile' : 'desktop'),
  detail(facts(s.user, s.agent ?? 'Navegador sin identificar'),
    facts('Entró el ' + when(s.since), s.seen ? 'última vez ' + ago(s.seen) : 'sin uso reciente')),
  watching.some((w) => w.session === s.id) ? label('Viendo ahora', 'good') : '',
  close(s.id),
)

export function sessionsView({ watching, web }) {
  const total = (n) => (n ? ' · ' + n : '')
  return box('Viendo ahora' + total(watching.length),
    (watching.map(viewer).join('') || '<p>Ahora mismo nadie está viendo nada.</p>') +
    '<p>Sale quien ha pedido vídeo en el último minuto. Si pausa, deja de salir. Para cortar una tele, revoca su acceso en Dispositivos.</p>') +
    box('Sesiones de la web' + total(web.length),
      (web.map((s) => browser(s, watching)).join('') || '<p>No hay ninguna sesión abierta.</p>') +
      '<p>Al cerrar una sesión se corta lo que esté viendo y ese navegador tiene que volver a entrar. Sus teles siguen vinculadas.</p>')
}
