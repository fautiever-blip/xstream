// Bandeja de soporte. Los datos vienen de la API y se escapan aquí.
import { box, detail, esc, icon, label, line, row } from './ui.js'

const platforms = { web: 'Web', roku: 'Roku', 'android-tv': 'Android TV', tizen: 'Samsung', webos: 'LG' }
const moment = new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' })
const seconds = new Intl.NumberFormat('es', { maximumFractionDigits: 1 })
const when = (ts) => moment.format(ts * 1000)

export function ticketCard(t) {
  const context = [
    t.device,
    t.app,
    t.episode && 'Episodio ' + t.episode,
    t.codec,
    t.startup_ms && 'arrancó en ' + seconds.format(t.startup_ms / 1000) + ' s',
  ].filter(Boolean).join(' · ')
  const subject = t.title || (t.content ? 'Título sin nombre · ' + t.content.slice(0, 12) : 'Sin título')
  return `<div data-ticket="${t.id}">${box('',
    line(detail(esc(t.reason || 'Comentario'), esc(`${t.user ?? 'Cuenta eliminada'} · ${when(t.created)}`)), label(esc(platforms[t.platform] ?? t.platform ?? 'Sin dato'), 'info')) +
    row(icon('film-strip'), detail(esc(t.guessed ? 'Lo último que abrió: ' + subject : subject), esc(context))) +
    (t.message ? `<blockquote>${esc(t.message)}</blockquote>` : '') +
    (t.reply ? row(icon('chat-text'), detail(esc(t.reply), esc(`${t.agent ?? 'Sin correo · túnel SSH'} · ${when(t.closed ?? t.created)}`))) : '') +
    `<form><label class="field">${t.reply ? 'Volver a responder' : 'Respuesta'}<textarea name="message" rows="2" maxlength="400" required placeholder="Le llegará en sus avisos, en la web y en la tele"></textarea></label>
      <div class="actions"><button type="button" class="secondary" data-close="${t.closed ? 'false' : 'true'}">${t.closed ? 'Volver a abrir' : 'Resolver sin responder'}</button><button>Responder</button></div></form>`)}</div>`
}
