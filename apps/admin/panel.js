import { setupNav, navigate, sections } from './navigation.js'
import { setupPreview } from './preview.js'
import { home } from './operations.js'
import { demo, allowed } from './model.js'
import { setupBoards } from './workspace.js'
import { changeRow } from './changes.js'
import { ticketCard } from './support.js'
import { qualityView } from './quality.js'
import { sessionsView } from './sessions.js'

setupPreview(notify)
const $ = (selector) => document.querySelector(selector)
setupNav(showTab)
setupBoards(notify,showTab)
let key = ''
let snapshot
let timer
let noticeTimer
const request = async (path, method = 'GET', data) => {
  const res = await fetch('/api/v1/' + path, {
    method, cache: 'no-store', headers: {
      ...(key ? { Authorization: 'Bearer ' + key } : {}),
      ...(data ? { 'Content-Type': 'application/json' } : {}),
    }, body: data ? JSON.stringify(data) : undefined,
  })
  if (!res.ok) {
    const issue = await res.json().catch(() => ({}))
    throw new Error(typeof issue.detail === 'string' ? issue.detail : 'Revisa los datos e inténtalo de nuevo.')
  }
  if (res.status !== 204) return res.json()
}
function notify(text, error = false) {
  const box = $('#message')
  box.textContent = text
  box.classList.toggle('error', error)
  clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { box.textContent = '' }, 5000)
}
function node(tag, content, className) {
  const element = document.createElement(tag)
  if (content !== undefined) element.textContent = content
  if (className) element.className = className
  return element
}
function input(type, label, value = '') {
  const field = node('input')
  field.type = type
  field.setAttribute('aria-label', label)
  field.value = value
  return field
}
function action(text, callback) {
  const button = node('button', text, 'secondary')
  button.type = 'button'
  button.addEventListener('click', async () => {
    button.disabled = true
    try { await callback(); notify('Cambios guardados') }
    catch (error) { notify(error.message, true) }
    finally { button.disabled = false }
  })
  return button
}
function checkbox(label, checked) {
  const wrapper = node('label')
  const field = input('checkbox', label)
  field.checked = checked
  wrapper.append(field, document.createTextNode(label))
  return [wrapper, field]
}
async function refresh(render = false) {
  const generation = key
  const data = await request('admin/overview')
  if (!key || key !== generation) return
  snapshot = data
  const { local, users, devices } = snapshot
  if (render || tab === 'inicio') $('#home').innerHTML = home(snapshot)
  $('#summary-users').textContent = users.length
  $('#summary-devices').textContent = devices.length
  $('#active').textContent = local.devicesActive2m
  $('#plays').textContent = local.events30m.play_request ?? 0
  $('#startup').textContent = local.avgStartupMs30m === null ? '—' : local.avgStartupMs30m + ' ms'
  $('#sync').textContent = 'Actualizado a las ' + new Date().toLocaleTimeString('es')
  if (render) {
    $('#user-list').replaceChildren(...users.map(userRow))
    $('#device-list').replaceChildren(...devices.map(deviceRow))
    const select = $('#device select[name="user_id"]')
    select.replaceChildren(...users.map(u => new Option(u.name, u.id)))
  }
  request('admin/analytics').then(report => {
    if (key !== generation) return
    $('#ga').textContent = report.activeUsers ?? '—'
    $('#ga-status').textContent = {
      ok: 'Google Analytics 4 · últimos 30 minutos',
      unavailable: 'Google Analytics no está disponible en este momento.',
      unconfigured: 'Google Analytics pendiente de vincular.',
    }[report.state] ?? ''
  }).catch(() => {})
}
function userRow(user) {
  const row = node('div', undefined, 'row')
  const name = input('text', 'Nombre del usuario', user.name)
  name.maxLength = 80
  const plan = input('text', 'Plan', user.plan ?? 'Casa')
  const expires = input('date', 'Vencimiento', user.expires_on ?? '')
  const [userLabel, userEnabled] = checkbox('Usuario activo', Boolean(user.enabled))
  const [planLabel, subscribed] = checkbox('Suscripción activa', Boolean(user.subscribed))
  const saveAccount = action('Guardar usuario', async () => {
    await request('admin/users/' + user.id, 'PUT', { name: name.value, enabled: userEnabled.checked })
    await refresh(true)
  })
  const savePlan = action('Guardar suscripción', async () => {
    await request('admin/users/' + user.id + '/subscription', 'PUT', {
      plan: plan.value, expires_on: expires.value || null, enabled: subscribed.checked,
    })
    await refresh(true)
  })
  row.append(name, userLabel, saveAccount, plan, expires, planLabel, savePlan)
  if (user.web) row.append(node('small', (user.email ?? 'Sin correo') + (user.second_step ? ' · Verificación en dos pasos' : ''), 'name'), recoveryButton(user))
  return row
}
function recoveryButton(user) {
  const button = node('button', 'Crear enlace de recuperación', 'secondary')
  button.type = 'button'
  button.title = 'Para quien no puede recuperar la cuenta por correo'
  button.addEventListener('click', async () => {
    button.disabled = true
    try {
      const { url } = await request('admin/users/' + user.id + '/recovery', 'POST')
      const field = input('text', 'Enlace de recuperación de ' + user.name, url)
      field.readOnly = true
      button.replaceWith(field, node('small', 'Pásaselo solo a su dueño: vale una vez durante 24 horas, cambia la contraseña y quita la verificación en dos pasos.'))
      field.select()
    } catch (error) {
      notify(error.message, true)
      button.disabled = false
    }
  })
  return button
}
function deviceRow(device) {
  const row = node('div', undefined, 'row')
  row.append(node('strong', device.name + ' · ' + device.platform, 'name'))
  row.append(action(device.enabled ? 'Revocar acceso' : 'Restaurar acceso', async () => {
    await request('admin/devices/' + device.id, 'PUT', { enabled: !device.enabled })
    await refresh(true)
  }))
  return row
}
function titleRow(item) {
  const row = node('div', undefined, 'row')
  const flags = snapshot.catalog[item.contentId] || {}
  const [featuredLabel, featured] = checkbox('Destacado', Boolean(flags.featured))
  const [hiddenLabel, hidden] = checkbox('Oculto', Boolean(flags.hidden))
  row.append(node('strong', item.name, 'name'), featuredLabel, hiddenLabel)
  row.append(action('Guardar', async () => {
    await request('admin/catalog/' + encodeURIComponent(item.contentId), 'PUT', {
      featured: featured.checked, hidden: hidden.checked,
    })
    await refresh()
  }))
  return row
}
function submit(selector, callback) {
  $(selector).addEventListener('submit', async event => {
    event.preventDefault()
    const form = event.currentTarget
    const button = form.querySelector('button:not([type=button])')
    button.disabled = true
    try { await callback(Object.fromEntries(new FormData(form)), form) }
    catch (error) { notify(error.message, true) }
    finally { button.disabled = false }
  })
}
submit('#login', async (data, form) => {
  key = data.key
  try { await refresh(true) } catch (error) { key = ''; throw error }
  form.reset()
  if ($('#key').type === 'text') $('#reveal').click()
  $('#signin').hidden = true
  $('#panel').hidden = false
  $('#logout').hidden = false
  showTab()
  loadFilters().catch(error => notify(error.message, true))
  timer = setInterval(() => {
    refresh().then(() => { if (tab === 'sesiones' && key) return showSessions() }).catch(error => notify(error.message, true))
  }, 30000)
})
submit('#user', async (data, form) => {
  await request('admin/users', 'POST', data)
  form.reset()
  await refresh(true)
  notify('Usuario añadido')
})
submit('#device', async data => {
  const result = await request('admin/devices', 'POST', { ...data, user_id: Number(data.user_id) })
  $('#device-key').value = result.token
  $('#issued').hidden = false
  await refresh(true)
  notify('Dispositivo vinculado')
})
const categories = { catalogo: '', peliculas: 'movie', series: 'teleplay', animados: '' }
let tab = 'inicio'
let pageOffset = 0
let generation = 0
let catalogTotal = 0
const pageSize = 24
async function loadFilters() {
  const [facets, summary] = await Promise.all([
    request('catalog/facets'), request('catalog?limit=1'),
  ])
  $('#summary-catalog').textContent = new Intl.NumberFormat('es').format(summary.total)
  for (const [name, entries] of Object.entries({ genre: facets.genres, actor: facets.actors })) {
    const field = $('#search select[name="' + name + '"]')
    while (field.options.length > 1) field.remove(1)
    for (const item of entries) field.add(new Option(item.name, item.name))
  }
  const genre = $('#search select[name="genre"]')
  if (![...genre.options].some(o => o.value === 'Animation')) genre.add(new Option('Animación', 'Animation'))
  if (tab === 'animados') genre.value = 'Animation'
}
function showTab() {
  const route = location.hash.slice(1).split('/')[0].split('?')[0]
  tab = Object.hasOwn(sections, route) && allowed(route) ? route : 'inicio'
  if (tab === 'inicio' && snapshot) $('#home').innerHTML = home(snapshot)
  const demo = navigate(tab)
  const isCatalog = Object.hasOwn(categories, tab)
  for (const section of document.querySelectorAll('.admin-view')) {
    section.hidden = section.id !== (demo ? 'preview' : isCatalog ? 'catalogo' : tab)
  }
  if (tab === 'soporte' && key) showTickets().catch(error => notify(error.message, true))
  if (tab === 'sesiones' && key) showSessions().catch(error => notify(error.message, true))
  if (tab === 'calidad' && key) showQuality().catch(error => notify(error.message, true))
  if (tab === 'cambios' && key) showChanges().catch(error => notify(error.message, true))
  if (isCatalog && key) {
    pageOffset = 0
    $('#search').reset()
    $('#search select[name="genre"]').value = tab === 'animados' ? 'Animation' : ''
    showPage().catch(error => notify(error.message, true))
  }
}
async function showSessions() {
  const current = key
  const data = await request('admin/sessions')
  if (key === current) $('#sesiones').innerHTML = sessionsView(data)
}
$('#sesiones').addEventListener('click', async event => {
  const button = event.target.closest('[data-session]')
  if (!button) return
  button.disabled = true
  try {
    await request('admin/sessions/' + button.dataset.session, 'DELETE')
    notify('Sesión cerrada')
  } catch (error) { notify(error.message, true) }
  await showSessions().catch(error => notify(error.message, true))
})
async function showQuality() {
  const current = key
  const days = $('#quality-days [aria-pressed=true]').value
  const report = await request('admin/quality?days=' + days)
  if (key !== current || days !== $('#quality-days [aria-pressed=true]').value) return
  $('#quality-view').innerHTML = qualityView(report)
}
$('#quality-days').addEventListener('click', event => {
  const chosen = event.target.closest('button')
  if (!chosen) return
  for (const button of event.currentTarget.children) button.setAttribute('aria-pressed', button === chosen)
  showQuality().catch(error => notify(error.message, true))
})
let oldestTicket
async function showTickets(older = false) {
  const current = key
  const closed = $('#ticket-state [aria-pressed=true]').value
  const page = await request('admin/tickets?closed=' + closed + (older ? '&before=' + oldestTicket : ''))
  if (key !== current || closed !== $('#ticket-state [aria-pressed=true]').value) return
  oldestTicket = page.items.at(-1)?.id
  if (snapshot) snapshot.tickets = page.pending
  const list = $('#ticket-list')
  if (!older) list.replaceChildren()
  list.insertAdjacentHTML('beforeend', page.items.map(ticketCard).join(''))
  if (!list.children.length) list.append(node('p', closed === 'true' ? 'Todavía no hay reportes resueltos.' : 'No hay reportes pendientes.'))
  $('#ticket-state button').textContent = 'Pendientes' + (page.pending ? ' · ' + page.pending : '')
  $('#older-tickets').hidden = !page.more
}
$('#ticket-state').addEventListener('click', event => {
  const chosen = event.target.closest('button')
  if (!chosen) return
  for (const button of event.currentTarget.children) button.setAttribute('aria-pressed', button === chosen)
  showTickets().catch(error => notify(error.message, true))
})
$('#older-tickets').addEventListener('click', () => showTickets(true).catch(error => notify(error.message, true)))
async function updateTicket(element, method, path, data, done) {
  const card = element.closest('[data-ticket]')
  const buttons = card.querySelectorAll('button')
  for (const button of buttons) button.disabled = true
  try {
    await request('admin/tickets/' + card.dataset.ticket + path, method, data)
    notify(done)
    await showTickets()
  } catch (error) {
    notify(error.message, true)
    for (const button of buttons) button.disabled = false
  }
}
$('#ticket-list').addEventListener('submit', event => {
  event.preventDefault()
  updateTicket(event.target, 'POST', '/reply', { message: event.target.elements.message.value }, 'Respuesta enviada')
})
$('#ticket-list').addEventListener('click', event => {
  const button = event.target.closest('[data-close]')
  if (!button) return
  const closed = button.dataset.close === 'true'
  updateTicket(button, 'PUT', '', { closed }, closed ? 'Reporte resuelto' : 'Reporte abierto')
})
let oldestChange
async function showChanges(older = false) {
  const current = key
  const page = await request('admin/changes' + (older ? '?before=' + oldestChange : ''))
  if (key !== current) return
  oldestChange = page.items.at(-1)?.id
  const list = $('#change-list')
  if (!older) list.replaceChildren()
  list.insertAdjacentHTML('beforeend', page.items.map(changeRow).join(''))
  if (!list.children.length) list.append(node('p', 'Todavía no hay cambios. Aparecerán aquí al guardar algo en el panel.'))
  $('#older-changes').hidden = !page.more
}
$('#older-changes').addEventListener('click', async event => {
  event.currentTarget.disabled = true
  try { await showChanges(true) }
  catch (error) { notify(error.message, true) }
  finally { $('#older-changes').disabled = false }
})
async function showPage() {
  const current = ++generation
  const filters = new FormData($('#search'))
  const query = new URLSearchParams({ limit: String(pageSize), offset: String(pageOffset) })
  if (categories[tab]) query.set('type', categories[tab])
  for (const [name, value] of filters) if (value) query.set(name, String(value))
  if (tab === 'animados' && !query.has('genre')) query.set('genre', 'Animation')
  $('#catalog-status').textContent = 'Cargando catálogo…'
  const result = await request('admin/catalog-search?' + query)
  if (current !== generation || !key) return
  catalogTotal = result.total
  $('#catalog-status').textContent = result.total
    ? (result.offset + 1) + '–' + (result.offset + result.items.length) + ' de ' + new Intl.NumberFormat('es').format(result.total)
    : 'No se encontraron títulos.'
  $('#titles').replaceChildren(...result.items.map(titleRow))
  $('#previous-page').disabled = pageOffset === 0
  $('#next-page').disabled = pageOffset + pageSize >= catalogTotal
}
submit('#search', async () => { pageOffset = 0; await showPage() })
for (const [id, shift] of [['#previous-page', -pageSize], ['#next-page', pageSize]]) {
  $(id).addEventListener('click', () => {
    pageOffset = Math.max(0, pageOffset + shift)
    showPage().catch(err => notify(err.message, true))
  })
}
window.addEventListener('hashchange', () => { if (key || demo) showTab() })
if (demo) {
  $('#signin').hidden = true
  $('#panel').hidden = false
  $('#logout').lastChild.textContent = 'Salir de la demo'
  showTab()
}
function hideKey() {
  $('#device-key').value = ''
  $('#issued').hidden = true
}
$('#hide-key').addEventListener('click', hideKey)
$('#logout').addEventListener('click', () => {
  if (demo) return location.assign(location.pathname)
  clearInterval(timer)
  $('#panel').classList.remove('open')
  $('.workspace').inert = false
  $('#menu').setAttribute('aria-expanded', 'false')
  $('#preview').replaceChildren()
  $('#home').replaceChildren()
  document.title = 'Administración · Xstream'
  key = ''
  snapshot = undefined
  hideKey()
  for (const id of ['#user-list', '#device-list', '#titles', '#change-list', '#ticket-list', '#quality-view', '#sesiones']) $(id).replaceChildren()
  $('#panel').hidden = true
  $('#logout').hidden = true
  $('#signin').hidden = false
})
