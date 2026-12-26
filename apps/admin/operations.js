import {
  esc, icon, cover, movies, scene, detail, label, line, row, split, box, btn, primary, tool, link,
  field, select, area, switcher, grid, meter, tiles, tabs, avatar, save, timeline, notice,
} from './ui.js'

export function home(data) {
  const pending = data.users.filter(u => !u.enabled || !u.subscribed).length
  return split(
    `<div class="spotlight" style="--image:url('${scene(0)}')">
      <div><small>${icon('film-slate')} Estudio de contenido · Vista previa</small>
      <h2>Portada de Xstream</h2>${link('portada', 'Editar portada')}</div></div>`,
    box('Actividad reciente',
      row(icon('monitor-play'), detail('Dispositivos activos', 'Últimos 2 minutos'), `<b>${esc(data.local.devicesActive2m)}</b>`) +
      row(icon('play'), detail('Reproducciones iniciadas', 'Últimos 30 minutos'), `<b>${esc(data.local.events30m.play_request ?? 0)}</b>`) +
      row(icon('user-circle'), detail('Cuentas por revisar', 'Usuario o plan inactivo'), `<b>${pending}</b>`) +
      row(icon('lifebuoy'), detail('<a href="#soporte">Reportes por responder</a>', 'De la web y las teles'), `<b>${esc(data.tickets)}</b>`),
      link('analytics', 'Analytics')), 'balanced') +
    `<h2 class="subheading">Accesos rápidos</h2><div class="shortcuts">${[
      ['sesiones', 'Sesiones en vivo', 'broadcast'], ['subida', 'Subir vídeo', 'stack-plus'],
      ['calendario', 'Calendario editorial', 'calendar-check'], ['soporte', 'Soporte', 'lifebuoy'],
    ].map(([id, title, glyph]) => link(id, title, glyph)).join('')}</div>`
}

const roles = ['Administrador', 'Editor', 'Soporte', 'Analista']
export function equipo() {
  const team = [['Lucía Ramos', 0, 'Hoy, 11:42'], ['Diego Paz', 1, 'Hoy, 10:11'], ['Carmen Gil', 2, 'Ayer, 19:40'], ['Iván León', 3, 'Ayer, 18:22']]
  const members = team.map(([name, role, time]) => row(avatar(name), detail(name, time), label(roles[role]), label('2FA', 'good'), tool('Editar rol de ' + name, 'role:' + role, 'pencil-simple'))).join('')
  const matrix = `<div class="scroll"><table><thead><tr><th>Permiso</th>${roles.map(r => `<th>${r}</th>`).join('')}</tr></thead><tbody>${[
    ['Gestionar equipo', [0]], ['Publicar títulos', [0, 1]], ['Responder tickets', [0, 2]], ['Consultar ingresos', [0, 3]],
  ].map(([permission, allowed]) => `<tr><td>${permission}</td>${roles.map((r, i) => `<td><input type="checkbox" aria-label="${permission} · ${r}" ${allowed.includes(i) ? 'checked' : ''}></td>`).join('')}</tr>`).join('')}</tbody></table></div>`
  return tabs([
    ['Equipo', split(box('Miembros', members, primary('Invitar', 'invite', 'user-plus')),
      box('Acceso al panel', icon('fingerprint', 'depth') + switcher('Requerir 2FA', true, 'Para todo el equipo') +
        select('Cerrar sesión por inactividad', ['30 minutos', '15 minutos', '1 hora']) + btn('Probar verificación', 'verify', 'key') + save()))],
    ['Roles y permisos', box('Permisos por rol', matrix, save())],
    ['Auditoría', box('Registro de acciones', timeline([
      ['11:42', 'Lucía Ramos inició sesión', 'Código de verificación aceptado · Navegador'],
      ['10:13', 'Diego Paz modificó la portada', 'Fila 02 · Tendencias'],
      ['Ayer', 'Carmen Gil cerró el ticket #1038', 'Soporte · Vinculación de TV'],
      ['Ayer', 'Lucía Ramos invitó a Iván León', 'Rol asignado · Analista'],
    ]))],
  ])
}

const receipts = [
  ['XS-1048', 'Sofía Torres', '18 dic', '12,99', 'Pagada', 'good'],
  ['XS-1047', 'Nicolás Vera', '18 dic', '7,99', 'Fallida', 'bad'],
  ['XS-1046', 'Elena Pardo', '17 dic', '16,99', 'Reembolsada', 'info'],
  ['XS-1045', 'Mateo Ruiz', '17 dic', '12,99', 'Pagada', 'good'],
]
const receipt = ([id, name, date, total, status, tone], i) => row(icon('receipt'), detail(id, name + ' · ' + date), `<b>USD ${total}</b>`, label(status, tone), tool('Ver factura ' + id, 'bill:' + i, 'caret-right'))

export function cliente() {
  return split(
    box('', line(avatar('Sofía Torres'), detail('Sofía Torres', 'Cliente #0842 · México'), label('Activa', 'good')) +
      `<div class="membership">${icon('crown')}<h2>Plan Casa</h2>USD 12,99 / mes<small>Renueva el 18 ene · 2 pantallas</small></div>` +
      row(icon('credit-card'), detail('Visa ···· 4280', 'Último pago el 18 dic')) + link('planes', 'Comparar planes')),
    tabs([
      ['Sesiones', box('Reproduciendo ahora', session(sessions[0], 0), link('sesiones', 'Ver todas'))],
      ['Pagos', box('Historial de pagos', ['18 dic', '18 nov', '18 oct'].map(date =>
        row(icon('receipt'), detail('Plan Casa', date), 'USD 12,99', label('Pagada', 'good'))).join(''), link('pagos', 'Facturas'))],
      ['Dispositivos', box('Equipos vinculados', row(icon('television-simple'), detail('Roku · Sala', 'Vinculado el 18 oct'), label('En línea', 'good')) +
        row(icon('device-mobile'), detail('Android · Móvil', 'Último acceso ayer')))],
      ['Historial', box('Actividad de cuenta', timeline([['Hoy', 'Dune: Parte dos', 'Roku · Sala'], ['18 dic', 'Pago recibido', 'USD 12,99 · Casa'], ['18 oct', 'Dispositivo vinculado', 'Roku · Sala'], ['18 oct', 'Alta de cuenta', 'Prueba de 7 días']]))],
    ]), 'reverse')
}
const plans = [
  ['Individual', '7.99', 'HD · 720p', 1, 7, 'user'],
  ['Casa', '12.99', 'Full HD · 1080p', 2, 14, 'house'],
  ['Premium', '16.99', '4K · HDR', 4, 30, 'crown'],
]
export function planes() {
  return `<div class="plans">${plans.map(([name, price, quality, count, trial, glyph], i) =>
    box('', line(icon(glyph, 'depth'), label(i === 1 ? 'Más elegido' : 'Activo', i === 1 ? 'wine' : 'good')) +
      `<h2>${name}</h2><div class="price"><b>$${price.replace('.', ',')}</b> USD / mes</div>` +
      row(icon('monitor-play'), quality) + row(icon('devices'), count + (count === 1 ? ' pantalla' : ' pantallas simultáneas')) +
      row(icon('gift'), trial + ' días gratis') + btn('Editar plan', 'plan:' + i, 'pencil-simple'))).join('')}</div>` +
    box('Pruebas gratuitas', switcher('Limitar a una prueba por cuenta') + switcher('Solicitar método de pago al iniciar', false), primary('Crear plan', 'plan:new', 'plus'))
}

export function pagos() {
  return tiles([['Cobros recibidos', '$25,98', 'wallet'], ['Pendiente de cobro', '$7,99', 'warning-circle'], ['Reembolsado', '$16,99', 'repeat']]) +
    tabs([['Facturas', box('Últimas facturas · USD', receipts.map(receipt).join(''))],
      ['Cobros fallidos', box('Tarjeta rechazada', receipt(receipts[1], 1) + notice('Próximo intento el 20 de diciembre.'), btn('Reintentar cobro', 'retry', 'repeat'))],
      ['Reembolsos', box('Devoluciones', receipt(receipts[2], 2) + notice('Abre una factura pagada para simular un reembolso.'))],
      ['Cupones', box('Descuentos activos', row(icon('ticket'), detail('ESTRENO20', '20 % el primer mes · 34 de 100 usos'), label('Activo', 'good')) +
        row(icon('ticket'), detail('CASA10', '10 % por 3 meses · 16 de 50 usos'), label('Activo', 'good')), primary('Crear cupón', 'coupon', 'plus'))]])
}

const sessions = [
  [0, 'Sofía Torres', 'Roku · México', '1080p', 42, '01:09:15'],
  [14, 'Mateo Ruiz', 'Android TV · Colombia', '720p', 73, '00:35:11'],
  [2, 'Elena Pardo', 'Web · España', '4K', 18, '00:30:25'],
  [18, 'Leo Ortiz', 'Apple TV · Perú', '1080p', 53, '00:21:08'],
]
function session([id, name, device, quality, percent, elapsed], i) {
  return `<div class="stream" data-session="${i}"><div class="frame"><img src="${scene(id)}" alt=""><time>${elapsed}</time>${meter(percent)}</div>
    ${line(detail(movies[id], name), label(quality))}<small>${device}</small>
    ${line(label('En vivo', 'live'), btn('Cortar reproducción', 'stop:' + i, 'stop', 'ghost'))}</div>`
}
export function sesiones() {
  return `<div class="streams">${sessions.map(session).join('')}</div>`
}

const tickets = [
  ['Sofía Torres', 'Subtítulos desfasados', 'El audio y los subtítulos se desfasan al reanudar Dune en mi Roku.', 'Roku', '11:14'],
  ['Carlos Ríos', 'Problema con el código', 'El código de vinculación caduca antes de poder confirmarlo.', 'Android TV', '10:38'],
  ['Vera Gil', 'Cambio de plan', '¿Puedo pasar de Individual a Casa a mitad del mes?', 'Web', '09:25'],
]
export function soporte() {
  return tabs([['Tickets', split(box('Bandeja', tickets.map(([name, subject, , , time], i) =>
    `<button class="thread" data-do="thread:${i}" aria-pressed="${i === 0}">${detail(subject, name + ' · ' + time)}</button>`).join('')),
    `<div id="conversation">${conversation(0)}</div>`, 'reverse')],
  ['Comentarios', box('Desde TV y web', [
    ['Android TV', 'Me gustaría poder saltar los créditos al final de cada episodio.'],
    ['Roku', 'El texto de la guía se ve pequeño desde el sofá.'],
    ['Web', '¿Podrían añadir una fila de documentales?'],
  ].map(([platform, message], i) => row(icon('chat-text'), detail(message, platform), btn('Crear ticket', 'ticket:' + i, 'plus'))).join(''))]])
}
export function conversation(i) {
  const [name, subject, message, device, time] = tickets[i]
  return box('#' + (1041 - i) + ' · ' + subject, line(avatar(name), detail(name, device + ' · ' + time)) +
    `<p class="bubble">${message}</p><div class="replies"></div>` + area('Respuesta', '', 'placeholder="Escribe una respuesta…"') +
    line(btn('Resolver', 'resolve', 'check'), primary('Responder', 'reply', 'arrow-right')), label('Abierto', 'warn'))
}

export function operationDialog(action, id) {
  switch (action) {
    case 'invite': return ['Invitar al equipo', field('Correo', '', 'email', 'required') + select('Rol', roles), 'Invitar']
    case 'role': return ['Editar permisos', select('Rol', [roles[id], ...roles.filter(r => r !== roles[id])]), 'Guardar rol']
    case 'ticket': return ['Nuevo ticket', field('Asunto', ['Créditos de episodios', 'Texto de la guía', 'Fila de documentales'][id]) + select('Prioridad', ['Normal', 'Alta', 'Baja']), 'Crear ticket']
    case 'stop': return ['Cortar reproducción', row(cover(sessions[id][0]), detail(movies[sessions[id][0]], sessions[id][1] + ' · ' + sessions[id][2])) + area('Motivo','','required') + notice('La sesión solo se detendrá en esta vista previa.'), 'Cortar reproducción']
    case 'plan': {
      const [name, price, quality, count, days] = plans[id] || ['', '', 'HD · 720p', 1, 7]
      return [name || 'Nuevo plan', field('Nombre', name, 'text', 'required') + grid(field('Precio mensual · USD', price, 'number', 'min="0" step="0.01" required'),
        select('Calidad', [...new Set([quality, ...plans.map(p => p[2])])]), field('Pantallas simultáneas', count, 'number', 'min="1"'), field('Días gratis', days, 'number', 'min="0"')), 'Guardar plan']
    }
    case 'bill': {
      const [num, name, date, total, status, tone] = receipts[id]
      return ['Factura ' + num, row(detail(name, date + ' · Suscripción mensual'), label(status, tone)) +
        line('Total', `<b>USD ${total}</b>`) + (status === 'Pagada' ? btn('Reembolsar', 'refund:' + id, 'repeat') : ''), '']
    }
    case 'refund': return ['Reembolso · ' + receipts[id][0], field('Importe · USD', receipts[id][3].replace(',', '.'), 'number', 'min="0.01" step="0.01" required') + area('Motivo','','required'), 'Confirmar reembolso']
    case 'retry': return ['Reintentar cobro', detail('Factura XS-1047', 'USD 7,99 · Nicolás Vera'), 'Reintentar']
    case 'coupon': return ['Nuevo cupón', field('Código', '', 'text', 'required') + grid(field('Descuento (%)', 15, 'number', 'min="1" max="100"'), field('Usos máximos', 50, 'number', 'min="1"')) + field('Vencimiento', '2027-01-31', 'date'), 'Crear cupón']
  }
}
