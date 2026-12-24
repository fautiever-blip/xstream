// Cliente tipado contra el backend (API v2). Ver backend/API_SPEC.md.
export type Art = { fileType: string; fileUrl: string; cached?: string }

export type Item = {
  contentId: string
  name: string
  alias?: string
  programType: string
  type?: string
  tags: string
  releaseTime: string
  originalCountry?: string
  score: number | null
  duration: string
  director: string
  actorDisplay: string
  description: string
  viewPoint?: string
  volumnCount?: number
  updateCount: number
  updateTime?: string
  moreAudio?: number
  moreSubtitle?: number
  contentType?: string
  posterList?: Art[]
  art?: number
}

export type LiveAddress = {
  AVFormat?: string
  cdnType?: string
  license?: string
  playCode?: string
  quality?: string
  tag?: string
  url?: string
}

export type Channel = {
  channelCode: string
  channelKey?: string
  name: string
  alias?: string
  quality?: string
  restricted?: string | number | boolean
  supportVideoType?: string
  supportBusiness?: string
  tags: string
  mosaicChannelList?: unknown
  liveAddressList?: LiveAddress[]
  posterList?: Art[]
  description?: string
}

export type Session = {
  sessionId: string
  contentId: string
  title: string
  programType: string
  episodeName: string | null
  quality: string
  resolver: string
  mediaCode: string
  totalSize: number
  totalDurationMs: number
  segmentCount: number
  resolvedAt: number
  expiresAt: number
  expiresIn: number
  reused: boolean
  hls: string
  hlsH264: string
  stream: string
  watch: string
}

export type VodList = {
  total: number
  limit: number
  offset: number
  source: string
  items: Item[]
}
export type VodDetail = { item: Item }
export type PlayResult = {
  hls?: string
  hlsH264: string
  codec?: string
  encodeFormat?: string
  quality: string
  audioLangs?: string[]
}
export type LiveList = { total: number; items: Channel[] }
export type Health = { ok: boolean; service: string; time: number }
export type Status = {
  ok: boolean
  appPid: number | null
  resumed: string
  vip: { ok: boolean; [key: string]: unknown }
  catalog: { live: number; vod: number; curatedVod: number }
  fullCatalog: { total: number; byType: Record<string, number> }
  sessions: Array<Record<string, unknown>>
  serverTime: number
}

export const base = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

type FetchOptions = {
  post?: boolean
  timeout?: number
  key?: string
  json?: unknown
}

export class AccessError extends Error {}
export class SignalUnavailable extends Error {}

export async function api<T>(
  path: string,
  signal: AbortSignal,
  options: FetchOptions = {},
): Promise<T> {
  const post = options.post ?? false
  const timeout = options.timeout ?? (post ? 95000 : 14000)
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(abort, timeout)
  try {
    if (signal.aborted) controller.abort()
    const res = await fetch(base + '/api/' + path, {
      method: post ? 'POST' : 'GET',
      headers: {
        ...(options.key ? { Authorization: 'Bearer ' + options.key } : {}),
        ...(options.json ? { 'Content-Type': 'application/json' } : {}),
      },
      body: options.json ? JSON.stringify(options.json) : undefined,
      credentials: 'same-origin',
      signal: controller.signal,
      cache: post ? 'no-store' : 'default',
    })
    if (res.status === 503 && path.startsWith('v1/tv/playback/live/'))
      throw new SignalUnavailable('Esta señal no está disponible.')
    if (res.status === 401)
      throw new AccessError(
        'La sesión caducó. Vuelve a iniciar sesión desde Mi cuenta.',
      )
    if (res.status === 403) throw new AccessError('Necesitas una suscripción activa.')
    if (!res.ok)
      throw new Error(
        res.status === 404
          ? 'Este contenido ya no está disponible.'
          : post
            ? 'No se pudo iniciar la sesión de vídeo. Reintenta o cambia la calidad.'
            : 'El catálogo no responde. Inténtalo de nuevo.',
      )
    if (!res.headers.get('content-type')?.includes('json'))
      throw new Error('El servicio de Xstream no está conectado.')
    return (await res.json()) as T
  } catch (error) {
    if (controller.signal.aborted)
      throw new Error('Se agotó el tiempo de espera. Vuelve a intentarlo.')
    if (error instanceof TypeError)
      throw new Error('No pudimos conectar con Xstream. Comprueba tu conexión.')
    throw error
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', abort)
  }
}

export type VodParams = {
  q?: string
  type?: string
  sort?: string
  limit?: number
  offset?: number
  genre?: string
  actor?: string
}
export type PlayParams = { quality?: string; episode?: number; force?: boolean; hevc?: boolean }

export type Genre = { name: string; count: number }
export type Actor = { name: string; count: number }
export type GenreList = { genres: Genre[] }
export type ActorList = { actors: Actor[] }
export type SimilarList = { items: Item[] }

// Caché en memoria (stale-while-revalidate) para el catálogo: sirve al instante
// lo ya visto y revalida en background, de modo que «atrás» sea inmediato.
const mem = new Map<string, { data: unknown; at: number }>()
const FRESH_MS = 60_000
const MEM_MAX = 200

async function swr<T>(key: string, loader: () => Promise<T>): Promise<T> {
  const hit = mem.get(key)
  if (hit && Date.now() - hit.at < FRESH_MS) return hit.data as T
  if (hit) {
    loader()
      .then((data) => mem.set(key, { data, at: Date.now() }))
      .catch(() => {})
    return hit.data as T
  }
  const data = await loader()
  mem.set(key, { data, at: Date.now() })
  if (mem.size > MEM_MAX) {
    const oldest = [...mem.entries()].sort((a, b) => a[1].at - b[1].at)[0]
    if (oldest) mem.delete(oldest[0])
  }
  return data
}

const versioned = import.meta.env.VITE_XSTREAM_V1 !== 'false'
const catalogPath = versioned ? 'v1/catalog' : 'vod'

export function getVod(
  params: VodParams,
  signal: AbortSignal,
): Promise<VodList> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params))
    if (v !== undefined && v !== '') qs.set(k, String(v))
  return swr('vod?' + qs.toString(), () =>
    api<VodList>(catalogPath + '?' + qs.toString(), signal),
  )
}

export function getVodDetail(
  contentId: string,
  signal: AbortSignal,
): Promise<VodDetail> {
  return swr('vod/' + contentId, () =>
    api<VodDetail>(catalogPath + '/' + encodeURIComponent(contentId), signal),
  )
}

export function playSession(
  contentId: string,
  params: PlayParams,
  signal: AbortSignal,
): Promise<PlayResult> {
  return api<PlayResult>(
    'v1/playback/' + encodeURIComponent(contentId),
    signal,
    {
      post: true,
      json: {
        quality: '720',
        episode: params.episode || 1,
        retry: !!params.force,
        hevc: !!params.hevc,
      },
    },
  )
}

const preloaded = new Map<string, number>()
let detailsWarmPromise: Promise<unknown> | null = null

export function preloadDetailsChunk() {
  if (!detailsWarmPromise) {
    detailsWarmPromise = import('./Details').catch(() => {
      detailsWarmPromise = null
    })
  }
  return detailsWarmPromise
}

export function preloadMedia(
  kind: 'vod' | 'live',
  key: string,
  opts: { episode?: number; hevc?: boolean } = {},
) {
  if (!key) return
  const ep = kind === 'live' ? 1 : opts.episode || 1
  const hevc = !!opts.hevc
  const tag = `${kind}:${key}:${ep}:${hevc ? 1 : 0}`
  const now = Date.now()
  const last = preloaded.get(tag)
  if (last && now - last < 25_000) return
  preloaded.set(tag, now)
  if (preloaded.size > 100) {
    const oldest = preloaded.keys().next().value
    if (oldest) preloaded.delete(oldest)
  }
  fetch(base + '/api/v1/preload', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind, key, episode: ep, hevc }),
    keepalive: true,
  }).catch(() => {})
}

export function getLive(limit = 5000, signal: AbortSignal): Promise<LiveList> {
  return swr('live:' + limit, async () => {
    const page = async (offset: number) =>
      api<LiveList>('v1/live?limit=120&offset=' + offset, signal)
    const first = await page(0)
    for (let i = 120; i < Math.min(limit, first.total); i += 360) {
      const pages = await Promise.all(
        [i, i + 120, i + 240]
          .filter((o) => o < Math.min(limit, first.total))
          .map(page),
      )
      first.items.push(...pages.flatMap((p) => p.items))
    }
    return first
  })
}

export function getFeatured(signal: AbortSignal): Promise<{ items: Item[] }> {
  if (!versioned) return Promise.resolve({ items: [] })
  return swr('v1/featured', () =>
    api<{ items: Item[] }>('v1/catalog/featured', signal),
  )
}

export function getFacets(signal: AbortSignal) {
  if (!versioned)
    return Promise.all([getGenres(signal), getActors(signal)]).then(
      ([genres, actors]) => ({ ...genres, ...actors }),
    )
  return swr('v1/facets', () =>
    api<GenreList & ActorList>('v1/catalog/facets', signal),
  )
}

export function getGenres(signal: AbortSignal): Promise<GenreList> {
  return versioned
    ? getFacets(signal)
    : swr('catalog:genres', () => api<GenreList>('catalog/genres', signal))
}

export function getActors(
  signal: AbortSignal,
  limit = 200,
): Promise<ActorList> {
  return versioned
    ? getFacets(signal)
    : swr('catalog:actors', () =>
        api<ActorList>('catalog/actors?limit=' + limit, signal),
      )
}

export function getSimilar(
  contentId: string,
  signal: AbortSignal,
): Promise<SimilarList> {
  return swr('similar:' + contentId, () =>
    api<SimilarList>(
      'vod/' + encodeURIComponent(contentId) + '/similar',
      signal,
    ),
  )
}

export function getStatus(signal: AbortSignal): Promise<Status> {
  return api<Status>('status', signal)
}

export function getHealth(signal: AbortSignal): Promise<Health> {
  return api<Health>('health', signal)
}

// Preconexión al origen de la API cuando se sirve desde otro host (VITE_API_BASE).
// En desarrollo el backend va por el proxy de Vite (mismo origen) y no hace nada.
export function preconnect() {
  if (!base) return
  try {
    const { origin } = new URL(base)
    if (origin === location.origin) return
    const link = document.createElement('link')
    link.rel = 'preconnect'
    link.href = origin
    link.crossOrigin = 'anonymous'
    document.head.appendChild(link)
  } catch {
    /* base inválida: ignorar */
  }
}
