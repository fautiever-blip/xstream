// Registro de cambios. Los datos vienen de la API y se escapan aquí.
import { detail, esc, icon, row } from './ui.js'

const glyphs = { user: 'user-circle', subscription: 'crown', device: 'devices', title: 'film-strip', ticket: 'lifebuoy', session: 'sign-out' }
const fields = {
  name: 'Nombre', enabled: 'Activo', plan: 'Plan', expires_on: 'Vence', user: 'Usuario', platform: 'Plataforma',
  featured: 'Destacado', hidden: 'Oculto', reply: 'Respuesta', hours: 'Horas de validez',
}
const day = new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeZone: 'UTC' })
const moment = new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' })

const show = (field, value) =>
  typeof value === 'boolean' ? (value ? 'sí' : 'no')
    : field === 'expires_on' ? (value ? day.format(new Date(value)) : 'sin fecha')
      : value ?? 'ninguno'

export function describe({ action, label, before, after }) {
  const [thing, verb] = action.split('.')
  const only = ['enabled', 'closed'].includes(Object.keys(after).join())
  const text = {
    user: verb === 'recovery' ? 'Creó un enlace de recuperación para' : verb === 'create' ? 'Añadió el usuario' : only ? (after.enabled ? 'Activó el usuario' : 'Desactivó el usuario') : 'Cambió el usuario',
    subscription: !before ? 'Dio una suscripción a' : only ? (after.enabled ? 'Activó la suscripción de' : 'Desactivó la suscripción de') : 'Cambió la suscripción de',
    device: verb === 'create' ? 'Vinculó el dispositivo' : after.enabled ? 'Restauró el acceso de' : 'Revocó el acceso de',
    title: 'Cambió el título',
    session: 'Cerró la sesión web de',
    ticket: verb === 'reply' ? 'Respondió a' : after.closed ? 'Dio por resuelto el reporte de' : 'Volvió a abrir el reporte de',
  }[thing] ?? action
  // Lo que ya dice la frase no se repite: el nombre del usuario nuevo, que nace activo o el único interruptor.
  const values = (only && before ? [] : Object.entries(after)).filter(([k, v]) => before || (k !== 'name' && (k !== 'enabled' || !v)))
    .map(([k, v]) => `${fields[k] ?? k}: ${before ? show(k, before[k]) + ' → ' : ''}${show(k, v)}`)
  return [`${text} ${label}`, values.join(' · ')]
}

export const changeRow = (change) => {
  const [title, values] = describe(change)
  return row(
    icon(glyphs[change.action.split('.')[0]] ?? 'info'), detail(esc(title), esc(values)),
    `<div class="who"><strong>${esc(change.actor ?? 'Sin correo · túnel SSH')}</strong><small><time datetime="${new Date(change.ts * 1000).toISOString()}">${esc(moment.format(change.ts * 1000))}</time></small></div>`,
  )
}
