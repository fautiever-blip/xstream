import {
  esc,
  icon,
  field,
  area,
  select,
  grid,
  box,
  line,
  avatar,
  detail,
  label,
  progress,
  link,
  notice,
  tiles,
  cover,
  movies,
  timeline,
} from './ui.js'
import { dialog } from './preview.js'
import { allowed, readOnly, session, fold, changes, pending, record, stamp } from './model.js'
import { commercial, finance } from './commercial.js'
import { governance } from './governance.js'
import { infrastructure } from './infrastructure.js'
import { extensions } from './extensions.js'
import { existing, setTitles } from './existing.js'
import { qrcode } from './qr.js'
import { highlights } from './highlights.js'

export const boards = { ...commercial, ...finance, ...governance, ...infrastructure, ...extensions, ...existing }
const $ = (s) => document.querySelector(s)
const extras = new WeakMap()
let current, titleMap, notify, draw
const value = (x) => (typeof x === 'function' ? x() : x)
const button = (title, name, glyph = '', style = 'secondary') =>
  `<button type="button" class="${style}" data-work="${name}">${glyph ? icon(glyph) : ''}${esc(title)}</button>`
const filter = (name, values, i) =>
  `<select aria-label="${esc(name)}" data-filter="${i}"><option value="">${esc(name)}</option>${values.map((v) => `<option>${esc(v)}</option>`).join('')}</select>`
const datum = (r, k) => r[current.columns.indexOf(k)]
const num = (n) => Number(n) || 0
const id = () => location.hash.slice(1).split(/[/?]/)[0] || 'inicio'
const tabSlug = (name) =>
  fold(name)
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/-$/, '')
export const base = (route) => route.split('/')[0]
const canWrite = () => !readOnly(id()) && !(id() === 'equipo' && session.role !== 'Super Admin')
const canExport = () => !['Soporte', 'Marketing'].includes(session.role)
const permitted = (a) =>
  a && canWrite() && (!a.roles || a.roles.includes(session.role) || session.role === 'Super Admin')
const allowedRows = (t) => t.rows.filter((r) => !t.scope || t.scope(r))
function panesFor(board, route = id()) {
  return Object.entries(value(board.panes)).filter(([name, t]) => {
    if (route === 'equipo' && ['Auditor', 'Legal', 'Seguridad'].includes(session.role)) return name === 'Auditoría'
    if (route === 'atribucion-ventas' && session.role === 'Vendedor') return name !== 'Validación'
    if (route === 'comisiones' && session.role === 'Vendedor') return name === 'Liquidaciones'
    if (route === 'vendedores' && session.role === 'Vendedor') return name !== 'Red comercial'
    if (route === 'negocio' && session.role === 'Comercial') return name === 'Ingresos'
    if (route === 'calidad' && session.role === 'Soporte') return name === 'Diagnóstico'
    if (route === 'contabilidad' && session.role === 'Dirección') return name === 'Reconocimiento'
    return !t.roles || t.roles.includes(session.role) || session.role === 'Super Admin'
  })
}
const mask = (k, v) => {
  if (session.role === 'Soporte' && ['Correo', 'Teléfono', 'IP'].includes(k)) return String(v).slice(0, 2) + '••••'
  if (
    ['Auditor', 'Analista', 'Infraestructura', 'Marketing'].includes(session.role) &&
    ['Cuenta', 'Cliente', 'user_id', 'IP', 'Correo', 'Teléfono'].includes(k)
  )
    return '••••'
  return v
}
const display = (k, v) => esc(mask(k, v))
export function searchEntries() {
  const items = []
  for (const [route, board] of Object.entries(boards)) {
    if (!allowed(route) || typeof board.panes === 'function') continue
    for (const [name, t] of panesFor(board, route)) {
      if (!t.rows) continue
      for (const r of allowedRows(t)) {
        const text = r.map((v, i) => mask(t.columns[i], v)).join(' · ')
        const path =
          route === 'usuarios' && allowed('cliente')
            ? 'cliente/' + r[1]
            : route + '/' + tabSlug(name) + '?q=' + encodeURIComponent(mask(t.columns[0], r[0]))
        items.push([path, text, route])
      }
    }
  }
  return items
}

function badge(v) {
  const s = fold(v)
  const tone = /critico|fallid|bloquead|suspend|mora|vencido|baneado|discrepancia|error|rechazad/.test(s)
    ? 'bad'
    : /pendiente|revis|vencer|espera|saturado|degradado|abierta|pausado/.test(s)
      ? 'warn'
      : /^(activo|activa|vigente|conforme|conectado|aprobad.|pagad.|resuelto|publicado|verificad.|conciliado|entregado|completado|emitida|acreditado|renovado|sincronizado)$/.test(
            s,
          )
        ? 'good'
        : 'info'
  return label(esc(v), tone)
}
const poster = (title) => Object.keys(movies).find((n) => movies[n] === title)
function cell(t, r, i) {
  const k = t.columns[i],
    v = r[i],
    text = display(k, v)
  if (k === 'Estado') return badge(v)
  if (t.bars?.[0] === k) {
    const max = datum(r, t.bars[1])
    return progress('', text + ' / ' + esc(max), Math.min(100, (num(v) / Math.max(1, num(max))) * 100))
  }
  if (i) return text
  const prefix = t.avatar
    ? avatar(String(mask(k, v)))
    : t.covers && poster(v)
      ? datum(r, 'Estado') === 'Sin póster'
        ? icon('film-slate')
        : cover(poster(v))
      : ''
  return `<button class="ghost x-name" data-work="open:${t.rows.indexOf(r)}">${prefix}${text}</button>`
}
const chart = (values, unit = '') =>
  `<div class="x-trend">${values.map((v, i) => `<div><small>${v}${unit}</small><i style="height:${(v / Math.max(...values)) * 92}px"></i><small>${i + 4}:00</small></div>`).join('')}</div>`
function table(t) {
  const filters = (t.filters || [])
    .map((k) => {
      const i = t.columns.indexOf(k)
      return filter(k, [...new Set(allowedRows(t).map((r) => r[i]))], i)
    })
    .join('')
  const add = permitted(t.create) && !(session.role === 'Vendedor' && t.title.includes('distribuidores'))
  const controls = `<div class="x-tools"><label>${icon('magnifying-glass')}<input type="search" id="x-search" aria-label="Buscar en ${esc(t.title)}" placeholder="Buscar…" autocomplete="off"></label>${filters}
    ${canExport() ? button('CSV', 'csv', 'download-simple') : ''}${t.pdf ? button('PDF', 'print') : ''}</div>`
  const bulk =
    t.bulk && canWrite()
      ? `<div class="x-bulk actions" hidden>${t.bulk
          .filter(permitted)
          .map((a) => button(a.name, 'bulk:' + t.bulk.indexOf(a)))
          .join('')}</div>`
      : ''
  const funnel = t.funnel
    ? `<div class="x-funnel">${t.columns
        .slice(t.funnel)
        .map((k, i) => {
          const sum = (n) => allowedRows(t).reduce((total, r) => total + num(r[t.funnel + n]), 0)
          return progress(k, sum(i), (sum(i) / Math.max(1, sum(0))) * 100)
        })
        .join('')}</div>`
    : ''
  return (
    (t.chart ? box(t.chartTitle || 'Últimas siete horas', chart(t.chart)) : '') +
    funnel +
    box(
      t.title,
      (t.note ? notice(t.note) : '') +
        controls +
        bulk +
        '<div id="x-table" class="scroll"></div><div id="x-pages" class="line"></div>',
      add ? button(t.create.name, 'create', 'plus', 'primary') : '',
    ) +
    (t.related
      ? `<div class="actions">${t.related
          .filter(allowed)
          .map((key) => link(key, titleMap[key]))
          .join('')}</div>`
      : '')
  )
}

let filtered = [],
  page = 0,
  sort = -1,
  direction = 1
const selected = new Set()
const pageSize = 7
function drawRows() {
  const t = current
  if (!t?.rows || !$('#x-table')) return
  const term = fold($('#x-search').value.trim())
  const filters = [...document.querySelectorAll('[data-filter]')].filter((f) => f.value)
  filtered = allowedRows(t).filter(
    (r) =>
      fold(r.map((v, i) => mask(t.columns[i], v)).join(' ')).includes(term) &&
      filters.every((f) => String(r[f.dataset.filter]) === f.value),
  )
  if (sort !== -1)
    filtered.sort((a, b) => direction * String(a[sort]).localeCompare(String(b[sort]), 'es', { numeric: true }))
  page = Math.min(page, Math.max(0, Math.ceil(filtered.length / pageSize) - 1))
  const shown = filtered.slice(page * pageSize, (page + 1) * pageSize)
  const cols = t.columns
    .map((k, i) => i)
    .filter((i) => !t.hide?.includes(t.columns[i]) && t.columns[i] !== t.bars?.[1])
  const check = t.bulk && canWrite()
  const all = shown.every((r) => selected.has(r))
  const pick = (key, active, title) =>
    `<input type="checkbox" data-pick="${key}" aria-label="${esc(title)}" ${active ? 'checked' : ''}>`
  const html = `<table><thead><tr>${check ? '<th>' + pick('all', all, 'Seleccionar página') + '</th>' : ''}${cols.map((i) => `<th><button class="ghost" data-work="sort:${i}">${esc(t.columns[i])}${sort === i ? icon(direction === 1 ? 'caret-up' : 'caret-down') : ''}</button></th>`).join('')}<th></th></tr></thead><tbody>${shown
    .map((r) => {
      const index = t.rows.indexOf(r)
      return `<tr>${check ? '<td>' + pick(index, selected.has(r), 'Seleccionar ' + r[0]) + '</td>' : ''}${cols.map((i) => '<td>' + cell(t, r, i) + '</td>').join('')}<td><button class="ghost square" aria-label="Abrir detalle" data-work="open:${index}">${icon('caret-right')}</button></td></tr>`
    })
    .join('')}</tbody></table>`
  $('#x-table').innerHTML = shown.length
    ? html
    : `<div class="x-empty">${icon('magnifying-glass', 'depth')}${detail('Sin resultados', term || filters.length ? 'Prueba otra búsqueda o quita los filtros.' : 'No hay registros en esta vista.')}${term || filters.length ? button('Limpiar filtros', 'reset') : ''}</div>`
  $('#x-pages').innerHTML =
    `<small>${filtered.length ? 1 + page * pageSize : 0}–${page * pageSize + shown.length} de ${filtered.length}${selected.size ? ' · ' + selected.size + ' seleccionados' : ''}</small>` +
    (filtered.length > pageSize
      ? `<div class="actions"><button class="secondary" data-work="prev" ${!page ? 'disabled' : ''}>Anterior</button><button class="secondary" data-work="next" ${(page + 1) * pageSize >= filtered.length ? 'disabled' : ''}>Siguiente</button></div>`
      : '')
  if ($('.x-bulk')) $('.x-bulk').hidden = !selected.size
}

export function renderBoard(route, fallback, titles) {
  titleMap = titles
  setTitles(titles)
  const board = boards[route]
  current = null
  if (!board) return fallback?.() || ''
  const panes = panesFor(board)
  if (
    fallback &&
    !board.replace &&
    !readOnly(route) &&
    !(route === 'equipo' && session.role !== 'Super Admin') &&
    !(route === 'negocio' && session.role === 'Comercial') &&
    !(route === 'calidad' && session.role === 'Soporte') &&
    !(route === 'editor' && board.context() !== 'XS-14')
  )
    panes.unshift(['Resumen', { view: fallback }])
  const suffix = location.hash.split('?')[0].split('/').slice(1).at(-1)
  const [name, t] = panes.find(([n]) => tabSlug(n) === suffix) || panes[0]
  current = t
  const path = route + (board.context ? '/' + board.context() : '')
  const bar =
    panes.length < 2
      ? ''
      : `<div class="tabbar x-panes" aria-label="Vistas de ${titles[route]}">${panes.map(([n]) => `<a href="#${path}/${tabSlug(n)}" ${name === n ? 'aria-current="page"' : ''}>${esc(n)}</a>`).join('')}</div>`
  const metrics = value(board.metrics)
  const summary = metrics ? tiles(metrics) : t.rows ? highlights(route, name, allowedRows(t)) : ''
  return bar + summary + (t.view ? t.view() : table(t))
}
export function mountBoard() {
  page = 0
  sort = -1
  selected.clear()
  const active = $('.x-panes [aria-current]')
  if (active)
    active.parentElement.scrollLeft = Math.max(0, active.offsetLeft - active.parentElement.offsetLeft - 12)
  if (!current?.rows) return
  $('#x-search').value = new URLSearchParams(location.hash.split('?')[1]).get('q') || ''
  drawRows()
}

function saveFile(name, content, type) {
  const a = document.createElement('a')
  a.download = name
  a.href = URL.createObjectURL(new Blob([content], { type }))
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
function csv(cols, rows) {
  const quote = (v) =>
    '"' +
    String(v ?? '')
      .replace(/^[=+@\-\t\r]/, "'$&")
      .replaceAll('"', '""') +
    '"'
  const content = [cols, ...rows.map((r) => r.map((v, i) => mask(cols[i], v)))]
    .map((r) => r.map(quote).join(','))
    .join('\r\n')
  saveFile('xstream-' + id() + '.csv', '\ufeff' + content, 'text/csv;charset=utf-8')
}
function qrCode(code) {
  const url = 'https://example.com/mes?ref=' + encodeURIComponent(code)
  const qr = qrcode(0, 'M')
  qr.addData(url)
  qr.make()
  return `<div class="x-qr">${qr.createSvgTag({ cellSize: 5, scalable: true })}${field('Enlace de muestra', url, 'text', 'readonly id="qr-link"')}${button('Descargar QR', 'qr', 'download-simple')}</div>`
}
function openRow(i) {
  const t = current,
    r = t.rows[i]
  if (t.open && allowed(base(t.open(r)))) {
    location.hash = t.open(r)
    return
  }
  const fields = { ...Object.fromEntries(t.columns.map((k, j) => [k, r[j]])), ...extras.get(r) }
  const history = changes.filter((c) => c[3] === r[0]).slice(0, 6)
  const actions = (t.actions || [])
    .map((a, j) =>
      permitted(a) && (!a.when || a.when(r))
        ? button(a.name, 'edit:' + i + ':' + j, '', j === 0 ? 'primary' : 'secondary')
        : '',
    )
    .join('')
  const review = t.reviews && r[4] === 'Pendiente' && canWrite()
  const info = Object.entries(fields)
    .map(([k, v]) =>
      k === 'Diferencias JSON'
        ? '<pre class="x-diff">' + esc(JSON.stringify(JSON.parse(v), null, 2)) + '</pre>'
        : detail(esc(k), display(k, v)),
    )
    .join('')
  dialog(
    display(t.columns[0], r[0]),
    (t.qr ? qrCode(r[0]) : '') +
      `<div class="form-grid x-info">${info}</div>` +
      (t.detail ? t.detail(r) : '') +
      (history.length && t.history ? timeline(history.map((c) => [c[0], esc(c[2]), esc(c[1])])) : '') +
      (t.report ? reportTable(r) : '') +
      (review ? notice(esc(r.summary)) + button('Revisar solicitud', 'review:' + i) : '') +
      `<div class="actions">${canExport() ? button('Descargar', 'single:' + i, 'download-simple') : ''}${actions}</div>`,
  )
}
function reportTable(r) {
  const groups = {
    País: ['México', 'Colombia', 'España'],
    Plan: ['Casa', 'Premium', 'Individual'],
    Título: ['Dune', 'Arcane', 'Flow'],
    Plataforma: ['Roku', 'PWA', 'Android TV'],
  }
  const data = {
    'Ingresos recurrentes': ['$10.131', '$5.526', '$2.763'],
    'Horas vistas': [6820, 4400, 1950],
    'Retención D30': ['82 %', '78 %', '55 %'],
    'Errores de inicio': [18, 8, 6],
    Regalías: ['$850', '$500', '$320'],
    'Licencias por vencer': [4, 3, 1],
  }
  const rows = (groups[r[2]] || []).map((v, j) => [v, data[r[1]]?.[j] ?? '—'])
  return box(
    esc(r[1]),
    rows.map(([name, n]) => line('<span>' + name + '</span>', '<b>' + n + '</b>')).join('') +
      button('Exportar ' + r[5], 'report:' + current.rows.indexOf(r), 'download-simple'),
  )
}
function inputFor(k, def, r, t) {
  const old = r ? (datum(r, k) ?? extras.get(r)?.[k]) : undefined
  let attr = `name="${esc(k)}" required maxlength="96"`
  if (Array.isArray(def)) {
    const list = session.role === 'Vendedor' && k === 'Vendedor' ? ['Ana Ruiz'] : def
    return select(esc(k), old && list.includes(old) ? [old, ...list.filter((v) => v !== old)] : list, attr)
  }
  if (typeof def === 'boolean')
    return `<label class="switch">${esc(k)}<input type="checkbox" role="switch" name="${esc(k)}" ${(old ? old === 'Sí' : def) ? 'checked' : ''}></label>`
  let type = typeof def === 'number' ? 'number' : 'text',
    initial = def
  if (typeof def === 'string' && /^(date|email|file|datetime-local|time|textarea|url):/.test(def)) {
    type = def.split(':')[0]
    initial = def.slice(type.length + 1)
  }
  if (k === 'Valor' && r && t.columns.includes('Tipo'))
    type = { Segundos: 'number', Entero: 'number', Fecha: 'datetime-local', URL: 'url' }[datum(r, 'Tipo')] || type
  if (type === 'number')
    attr +=
      ' min="0" step="' +
      (k === 'Valor' || (Number.isInteger(def) && !['Xstream', 'Depósito', 'Precio'].includes(k)) ? '1' : '0.01') +
      '"' +
      (k.includes('%') ? ' max="100"' : '')
  if (['Créditos', 'Cantidad', 'Cupo', 'Límite'].includes(k)) attr = attr.replace('min="0"', 'min="1"')
  if (k === 'SHA-256') attr += ' pattern="[a-fA-F0-9]{64}"'
  if (k === 'Código')
    attr += ' pattern="[A-Za-z0-9_]{2,32}" title="Usa entre 2 y 32 letras, números o guiones bajos"'
  const v =
    old !== undefined &&
    old !== '—' &&
    k !== 'Motivo' &&
    type !== 'file' &&
    (type !== 'number' || Number.isFinite(Number(old)))
      ? old
      : initial
  return type === 'textarea'
    ? area(esc(k), v, attr.replace('96', '1600'))
    : field(esc(k), type === 'file' ? '' : v, type, attr)
}
function refreshView() {
  $('#modal').close()
  selected.clear()
  draw()
}
function confirmReview(entry) {
  dialog(
    'Segunda aprobación',
    notice('Simulación con otro operador · ' + esc(entry.summary)) +
      select('Revisor', ['Control interno', 'Responsable de área'], 'name="reviewer"') +
      select('Decisión', ['Aprobar', 'Rechazar'], 'name="decision"') +
      field('Justificación', '', 'text', 'name="reason" required'),
    'Confirmar revisión',
    () => {
      const data = Object.fromEntries(new FormData($('#modal form')))
      const approved = data.decision === 'Aprobar'
      if (approved) entry.commit()
      entry[4] = approved ? 'Aprobada' : 'Rechazada'
      record(data.decision, entry[1], entry[2], data.reviewer, data.reason)
      refreshView()
      notify('Solicitud ' + entry[4].toLowerCase() + ' · Vista previa')
    },
  )
}
function run(t, a, targets = [], create = false) {
  if (!permitted(a)) return
  const source = targets.length === 1 ? targets[0] : null
  const inputs = Object.entries(a.fields).map(([k, v]) => inputFor(k, v, source, t))
  const subject = source?.[0] || (targets.length ? targets.length + ' registros' : t.title)
  dialog(
    esc(a.name),
    notice(esc(subject) + ' · ' + (a.dual ? 'Requiere segunda aprobación' : 'Simulación local')) +
      (inputs.length > 4 ? grid(...inputs) : inputs.join('')) +
      '<small role="alert" class="bad" id="x-error"></small>',
    a.dual ? 'Solicitar aprobación' : a.name,
    () => {},
  )
  const form = $('#modal form')
  form.onsubmit = (e) => {
    e.preventDefault()
    const values = Object.fromEntries(
      [...new FormData(form)].map(([k, v]) => [k, v instanceof File ? v.name : v.trim()]),
    )
    for (const input of form.querySelectorAll('[type=checkbox]')) values[input.name] = input.checked ? 'Sí' : 'No'
    const error = Object.values(values).some((v) => !v)
      ? 'Completa todos los campos.'
      : values.Desde && values.Hasta && values.Desde >= values.Hasta
        ? 'La fecha final debe ser posterior al inicio.'
        : values.Activas && +values.Activas > +values.Cupo
          ? 'Las licencias superan el cupo.'
          : values.Código && t.rows.some((r) => r[0] === values.Código)
            ? 'El código ya existe.'
            : (targets.length ? targets : [null]).map((r) => a.check?.(r, values)).find(Boolean)
    if (error) {
      $('#x-error').textContent = error
      return
    }
    const commit = () => {
      if (create) {
        const row = t.columns.map(
          (k, i) =>
            values[k] ??
            (k === 'ID'
              ? String(1000 + t.rows.length)
              : k === 'Estado'
                ? 'Activo'
                : i === 0
                  ? 'XS-' + (1200 + t.rows.length)
                  : ['Altas', 'Renovaciones', 'Activas'].includes(k)
                    ? '0'
                    : '—'),
        )
        t.rows.unshift(row)
        targets = [row]
      }
      for (const r of targets) {
        const before = create ? null : [...r]
        const info = extras.get(r) || {}
        for (const [k, v] of Object.entries(values)) {
          const col = t.columns.indexOf(k)
          if (!create && k === 'Importe USD') info['Reembolso USD'] = v
          else if (col >= 0 && (k !== 'Motivo' || create)) r[col] = v
          else info[k] = v
        }
        if (a.status && t.columns.includes('Estado')) r[t.columns.indexOf('Estado')] = a.status
        if (t.columns.includes('Registro') && create) r[t.columns.indexOf('Registro')] = stamp()
        if (values['Vencimiento UTC'] && t.columns.includes('Vencimiento'))
          r[t.columns.indexOf('Vencimiento')] = values['Vencimiento UTC'].slice(0, 10)
        a.apply?.(r, values)
        extras.set(r, info)
        record(a.name, r[0], before, { fila: r, campos: values }, values.Motivo)
      }
    }
    if (a.dual || (a.name === 'Reembolsar' && Number(values['Importe USD']) > 15)) {
      const entry = [a.name, subject, session.role, stamp(), 'Pendiente']
      entry.commit = commit
      entry.summary =
        a.name +
        ' · ' +
        subject +
        ' · ' +
        Object.entries(values)
          .map(([k, v]) => k + ' ' + v)
          .join(' · ')
      pending.unshift(entry)
      record('Solicitar ' + a.name, subject, null, values, values.Motivo)
      dialog(
        'Solicitud pendiente',
        notice('Un segundo operador debe revisar estos cambios.') +
          (session.role === 'Super Admin'
            ? button('Simular segunda revisión', 'review:0', 'shield-check', 'primary')
            : '') +
          (allowed('equipo') ? link('equipo/doble-aprobacion', 'Ver solicitudes') : ''),
      )
      return
    }
    commit()
    refreshView()
    if (a.name === 'Ver como cliente')
      dialog(
        'Vista de solo lectura',
        notice(esc(subject) + ' · ' + esc(values['Duración (min)']) + ' minutos · Acceso registrado') +
          '<img class="landscape" src="/admin/art/wide0.webp" alt="Dune: Parte dos">' +
          detail('Seguir viendo', 'Dune: Parte dos · 1 h 09 min') +
          progress('Reproducción', '42 %', 42),
      )
    else if (t.qr && create) openRow(0)
    else notify(a.name + ' · Simulación completada')
  }
}

export function setupBoards(message, redraw) {
  notify = message
  draw = redraw
  document.addEventListener('input', (e) => {
    if (!e.target.matches('#x-search,[data-filter]')) return
    page = 0
    selected.clear()
    drawRows()
  })
  document.addEventListener('change', (e) => {
    const key = e.target.dataset.pick
    if (key === undefined) return
    const items = key === 'all' ? filtered.slice(page * pageSize, (page + 1) * pageSize) : [current.rows[key]]
    for (const item of items)
      if (e.target.checked) selected.add(item)
      else selected.delete(item)
    drawRows()
  })
  document.addEventListener('click', (e) => {
    if (e.target.closest('#x-table tbody tr') && !e.target.closest('button,input,label')) {
      e.target.closest('tr').querySelector('.x-name').click()
      return
    }
    const value = e.target.closest('[data-work]')?.dataset.work
    if (!value) return
    const [action, i, j] = value.split(':')
    const t = current
    switch (action) {
      case 'open':
        return openRow(+i)
      case 'next':
        page++
        break
      case 'prev':
        page--
        break
      case 'reset':
        mountBoard()
        return
      case 'sort':
        direction = sort === +i ? -direction : 1
        sort = +i
        page = 0
        break
      case 'print':
        return window.print()
      case 'csv':
        return csv(t.columns, filtered)
      case 'single':
        return csv(t.columns, [t.rows[i]])
      case 'qr':
        return saveFile('xstream-qr.svg', $('.x-qr svg').outerHTML, 'image/svg+xml')
      case 'report': {
        const r = t.rows[i]
        return r[5] === 'PDF'
          ? window.print()
          : csv(
              [r[2], r[1]],
              [...$('#modal .box').querySelectorAll('.line')].map((el) => [
                el.firstChild.textContent,
                el.lastChild.textContent,
              ]),
            )
      }
      case 'create':
        return run(t, t.create, [], true)
      case 'edit':
        return run(t, t.actions[j], [t.rows[i]])
      case 'bulk':
        return run(t, t.bulk[i], [...selected])
      case 'review':
        return confirmReview(pending[i])
    }
    drawRows()
  })
}
