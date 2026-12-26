// Calidad de reproducción medida en las teles y la web. Los datos vienen de la API y se escapan aquí.
import { box, detail, esc, icon, label, row, tiles } from './ui.js'
import { platforms, seconds, when } from './support.js'

const secs = (ms) => (ms == null ? '—' : seconds.format(ms / 1000) + ' s')
const share = (part, whole) => (part && whole ? ` · ${seconds.format((part / whole) * 100)} %` : '')
const name = (platform) => platforms[platform] ?? platform
const lasted = (s) => (s < 60 ? s + ' s' : s < 3600 ? Math.round(s / 60) + ' min' : seconds.format(s / 3600) + ' h')

function problem(x) {
  return {
    signal: 'No se consiguió la señal',
    off: 'El proveedor no emite este canal',
    provider: 'Falló el proveedor',
    blocked: 'Dirección del proveedor sin permitir',
    server: 'Xstream no contestó',
    start: 'No llegó a verse',
    cut: 'Se cortó a los ' + lasted(x.watched_s),
    web: 'Falló en la web',
  }[x.kind]
}

function entry(x, badge, note) {
  const title = (x.title ?? 'Sin título') + (x.episode ? ' · Episodio ' + x.episode : '')
  const where = [name(x.platform), x.device, x.user, when(x.ts), x.codec === 'hevc' ? 'HEVC' : x.codec && 'H.264', note]
  return row(icon(x.live ? 'television-simple' : 'film-strip'), detail(esc(title), esc(where.filter(Boolean).join(' · '))), badge)
}

const failure = (x) => entry(x, label(esc(problem(x)), 'bad'), x.detail)
const slow = (x) => entry(
  x,
  label(esc(x.startup_ms == null ? 'Se fue sin verlo' : secs(x.startup_ms)), 'warn'),
  x.ready_ms != null && secs(x.ready_ms) + ' esperando la señal',
)

function silent({ total, off }) {
  if (!total) return ''
  const names = `<details><summary>Ver ${off.length === 1 ? 'cuál' : 'cuáles'}</summary><ul class="silent">${
    off.map((c) => `<li>${esc(c.title)}<small>desde ${esc(when(c.since))}</small></li>`).join('')
  }</ul></details>`
  return box('Canales sin señal', off.length
    ? `<p>El proveedor no emite ahora <b>${esc(off.length)}</b> de ${esc(total)} canales${share(off.length, total)}. En la guía salen al final, con «Sin señal», y vuelven a su sitio cuando se recuperan.</p>${names}`
    : `<p>Los ${esc(total)} canales tienen señal, según el último repaso.</p>`)
}

export function qualityView({ slow_ms, total, platforms: rows, titles, failures, slow: late, channels }) {
  const limit = secs(slow_ms)
  const table = `<div class="scroll"><table><thead><tr>${
    ['Aparato', 'Inicios', 'Arranque normal', '9 de cada 10', 'Lentos', 'Fallos', 'Sin llegar a verse', 'Parones'].map((h) => `<th scope="col">${h}</th>`).join('')
  }</tr></thead><tbody>${rows.map((p) => `<tr><td>${esc(name(p.platform))}</td>${
    [p.starts, secs(p.median_ms), p.p90_ms == null ? '—' : 'hasta ' + secs(p.p90_ms), p.slow + share(p.slow, p.starts),
      p.failed + share(p.failed, p.starts), p.unseen ?? '—', p.stalls ?? '—'].map((v) => `<td>${esc(v)}</td>`).join('')
  }</tr>`).join('')}</tbody></table></div>`
  return tiles([
    ['Inicios', esc(total.starts), 'play', 'En las teles y la web'],
    ['Arranque normal', esc(secs(total.median_ms)), 'speedometer', 'La mitad tarda menos'],
    ['Arranques lentos', esc(total.slow + share(total.slow, total.starts)), 'circle-notch', 'Más de ' + limit],
    ['Fallos', esc(total.failed + share(total.failed, total.starts)), 'warning-circle', 'No se vieron o se cortaron'],
  ]) +
    box('Por aparato', rows.length
      ? table + '<p>«Sin llegar a verse» son inicios que se dejaron antes de la primera imagen, por ejemplo al cambiar rápido de canal. Las teles no informan de los parones y la web no distingue los inicios que se dejaron.</p>'
      : '<p>No se ha reproducido nada en este periodo.</p>') +
    silent(channels) +
    (titles.length ? box('Títulos con más problemas', titles.map((t) => row(icon('film-strip'), detail(esc(t.title)),
      t.failed ? label(esc(t.failed === 1 ? '1 fallo' : t.failed + ' fallos'), 'bad') : '',
      t.unseen ? label(esc(t.unseen + ' sin llegar a verse'), 'warn') : '')).join('')) : '') +
    box('Últimos fallos', failures.map(failure).join('') || '<p>Ningún fallo en este periodo.</p>') +
    box('Arranques lentos', late.map(slow).join('') || `<p>Ninguno tardó más de ${limit}.</p>`)
}
