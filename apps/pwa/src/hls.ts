// WebKit provides native HLS. On desktop Chromium prefer MediaSource even when
// canPlayType reports HLS support, so adaptive levels and tracks remain accessible.
export async function createEngine(video: HTMLVideoElement, signal: AbortSignal, live = false) {
  const native = video.canPlayType('application/vnd.apple.mpegurl')
  if (native && (!window.MediaSource || /Apple/.test(navigator.vendor))) return null
  const { default: Hls } = await import('hls.js')
  if (signal.aborted) return null
  if (!Hls.isSupported()) {
    if (native) return null
    throw new Error('Este navegador no admite vídeo HLS.')
  }
  return {
    Hls,
    instance: new Hls({
      maxBufferLength: 24,
      backBufferLength: 35,
      lowLatencyMode: false,
      ...(live && {
        liveSyncDurationCount: 3,
        liveMaxLatencyDurationCount: 5,
        maxLiveSyncPlaybackRate: 1.05,
        liveDurationInfinity: true,
      }),
    }),
  }
}

// Detecta si el dispositivo puede decodificar HEVC (h.265). Si es así, servimos
// el flujo original sin transcodificar (ahorro de CPU); si no, se usa H.264.
export function canPlayHevc() {
  const el = document.createElement('video')
  const codecs = [
    'hev1.1.6.L93.B0', // Main, 720p
    'hvc1.1.6.L93.B0',
    'hev1.2.4.L93.B0', // Main10, 720p
    'hvc1.2.4.L93.B0',
  ]
  return codecs.some((c) => el.canPlayType(`video/mp4; codecs="${c}"`) !== '')
}
