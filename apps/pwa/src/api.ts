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
export type PlayResult = Session & { item: Item }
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

const secureOrigin = (import.meta.env.VITE_XSTREAM_SECURE_ORIGIN || '').replace(/\/$/, '')
const allowLegacyPlayback = import.meta.env.VITE_XSTREAM_LEGACY_PLAYBACK === 'true'
type FetchOptions = { post?: boolean; timeout?: number; key?: string; json?: unknown }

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
    const res = await fetch((options.key ? secureOrigin || base : base) + '/api/' + path, {
      method: post ? 'POST' : 'GET',
      headers: {
        ...(options.key ? { Authorization: 'Bearer ' + options.key } : {}),
        ...(options.json ? { 'Content-Type': 'application/json' } : {}),
      },
      body: options.json ? JSON.stringify(options.json) : undefined,
      signal: controller.signal,
      cache: post ? 'no-store' : 'default',
    })
    if (res.status === 401 && options.key)
      throw new Error('El acceso de este dispositivo o su suscripción está inactivo.')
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
export type PlayParams = { quality?: string; episode?: number; force?: boolean }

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

export function getVod(params: VodParams, signal: AbortSignal): Promise<VodList> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params))
    if (v !== undefined && v !== '') qs.set(k, String(v))
  return swr('vod?' + qs.toString(), () => api<VodList>(catalogPath + '?' + qs.toString(), signal))
}

export function getVodDetail(contentId: string, signal: AbortSignal): Promise<VodDetail> {
  return swr('vod/' + contentId, () => api<VodDetail>(catalogPath + '/' + encodeURIComponent(contentId), signal))
}

const deviceKeyName = 'xs.1.deviceKey'
export function getDeviceKey() {
  try { return localStorage.getItem(deviceKeyName) ?? '' } catch { return '' }
}

export function saveDeviceKey(key: string) {
  if (key.trim()) localStorage.setItem(deviceKeyName, key.trim())
  else localStorage.removeItem(deviceKeyName)
}

export function recordDeviceEvent(
  name: 'heartbeat' | 'play_request' | 'first_frame' | 'play_error',
  startupMs?: number,
) {
  const key = getDeviceKey()
  if (!versioned || !key) return
  void fetch((secureOrigin || base) + '/api/v1/events', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + key },
    body: JSON.stringify({ name, startup_ms: startupMs }),
    keepalive: true,
  }).catch(() => {})
}

export function playSession(
  contentId: string,
  params: PlayParams,
  signal: AbortSignal,
): Promise<PlayResult> {
  const key = getDeviceKey()
  if (versioned && (key || !allowLegacyPlayback)) {
    if (!key) return Promise.reject(new Error('Vincula este dispositivo desde Mi cuenta para reproducir.'))
    recordDeviceEvent('play_request')
    return api<PlayResult>('v1/playback/' + encodeURIComponent(contentId), signal, {
      post: true, key,
      json: { quality: params.quality || '720', episode: params.episode || 1, retry: !!params.force },
    })
  }
  const qs = new URLSearchParams()
  if (params.quality) qs.set('quality', params.quality)
  if (params.episode != null) qs.set('episode', String(params.episode))
  if (params.force) qs.set('force', '1')
  const suffix = qs.size ? '?' + qs.toString() : ''
  return api<PlayResult>('play/' + encodeURIComponent(contentId) + suffix, signal, {
    post: true,
  })
}

export function getLive(limit = 5000, signal: AbortSignal): Promise<LiveList> {
  return swr('live:' + limit, () => api<LiveList>('live?limit=' + limit, signal))
}

export function getFeatured(signal: AbortSignal): Promise<{items: Item[]}> {
  if (!versioned) return Promise.resolve({ items: [] })
  return swr('v1/featured', () => api<{items: Item[]}>('v1/catalog/featured', signal))
}

export function getFacets(signal: AbortSignal) {
  if (!versioned) return Promise.all([getGenres(signal), getActors(signal)])
    .then(([genres, actors]) => ({ ...genres, ...actors }))
  return swr('v1/facets', () => api<GenreList & ActorList>('v1/catalog/facets', signal))
}

export function getGenres(signal: AbortSignal): Promise<GenreList> {
  return versioned ? getFacets(signal) : swr('catalog:genres', () => api<GenreList>('catalog/genres', signal))
}

export function getActors(signal: AbortSignal, limit = 200): Promise<ActorList> {
  return versioned ? getFacets(signal) : swr('catalog:actors', () => api<ActorList>('catalog/actors?limit=' + limit, signal))
}

export function getSimilar(contentId: string, signal: AbortSignal): Promise<SimilarList> {
  return swr('similar:' + contentId, () =>
    api<SimilarList>('vod/' + encodeURIComponent(contentId) + '/similar', signal),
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
