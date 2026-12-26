import { icon, line, detail, label, tool, btn, field, notice, scene, movies, progress, esc, select } from './ui.js'
import { equipo, cliente, planes, pagos, sesiones, soporte, conversation, operationDialog } from './operations.js'
import { editor, subida, licencias, portada, canales, edades, calendario, episodes, banners, billboard, ageCatalog, agenda, studioDialog } from './studio.js'
import { negocio, calidad, campanas, versiones, pruebas, estado, privacidad, growthDialog } from './growth.js'

export const previews = {
  equipo, cliente, planes, pagos, sesiones, soporte, editor, subida, licencias, portada, canales,
  edades, calendario, negocio, calidad, campanas, versiones, pruebas, estado, privacidad,
}

const $ = selector => document.querySelector(selector)
const modal = $('#modal')
export function dialog(title, body, submit = '', onSubmit) {
  if (modal.open) modal.close()
  modal.innerHTML = `<form class="stack">${line(`<h2 id="modal-title">${title}</h2>`, tool('Cerrar diálogo', 'close', 'x'))}
    ${body}${submit ? `<div class="actions">${btn('Cancelar', 'close')}<button>${submit}</button></div>` : ''}</form>`
  modal.querySelector('form').onsubmit = event => {
    event.preventDefault()
    modal.close()
    onSubmit?.()
  }
  modal.showModal()
}
function verify() {
  dialog('Verificación en dos pasos', notice('Vista previa de 2FA. Usa el código de ejemplo 123456. Esta prueba no da acceso al panel.') +
    field('Código de seis dígitos', '', 'text', 'class="otp" placeholder="000000" inputmode="numeric" maxlength="6" pattern="123456" title="Usa el código 123456" required'),
    'Verificar', () => dialog('Código de ejemplo verificado', line(icon('check-circle', 'depth'), detail('Simulación completada', 'El acceso al panel sigue requiriendo la clave de administración.')) + btn('Volver', 'close')))
}

function choose(button) {
  for (const sibling of button.parentElement.querySelectorAll('[aria-pressed]')) {
    sibling.setAttribute('aria-pressed', sibling === button)
  }
}

function localAction(button, action, id, notify) {
  const parent = button.closest('.entry')
  switch (action) {
    case 'close': modal.close(); return
    case 'verify': verify(); return
    case 'thread': choose(button); $('#conversation').innerHTML = conversation(id); return
    case 'resolve':
      $('#conversation .badge').textContent = 'Resuelto'
      $('#conversation .badge').className = 'badge good'
      button.disabled = true
      return
    case 'reply': {
      const answer = $('#conversation textarea')
      if (!answer.value.trim()) return answer.focus()
      const reply = document.createElement('p')
      reply.className = 'bubble response'
      reply.textContent = answer.value
      $('#conversation .replies').append(reply)
      answer.value = ''
      notify('Respuesta de ejemplo · No enviada')
      return
    }
    case 'banner':
      choose(button)
      $('#featured-title').selectedIndex = banners.indexOf(Number(id))
      $('#billboard').innerHTML = billboard(Number(id))
      return
    case 'day': choose(button); $('#agenda').innerHTML = agenda(id); return
    case 'up':
      if (parent.previousElementSibling) parent.previousElementSibling.before(parent)
      return
    case 'down':
      if (parent.nextElementSibling) parent.nextElementSibling.after(parent)
      return
    case 'process': {
      const file = $('#video-file').files[0]
      if (!file) return notify('Selecciona un archivo de vídeo para simular el procesado.', true)
      $('#queue').innerHTML = progress(esc(file.name), 'En espera', 0)
      return
    }
    case 'save': notify('Vista previa · No se guardaron cambios'); return
  }
  const config = operationDialog(action, id) || studioDialog(action, id) || growthDialog(action, id)
  if (!config) return
  const [title, body, submit] = config
  dialog(title, '<small class="warn">Vista previa · Datos de ejemplo</small>' + body, submit, () => {
    if (action === 'stop') {
      const stream = $('#preview [data-session="' + id + '"]')
      stream.querySelector('.line:last-child').innerHTML = label('Reproducción detenida')
      stream.classList.add('ended')
    }
    notify('Simulación completada · Sin cambios reales')
  })
}

export function setupPreview(notify) {
  for (const el of document.querySelectorAll('[data-icon]')) el.innerHTML = icon(el.dataset.icon)
  const slides = [1, 0, 2]
  $('#slides').innerHTML = slides.map((id, i) =>
    `<button aria-label="${movies[id]}" aria-pressed="${i === 0}" class="ghost"></button>`).join('')
  $('#slides').onclick = e => {
    const button = e.target.closest('button')
    if (!button) return
    choose(button)
    const id = slides[[...button.parentElement.children].indexOf(button)]
    $('#still').src = scene(id)
    $('#film').textContent = movies[id]
  }
  $('#two-factor').onclick = () => dialog('Acceso corporativo',notice('Solo demostración. Usa los datos ficticios precargados.')+
    field('Correo de trabajo','equipo@example.com','email','readonly')+field('Contraseña de ejemplo','demostracion','password','readonly autocomplete="off"')+
    select('Proveedor',['Cuenta individual','Google Workspace · OIDC','Okta · SAML 2.0','Azure AD · OIDC','Acceso de emergencia'])+
    select('Segundo factor',['TOTP','Passkey / WebAuthn','YubiKey','Código de respaldo'],'id="factor"'),
    'Continuar',()=>{
      const method=$('#factor').value
      if(method==='TOTP') return verify()
      dialog(method,notice('Simulación sin acceso a dispositivos ni credenciales.')+
        (method==='Código de respaldo'?field('Código de prueba','XS-DEMO','text','readonly'):icon('fingerprint','depth')),'Simular verificación',()=>
        dialog('Verificación de ejemplo completada','<a class="demo-link" href="?demo#inicio">Explorar demostración</a>'))
    })
  $('#reveal').onclick = () => {
    const hidden = $('#key').type === 'password'
    $('#key').type = hidden ? 'text' : 'password'
    $('#reveal').setAttribute('aria-label', hidden ? 'Ocultar clave' : 'Mostrar clave')
    $('#reveal').innerHTML = icon(hidden ? 'eye-slash' : 'eye')
  }
  for (const container of [$('#preview'), modal]) {
    container.addEventListener('click', event => {
      const button = event.target.closest('button')
      if (button?.dataset.pane !== undefined) {
        choose(button)
        const panes = button.closest('.tabs').querySelectorAll(':scope > .pane')
        panes.forEach((pane, i) => { pane.hidden = String(i) !== button.dataset.pane })
      }
      if (button?.dataset.do) {
        const [action, id] = button.dataset.do.split(':')
        localAction(button, action, id, notify)
      }
    })
  }
  $('#preview').addEventListener('input', ({target}) => {
    const mirror = { headline: 'push-title', copy: 'push-body', channel: 'push-channel', audience: 'target' }
    if (Object.hasOwn(mirror, target.id)) document.getElementById(mirror[target.id]).textContent = target.value
    if (target.type === 'range') $('#preview output').textContent = target.value + ' %'
  })
  $('#preview').addEventListener('change', ({target}) => {
    if (target.id === 'age') $('#age-catalog').innerHTML = ageCatalog(parseInt(target.value, 10))
    if (target.id === 'season') $('#episodes').innerHTML = episodes(target.selectedIndex)
    if (target.id === 'video-file') $('#file-name').textContent = target.files[0]?.name || 'Seleccionar vídeo'
    if (target.id === 'featured-title') $('.thumbs').children[target.selectedIndex].click()
  })
}
