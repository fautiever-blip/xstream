import { Select } from './Select'
import { useState, useEffect, useRef } from 'react'
import type Hls from 'hls.js'
import { AccessError, ScreenLimitError } from './api'
import { canPlayHevc, createEngine, preloadHlsEngine } from './hls'
import { watchPlayback } from './telemetry'
import { Report } from './Viewer'
import { addresses, takeWarm, warmUp, type Warm } from './warm'
import {
  base,
  byId,
  enrich,
  series,
  episodes,
  tags,
  title,
  playSession,
  preloadMedia,
  getVodDetail,
  getSimilar,
  type Item,
} from './catalog'
import {
  Icon,
  Meta,
  Save,
  Shelf,
  Empty,
  Loader,
  Notice,
  Art,
  play,
  detail,
  useApp,
} from './ui'
import { MovieGallery } from './MovieGallery'
import { copyOf, frames, shown } from './artwork'
type Track = {
  language?: string
  lang?: string
  name?: string
  label?: string
  enabled?: boolean
}
// Cada cuánto llega la posición a la cuenta. También se guarda al pausar, ocultar o cerrar.
const SAVE_SECONDS = 20
// Sin respuesta de la red se sigue pidiendo el vídeo este tiempo antes de avisar.
const PATIENCE_MS = 60_000
type Native = HTMLVideoElement & { audioTracks?: ArrayLike<Track> }
const label = (track: Track, i: number) =>
  track.label ||
  track.name ||
  track.lang ||
  track.language ||
  'Pista ' + (i + 1)
// Con un solo audio no llega una lista de pistas: el idioma lo dice la respuesta de reproducción.
function onlyAudio(langs: string[] = []) {
  if (langs.length !== 1 || !/^[a-z]{2,3}$/i.test(langs[0]) || /^und$/i.test(langs[0])) return ''
  const name = new Intl.DisplayNames('es', { type: 'language' }).of(langs[0]) || ''
  return name.charAt(0).toUpperCase() + name.slice(1)
}
function Player({ v, episode }: { v: Item; episode: number }) {
  const { settings, track, history } = useApp(),
    [quality, setQuality] = useState('720')
  const [error, fail] = useState(''),
    [loading, wait] = useState(true),
    [attempt, retry] = useState(0)
  const video = useRef<Native>(null),
    hls = useRef<Hls | null>(null)
  const [audio, audios] = useState<string[]>([]),
    [single, setSingle] = useState(''),
    [sub, subs] = useState<string[]>([]),
    [language, choose] = useState(0),
    [subtitle, caption] = useState(-1)
  const saved = history.find(
    (p) => p.item.contentId === v.contentId && p.episode === episode,
  )
  const resume = useRef(saved?.time || 0)
  const [activeCodec, setActiveCodec] = useState<'hevc' | 'h264'>('h264')
  function setAudio(index: number) {
    choose(index)
    if (hls.current) hls.current.audioTrack = index
    else
      Array.from(video.current?.audioTracks || []).forEach(
        (t, i) => (t.enabled = i === index),
      )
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
    const t0 = performance.now()
    const watch = watchPlayback(el, { kind: 'vod', key: v.contentId, episode })
    let last = 0,
      started = false,
      prepared = false,
      firstFrame = false,
      nextPreloaded = false,
      fallbackUrl = '',
      triedFallback = false
    fail('')
    wait(true)
    audios([])
    subs([])
    caption(-1)
    choose(0)
    setActiveCodec('h264')
    delete el.dataset.startupMs
    delete el.dataset.codec
    function tracks() {
      const a: Track[] =
        hls.current?.audioTracks || Array.from(el.audioTracks || [])
      const s: Track[] =
        hls.current?.subtitleTracks || Array.from(el.textTracks)
      audios(a.map(label))
      subs(s.map(label))
      const preferred = a.findIndex((t) =>
        (t.lang || t.language || '').startsWith(settings.language),
      )
      if (preferred >= 0) setAudio(preferred)
      else
        choose(
          Math.max(0, hls.current?.audioTrack ?? a.findIndex((t) => t.enabled)),
        )
      if (s.length)
        setSub(
          settings.subs
            ? Math.max(
                0,
                s.findIndex((t) =>
                  (t.lang || t.language || '').startsWith('es'),
                ),
              )
            : -1,
        )
    }
    function recordFirstFrame() {
      if (firstFrame) return
      firstFrame = true
      const ms = Math.round(performance.now() - t0)
      el.dataset.startupMs = String(ms)
      el.dataset.codec = triedFallback ? 'h264' : activeCodecLabel
      watch.started(ms, prepared ? 'preparado' : undefined)
    }
    let activeCodecLabel: 'hevc' | 'h264' = 'h264'
    function ready() {
      if (started) return
      started = true
      wait(false)
      tracks()
      // hls.js ya empieza en su sitio.
      if (!hls.current && resume.current > 0 && resume.current < el.duration)
        el.currentTime = resume.current
      el.play().catch(() => {})
    }
    function report(reason: string) {
      if (!ac.signal.aborted) {
        fail(reason)
        wait(false)
      }
    }
    async function attach(url: string, warm?: Warm) {
      const ready = await warm?.engine
      prepared = Boolean(ready)
      const engine = ready || (await createEngine(el, ac.signal, { start: resume.current }))
      if (ac.signal.aborted) {
        engine?.instance.destroy()
        return
      }
      if (!engine) {
        el.src = url
        return
      }
      const { Hls, instance } = engine
      hls.current = instance
      let lostAt = 0
      instance.on(Hls.Events.FRAG_LOADED, () => (lostAt = 0))
      instance.on(Hls.Events.ERROR, (_, data) => {
        if (!data.fatal) return
        const reason = `${data.details} ${data.response?.code || ''}`
        // Sin respuesta, el fallo es de la red: H.264 sale del mismo sitio y pesa casi el doble.
        if (data.type !== Hls.ErrorTypes.NETWORK_ERROR || data.response?.code) return failed(reason)
        lostAt ||= performance.now()
        if (performance.now() - lostAt > PATIENCE_MS) stopped(reason)
        // Antes de la primera imagen hls.js no recuerda por dónde iba a empezar.
        else if (instance.levels.length) instance.startLoad(firstFrame ? -1 : instance.config.startPosition)
        else instance.loadSource(url)
      })
      instance.on(Hls.Events.AUDIO_TRACKS_UPDATED, tracks)
      instance.on(Hls.Events.SUBTITLE_TRACKS_UPDATED, tracks)
      if (!ready) instance.loadSource(url)
      instance.attachMedia(el)
    }
    function tryFallback(reason: unknown): boolean {
      if (!fallbackUrl || triedFallback || ac.signal.aborted) return false
      triedFallback = true
      watch.fallback(reason)
      watch.use('h264')
      activeCodecLabel = 'h264'
      setActiveCodec('h264')
      started = false
      if (hls.current) {
        hls.current.destroy()
        hls.current = null
        attach(fallbackUrl).catch(failed)
        return true
      }
      el.src = fallbackUrl
      return true
    }
    function failed(reason: unknown) {
      if (!ac.signal.aborted && !tryFallback(reason)) stopped(reason)
    }
    function stopped(reason: unknown) {
      if (ac.signal.aborted) return
      watch.error(reason)
      report('La señal se interrumpió. Renueva la sesión para continuar.')
    }
    function store() {
      if (!Number.isFinite(el.duration) || el.currentTime < 2) return
      resume.current = el.currentTime
      last = el.currentTime
      track({
        item: v,
        episode,
        time: el.currentTime,
        duration: el.duration,
        updated: Date.now(),
      })
    }
    function hidden() {
      // En el móvil es el último aviso seguro: al cerrar la app desde segundo plano no hay pagehide.
      if (document.hidden) store()
    }
    function progress() {
      // Si la señal falla se continúa desde aquí, no desde el último guardado.
      if (started && !el.seeking && el.currentTime >= 2) resume.current = el.currentTime
      if (Math.abs(el.currentTime - last) > SAVE_SECONDS) store()
      if (
        !nextPreloaded &&
        series(v) &&
        episode < episodes(v) &&
        Number.isFinite(el.duration) &&
        el.duration > 30 &&
        (el.duration - el.currentTime <= 90 || el.currentTime / el.duration >= 0.85)
      ) {
        nextPreloaded = true
        preloadMedia('vod', v.contentId, {
          episode: episode + 1,
          hevc: canPlayHevc(el),
        })
      }
    }
    el.addEventListener('loadedmetadata', ready)
    el.addEventListener('playing', recordFirstFrame)
    el.addEventListener('loadeddata', recordFirstFrame)
    el.addEventListener('error', failed)
    el.addEventListener('timeupdate', progress)
    el.addEventListener('pause', store)
    window.addEventListener('pagehide', store)
    document.addEventListener('visibilitychange', hidden)
    async function start() {
      watch.request()
      try {
        const hevcSupported = canPlayHevc(el)
        const request = () =>
          playSession(
            v.contentId,
            { quality, episode, force: attempt > 0, hevc: hevcSupported },
            ac.signal,
          )
        const warm = attempt ? undefined : takeWarm(v.contentId, episode, resume.current)
        const session = await (warm ? warm.session.catch(request) : request())
        if (ac.signal.aborted) {
          warm?.engine.then((ready) => ready?.instance.destroy())
          return
        }
        setSingle(onlyAudio(session.audioLangs))
        const source = addresses(session, hevcSupported)
        activeCodecLabel = source.hevc ? 'hevc' : 'h264'
        setActiveCodec(activeCodecLabel)
        watch.use(activeCodecLabel)
        fallbackUrl = source.fallback
        await attach(source.url, warm)
      } catch (e) {
        if (!ac.signal.aborted && e instanceof ScreenLimitError) location.hash = '#/limite'
        if (!ac.signal.aborted && !(e instanceof AccessError)) watch.error(e)
        report((e as Error).message)
      }
    }
    start()
    return () => {
      store()
      watch.stop()
      ac.abort()
      window.removeEventListener('pagehide', store)
      document.removeEventListener('visibilitychange', hidden)
      el.removeEventListener('error', failed)
      el.removeEventListener('loadedmetadata', ready)
      el.removeEventListener('playing', recordFirstFrame)
      el.removeEventListener('loadeddata', recordFirstFrame)
      el.removeEventListener('pause', store)
      el.removeEventListener('timeupdate', progress)
      hls.current?.destroy()
      hls.current = null
      el.pause()
      el.removeAttribute('src')
      el.load()
    }
  }, [quality, episode, attempt, v.contentId])
  return (
    <div className="player">
      <div className="video">
        <video
          aria-label={title(v)}
          controls
          playsInline
          preload="auto"
          ref={video}
          // Al entrar directamente se pide una copia. Si no existe, no hay cartel: el original pesa
          // unos 2 MB y retrasaría el vídeo.
          poster={
            series(v)
              ? undefined
              : (shown.get(v.contentId) ?? copyOf(frames(v)[0]?.url ?? '', 1280, base))
          }
        />
        {loading && <Loader label="Preparando vídeo" />}
        {error && (
          <Empty icon="warning-circle" label={error}>
            <div className="buttons">
              <button
                className="btn primary"
                onClick={() => retry(attempt + 1)}
              >
                Reintentar
              </button>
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
          options={{ '720': activeCodec === 'hevc' ? '720p · HEVC directo' : '720p · HD' }}
        />
        <Select
          caption
          label="Audio"
          value={String(language)}
          set={(key) => setAudio(Number(key))}
          options={
            audio.length
              ? Object.fromEntries(audio.map((name, i) => [i, name]))
              : { '0': single || 'Original' }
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
  const { list, history, settings } = useApp()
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
    getVodDetail(id, ac.signal, { fresh: attempt > 0, onStale: (e) => fail(e.message) })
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
  const targetEp = item ? Math.min(episode, episodes(item)) : episode
  const prev = history.find((x) => x.item.contentId === id)
  // Precarga inteligente: prepara hls.js y la sesión/segmento 0 al abrir la ficha sin esperar metadatos.
  useEffect(() => {
    if (watching) return
    preloadHlsEngine().catch(() => {})
    preloadMedia('vod', id, { episode: prev?.episode || targetEp, hevc: canPlayHevc() })
  }, [watching, id, prev?.episode, targetEp])
  useEffect(() => {
    if (watching) return
    return warmUp({
      id,
      episode: prev?.episode || targetEp,
      start: prev?.time || 0,
      language: settings.language,
    })
  }, [watching, id, prev?.episode, prev?.time, targetEp, settings.language])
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
    gallery = !watching && !series(v) && !noGallery && frames(v).length > 0
  return (
    <div className="wrap page details">
      <a className="back" href={watching ? detail(v) : back}>
        <Icon name="arrow-left" />
        {watching ? 'Ficha del título' : 'Volver'}
      </a>
      {error && !watching && (
        <Notice retry={() => retry(attempt + 1)}>{error} Mostrando la ficha guardada.</Notice>
      )}
      <div className={watching || gallery ? 'watchLayout' : undefined}>
        {watching && <Player v={v} episode={targetEp} />}
        {gallery && (
          <MovieGallery item={v} onUnavailable={() => setNoGallery(true)} />
        )}
        <div className={'info ' + (watching || gallery ? 'watching' : '')}>
          {!watching && !gallery && (
            <Art item={v} sizes="(min-width: 768px) 370px, 55vw" original={800} />
          )}
          <div>
            <h1>
              {title(v)}
              {watching && series(v) && ' · Episodio ' + targetEp}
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
                targetEp < episodes(v) && (
                  <a
                    className="btn primary"
                    href={play(v, targetEp + 1)}
                    onPointerEnter={() =>
                      preloadMedia('vod', v.contentId, { episode: targetEp + 1, hevc: canPlayHevc() })
                    }
                  >
                    Siguiente episodio
                  </a>
                )
              )}
              <Save v={v} />
            </div>
            <Report title={title(v)} contentId={v.contentId} episode={series(v)?targetEp:undefined}/>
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
                aria-current={watching && targetEp === i + 1 ? 'true' : undefined}
                onPointerEnter={() =>
                  preloadMedia('vod', v.contentId, { episode: i + 1, hevc: canPlayHevc() })
                }
                onFocus={() =>
                  preloadMedia('vod', v.contentId, { episode: i + 1, hevc: canPlayHevc() })
                }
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
