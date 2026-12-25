import { base } from './api'

type Watched = { kind: 'vod' | 'live'; key: string; episode?: number }
type Extra = { ms?: number; detail?: string }

// Un parón más corto apenas se aprecia.
const STALL_MS = 1000

function describe(reason: unknown, el: HTMLVideoElement) {
  if (typeof reason === 'string') return reason.trim()
  if (reason instanceof Error) return reason.message
  const type = reason instanceof Event ? reason.type : 'error'
  return el.error ? `${type} media ${el.error.code}` : type
}

/** Informa a la API de cómo va un vídeo: arranque, parones y errores. Nunca lo interrumpe. */
export function watchPlayback(el: HTMLVideoElement, item: Watched) {
  const live = item.kind === 'live'
  let codec: 'hevc' | 'h264' | undefined
  let playing = false
  let since = 0
  function send(name: string, extra: Extra = {}) {
    fetch(base + '/api/v1/events/web', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        ...item,
        codec,
        position: Math.min(1e6, Math.round(el.currentTime) || 0),
        ms: extra.ms === undefined ? undefined : Math.min(180000, Math.round(extra.ms)),
        detail: extra.detail?.slice(0, 120),
      }),
      keepalive: true,
    }).catch(() => {})
  }
  function waiting() {
    // En una película, esperar tras un salto es normal. En directo salta el propio
    // reproductor para alcanzar la señal, y eso forma parte del parón.
    if (playing && !el.paused && (live || !el.seeking)) since ||= performance.now()
  }
  function finish(detail?: string) {
    const ms = since ? performance.now() - since : 0
    since = 0
    if (ms >= STALL_MS) send('stall', { ms, detail })
  }
  const resumed = () => finish()
  const left = () => finish('abandonado')
  const skipped = () => {
    if (!live) since = 0
  }
  el.addEventListener('waiting', waiting)
  el.addEventListener('playing', resumed)
  el.addEventListener('pause', resumed)
  el.addEventListener('seeking', skipped)
  window.addEventListener('pagehide', left)
  return {
    request: () => send('play_request'),
    use(value: 'hevc' | 'h264') {
      codec = value
    },
    started(ms: number, detail?: string) {
      playing = true
      send('first_frame', { ms, detail })
    },
    fallback(reason: unknown) {
      finish()
      send('play_fallback', { detail: describe(reason, el) })
    },
    error(reason: unknown) {
      finish()
      send('play_error', { detail: describe(reason, el) })
      playing = false
    },
    stop() {
      left()
      el.removeEventListener('waiting', waiting)
      el.removeEventListener('playing', resumed)
      el.removeEventListener('pause', resumed)
      el.removeEventListener('seeking', skipped)
      window.removeEventListener('pagehide', left)
    },
  }
}
