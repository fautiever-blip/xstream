import { signedIn } from './AccountLink'
import { base, playSession, type PlayResult } from './api'
import { canPlayHevc, createEngine, willUseNativeHls, type Engine } from './hls'

type Target = { id: string; episode: number; start: number; language: string }
export type Warm = { session: Promise<PlayResult>; engine: Promise<Engine | null> }
type Entry = Warm & { target: Target; born: number; drop: () => void; timer?: number }

// Pasar de una ficha a otra no descarga nada.
const DWELL_MS = 600
// Al pulsar Reproducir la ficha se cierra antes de que el reproductor lo recoja.
const GRACE_MS = 3000
const MAX_AGE_MS = 30 * 60_000
let current: Entry | undefined

/** Dirección que reproduce este navegador, y la de reserva si es HEVC y falla. */
export function addresses(session: PlayResult, hevcSupported: boolean) {
  const hevc = Boolean(hevcSupported && session.hls && session.codec === 'hevc')
  return {
    hevc,
    url: base + (hevc ? session.hls! : session.hlsH264),
    fallback: hevc && session.hlsH264 && session.hls !== session.hlsH264 ? base + session.hlsH264 : '',
  }
}

function discard(entry?: Entry) {
  if (!entry || current !== entry) return
  current = undefined
  window.clearTimeout(entry.timer)
  entry.drop()
}

function begin(target: Target): Entry {
  const ac = new AbortController()
  const hevc = canPlayHevc()
  const session = playSession(target.id, { quality: '720', episode: target.episode, hevc }, ac.signal)
  const engine = session.then(async (result) => {
    const ready = await createEngine(document.createElement('video'), ac.signal, {
      start: target.start,
      prefetch: true,
    })
    if (!ready) return null
    const { Hls, instance } = ready
    instance.on(Hls.Events.ERROR, (_, data) => {
      if (data.fatal) discard(entry)
    })
    instance.on(Hls.Events.AUDIO_TRACKS_UPDATED, (_, data) => {
      const own = data.audioTracks.findIndex((t) => (t.lang || '').startsWith(target.language))
      if (own >= 0) instance.audioTrack = own
    })
    instance.loadSource(addresses(result, hevc).url)
    return ready
  })
  const entry: Entry = {
    target,
    session,
    engine: engine.catch(() => {
      discard(entry)
      return null
    }),
    born: Date.now(),
    drop() {
      ac.abort()
      entry.engine.then((ready) => ready?.instance.destroy())
    },
  }
  return entry
}

/** Deja listo en la ficha el primer trozo del vídeo. Devuelve cómo cancelarlo al salir de ella. */
export function warmUp(target: Target) {
  let left = false
  let own: Entry | undefined
  // Se pregunta ya: cuando pase la espera, la respuesta suele estar.
  const allowed = signedIn()
  const timer = window.setTimeout(async () => {
    const link = (navigator as { connection?: { saveData?: boolean } }).connection
    if (document.hidden || link?.saveData || willUseNativeHls()) return
    if (!(await allowed) || left) return
    discard(current)
    own = current = begin(target)
  }, DWELL_MS)
  return () => {
    left = true
    window.clearTimeout(timer)
    if (own) own.timer = window.setTimeout(discard, GRACE_MS, own)
  }
}

/** Entrega lo preparado si es justo lo que se va a ver. En otro caso lo cierra. */
export function takeWarm(id: string, episode: number, start: number): Warm | undefined {
  const entry = current
  if (!entry) return
  const { target } = entry
  if (
    target.id !== id ||
    target.episode !== episode ||
    Math.abs(target.start - start) > 2 ||
    Date.now() - entry.born > MAX_AGE_MS
  ) {
    discard(entry)
    return
  }
  current = undefined
  window.clearTimeout(entry.timer)
  return entry
}
