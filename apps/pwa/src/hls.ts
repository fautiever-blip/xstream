// WebKit provides native HLS. On desktop Chromium prefer MediaSource even when
// canPlayType reports HLS support, so adaptive levels and tracks remain accessible.
export function willUseNativeHls(video?: HTMLVideoElement) {
  const el = video || document.createElement('video')
  const native = el.canPlayType('application/vnd.apple.mpegurl')
  return Boolean(native && (!window.MediaSource || /Apple/.test(navigator.vendor)))
}

let hlsModulePromise: Promise<typeof import('hls.js')> | null = null

export function preloadHlsEngine() {
  if (!hlsModulePromise) {
    hlsModulePromise = import('hls.js').catch((err) => {
      hlsModulePromise = null
      throw err
    })
  }
  return hlsModulePromise
}

type Options = { live?: boolean; start?: number; prefetch?: boolean }
export type Engine = NonNullable<Awaited<ReturnType<typeof createEngine>>>

/** ``start`` pide directamente ese segundo, sin bajar antes el principio. Se empieza donde empieza su
 *  trozo, hasta unos segundos antes: si acaba justo ahí, habría que esperar al siguiente.
 *  ``prefetch`` baja el primer trozo aunque todavía no haya un vídeo en pantalla. */
export async function createEngine(
  video: HTMLVideoElement,
  signal: AbortSignal,
  { live = false, start = 0, prefetch = false }: Options = {},
) {
  const native = video.canPlayType('application/vnd.apple.mpegurl')
  if (native && (!window.MediaSource || /Apple/.test(navigator.vendor))) return null
  const { default: Hls } = await preloadHlsEngine()
  if (signal.aborted) return null
  if (!Hls.isSupported()) {
    if (native) return null
    throw new Error('Este navegador no admite vídeo HLS.')
  }
  return {
    Hls,
    instance: new Hls({
      enableWorker: true,
      startFragPrefetch: prefetch,
      startPosition: start > 2 ? start : -1,
      startOnSegmentBoundary: start > 2,
      backBufferLength: 30,
      lowLatencyMode: false,
      manifestLoadingTimeOut: 10000,
      ...(live
        ? {
            maxBufferLength: 12,
            maxMaxBufferLength: 24,
            fragLoadingTimeOut: 15000,
            liveSyncDurationCount: 2,
            liveMaxLatencyDurationCount: 5,
            maxLiveSyncPlaybackRate: 1.05,
            liveDurationInfinity: true,
          }
        : {
            // Un corte de 45 s paró una película con 24 s guardados. Un minuto son unos 8 MB en HEVC.
            maxBufferLength: 60,
            maxMaxBufferLength: 60,
            fragLoadPolicy: {
              default: {
                ...Hls.DefaultConfig.fragLoadPolicy.default,
                maxTimeToFirstByteMs: 15000,
                // Con la red lenta, cortar a los 15 s un trozo que va llegando obliga a empezarlo otra vez.
                maxLoadTimeMs: 30000,
              },
            },
          }),
    }),
  }
}

// Detecta si el dispositivo puede decodificar HEVC (h.265) usando el motor activo
// (MSE en Chromium/Edge, nativo en WebKit/Safari) para servir flujo directo sin transcodificar.
export function canPlayHevc(video?: HTMLVideoElement) {
  const el = video || document.createElement('video')
  const codecs = [
    'hvc1.1.6.L93.B0', // Main, 720p
    'hev1.1.6.L93.B0',
    'hvc1.2.4.L93.B0', // Main10, 720p
    'hev1.2.4.L93.B0',
  ]
  if (willUseNativeHls(el)) {
    return codecs.some((c) => el.canPlayType(`video/mp4; codecs="${c}"`) !== '')
  }
  if (!window.MediaSource || typeof MediaSource.isTypeSupported !== 'function') return false
  return codecs.some((c) => MediaSource.isTypeSupported(`video/mp4; codecs="${c}"`))
}
