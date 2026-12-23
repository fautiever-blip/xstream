// All HTML from the UI builders is trusted markup. Escape API and form values at the boundary.
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[c])
export const icon = (name, variant = 'duo') => `<svg class="icon" aria-hidden="true"><use href="/admin/icons.svg#${name}-${variant}"/></svg>`
export const movies = {
  0: 'Dune: Parte dos', 1: 'The Batman', 2: 'Interestelar', 4: 'The Last of Us', 5: 'Oppenheimer',
  14: 'Stranger Things', 16: 'Breaking Bad', 18: 'Arcane', 22: 'Dark', 30: 'Robot salvaje',
  35: 'Flow', 44: 'Cómo entrenar a tu dragón',
}
export const art = id => `/admin/art/${id}.webp`
export const scene = id => art(id < 3 ? 'wide' + id : 'scene' + id)
export const cover = id => `<img class="cover" src="${art(id)}" alt="${movies[id]}">`
export const detail = (title, text = '') => `<div class="detail"><strong>${title}</strong>${text ? `<small>${text}</small>` : ''}</div>`
export const label = (text, tone = '') => `<span class="badge ${tone}">${text}</span>`
export const line = (...parts) => `<div class="line">${parts.join('')}</div>`
export const row = (...parts) => `<div class="entry">${parts.join('')}</div>`
export const split = (main, side, cls = '') => `<div class="split ${cls}"><div class="stack">${main}</div><div class="stack">${side}</div></div>`
export const box = (title, body, tools = '') => `<section class="box">${title ? `<div class="box-head"><h2>${title}</h2>${tools}</div>` : ''}${body}</section>`
export const btn = (text, action, glyph = '', style = 'secondary') =>
  `<button type="button" class="${style}" data-do="${action}">${glyph ? icon(glyph) : ''}${text}</button>`
export const primary = (text, action, glyph) => btn(text, action, glyph, 'primary')
export const tool = (text, action, glyph) =>
  `<button type="button" class="ghost square" data-do="${action}" title="${text}" aria-label="${text}">${icon(glyph)}</button>`
export const link = (tab, text, glyph = 'arrow-right') => `<a class="shortcut" href="#${tab}">${text}${icon(glyph)}</a>`
export const field = (title, value = '', type = 'text', attr = '') => `<label class="field">${title}<input type="${type}" value="${esc(value)}" ${attr}></label>`
export const select = (title, opts, attr = '') => `<label class="field">${title}<select ${attr}>${opts.map(x => `<option>${esc(x)}</option>`).join('')}</select></label>`
export const area = (title, text = '', attr = '') => `<label class="field">${title}<textarea rows="3" ${attr}>${esc(text)}</textarea></label>`
export const switcher = (title, on = true, desc = '') => `<label class="switch">${detail(title, desc)}<input type="checkbox" role="switch" ${on ? 'checked' : ''}></label>`
export const grid = (...fields) => `<div class="form-grid">${fields.join('')}</div>`
export const meter = (value, tone = '') => `<div class="meter ${tone}"><i style="width:${value}%"></i></div>`
export const progress = (title, amount, value, tone) => `<div class="measure">${line(title, `<b>${amount}</b>`)}${meter(value, tone)}</div>`
export const tiles = entries => `<div class="metrics">${entries.map(([title, value, glyph, desc, tone]) =>
  `<article>${line(`<small>${title}</small>`, icon(glyph))}<strong>${value}</strong>${desc ? `<small class="${tone || ''}">${desc}</small>` : ''}</article>`).join('')}</div>`
export const tabs = entries => `<div class="tabs"><div class="tabbar">${entries.map(([title], i) =>
  `<button type="button" data-pane="${i}" aria-pressed="${!i}">${title}</button>`).join('')}</div>${entries.map(([, body], i) =>
    `<div class="pane stack" ${i ? 'hidden' : ''}>${body}</div>`).join('')}</div>`
export const avatar = name => `<span class="avatar">${esc(name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase())}</span>`
export const save = (text = 'Guardar cambios') => primary(text, 'save', 'check')
export const timeline = entries => `<ol class="timeline">${entries.map(([time, title, desc]) =>
  `<li><time>${time}</time>${detail(title, desc)}</li>`).join('')}</ol>`
export const notice = text => `<p class="note">${icon('info')}<span>${text}</span></p>`
export const cards = ids => `<div class="posters">${ids.map(id => `<figure>${cover(id)}<figcaption>${movies[id]}</figcaption></figure>`).join('')}</div>`
