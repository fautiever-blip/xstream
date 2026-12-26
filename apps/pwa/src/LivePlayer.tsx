import { useEffect, useRef, useState } from 'react'
import type Hls from 'hls.js'
import { AccessError, ChannelOff, ScreenLimitError, SignalUnavailable, preloadMedia } from './api'
import { createEngine } from './hls'
import { Select } from './Select'
import { type Station, resolveSignal, stationLink } from './live'
import { watchPlayback } from './telemetry'
import { Empty, Loader, Icon, useApp } from './ui'
import { Report } from './Viewer'
import { tuneRoute, leaveGuidePlayer } from './navigation'

function Broadcast({ station, alternate }: { station: Station; alternate?: Station }) {
  const media = useRef<HTMLVideoElement>(null)
  const engine = useRef<Hls | null>(null)
  const retries = useRef(0)
  const [fallback, setAlternate] = useState(false)
  useEffect(() => {
    retries.current = 0
  }, [station])
  const [attempt, retry] = useState(0),
    [error, fail] = useState<Error | null>(null),
    [busy, wait] = useState(true)
  const [levels, setLevels] = useState<Record<string, string>>({})
  const [chosen, choose] = useState('auto'),
    [behind, delayed] = useState(false)
  useEffect(() => {
    const video = media.current!
    const ac = new AbortController()
    const t0 = performance.now()
    const watch = watchPlayback(video, { kind: 'live', key: station.channelCode })
    if (!retries.current) watch.request()
    let active = true
    let reconnect = 0
    let healthy = 0
    let firstFrame = false
    let altPreloaded = false
    wait(true)
    setAlternate(false)
    fail(null)
    choose('auto')
    setLevels({})
    delayed(false)
    delete video.dataset.startupMs
    delete video.dataset.codec
    function failed(reason: unknown = 'tiempo de espera') {
      if (!active || ac.signal.aborted) return
      if (reason instanceof ScreenLimitError) location.hash = '#/limite'
      window.clearTimeout(deadline)
      window.clearTimeout(healthy)
      ac.abort()
      if (!(reason instanceof AccessError)) watch.error(reason)
      if (import.meta.env.DEV)
        console.warn(
          'TV en vivo',
          engine.current ? 'MSE' : 'native',
          typeof reason === 'string' ? reason : video.error?.code || 'error de vídeo',
        )
      engine.current?.stopLoad()
      video.pause()
      // Si el proveedor no emite el canal, insistir solo alarga la espera.
      const settled = reason instanceof AccessError || reason instanceof ChannelOff
      if (
        !settled &&
        retries.current < (alternate ? 1 : 2) &&
        navigator.onLine
      ) {
        wait(true)
        reconnect = window.setTimeout(() => retry((n) => n + 1), 1500 * ++retries.current)
        return
      }
      wait(false)
      fail(
        settled
          ? reason
          : new Error('Esta señal no está disponible ahora. Reintenta o elige otro canal.'),
      )
    }
    let deadline = window.setTimeout(failed, 95000)
    function ready() {
      if (ac.signal.aborted) return
      window.clearTimeout(deadline)
      wait(false)
      video.play().catch(() => {
        /* Safari can require a tap on the native play control. */
      })
    }
    function edge() {
      return (
        engine.current?.liveSyncPosition ??
        (video.seekable.length ? video.seekable.end(video.seekable.length - 1) : 0)
      )
    }
    function progress() {
      delayed(edge() - video.currentTime > 12 || video.paused)
    }
    function stalled() {
      if (ac.signal.aborted) return
      window.clearTimeout(healthy)
      window.clearTimeout(deadline)
      deadline = window.setTimeout(failed, 25000)
    }
    function playing() {
      if (!firstFrame) {
        firstFrame = true
        const ms = Math.round(performance.now() - t0)
        video.dataset.startupMs = String(ms)
        watch.started(ms)
      }
      window.clearTimeout(deadline)
      window.clearTimeout(healthy)
      if (!altPreloaded && alternate?.channelKey) {
        altPreloaded = true
        preloadMedia('live', alternate.channelKey)
      }
      healthy = window.setTimeout(() => {
        retries.current = 0
      }, 60000)
      progress()
    }
    async function connect() {
      const url = await resolveSignal(station, ac.signal).catch(async (reason) => {
        if (!(reason instanceof SignalUnavailable) || !alternate?.channelKey || ac.signal.aborted)
          throw reason
        setAlternate(true)
        return resolveSignal(alternate, ac.signal)
      })
      if (!active || ac.signal.aborted) return
      if (!url) return failed()
      if(url.includes('/hls_h264/'))video.dataset.codec='H.264'
      stalled()
      const player = await createEngine(video, ac.signal, { live: true })
      if (!active || ac.signal.aborted) return
      if (!player) {
        video.src = url
        return
      }
      const { Hls, instance: hls } = player
      engine.current = hls
      hls.on(Hls.Events.ERROR, (_, e) => {
        if (e.fatal) failed(e.details + ' ' + (e.response?.code || ''))
      })
      hls.on(Hls.Events.MANIFEST_PARSED, (_, data) => {
        const codec=data.levels[0]?.videoCodec
        if(codec)video.dataset.codec=/hvc|hev/i.test(codec)?'HEVC':/avc/i.test(codec)?'H.264':codec
        const options: Record<string, string> = {}
        if (data.levels.length < 2) return
        data.levels.forEach((level, index) => {
          const value = level.height
            ? level.height + 'p'
            : Math.round(level.bitrate / 1000) + ' kb/s'
          if (!Object.values(options).includes(value)) options['level' + index] = value
        })
        setLevels(options)
      })
      hls.loadSource(url)
      hls.attachMedia(video)
    }
    video.addEventListener('loadeddata', ready, { once: true })
    video.addEventListener('error', failed)
    video.addEventListener('ended', failed)
    video.addEventListener('pause', progress)
    video.addEventListener('timeupdate', progress)
    video.addEventListener('waiting', stalled)
    video.addEventListener('playing', playing)
    connect().catch(failed)
    return () => {
      active = false
      watch.stop()
      ac.abort()
      window.clearTimeout(deadline)
      video.removeEventListener('loadeddata', ready)
      window.clearTimeout(healthy)
      window.clearTimeout(reconnect)
      video.removeEventListener('ended', failed)
      video.removeEventListener('error', failed)
      video.removeEventListener('pause', progress)
      video.removeEventListener('timeupdate', progress)
      video.removeEventListener('waiting', stalled)
      video.removeEventListener('playing', playing)
      engine.current?.destroy()
      engine.current = null
      video.pause()
      video.removeAttribute('src')
      video.load()
    }
  }, [station, alternate, attempt])
  function live() {
    const video = media.current!
    const end =
      engine.current?.liveSyncPosition ??
      (video.seekable.length ? video.seekable.end(video.seekable.length - 1) - 1 : 0)
    if (end > 0) video.currentTime = end
    video.play().catch(() => {})
  }
  return (
    <div className="player">
      <div className="video">
        <video ref={media} aria-label={station.name} controls playsInline preload="auto" />
        {busy && (
          <Loader
            label={retries.current ? 'Reconectando con el directo' : 'Conectando con el canal'}
          />
        )}
        {error && (
          <Empty icon="warning-circle" label={error.message}>
            <button
              className="btn primary"
              onClick={() => {
                retries.current = 0
                retry(attempt + 1)
              }}
            >
              Reintentar
            </button>
            {alternate && !(error instanceof AccessError) && (
              <a className="btn secondary" href={stationLink(alternate.channelCode)} onClick={e=>{e.preventDefault();tuneRoute(stationLink(alternate.channelCode))}}>
                Probar {alternate.name}
              </a>
            )}
            {error instanceof AccessError && (
              <a className="btn secondary" href="#/acceso">
                Mi cuenta
              </a>
            )}
          </Empty>
        )}
      </div>
      {fallback && alternate && !error && <p role="status" className="liveSubstitute">
        <Icon name="broadcast" size={18}/>{busy ? 'Probando' : 'Señal alternativa'} · {alternate.name}
      </p>}
      <div className="controls">
        <Select
          caption
          label="Calidad"
          disabled={busy || !!error}
          options={{ auto: 'Automática', ...levels }}
          value={chosen}
          set={(key) => {
            if (engine.current)
              engine.current.currentLevel = key === 'auto' ? -1 : Number(key.slice(5))
            choose(key)
          }}
        />
        <button className="btn secondary" disabled={busy || !!error || !behind} onClick={live}>
          <Icon name="broadcast" />
          {error ? 'Sin señal' : busy ? 'Conectando' : behind ? 'Volver al directo' : 'En directo'}
        </button>
      </div>
    </div>
  )
}

export function LivePlayer({
  station,
  stations,
  all,
}: {
  station: Station
  stations: Station[]
  all: Station[]
}) {
  const baseName = (s: Station) =>
    s.name
      .trim()
      .toUpperCase()
      .replace(/\s+(FHD|HD|SD|4K|UHD)$/, '')
  // La señal de respaldo sale de la guía completa: si dependiera del filtro, buscar un canal
  // cambiaría el respaldo y reiniciaría el directo que se está viendo.
  const alternate = all.find((s) =>
    s.channelCode !== station.channelCode && !s.off && s.name !== station.name && baseName(s) === baseName(station))
  const { favorites, favorite } = useApp(),
    saved = favorites.includes(station.channelCode)
  function zap(delta:number){
    const list=stations.filter(s=>!s.off||s.channelCode===station.channelCode)
    const index=list.findIndex(s=>s.channelCode===station.channelCode)
    const next=list[(index+delta+list.length)%list.length]
    if(next)tuneRoute(stationLink(next.channelCode))
  }
  useEffect(()=>{
    function keys(e:KeyboardEvent){
      if(e.defaultPrevented||e.ctrlKey||e.altKey||e.metaKey||document.querySelector('dialog[open], [role=listbox]'))return
      if(e.target instanceof Element&&e.target.closest('input,textarea,select,nav,header,.channels,[role=combobox]'))return
      if(e.key==='Escape'&&!document.fullscreenElement){e.preventDefault();leaveGuidePlayer();return}
      if(!['ArrowUp','ArrowDown','ChannelUp','ChannelDown'].includes(e.key))return
      e.preventDefault()
      if(!e.repeat)zap(e.key.endsWith('Up')?1:-1)
    }
    window.addEventListener('keydown',keys)
    return ()=>window.removeEventListener('keydown',keys)
  },[station,stations])
  return (
    <section className="liveStage">
      <a href="#/tv" className="back" onClick={e=>{e.preventDefault();leaveGuidePlayer()}}>
        <Icon name="arrow-left" />
        Volver a la guía
      </a>
      <div className="watchLayout">
        <Broadcast station={station} alternate={alternate} />
        <div className="info watching">
          <span className="signal">
            {station.preview ? 'Señal pública · Prueba local' : 'TV en vivo'}
          </span>
          <h1>{station.name}</h1>
          {stations.length>1&&<div className="zap"><button className="btn secondary" onClick={()=>zap(-1)}>↓ Anterior</button><button className="btn secondary" onClick={()=>zap(1)}>↑ Siguiente</button></div>}
          {station.description && <p>{station.description}</p>}
          <button
            className="btn secondary"
            aria-pressed={saved}
            onClick={() => favorite(station.channelCode)}
          >
            <Icon name="heart" variant={saved ? 'solid' : 'duo'} />
            {saved ? 'En favoritos' : 'Añadir a favoritos'}
          </button>
          <Select
            caption
            label="Cambiar de canal"
            options={Object.fromEntries(stations.map((c) => [c.channelCode, c.name]))}
            value={station.channelCode}
            set={(key) => {
              tuneRoute(stationLink(key))
            }}
          />
          <Report title={station.name} contentId={station.channelKey||station.channelCode}/>
        </div>
      </div>
    </section>
  )
}
