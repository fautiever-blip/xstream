// Cliente tipado contra el backend (API v2). Ver backend/API_SPEC.md.
import { swr, type Cached } from './swr'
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
  off?: number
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
export class ScreenLimitError extends AccessError {}
export class SignalUnavailable extends Error {}
export class ChannelOff extends SignalUnavailable {}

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
    if (!res.ok && /^v1\/(tv\/)?playback\//.test(path)) {
      const reason = await res.json().catch(() => null)
      if (reason?.code === 'concurrency_limit' || reason?.code === 'screen_limit')
        throw new ScreenLimitError('Límite de pantallas alcanzado.')
    }
    if (res.status === 410 && path.startsWith('v1/tv/playback/live/'))
      throw new ChannelOff('Este canal no tiene señal ahora. Elige otro.')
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

const versioned = import.meta.env.VITE_XSTREAM_V1 !== 'false'
const catalogPath = versioned ? 'v1/catalog' : 'vod'

export function getVod(
  params: VodParams,
  signal: AbortSignal,
  cached?: Cached,
): Promise<VodList> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params))
    if (v !== undefined && v !== '') qs.set(k, String(v))
  return swr(
    'vod?' + qs.toString(),
    signal,
    () => api<VodList>(catalogPath + '?' + qs.toString(), signal),
    cached,
  )
}

export function getVodDetail(
  contentId: string,
  signal: AbortSignal,
  cached?: Cached,
): Promise<VodDetail> {
  return swr(
    'vod/' + contentId,
    signal,
    () => api<VodDetail>(catalogPath + '/' + encodeURIComponent(contentId), signal),
    cached,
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

// La guía entera cabe en una respuesta, que el servidor guarda ya comprimida.
export function getLive(
  limit = 5000,
  signal: AbortSignal,
  cached?: Cached,
): Promise<LiveList> {
  return swr(
    'live:' + limit,
    signal,
    () => api<LiveList>('live?limit=' + limit, signal),
    cached,
  )
}

export function getFeatured(
  signal: AbortSignal,
  cached?: Cached,
): Promise<{ items: Item[] }> {
  if (!versioned) return Promise.resolve({ items: [] })
  return swr(
    'v1/featured',
    signal,
    () => api<{ items: Item[] }>('v1/catalog/featured', signal),
    cached,
  )
}

export function getFacets(signal: AbortSignal) {
  if (!versioned)
    return Promise.all([getGenres(signal), getActors(signal)]).then(
      ([genres, actors]) => ({ ...genres, ...actors }),
    )
  return swr('v1/facets', signal, () =>
    api<GenreList & ActorList>('v1/catalog/facets', signal),
  )
}

export function getGenres(signal: AbortSignal): Promise<GenreList> {
  return versioned
    ? getFacets(signal)
    : swr('catalog:genres', signal, () =>
        api<GenreList>('catalog/genres', signal),
      )
}

export function getActors(
  signal: AbortSignal,
  limit = 200,
): Promise<ActorList> {
  return versioned
    ? getFacets(signal)
    : swr('catalog:actors', signal, () =>
        api<ActorList>('catalog/actors?limit=' + limit, signal),
      )
}

export function getSimilar(
  contentId: string,
  signal: AbortSignal,
): Promise<SimilarList> {
  return swr('similar:' + contentId, signal, () =>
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

/** Pide o envía datos de la cuenta. El mensaje del error se puede enseñar tal cual. */
export async function call<T = unknown>(path: string, body?: object): Promise<T> {
  const r = await fetch('/api/v1/' + path, {
    method: body ? 'POST' : 'GET',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await r.json().catch(() => null)
  if (!r.ok || !data)
    throw new Error(
      typeof data?.detail === 'string'
        ? data.detail
        : r.status === 422
          ? 'Revisa los datos e inténtalo de nuevo.'
          : 'No se pudo conectar con Xstream.',
    )
  return data
}
