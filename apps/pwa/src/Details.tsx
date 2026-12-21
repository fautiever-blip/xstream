import { Select } from './Select'
import { useState, useEffect, useRef } from 'react'
import type Hls from 'hls.js'
import { recordDeviceEvent } from './api'
import { createEngine, canPlayHevc } from './hls'
import {
  base,
  byId,
  enrich,
  series,
  episodes,
  tags,
  title,
  playSession,
  getVodDetail,
  getSimilar,
  type Item,
} from './catalog'
import { Icon, Meta, Save, Shelf, Empty, Loader, Art, play, detail, useApp } from './ui'
import { MovieGallery } from './MovieGallery'
import { frames, images } from './artwork'
type Track = { language?: string; lang?: string; name?: string; label?: string; enabled?: boolean }
type Native = HTMLVideoElement & { audioTracks?: ArrayLike<Track> }
const label = (track: Track, i: number) =>
  track.label || track.name || track.lang || track.language || 'Pista ' + (i + 1)
function Player({ v, episode }: { v: Item; episode: number }) {
  const { settings, track, history } = useApp(),
    [quality, setQuality] = useState(series(v) ? '720' : settings.quality)
  const [error, fail] = useState(''),
    [loading, wait] = useState(true),
    [attempt, retry] = useState(0)
  const video = useRef<Native>(null),
    hls = useRef<Hls | null>(null)
  // HEVC passthrough: si el dispositivo decodifica h.265, servimos el flujo
  // original (sin transcodificar); si falla, reintentamos con H.264.
  const [hevc] = useState(() => canPlayHevc()),
    [forceH264, setForceH264] = useState(false)
  const [audio, audios] = useState<string[]>([]),
    [sub, subs] = useState<string[]>([]),
    [language, choose] = useState(0),
    [subtitle, caption] = useState(-1)
  const saved = history.find((p) => p.item.contentId === v.contentId && p.episode === episode)
  const resume = useRef(saved?.time || 0)
  function setAudio(index: number) {
    choose(index)
    if (hls.current) hls.current.audioTrack = index
    else Array.from(video.current?.audioTracks || []).forEach((t, i) => (t.enabled = i === index))
  }
  function setSub(index: number) {
    caption(index)
    if (hls.current) hls.current.subtitleTrack = index
    else
      Array.from(video.current?.textTracks || []).forEach(
        (t, i) => (t.mode = index === i ? 'showing' : 'disabled'),
      )
  }
  useEffect(() => {
    const el = video.current!,
      ac = new AbortController()
    let last = 0,
      started = false
    fail('')
    wait(true)
    audios([])
    subs([])
    caption(-1)
    choose(0)
    function tracks() {
      const a: Track[] = hls.current?.audioTracks || Array.from(el.audioTracks || [])
      const s: Track[] = hls.current?.subtitleTracks || Array.from(el.textTracks)
      audios(a.map(label))
      subs(s.map(label))
      const preferred = a.findIndex((t) => (t.lang || t.language || '').startsWith(settings.language))
      if (preferred >= 0) setAudio(preferred)
      else choose(Math.max(0, hls.current?.audioTrack ?? a.findIndex((t) => t.enabled)))
      if (s.length)
        setSub(
          settings.subs
            ? Math.max(
                0,
                s.findIndex((t) => (t.lang || t.language || '').startsWith('es')),
              )
            : -1,
        )
    }
    function ready() {
      if (started) return
      started = true
      wait(false)
      tracks()
      if (resume.current > 0 && resume.current < el.duration) el.currentTime = resume.current
      el.play().catch(() => {})
    }
    const requestedAt = performance.now()
    let failureRecorded = false
    function recordFirstFrame() {
      recordDeviceEvent('first_frame', Math.min(180000, Math.round(performance.now() - requestedAt)))
    }
    function report(reason: string) {
      if (!ac.signal.aborted) {
        if (!failureRecorded) recordDeviceEvent('play_error')
        failureRecorded = true
        fail(reason)
        wait(false)
      }
    }
    function failed() {
      report('La señal se interrumpió. Renueva la sesión para continuar.')
    }
    function store() {
      if (!Number.isFinite(el.duration) || el.currentTime < 2) return
      resume.current = el.currentTime
      last = el.currentTime
      track({ item: v, episode, time: el.currentTime, duration: el.duration, updated: Date.now() })
    }
    function progress() {
      if (Math.abs(el.currentTime - last) > 6) store()
    }
    el.addEventListener('playing', recordFirstFrame, { once: true })
    el.addEventListener('loadedmetadata', ready)
    el.addEventListener('error', failed)
    el.addEventListener('timeupdate', progress)
    el.addEventListener('pause', store)
    window.addEventListener('pagehide', store)
    async function start() {
      try {
        const session = await playSession(
          v.contentId,
          { quality, episode, force: attempt > 0 },
          ac.signal,
        )
        if (ac.signal.aborted) return
        const engine = await createEngine(el, ac.signal)
        if (ac.signal.aborted) return
        if (!engine) {
          // HLS nativo (WebKit/iOS): el HEVC original no se reproduce de forma
          // fiable en Safari; usa H.264 transcodificado (compatibilidad universal).
          el.src = base + session.hlsH264
          return
        }
        // hls.js (Chrome/Android): HEVC original si el dispositivo lo soporta,
        // con fallback automático a H.264.
        const useHevc = hevc && !forceH264
        const playlist = useHevc ? session.hls : session.hlsH264
        if (!playlist) return failed()
        const url = base + playlist
        const { Hls, instance } = engine
        hls.current = instance
        instance.on(Hls.Events.ERROR, (_, data) => {
          if (!data.fatal) return
          if (hevc && !forceH264) setForceH264(true)
          else failed()
        })
        instance.on(Hls.Events.AUDIO_TRACKS_UPDATED, tracks)
        instance.on(Hls.Events.SUBTITLE_TRACKS_UPDATED, tracks)
        instance.loadSource(url)
        instance.attachMedia(el)
      } catch (e) {
        report((e as Error).message)
      }
    }
    start()
    return () => {
      store()
      ac.abort()
      window.removeEventListener('pagehide', store)
      el.removeEventListener('playing', recordFirstFrame)
      el.removeEventListener('error', failed)
      el.removeEventListener('loadedmetadata', ready)
      el.removeEventListener('pause', store)
      el.removeEventListener('timeupdate', progress)
      hls.current?.destroy()
      hls.current = null
      el.pause()
      el.removeAttribute('src')
      el.load()
    }
  }, [quality, episode, attempt, v.contentId, forceH264])
  return (
    <div className="player">
      <div className="video">
        <video
          aria-label={title(v)}
          controls
          playsInline
          ref={video}
          poster={series(v) ? undefined : images(v, 'poster')[0]}
        />
        {loading && (
          <Loader
            label={
              quality === '1080' ? 'Preparando Full HD · puede tardar hasta 70 s' : 'Preparando vídeo'
            }
          />
        )}
        {error && (
          <Empty icon="warning-circle" label={error}>
            <div className="buttons">
              <button className="btn primary" onClick={() => retry(attempt + 1)}>
                Reintentar
              </button>
              {quality === '1080' && (
                <button className="btn secondary" onClick={() => setQuality('720')}>
                  Usar HD
                </button>
              )}
            </div>
          </Empty>
        )}
      </div>
      <div className="controls">
        <Select
          caption
          label="Calidad"
          value={quality}
          set={setQuality}
          options={
            series(v) ? { '720': '720p · HD' } : { '720': '720p · HD', '1080': '1080p · Full HD' }
          }
        />
        <Select
          caption
          label="Audio"
          value={String(language)}
          set={(key) => setAudio(Number(key))}
          options={
            audio.length ? Object.fromEntries(audio.map((name, i) => [i, name])) : { '0': 'Original' }
          }
        />
        <Select
          caption
          label="Subtítulos"
          value={String(subtitle)}
          set={(key) => setSub(Number(key))}
          options={{
            '-1': sub.length ? 'Desactivados' : 'No disponibles',
            ...Object.fromEntries(sub.map((name, i) => [i, name])),
          }}
        />
      </div>
    </div>
  )
}
export default function Details({
  id,
  watching,
  episode,
  back,
}: {
  back: string
  id: string
  watching: boolean
  episode: number
}) {
  const { list, history } = useApp()
  const [noGallery, setNoGallery] = useState(false)
  const [item, set] = useState<Item | undefined>(
    () =>
      byId.get(id) ||
      list.find((x) => x.contentId === id) ||
      history.find((x) => x.item.contentId === id)?.item,
  )
  const [error, fail] = useState(''),
    [attempt, retry] = useState(0)
  const [related, setRelated] = useState<Item[]>([])
  useEffect(() => {
    const ac = new AbortController()
    fail('')
    getVodDetail(id, ac.signal)
      .then((data) => {
        if (!ac.signal.aborted) set(enrich(data.item))
      })
      .catch((e) => {
        if (!ac.signal.aborted) fail(e.message)
      })
    return () => ac.abort()
  }, [id, attempt])
  // «También te podría gustar» desde la API (por género/actores).
  useEffect(() => {
    const ac = new AbortController()
    getSimilar(id, ac.signal)
      .then((data) => {
        if (!ac.signal.aborted) setRelated(data.items.map(enrich))
      })
      .catch(() => {})
    return () => ac.abort()
  }, [id])
  // Preload de hls.js al abrir la ficha (sin resolver sesión: evita saturar
  // PortalCore con resoluciones por cada ficha visitada).
  useEffect(() => {
    if (watching) return
    import('hls.js').catch(() => {})
  }, [watching])
  if (!item)
    return error ? (
      <Empty icon="warning-circle" label={error}>
        <button className="btn primary" onClick={() => retry(attempt + 1)}>
          Reintentar
        </button>
      </Empty>
    ) : (
      <Loader />
    )
  const v = item,
    gallery = !watching && !series(v) && !noGallery && frames(v).length > 0,
    ep = Math.min(episode, episodes(v)),
    prev = history.find((x) => x.item.contentId === id)
  return (
    <div className="wrap page details">
      <a className="back" href={watching ? detail(v) : back}>
        <Icon name="arrow-left" />
        {watching ? 'Ficha del título' : 'Volver'}
      </a>
      <div className={watching || gallery ? 'watchLayout' : undefined}>
        {watching && <Player v={v} episode={ep} />}
        {gallery && <MovieGallery item={v} onUnavailable={() => setNoGallery(true)} />}
        <div className={'info ' + (watching || gallery ? 'watching' : '')}>
          {!watching && !gallery && <Art item={v} />}
          <div>
            <h1>
              {title(v)}
              {watching && series(v) && ' · Episodio ' + ep}
            </h1>
            <Meta v={v} />
            <div className="buttons">
              {!watching ? (
                <a className="btn primary" href={play(v, prev?.episode)}>
                  <Icon name="play" variant="solid" />
                  {prev ? 'Continuar' : 'Reproducir'}
                </a>
              ) : (
                series(v) &&
                ep < episodes(v) && (
                  <a className="btn primary" href={play(v, ep + 1)}>
                    Siguiente episodio
                  </a>
                )
              )}
              <Save v={v} />
            </div>
            {v.description && <p>{v.description}</p>}
            <dl>
              {[
                ['Reparto', v.actorDisplay],
                ['Dirección', v.director],
                ['Géneros', tags(v).join(', ')],
              ].map(([k, val]) =>
                val ? (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{val.replace(/,\s*/g, ', ')}</dd>
                  </div>
                ) : null,
              )}
            </dl>
          </div>
        </div>
      </div>
      {series(v) && (
        <section className="episodes">
          <h2>Episodios</h2>
          <div>
            {Array.from({ length: Math.min(episodes(v), 2000) }, (_, i) => (
              <a
                href={play(v, i + 1)}
                className="btn secondary"
                aria-current={watching && ep === i + 1 ? 'true' : undefined}
                key={i}
              >
                <Icon name="play" size={16} /> {i + 1}
              </a>
            ))}
          </div>
        </section>
      )}
      <Shelf label="También te podría gustar" items={related} />
    </div>
  )
}
