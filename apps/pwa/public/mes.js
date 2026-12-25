'use strict'
const el = id => document.getElementById(id)
const form = el('signup')
const campaign = () => location.hash.slice(1)
const button = form.querySelector('button')
const format = seconds => new Date(seconds * 1000).toLocaleString('es', { dateStyle: 'long', timeStyle: 'short' })

function showResult(title, message, href = '/', label = 'Empezar a ver') {
  el('checking').hidden = form.hidden = true
  el('title').textContent = title
  el('message').textContent = message
  el('next').href = href
  el('next').textContent = label
  el('result').hidden = false
}

function active(until) {
  showResult('Tu mes gratis está activo', 'Disfruta el plan Individual hasta el ' + format(until) + '. La prueba termina automáticamente y no se harán cargos.')
}

async function checkAccount() {
  try {
    const response = await fetch('/api/v1/accounts/me', { cache: 'no-store' })
    if (response.status === 401) {
      if (!/^[a-zA-Z0-9_-]{15}$/.test(campaign())) {
        showResult('Escanea el QR del flyer', 'Abre el enlace completo de la promoción para activar tu mes gratis.', '/', 'Volver a Xstream')
        return
      }
      el('checking').hidden = el('result').hidden = true
      form.hidden = false
      return
    }
    if (!response.ok) throw Error()
    const user = await response.json()
    if (user.entitled && user.trialUntil) return active(user.trialUntil)
    if (user.entitled) {
      showResult('Ya tienes un plan activo', 'Esta promoción es para cuentas nuevas. Tu suscripción actual sigue igual.')
    } else {
      showResult('Ya tienes una cuenta', 'La prueba de 30 días se ofrece solo al crear una cuenta nueva.', '/#/planes', 'Ver planes')
    }
  } catch {
    showResult('Sin conexión', 'Comprueba tu conexión y vuelve a abrir el enlace.', '/', 'Volver a Xstream')
  }
}

form.addEventListener('submit', async event => {
  event.preventDefault()
  if (button.disabled) return
  const fields = new FormData(form)
  const username = String(fields.get('username')).trim()
  const password = fields.get('password')
  const error = el('error')
  error.hidden = true
  if (password !== fields.get('confirm')) {
    error.textContent = 'Las contraseñas no coinciden.'
    error.hidden = false
    return
  }
  button.disabled = true
  button.textContent = 'Activando tu prueba…'
  try {
    const response = await fetch('/api/v1/accounts/register', {
      method: 'POST', cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password, campaign: campaign() })
    })
    const data = await response.json()
    if (!response.ok || data.state !== 'trial') {
      error.textContent = typeof data.detail === 'string' ? data.detail : 'Revisa los datos del registro y vuelve a intentarlo.'
      error.hidden = false
      return
    }
    form.reset()
    active(data.trialUntil)
  } catch {
    error.textContent = 'No pudimos confirmar la activación. Recarga esta página para comprobar tu cuenta.'
    error.hidden = false
  } finally {
    button.disabled = false
    button.textContent = 'Activar mis 30 días gratis'
  }
})
window.addEventListener('pageshow', checkAccount)
window.addEventListener('hashchange', checkAccount)

