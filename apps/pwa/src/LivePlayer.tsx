import { useEffect, useRef, useState } from 'react'
import type Hls from 'hls.js'
import { AccessError } from './api'
import { createEngine } from './hls'
import { Select } from './Select'
import { type Station, resolveSignal, stationLink } from './live'
import { Empty, Loader, Icon, useApp } from './ui'

function Broadcast({ station }: { station: Station }) {
  const media = useRef<HTMLVideoElement>(null)
  const engine = useRef<Hls | null>(null)
  const [attempt, retry] = useState(0),
    [error, fail] = useState<Error | null>(null),
    [busy, wait] = useState(true)
  const [levels, setLevels] = useState<Record<string, string>>({})
  const [chosen, choose] = useState('auto'),
    [behind, delayed] = useState(false)
  useEffect(() => {
    const video = media.current!
    const ac = new AbortController()
    let active = true
    wait(true)
    fail(null)
    choose('auto')
    setLevels({})
    delayed(false)
    function failed(reason: unknown = 'tiempo de espera') {
      if (!active || ac.signal.aborted) return
      window.clearTimeout(deadline)
      ac.abort()
      if (import.meta.env.DEV)
        console.warn(
          'TV en vivo',
          engine.current ? 'MSE' : 'native',
          typeof reason === 'string' ? reason : video.error?.code || 'error de vídeo',
        )
      wait(false)
      fail(
        reason instanceof AccessError
          ? reason
          : new Error('Esta señal no está disponible ahora. Reintenta o elige otro canal.'),
      )
      engine.current?.stopLoad()
      video.pause()
    }
    let deadline = window.setTimeout(failed, 95000)
    function ready() {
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
      window.clearTimeout(deadline)
      deadline = window.setTimeout(failed, 25000)
    }
    function playing() {
      window.clearTimeout(deadline)
      progress()
    }
    async function connect() {
      const url = await resolveSignal(station, ac.signal)
      if (!active || ac.signal.aborted) return
      if (!url) return failed()
      stalled()
      const player = await createEngine(video, ac.signal)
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
        const options: Record<string, string> = {}
        if (data.levels.length < 2) return
        data.levels.forEach((level, index) => {
          const value = level.height ? level.height + 'p' : Math.round(level.bitrate / 1000) + ' kb/s'
          if (!Object.values(options).includes(value)) options['level' + index] = value
        })
        setLevels(options)
      })
      hls.loadSource(url)
      hls.attachMedia(video)
    }
    video.addEventListener('loadeddata', ready, { once: true })
    video.addEventListener('error', failed)
    video.addEventListener('pause', progress)
    video.addEventListener('timeupdate', progress)
    video.addEventListener('waiting', stalled)
    video.addEventListener('playing', playing)
    connect().catch(failed)
    return () => {
      active = false
      ac.abort()
      window.clearTimeout(deadline)
      video.removeEventListener('loadeddata', ready)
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
  }, [station, attempt])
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
        <video ref={media} aria-label={station.name} controls playsInline />
        {busy && <Loader label="Conectando con el canal" />}
        {error && (
          <Empty icon="warning-circle" label={error.message}>
            <button className="btn primary" onClick={() => retry(attempt + 1)}>
              Reintentar
            </button>
            {error instanceof AccessError && (
              <a className="btn secondary" href="#/acceso">Mi cuenta</a>
            )}
          </Empty>
        )}
      </div>
      <div className="controls">
        <Select
          caption
          label="Calidad"
          disabled={busy || !!error}
          options={{ auto: 'Automática', ...levels }}
          value={chosen}
          set={(key) => {
            if (engine.current) engine.current.currentLevel = key === 'auto' ? -1 : Number(key.slice(5))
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

export function LivePlayer({ station, stations }: { station: Station; stations: Station[] }) {
  const { favorites, favorite } = useApp(),
    saved = favorites.includes(station.channelCode)
  return (
    <section className="liveStage">
      <a href="#/tv" className="back">
        <Icon name="arrow-left" />
        Volver a la guía
      </a>
      <div className="watchLayout">
        <Broadcast station={station} key={station.channelCode} />
        <div className="info watching">
          <span className="signal">
            {station.preview ? 'Señal pública · Prueba local' : 'TV en vivo'}
          </span>
          <h1>{station.name}</h1>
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
              location.hash = stationLink(key)
            }}
          />
        </div>
      </div>
    </section>
  )
}
