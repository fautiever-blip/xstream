const $ = (selector) => document.querySelector(selector)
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
  return row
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
    const button = form.querySelector('button')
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
  $('#signin').hidden = true
  $('#panel').hidden = false
  $('#logout').hidden = false
  timer = setInterval(() => refresh().catch(error => notify(error.message, true)), 30000)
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
submit('#search', async data => {
  const result = await request('admin/catalog-search?q=' + encodeURIComponent(data.q))
  $('#titles').replaceChildren(...(result.items.length ? result.items.map(titleRow) : [node('p', 'No se encontraron títulos.')]))
})
function hideKey() {
  $('#device-key').value = ''
  $('#issued').hidden = true
}
$('#hide-key').addEventListener('click', hideKey)
$('#logout').addEventListener('click', () => {
  clearInterval(timer)
  key = ''
  snapshot = undefined
  hideKey()
  for (const id of ['#user-list', '#device-list', '#titles']) $(id).replaceChildren()
  $('#panel').hidden = true
  $('#logout').hidden = true
  $('#signin').hidden = false
})
