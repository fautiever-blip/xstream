import {
  icon, cover, cards, movies, scene, detail, label, line, row, split, box, btn, primary, tool, link, field,
  select, area, switcher, grid, progress, tabs, save, notice, timeline,
} from './ui.js'

const seasons = [
  ['La desaparición de Will Byers', 'La chica rara de la calle Maple', 'Todo está bien'],
  ['Madmax', 'Truco o trato, bicho raro', 'El renacuajo'],
]
export const episodes = n => seasons[n].map((title, i) => row(`<b>0${i + 1}</b>`, detail(title, [48, 55, 51][i] + ' min'), tool('Editar episodio ' + (i + 1), `episode:${n}-${i}`, 'pencil-simple'))).join('')
export function editor() {
  return split(`<div class="poster-edit">${cover(14)}${btn('Cambiar póster', 'poster', 'pencil-simple')}</div>`,
    tabs([
      ['Ficha', box('Información del título', field('Título', movies[14]) + grid(select('Tipo', ['Serie', 'Película']), field('Año', 2016, 'number'),
        field('Géneros', 'Ciencia ficción, misterio'), select('Clasificación', ['16+', '13+', '18+'])) +
        area('Sinopsis', 'En Hawkins, un grupo de amigos busca a un niño desaparecido y descubre un laboratorio con un secreto.') + save('Guardar borrador'))],
      ['Temporadas', box('Episodios', select('Temporada', ['Temporada 1', 'Temporada 2'], 'id="season"') +
        `<div id="episodes">${episodes(0)}</div>` + btn('Nuevo episodio', 'episode:new', 'plus'), btn('Temporada', 'season', 'plus'))],
      ['Imágenes y tráiler', box('Fondo horizontal', `<img src="${scene(14)}" alt="Fondo de Stranger Things" class="landscape">` +
        field('Reemplazar imagen', '', 'file', 'accept="image/*"') + field('URL del tráiler', '', 'url', 'placeholder="https://…"') + save())],
      ['Idiomas', box('Localización', select('Idioma original', ['Inglés', 'Español']) + switcher('Español latino') + switcher('Español de España') + switcher('Portugués', false) + save())],
    ]), 'poster-layout')
}
export function subida() {
  return split(box('Archivo maestro',
    `<label class="drop">${icon('stack-plus', 'depth')}<b id="file-name">Seleccionar vídeo</b><small>MP4, MOV o MKV</small><input id="video-file" type="file" accept=".mkv,.mp4,.mov"></label>` +
    field('Título de destino', 'Stranger Things · T1 E01') +
    tabs([['Calidades', switcher('4K · 2160p', false) + switcher('Full HD · 1080p') + switcher('HD · 720p') + switcher('SD · 480p')],
      ['Audio', select('Pista principal', ['Español latino · 5.1', 'Inglés · Estéreo']) + field('Pista adicional', '', 'file', 'accept="audio/*"')],
      ['Subtítulos', select('Idioma', ['Español', 'Inglés']) + field('Archivo de subtítulos', '', 'file', 'accept=".vtt,.srt"')],
      ['DRM', switcher('Widevine') + switcher('FairPlay') + switcher('PlayReady', false)]]) +
    primary('Simular procesado', 'process', 'play')),
    box('Cola de procesado', `<div id="queue"></div>` +
      [[18, 'Codificando · 1080p', 72], [30, 'Extrayendo audio', 28], [0, 'Listo para revisión', 100]].map(([id, status, value]) =>
        row(cover(id), `<div class="grow">${detail(movies[id], status)}${progress('', value + ' %', value, value === 100 ? 'good' : '')}</div>`)).join('')) + notice('Los archivos seleccionados permanecen en tu dispositivo.'))
}

const rights = [
  [4, 'Norte Audiovisual', 'México, Colombia', '2026-12-26', 'Por vencer', 'warn'],
  [0, 'Arena Films', 'México, Perú, Chile', '2027-06-30', 'Vigente', 'good'],
  [18, 'Atlas Media', 'España', '2027-09-30', 'Vigente', 'good'],
  [2, 'Órbita Cine', 'México, Argentina', '2026-12-16', 'Vencida', 'bad'],
]
function agreement(i) {
  const [id, owner, countries, end] = rights[i] || ['', '', '', '2027-12-31']
  return field('Título', movies[id] || '', 'text', 'required') + field('Titular de derechos', owner, 'text', 'required') +
    field('Países con licencia', countries, 'text', 'required') + grid(field('Desde', '2026-01-01', 'date'), field('Hasta', end, 'date')) +
    switcher('Retirar automáticamente al vencer', true, 'Simulación del bloqueo por territorio')
}
export function licencias() {
  return split(box('Derechos de exhibición', rights.map(([id, owner, countries, end, state, tone], i) =>
    row(cover(id), detail(movies[id], owner + ' · ' + countries + '<br>Hasta ' + end.split('-').reverse().join('/')),
      label(state, tone), tool('Editar licencia de ' + movies[id], 'license:' + i, 'pencil-simple'))).join(''), primary('Nueva licencia', 'license:new', 'plus')),
    box('Próximo vencimiento', `<img src="${scene(4)}" alt="" class="landscape">` +
      detail('The Last of Us', '26 dic 2026 · 23:59 UTC') + switcher('Retirada automática') +
      select('Avisar al equipo', ['7 días antes', '15 días antes', '30 días antes']) + link('calendario', 'Ver calendario')) +
      notice('Esta vista previa no cambia la disponibilidad del catálogo.'))
}

export const banners = [0, 14, 2]
export const billboard = id => `<div class="spotlight billboard" style="--image:url('${scene(id)}')">
  <img src="/brand-assets/logo.svg" alt="Xstream"><div><small>Destacado</small><h2>${movies[id]}</h2>
  ${line(label('Reproducir', 'wine'), 'Más información')}</div></div>`
export function portada() {
  return split(`<div id="billboard">${billboard(0)}</div><div class="thumbs">${banners.map((id, i) =>
    `<button data-do="banner:${id}" aria-pressed="${!i}"><img src="${scene(id)}" alt="${movies[id]}"></button>`).join('')}</div>` +
    box('Filas de contenido', `<div class="rails">${['Seguir viendo', 'Tendencias', 'Para toda la familia'].map((title, i) =>
      row(icon('film-strip'), detail(title, [8, 12, 6][i] + ' títulos'), tool('Subir ' + title, 'up', 'caret-up'), tool('Bajar ' + title, 'down', 'caret-down'), tool('Editar ' + title, 'rail:' + i, 'pencil-simple'))).join('')}</div>`,
      btn('Añadir fila', 'rail:new', 'plus')),
    box('Banner principal', select('Título destacado', banners.map(id => movies[id]), 'id="featured-title"') + select('Audiencia', ['Todos', 'Adultos', 'Infantil']) +
      field('Publicar desde', '2026-12-24T18:00', 'datetime-local') + field('Retirar el', '2026-12-31T23:59', 'datetime-local') +
      switcher('Activar programación') + save('Programar portada')))
}

const channels = [
  ['X Cine', 'film-slate', ['Flow', 'Dune: Parte dos', 'Cine detrás de cámaras']],
  ['X Series', 'film-strip', ['Dark · E01', 'Arcane · E02', 'Arcane · E03']],
  ['X Noticias', 'newspaper', ['Edición central', 'En directo', 'La entrevista']],
  ['X Familia', 'baby', ['Robot salvaje', 'Pequeños viajeros', 'Animación']],
]
export function canales() {
  return tabs([['Guía EPG', box('Miércoles 23 de diciembre · UTC', `<div class="scroll"><div class="epg">
    <div><b>Canales</b>${['18:00', '19:00', '20:00'].map(h => `<time>${h}</time>`).join('')}</div>
    ${channels.map(([name, glyph, shows], i) => `<div><b>${icon(glyph)}${name}</b>${shows.map((show, j) =>
      `<button class="secondary" data-do="program:${i}-${j}">${show}<small>${18+j}:00 – ${19+j}:00</small></button>`).join('')}</div>`).join('')}
    </div></div>`, label('18:30', 'live'))],
  ['Canales', box('Señales', channels.map(([name, glyph], i) => row(icon(glyph), detail(name, 'Canal 0' + (i + 1)), label('En directo', 'live'), tool('Editar canal ' + name, 'channel:' + i, 'pencil-simple'))).join(''),
    primary('Añadir canal', 'channel:new', 'plus'))]])
}

export const ratings = [7, 13, 16, 18]
export const ageCatalog = age => cards([[35, 7], [30, 7], [44, 7], [2, 13], [14, 16], [16, 18]].filter(([, rating]) => rating <= age).map(([id]) => id))
export function edades() {
  return split(box('Perfil infantil', select('Edad máxima permitida', ratings.map(n => n + '+'), 'id="age"') +
    switcher('Solicitar PIN para cambiar de perfil') + switcher('Ocultar títulos sin clasificar') + save('Guardar perfil')),
    box('Catálogo visible', `<div id="age-catalog">${ageCatalog(7)}</div>`) +
    notice('El filtro se aplica solo a los ejemplos de esta pantalla. El PIN de las aplicaciones sigue igual.'), 'reverse') +
    box('Clasificación por título', [[35, 7], [2, 13], [14, 16], [16, 18]].map(([id, rating]) => row(cover(id), detail(movies[id]), label(rating + '+'), link('editor', 'Editor'))).join(''))
}

const events = [
  [['10:00', 'Revisar subtítulos', 'Arcane · T1'], ['18:00', 'Programar guía EPG', 'X Series']],
  [['18:00', 'Publicar portada', 'Dune: Parte dos']],
  [['12:30', 'Estreno familiar', 'Robot salvaje']],
  [['23:59', 'Vence la licencia', 'The Last of Us · México y Colombia']],
  [['19:00', 'Campaña de regreso', 'Suscripciones vencidas']],
  [['20:15', 'Estreno de temporada', 'Stranger Things']],
  [['16:00', 'Actualizar fila', 'Tendencias']],
]
export const agenda = i => timeline(events[i])
export function calendario() {
  return box('Diciembre de 2026', `<div class="week">${['Mié', 'Jue', 'Vie', 'Sáb', 'Dom', 'Lun', 'Mar'].map((day, i) =>
    `<button class="secondary" data-do="day:${i}" aria-pressed="${!i}">${day}<b>${23+i}</b></button>`).join('')}</div>`, primary('Nuevo evento', 'event', 'plus')) +
    split(box('Agenda del día', `<div id="agenda">${agenda(0)}</div>`),
      box('Esta semana', row(icon('film-strip'), detail('2 estrenos'), link('editor', 'Editor')) +
        row(icon('calendar-check'), detail('1 licencia por vencer'), link('licencias', 'Revisar'))))
}

export function studioDialog(action, id) {
  switch (action) {
    case 'episode': {
      const [s, e] = id.split('-')
      return ['Episodio', field('Título', seasons[s]?.[e] || '', 'text', 'required') + field('Duración en minutos', [48, 55, 51][e] || '', 'number', 'min="1"') + area('Sinopsis'), 'Guardar episodio']
    }
    case 'season': return ['Nueva temporada', field('Número de temporada', 3, 'number', 'min="1"') + field('Estreno', '', 'date'), 'Crear temporada']
    case 'poster': return ['Cambiar póster', field('Imagen vertical · 2:3', '', 'file', 'accept="image/*" required'), 'Aplicar']
    case 'license': return ['Licencia de exhibición', agreement(id), 'Guardar licencia']
    case 'rail': return ['Fila de portada', field('Nombre de fila', ['Seguir viendo', 'Tendencias', 'Para toda la familia'][id] || '', 'text', 'required') +
      select('Orden de títulos', ['Manual', 'Popularidad', 'Recientes']) + cards([0, 4, 14, 2]), 'Guardar fila']
    case 'program': {
      const [i, j] = id.split('-')
      return [channels[i][0], field('Programa', channels[i][2][j]) + grid(field('Inicio', (18 + Number(j)) + ':00', 'time'), field('Fin', (19 + Number(j)) + ':00', 'time')), 'Guardar programa']
    }
    case 'channel': return ['Señal en vivo', field('Nombre', channels[id]?.[0] || '') + field('Origen HLS', '', 'url') + field('Guía XMLTV', '', 'url'), 'Guardar señal']
    case 'event': return ['Nuevo evento', field('Nombre', '', 'text', 'required') + select('Tipo', ['Estreno', 'Licencia', 'Portada', 'Campaña']) + field('Fecha y hora', '2026-12-23T18:00', 'datetime-local'), 'Programar']
  }
}
