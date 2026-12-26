import { api, getLive, base, type Channel } from './catalog'
import type { Cached } from './swr'

type Source = { url: string; name?: string; description?: string; localOnly?: boolean }
export type Station = Channel & { url?: string; description?: string; preview: boolean }
export const playableStation = (station: Station) => Boolean(station.channelKey || station.url)

export async function resolveSignal(station: Station, signal: AbortSignal) {
  if (!station.channelKey) return station.url
  const result = await api<{ live: boolean; hls?: string; hlsH264: string }>(
    'v1/tv/playback/live/' + encodeURIComponent(station.channelKey),
    signal,
    { post: true, json: {} },
  )
  const path = result.hls || result.hlsH264
  if (
    !result.live ||
    !/^\/(?:hls_h264\/[A-Za-z0-9_-]{43}\.m3u8|api\/v1\/media\/[A-Za-z0-9_-]{43}\/master\.m3u8)$/.test(
      path,
    )
  )
    return
  return new URL(path, location.origin).href
}

const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)

function address(value: unknown, origin: string) {
  if (typeof value !== 'string' || !value.trim()) return
  try {
    if (value.startsWith('/') && !value.startsWith('//') && !value.includes('\\'))
      return new URL(value, origin || location.origin).href
    const url = new URL(value)
    if (url.protocol === 'https:' && !url.username && !url.password) return url.href
  } catch {
    return
  }
}
function stream(item: unknown) {
  if (!item || typeof item !== 'object') return
  const h = item as { hlsH264?: unknown; hlsUrl?: unknown }
  return address(h.hlsH264, base) || address(h.hlsUrl, base)
}
async function sources(signal: AbortSignal): Promise<Record<string, Source>> {
  const r = await fetch('/live-sources.json', { cache: 'no-store', signal })
  if (!r.ok) throw new Error('No se pudo abrir la configuración de señales.')
  const config = await r.json()
  if (!config || typeof config !== 'object' || Array.isArray(config))
    throw new Error('Configuración de señales incorrecta.')
  return config
}
export async function loadGuide(signal: AbortSignal, cached?: Cached) {
  const [live, config] = await Promise.allSettled([
    getLive(5000, signal, cached),
    sources(signal),
  ])
  if (signal.aborted) throw new DOMException('Cancelado', 'AbortError')
  const entries = live.status === 'fulfilled' && Array.isArray(live.value.items) ? live.value.items : []
  const additional = config.status === 'fulfilled' ? config.value : {}
  const stations = new Map<string, Station>()
  for (const c of entries) {
    if (!c?.name || !c.channelCode) continue
    const allowed = [undefined, '0', 0, false].includes(c.restricted)
    if (!allowed) continue
    const source = Object.hasOwn(additional, c.channelCode) ? additional[c.channelCode] : undefined
    const fromApi =
      stream(c) ||
      (Array.isArray(c.liveAddressList) ? c.liveAddressList.map(stream).find(Boolean) : undefined)
    const linked =
      !fromApi && source && (!source.localOnly || local)
        ? address(source.url, location.origin)
        : undefined
    stations.set(c.channelCode, {
      channelCode: c.channelCode,
      channelKey: c.channelKey,
      name: (linked && source?.name) || c.name.trim(),
      tags: c.tags || '',
      posterList: c.posterList,
      url: fromApi || linked,
      preview: Boolean(linked && source?.localOnly),
      description: (linked && source?.description) || c.description,
      off: c.off,
    })
  }
  // Independently configured public broadcasts can remain available during a guide outage.
  if (!entries.length)
    for (const [code, c] of Object.entries(additional)) {
      const url = address(c?.url, location.origin)
      if (url && c.name && (!c.localOnly || local))
        stations.set(code, {
          channelCode: code,
          name: c.name,
          description: c.description,
          tags: '',
          url,
          preview: !!c.localOnly,
        })
    }
  if (!stations.size && live.status === 'rejected') throw live.reason
  const warning = !entries.length
    ? 'La guía de Xuper no está disponible.'
    : config.status === 'rejected'
      ? 'No se pudieron cargar las señales adicionales.'
      : ''
  return {
    stations: Array.from(stations.values()).sort((a, b) => Number(playableStation(b)) - Number(playableStation(a))),
    warning,
  }
}
export const stationLink = (code: string) => '#/tv/' + encodeURIComponent(code)
