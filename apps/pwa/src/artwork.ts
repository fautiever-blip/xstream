import type { Item, Channel } from './catalog'

type Source = Item | Channel
export type Format = 'icon' | 'poster' | 'stage'
export type Frame = { url: string; type: Format; backup?: string }

function files(item: Source, type: string) {
  const unique = new Set<string>()
  for (const art of item.posterList || []) {
    if (
      typeof art?.fileType !== 'string' ||
      art.fileType.toLowerCase() !== type ||
      typeof art.fileUrl !== 'string'
    )
      continue
    const url = art.fileUrl?.trim()
    if (url && /^https?:\/\//i.test(url)) unique.add(url)
  }
  return [...unique]
}

// The provider sometimes labels full-size stills as 100×100. Classify by role, not size.
export function frames(item: Item, first: 'stage' | 'poster' = 'stage'): Frame[] {
  const result: Frame[] = []
  const seen = new Set<string>()
  const types: Format[] = first === 'stage' ? ['stage', 'poster'] : ['poster', 'stage']
  for (const type of types) {
    for (const url of files(item, type)) {
      if (seen.has(url)) continue
      seen.add(url)
      const cached = item.posterList?.find((p) => p?.fileUrl === url)?.cached
      result.push(
        cached && type === 'poster' && cached === '/art/poster-' + item.art + '.webp'
          ? { url: cached, type, backup: url }
          : { url, type },
      )
    }
  }
  return result
}

// La API guarda copias JPEG del arte en estos anchos (services/api/xstream/thumbs.py). Los
// originales pesan de 0,2 a 3 MB. Faltan copias de parte del catálogo: Picture vuelve al original.
const widths = { tall: [218, 436], wide: [672, 840, 1280] }
export type Shape = keyof typeof widths
export function copyOf(url: string, width: number, base = '') {
  const id = url.match(
    /\/public\/images\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?:\.(?:jpe?g|png|webp))?$/i,
  )?.[1]
  return id && `${base}/api/v1/img/1/${width}/${id.toLowerCase()}.jpg`
}
export function reduced(url: string, shape: Shape, base = '', original = 0) {
  if (!copyOf(url, 0)) return
  const set = widths[shape].map((w) => `${copyOf(url, w, base)} ${w}w`)
  if (original) set.push(`${url} ${original}w`)
  return set.join(', ')
}
// La última imagen horizontal que se ha visto de cada título. Ya está descargada: el reproductor
// la usa de cartel.
export const shown = new Map<string, string>()

export function images(item: Source, role: Format = 'icon') {
  const local = 'art' in item && item.art != null ? ['/art/' + item.art + '.webp'] : []
  if (!('contentId' in item) || item.programType !== 'movie') {
    return [
      ...new Set([
        ...local,
        ...['icon', 'poster', 'banner', 'stage', 'logo'].flatMap((type) => files(item, type)),
      ]),
    ]
  }
  if (role === 'icon') {
    // Keep 1080p backdrops out of the scrolling grid, including on failed card loads.
    return [...new Set([...files(item, 'icon'), ...local, ...files(item, 'logo')])]
  }
  const wide = frames(item, role).flatMap((frame) =>
    frame.backup ? [frame.url, frame.backup] : [frame.url],
  )
  if (item.art != null && item.art < 3) wide.push('/art/wide' + item.art + '.webp')
  return [...new Set([...wide, ...files(item, 'banner')])]
}
