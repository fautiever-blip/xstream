import { icon, field } from './ui.js'
import { dialog, previews } from './preview.js'

const groups = {
  General: [
    ['inicio', 'Inicio', 'house'], ['analytics', 'Analytics', 'chart-line-up'], ['negocio', 'Negocio', 'bank'],
  ],
  Gestión: [
    ['usuarios', 'Usuarios', 'users'], ['cliente', 'Ficha de cliente', 'identification-card'],
    ['planes', 'Planes y precios', 'crown'], ['pagos', 'Pagos', 'receipt'], ['dispositivos', 'Dispositivos', 'devices'],
    ['sesiones', 'Sesiones en vivo', 'broadcast'], ['soporte', 'Soporte', 'lifebuoy'],
  ],
  Contenido: [
    ['catalogo', 'Catálogo', 'squares-four'], ['peliculas', 'Películas', 'film-slate'], ['series', 'Series', 'film-strip'],
    ['animados', 'Animados', 'lightning'], ['editor', 'Editor de títulos', 'pencil-simple'], ['subida', 'Subida de vídeo', 'stack-plus'],
    ['licencias', 'Licencias', 'seal-check'], ['portada', 'Editor de portada', 'monitor-play'],
    ['calendario', 'Calendario editorial', 'calendar-check'], ['canales', 'Canales y EPG', 'television-simple'],
    ['edades', 'Clasificación por edades', 'baby'],
  ],
  Crecimiento: [
    ['campanas', 'Campañas', 'bell'], ['pruebas', 'Pruebas A/B', 'shuffle'],
  ],
  Sistema: [
    ['calidad', 'Calidad de vídeo', 'speedometer'], ['versiones', 'Versiones de apps', 'cube'],
    ['estado', 'Servidores y CDN', 'stack'], ['equipo', 'Equipo y acceso', 'shield-check'], ['privacidad', 'Privacidad', 'lock'],
  ],
}
export const sections = Object.fromEntries(Object.values(groups).flat().map(([id, title]) => [id, title]))
const $ = selector => document.querySelector(selector)
const normalize = text => text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
const navLink = ([id, title, glyph]) =>
  `<a href="#${id}" data-tab="${id}">${icon(glyph)}${title}</a>`
function menu(open) {
  $('#panel').classList.toggle('open', open)
  $('#menu').setAttribute('aria-expanded', open)
  $('.workspace').inert = open
  if (open) $('#close-menu').focus()
}
function find() {
  dialog('Buscar sección', field('Nombre de la sección', '', 'search', 'id="query" placeholder="Ej. licencias" autocomplete="off"') +
    `<div class="results">${Object.values(groups).flat().map(navLink).join('')}<p hidden>Sin resultados</p></div>`)
  $('#query').focus()
  $('#query').oninput = event => {
    const term = normalize(event.target.value.trim())
    for (const a of document.querySelectorAll('.results a')) a.hidden = !normalize(a.textContent).includes(term)
    $('.results p').hidden = !!$('.results a:not([hidden])')
  }
  $('#modal form').onsubmit = e => { e.preventDefault(); $('.results a:not([hidden])')?.click() }
  $('.results').onclick = e => { if (e.target.closest('a')) $('#modal').close() }
}
export function setupNav() {
  $('nav').innerHTML = Object.entries(groups).map(([group, items]) =>
    `<div><h3>${group}</h3>${items.map(navLink).join('')}</div>`).join('')
  $('#menu').onclick = () => menu(true)
  $('#scrim').onclick = $('#close-menu').onclick = () => { menu(false); $('#menu').focus() }
  $('nav').onclick = e => { if (e.target.closest('a')) menu(false) }
  $('#find').onclick = find
  matchMedia('(max-width: 900px)').addEventListener('change', () => menu(false))
  document.addEventListener('keydown', e => {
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
  const demo = Object.hasOwn(previews, tab)
  $('#preview').innerHTML = demo ? previews[tab]() : ''
  $('.preview').hidden = !demo
  $('#sync').hidden = demo
  $('#group').textContent = Object.keys(groups).find(group => groups[group].some(([id]) => id === tab))
  $('#view-title').textContent = sections[tab]
  document.title = sections[tab] + ' · Xstream'
  for (const a of document.querySelectorAll('nav a')) {
    if (a.dataset.tab === tab) {
      a.setAttribute('aria-current', 'page')
      a.querySelector('use').setAttribute('href', a.querySelector('use').getAttribute('href').replace('-duo', '-solid'))
      a.scrollIntoView({block: 'nearest'})
    } else {
      a.removeAttribute('aria-current')
      a.querySelector('use').setAttribute('href', a.querySelector('use').getAttribute('href').replace('-solid', '-duo'))
    }
  }
  window.scrollTo(0, 0)
  $('#view-title').focus({preventScroll: true})
  return demo
}
