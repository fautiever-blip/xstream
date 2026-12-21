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
