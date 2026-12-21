// Refresh the editorial movie references without copying sessions or signed URLs.
import { readFile, writeFile } from 'node:fs/promises'
import assert from 'node:assert/strict'
import sharp from 'sharp'
const source = process.env.XSTREAM_PROXY || 'http://127.0.0.1:8077'
const selection = JSON.parse(await readFile('src/selection.json', 'utf8'))
const movies = selection.filter((v) => v.programType === 'movie')
const counts = { icon: 0, poster: 0, stage: 0 }
for (let i = 0; i < movies.length; i += 4) {
  await Promise.all(
    movies.slice(i, i + 4).map(async (v) => {
      const res = await fetch(source + '/api/vod/' + encodeURIComponent(v.contentId), {
        signal: AbortSignal.timeout(12000),
      })
      assert.ok(res.ok, 'Sin ficha de ' + v.name)
      const { item } = await res.json()
      assert.equal(item.contentId, v.contentId)
      const urls = new Set()
      v.posterList = []
      for (const { fileType, fileUrl } of item.posterList ?? []) {
        if (!Object.hasOwn(counts, fileType) || !URL.canParse(fileUrl) || urls.has(fileUrl)) continue
        const url = new URL(fileUrl)
        if (
          url.protocol !== 'https:' ||
          url.search ||
          url.username ||
          url.password ||
          !url.pathname.startsWith('/public/images/')
        )
          continue
        urls.add(fileUrl)
        v.posterList.push({ fileType, fileUrl })
        counts[fileType]++
      }
      assert.ok(v.posterList.length, 'Sin arte público de ' + v.name)
    }),
  )
}
// Keep the three featured poster files small enough for the PWA's offline cache.
for (const movie of selection.slice(0, 3)) {
  const poster = movie.posterList.find((entry) => entry.fileType === 'poster')
  const response = await fetch(poster.fileUrl, { signal: AbortSignal.timeout(18000) })
  assert.ok(response.ok, 'Sin banner de ' + movie.name)
  const file = 'art/poster-' + movie.art + '.webp'
  await sharp(Buffer.from(await response.arrayBuffer()))
    .webp({ quality: 88 })
    .toFile('public/' + file)
  poster.cached = '/' + file
}
await writeFile('src/selection.json', JSON.stringify(selection, null, 2) + '\n')
console.log(movies.length, 'películas', counts)
