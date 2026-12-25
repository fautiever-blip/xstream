import assert from 'node:assert/strict'
import { copyOf, frames, images, reduced } from '../src/artwork.ts'
import { swr } from '../src/swr.ts'
import { existsSync, readFileSync } from 'node:fs'
const brandOnly = process.argv.includes('--brand-only')
const read = (p) => readFileSync(p, 'utf8')
const items = JSON.parse(read('src/selection.json'))
const movies = items.filter((item) => item.programType === 'movie')
for (const film of movies) {
  assert.equal(images(film, 'icon')[0], film.posterList.find((p) => p.fileType === 'icon')?.fileUrl)
  const wide = frames(film, 'poster')
  assert.equal(wide[0]?.type, 'poster')
  assert.ok(!images(film, 'icon').some((src) => wide.some((img) => img.url === src)))
  assert.equal(
    frames(film).filter((f) => f.type === 'stage').length,
    film.posterList.filter((p) => p.fileType === 'stage').length,
  )
}
for (const film of items.slice(0, 3)) {
  const poster = frames(film, 'poster')[0]
  assert.ok(poster.backup && (brandOnly || existsSync('public' + poster.url)))
}
const one = { fileType: 'stage', fileUrl: 'https://example.com/s.jpg', size: '100*100' }
const sample = {
  contentId: 'abc',
  programType: 'movie',
  posterList: [one, one, { fileType: 'poster', fileUrl: 'https://example.com/p.jpg' }],
}
assert.deepEqual(images(sample, 'icon'), [])
assert.deepEqual(
  frames(sample).map((f) => f.type),
  ['stage', 'poster'],
)
assert.deepEqual(images({ ...sample, posterList: [one] }, 'poster'), [one.fileUrl])
assert.deepEqual(frames({ ...sample, posterList: [] }), [])
// Copias reducidas: solo del arte del catálogo, y solo en medidas que la API guarda.
const id = '66a33127-ad87-4118-98ea-baac3f7b2094'
const art = 'https://cdn.example/public/images/' + id
assert.equal(
  reduced(art, 'tall'),
  `/api/v1/img/1/218/${id}.jpg 218w, /api/v1/img/1/436/${id}.jpg 436w`,
)
assert.equal(reduced(art.toUpperCase().replace('/PUBLIC/IMAGES/', '/public/images/') + '.PNG', 'tall'), reduced(art, 'tall'))
assert.equal(
  reduced(art + '.jpg', 'wide', 'https://api.example', 1920).split(', ').at(-2),
  `https://api.example/api/v1/img/1/1280/${id}.jpg 1280w`,
)
assert.ok(reduced(art, 'wide', '', 1920).endsWith(', ' + art + ' 1920w'))
for (const other of ['/art/0.webp', 'https://example.com/p.jpg', art + '/x', art + '?a=1', art.slice(0, -1)])
  assert.equal(reduced(other, 'tall'), undefined, other)
assert.equal(copyOf(art, 1280), `/api/v1/img/1/1280/${id}.jpg`)
assert.equal(copyOf('/art/0.webp', 1280), undefined)
const thumbs = read('../../services/api/xstream/thumbs.py')
assert.match(thumbs, /^VERSION = 1$/m)
for (const [, width] of (reduced(art, 'tall') + ' ' + reduced(art, 'wide')).matchAll(/ (\d+)w/g))
  assert.match(thumbs, new RegExp(`^    "${width}": \\(${width}, `, 'm'), 'La API no guarda copias de ' + width)
console.log(movies.length, 'películas verificadas con sus recursos de Xuper.')
// El catálogo sirve al instante lo ya visto, pero avisa si no lo puede actualizar.
{
  const clock = Date.now
  let online = true,
    version = 1,
    requests = 0
  const warnings = []
  const load = async () => {
    requests++
    if (!online) throw new Error('Sin conexión')
    return version
  }
  const ask = async (options, signal = new AbortController().signal) => {
    const data = await swr('título', signal, load, { onStale: (e) => warnings.push(e.message), ...options })
    await new Promise((done) => setTimeout(done))
    return data
  }
  assert.equal(await ask(), 1)
  version = 2
  assert.equal(await ask(), 1)
  assert.equal(requests, 1, 'Lo reciente no se vuelve a pedir')
  Date.now = () => clock() + 61_000
  online = false
  assert.equal(await ask(), 1)
  assert.deepEqual(warnings, ['Sin conexión'], 'Una copia que no se pudo actualizar lleva aviso')
  assert.equal(await ask({ fresh: true }), 1, 'Reintentar sin red conserva la copia')
  assert.equal(warnings.length, 2)
  assert.equal(await ask({}, AbortSignal.abort()), 1)
  assert.equal(warnings.length, 2, 'Cambiar de pantalla no es un fallo')
  online = true
  assert.equal(await ask({ fresh: true }), 2, 'Reintentar con red trae lo nuevo')
  version = 3
  assert.equal(await ask({ fresh: true }), 3, 'Reintentar pregunta aunque la copia sea reciente')
  assert.equal(warnings.length, 2)
  online = false
  await assert.rejects(swr('otro', new AbortController().signal, load), /Sin conexión/)
  Date.now = clock
}
const icons = JSON.parse(read('src/icons.json'))
const sprite = read('public/icons.svg')
for (const page of ['App', 'Browse', 'Brand', 'Details', 'LivePlayer']) {
  assert.doesNotMatch(read('src/' + page + '.tsx'), /<select\b/, 'Selector nativo en ' + page)
}
// Lo que no hace falta para abrir el inicio se descarga aparte.
assert.doesNotMatch(read('src/App.tsx'), /from '\.\/(Browse|Details|Brand|LivePlayer)'/)
assert.doesNotMatch(read('src/Browse.tsx'), /from '\.\/LivePlayer'/)
assert.doesNotMatch(read('src/main.tsx') + read('src/style.css'), /outfit/i)
const signals = JSON.parse(read('public/live-sources.json'))
for (const [code, entry] of Object.entries(signals)) {
  assert.ok(code.trim() && entry.name?.trim())
  assert.match(entry.url, /^(https:\/\/|\/(?!\/))/)
  if (entry.url.includes('canaloncelive.tv') || entry.url.includes('dwstream104'))
    assert.equal(entry.localOnly, true)
}
assert.equal(new Set(items.map((x) => x.contentId)).size, items.length)
assert.equal(new Set(icons).size, icons.length)
for (const i of items) {
  assert.match(i.contentId, /^[a-f0-9]{32}$/i)
  if (!brandOnly) assert.ok(existsSync('public/art/' + i.art + '.webp'))
}
for (const i of icons)
  for (const variant of ['solid', 'duo', 'depth']) {
    assert.ok(sprite.includes('id="' + i + '-' + variant + '"'))
    assert.ok(existsSync('public/icons/' + variant + '/' + i + '.svg'))
  }
const manifest = JSON.parse(read('public/manifest.webmanifest'))
for (const i of manifest.icons) assert.ok(existsSync('public' + i.src))
assert.ok(manifest.display === 'standalone')
console.log(items.length + ' títulos, ' + icons.length * 3 + ' variantes SVG y manifiesto verificados.')
if (brandOnly) process.exit(0)
if (process.argv[2]) {
  const origin = new URL(process.argv[2])
  const sw = await (await fetch(new URL('/sw.js', origin))).text()
  const assets = JSON.parse(sw.match(/new Set\((\[.+?\])\)/)[1])
  assert.ok(assets.includes('/index.html'))
  assert.ok(!assets.some((path) => /\/assets\/(hls-|.+-latin-ext-)/.test(path)))
  assert.ok(!assets.some((path) => /^\/(api|seg|hls)/.test(path)))
  assert.ok(!assets.includes('/live-sources.json'))
  const entry = await fetch(new URL('/suscripcion.html', origin))
  assert.ok(entry.ok)
  assert.equal(await entry.text(), await (await fetch(new URL('/index.html', origin))).text())
  const lookup = await fetch(new URL('/live-sources.json', origin))
  assert.deepEqual(await lookup.json(), signals)
  for (let i = 0; i < assets.length; i += 8)
    await Promise.all(
      assets.slice(i, i + 8).map(async (path) => {
        const res = await fetch(new URL(path, origin))
        assert.ok(res.ok, path)
        if (!path.endsWith('.html'))
          assert.ok(!res.headers.get('content-type').includes('text/html'), path)
        await res.arrayBuffer()
      }),
    )
  console.log(assets.length + ' recursos de caché accesibles en producción.')
}

// Contrato del backend nuevo (API v2). Se omite con aviso si el backend no responde.
const backendUrl = process.env.XSTREAM_PROXY || process.argv[3] || 'http://127.0.0.1:8081'
const apiBase = backendUrl.replace(/\/$/, '')
{
  let reachable = false
  try {
    const probe = await fetch(apiBase + '/api/health', { signal: AbortSignal.timeout(4000) })
    reachable = probe.ok
  } catch {
    reachable = false
  }
  if (!reachable) {
    console.log('Backend no disponible en ' + apiBase + ' — contrato omitido (arranca el backend para verificarlo).')
  } else {
    const health = await (await fetch(apiBase + '/api/health')).json()
    assert.equal(health.ok, true)

    const list = await (await fetch(apiBase + '/api/vod?limit=5&sort=name')).json()
    assert.equal(list.source, 'full')
    assert.ok(list.total > 0)
    assert.equal(list.items.length, 5)
    assert.match(list.items[0].contentId, /^[0-9a-f]{32}$/i)

    const id = list.items[0].contentId
    const detail = await (await fetch(apiBase + '/api/vod/' + id)).json()
    assert.equal(detail.item.contentId, id)
    assert.ok(!('session' in detail) && !('session1080' in detail), 'la ficha v2 no expone sesiones')

    assert.equal((await fetch(apiBase + '/api/vod/NOEXISTE')).status, 404)
    assert.equal((await fetch(apiBase + '/api/play/NOEXISTE', { method: 'POST' })).status, 404)

    const live = await (await fetch(apiBase + '/api/live?limit=5')).json()
    assert.ok(live.total >= live.items.length)
    assert.equal(live.items.length, 5)

    const r1 = await fetch(apiBase + '/api/vod?limit=5')
    const etag = r1.headers.get('etag')
    assert.ok(etag)
    assert.equal(
      (await fetch(apiBase + '/api/vod?limit=5', { headers: { 'If-None-Match': etag } })).status,
      304,
    )

    console.log(
      'Contrato del backend verificado en ' + apiBase + ' (' + list.total + ' títulos, ' + live.total + ' canales).',
    )
  }
}
