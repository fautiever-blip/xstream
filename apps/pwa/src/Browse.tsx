import { getFacets, preloadMedia } from './api'
import { preloadHlsEngine } from './hls'
import { Select } from './Select'
import { loadGuide, playableStation, stationLink, type Station } from './live'
import { tuneRoute } from './navigation'
import { useEffect, useRef, useState, useMemo } from 'react'
import { getVod, genreLabel, enrich, selection, series, tags, normalize, title, type Item } from './catalog'
import { Card, Empty, Icon, Loader, Modal, Notice, Art, later, useApp } from './ui'
import { collections } from './Home'
const LivePlayer = later(
  () => import('./LivePlayer').then((m) => m.LivePlayer),
  <section className="liveStage">
    <a href="#/tv" className="back">
      <Icon name="arrow-left" />
      Volver a la guía
    </a>
    <div className="watchLayout">
      <div className="player">
        <div className="video">
          <Loader label="Conectando con el canal" />
        </div>
      </div>
    </div>
  </section>,
)
function Search({
  value,
  change,
  placeholder,
  focus = false,
}: {
  value: string
  change: (s: string) => void
  placeholder: string
  focus?: boolean
}) {
  return (
    <label className="search">
      <Icon name="magnifying-glass" size={24} />
      <input
        aria-label={placeholder}
        autoFocus={focus}
        type="search"
        placeholder={placeholder}
        value={value}
        onChange={(e) => change(e.target.value)}
      />
      {value && (
        <button className="icon" aria-label="Borrar búsqueda" onClick={() => change('')}>
          <Icon name="x" />
        </button>
      )}
    </label>
  )
}
export function Skeleton() {
  return (
    <div aria-label="Cargando títulos" role="status" className="grid">
      {Array.from({ length: 12 }, (_, i) => (
        <div className="shimmer" key={i} />
      ))}
    </div>
  )
}
export function Grid({ items }: { items: Item[] }) {
  return (
    <div className="grid">
      {items.map((v) => (
        <Card key={v.contentId} v={v} />
      ))}
    </div>
  )
}
type Page = { items: Item[]; total: number }
export function Browse({ route, slug }: { route: string; slug: string }) {
  const { list } = useApp()
  const query = new URLSearchParams(location.hash.split('?')[1])
  const [q, search] = useState(query.get('q') || ''),
    [type, setType] = useState(query.get('type') || ''),
    [genre, setGenre] = useState(query.get('genre') || ''),
    [actor, setActor] = useState(query.get('actor') || ''),
    [rating, setRating] = useState(query.get('score') || ''),
    [sort, order] = useState(query.get('sort') || '')
  const [genreList, setGenreList] = useState<{ name: string; count: number }[]>([]),
    [actorList, setActorList] = useState<{ name: string; count: number }[]>([])
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [stale, setStale] = useState(''),
    [retry, reload] = useState(0)
  const [page, show] = useState<Page>({ items: [], total: 0 })
  const [offset, setOffset] = useState(0)
  const collection = route === 'coleccion' ? collections[slug] : undefined
  const saved = route === 'lista',
    remote = !collection && !saved
  useEffect(() => {
    if (!remote) return
    const ac = new AbortController()
    getFacets(ac.signal).then(({ genres, actors }) => {
      if (!ac.signal.aborted) {
        setGenreList(genres)
        setActorList(actors.slice(0, 100))
      }
    }).catch(() => {})
    return () => ac.abort()
  }, [remote])
  const filter = (v: Item) =>
    (!type || v.programType === type) &&
    (!genre || tags(v).includes(genreLabel(genre))) &&
    (!rating || Number(v.score) >= Number(rating))
  const matches = (v: Item) =>
    normalize([title(v), v.name, v.alias, v.actorDisplay, v.director, ...tags(v)].join(' ')).includes(
      normalize(q.trim()),
    )
  function reset() {
    search('')
    setType('')
    setGenre('')
    setActor('')
    setRating('')
    order('')
  }
  useEffect(() => {
    const qs = new URLSearchParams()
    for (const [k, val] of Object.entries({ q, type, genre, actor, score: rating, sort }))
      if (val) qs.set(k, val)
    history.replaceState(null, '', location.hash.split('?')[0] + (qs.size ? '?' + qs : ''))
    show({ items: [], total: 0 })
    setOffset(0)
    setError('')
  }, [q, type, genre, actor, rating, sort])
  useEffect(() => {
    if (!remote) return
    const ac = new AbortController()
    setBusy(true)
    setError('')
    // «Cargar más» no renueva las páginas anteriores: si eran una copia guardada, lo siguen siendo.
    if (!offset) setStale('')
    const id = setTimeout(
      async () => {
        try {
          const res = await getVod(
            {
              q: q.trim(),
              type: type || 'all',
              sort: sort || (q ? 'name' : 'recent'),
              limit: genre || actor || rating ? 120 : 36,
              offset,
              genre: genre || undefined,
              actor: actor || undefined,
            },
            ac.signal,
            {
              fresh: retry > 0,
              onStale: (e) => setStale(e.message + ' Mostrando el catálogo guardado.'),
            },
          )
          if (!Array.isArray(res.items)) throw new Error('Respuesta de catálogo incompleta.')
          if (!ac.signal.aborted)
            show((old) => ({
              total: res.total,
              items: [...(offset ? old.items : []), ...res.items.map(enrich)],
            }))
        } catch (e) {
          if (!ac.signal.aborted) setError((e as Error).message)
        } finally {
          if (!ac.signal.aborted) setBusy(false)
        }
      },
      q ? 320 : 0,
    )
    return () => {
      clearTimeout(id)
      ac.abort()
    }
  }, [remote, type, q, genre, actor, rating, sort, offset, retry])
  const local = saved ? list : collection?.items || selection
  const localMatches = local.filter((v) => filter(v) && matches(v))
  let items = localMatches
  if (remote) {
    // Catálogo/buscar: contenido de la API; la selección local es solo respaldo.
    items = page.items.filter((v) => filter(v))
    if (error && !items.length) items = localMatches
  } else if (sort)
    items.sort((a, b) =>
      sort === 'score'
        ? Number(b.score) - Number(a.score)
        : sort === 'name'
          ? a.name.localeCompare(b.name)
          : b.releaseTime.localeCompare(a.releaseTime),
    )
  const more = remote && page.total > page.items.length
  return (
    <div className="wrap page">
      <h1>{saved ? 'Mi lista' : collection?.label || (route === 'buscar' ? 'Buscar' : 'Catálogo')}</h1>
      {saved && !list.length ? (
        <Empty icon="bookmark" label="Guarda tu próxima película o serie">
          <a className="btn primary" href="#/catalogo">
            Explorar catálogo
          </a>
        </Empty>
      ) : (
        <>
          <div className="filters">
            <Search
              focus={route === 'buscar'}
              value={q}
              change={search}
              placeholder={saved ? 'Buscar en mi lista' : 'Título, reparto o dirección'}
            />
            <Select
              label="Formato"
              options={{ '': 'Todo', movie: 'Películas', teleplay: 'Series' }}
              value={type}
              set={setType}
            />
            <Select
              label="Género"
              options={{ '': 'Género', ...Object.fromEntries(genreList.map((g) => [g.name, genreLabel(g.name)])) }}
              value={genre}
              set={setGenre}
            />
            <Select
              label="Actor"
              options={{ '': 'Actor', ...Object.fromEntries(actorList.map((a) => [a.name, a.name])) }}
              value={actor}
              set={setActor}
            />
            <Select
              label="Calificación mínima"
              value={rating}
              set={setRating}
              options={{ '': 'Calificación', '7.0': '7 o más', '8.0': '8 o más', '9.0': '9 o más' }}
            />
            <Select
              label="Ordenar"
              options={
                q && remote
                  ? { name: 'De A a Z', recent: 'Recientes', score: 'Mejor valorados' }
                  : { '': 'Destacados', recent: 'Recientes', score: 'Mejor valorados', name: 'De A a Z' }
              }
              value={q && remote && !sort ? 'name' : sort}
              set={order}
            />
          </div>
          <div className="summary">
            <span>
              {remote && !error && !genre && !rating && !busy
                ? page.total.toLocaleString('es') + (page.total === 1 ? ' resultado' : ' resultados')
                : items.length + (items.length === 1 ? ' título' : ' títulos')}
              {remote && (genre || rating) && more ? ' en los resultados cargados' : ''}
            </span>
            {(q || type || genre || rating || sort) && (
              <button onClick={reset}>
                <Icon name="x" size={16} /> Limpiar filtros
              </button>
            )}
          </div>
          {error && (
            <Notice retry={() => reload(retry + 1)}>
              {error} {items.length > 0 && !page.items.length ? 'Mostrando la selección local.' : ''}
            </Notice>
          )}
          {stale && !error && (
            <Notice
              retry={() => {
                setOffset(0)
                reload(retry + 1)
              }}
            >
              {stale}
            </Notice>
          )}
          {!!items.length && <Grid items={items} />}
          {busy && <Skeleton />}
          {!items.length && !busy && !error && (
            <Empty label={more ? 'Sin coincidencias en este bloque' : 'Sin coincidencias'}>
              <p>
                {more
                  ? 'Carga más títulos para seguir buscando.'
                  : 'Prueba otro título o amplía los filtros.'}
              </p>
            </Empty>
          )}
          {!busy && !error && more && (
            <button className="btn secondary load" onClick={() => setOffset(page.items.length)}>
              Cargar más
            </button>
          )}
        </>
      )}
    </div>
  )
}
function elevatePlayer(){(document.activeElement as HTMLElement)?.blur?.()}
export function Live({ favoritesOnly, channelId }: { favoritesOnly: boolean; channelId: string }) {
  const [q, search] = useState(''),
    [fav, setFav] = useState(favoritesOnly),
    [only, setOnly] = useState('')
  const [legacy, setLegacy] = useState<string[]>(() => {
    try {
      const old = JSON.parse(localStorage.getItem('xs.1.channels') || '[]')
      return Array.isArray(old) ? old.filter(c => typeof c === 'string') : []
    } catch { return [] }
  })
  const [importing, setImporting] = useState(false)
  const [channels, setChannels] = useState<Station[]>([]),
    [selected, set] = useState<Station | null>(null)
  const [error, fail] = useState(''),
    [attempt, retry] = useState(0),
    [busy, loading] = useState(true),
    [limit, extend] = useState(36)
  const hoverTimer = useRef(0)
  const { favorites, favorite } = useApp()
  function scheduleChannelPreload(c: Station) {
    window.clearTimeout(hoverTimer.current)
    if (!c.channelKey || c.off) return
    hoverTimer.current = window.setTimeout(() => {
      preloadMedia('live', c.channelKey!)
    }, 250)
  }
  useEffect(() => {
    LivePlayer.warm()
    preloadHlsEngine().catch(() => {})
    return () => window.clearTimeout(hoverTimer.current)
  }, [])
  useEffect(() => {
    // Mantener filtros y posición al pasar de la guía a la señal y entre canales.
    if (channelId && !favoritesOnly) return
    setFav(favoritesOnly)
  }, [favoritesOnly,channelId])
  useEffect(() => {
    set(null)
  }, [channelId])
  useEffect(() => {
    const ac = new AbortController()
    let stale = ''
    fail('')
    loading(true)
    loadGuide(ac.signal, {
      fresh: attempt > 0,
      onStale: (e) => fail((stale = e.message + ' Mostrando la guía guardada.')),
    })
      .then((guide) => {
        if (!ac.signal.aborted) {
          setChannels(guide.stations)
          fail(stale || guide.warning)
        }
      })
      .catch((e) => {
        if (!ac.signal.aborted) fail(e.message)
      })
      .finally(() => {
        if (!ac.signal.aborted) loading(false)
      })
    return () => ac.abort()
  }, [attempt])
  const playable = useMemo(() => channels.filter(playableStation), [channels])
  async function importFavorites() {
    setImporting(true)
    try {
      const keys = new Set(channels.map(c => c.channelCode))
      for (const code of legacy) {
        if (!keys.has(code) || favorites.includes(code)) continue
        const r = await fetch('/api/v1/tv/favorites',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({code,present:true})})
        if (!r.ok) throw Error()
      }
      localStorage.removeItem('xs.1.channels')
      setLegacy([])
    } catch { fail('No se pudo completar la importación. Vuelve a intentarlo en un minuto.') }
    finally {
      window.dispatchEvent(new Event('accountchange'))
      setImporting(false)
    }
  }
  const current = playable.find((c) => encodeURIComponent(c.channelCode) === channelId)
  const sentinel=useRef<HTMLDivElement>(null)
  const grid=useRef<HTMLDivElement>(null)
  const visible = useMemo(
    () =>
      channels.filter(
        (c) =>
          (!fav || favorites.includes(c.channelCode)) &&
          (!only || playableStation(c)) &&
          normalize(c.name).includes(normalize(q.trim())),
      ),
    [fav, channels, q, favorites, only],
  )
  useEffect(()=>{
    if(!sentinel.current)return
    const observer=new IntersectionObserver(entries=>{
      if(entries[0].isIntersecting) extend(n=>n+36)
    },{root:document.querySelector('main'),rootMargin:'320px'})
    observer.observe(sentinel.current)
    return ()=>observer.disconnect()
  },[limit,visible,busy])
  const filtered=useMemo(()=>visible.filter(playableStation),[visible])
  return (
    <div className="wrap page live">
      {error && <Notice retry={() => retry(attempt + 1)}>{error}</Notice>}
      {current && <LivePlayer station={current} stations={filtered.includes(current)?filtered:playable} all={playable} />}
      {!current && channelId && !favoritesOnly && !busy && !error && (
        <div className="notice">
          <Icon name="warning-circle" />
          Este canal no tiene una señal disponible.
        </div>
      )}
      {legacy.length > 0 && fav && channels.length > 0 && <div className="notice">
        <span>Hay favoritos de TV guardados en este navegador.</span>
        <button disabled={importing} onClick={importFavorites}>{importing ? 'Importando…' : 'Añadir a mi cuenta'}</button>
      </div>}
      <div className="liveHead">
        {current ? <h2>Guía de canales</h2> : <h1>TV en vivo</h1>}
        {playable.length < channels.length && (
          <Select
            label="Disponibilidad"
            value={only}
            set={(value) => {
              setOnly(value)
              extend(36)
            }}
            options={{ '': 'Todos los canales', ready: 'Con reproductor (' + playable.length + ')' }}
          />
        )}
      </div>
      <div className="liveTools">
        <Search
          value={q}
          change={(s) => {
            search(s)
            extend(36)
          }}
          placeholder="Buscar canal"
        />
        <button
          className="btn secondary"
          aria-pressed={fav}
          onClick={() => {
            setFav(!fav)
            extend(36)
          }}
        >
          <Icon name="heart" variant={fav ? 'solid' : 'duo'} />
          Favoritos
        </button>
      </div>
      {!busy && (
        <p className="liveCount">
          {visible.length} {visible.length === 1 ? 'canal' : 'canales'}
        </p>
      )}
      {busy ? (
        <Skeleton />
      ) : !visible.length ? (
        <Empty
          icon="television-simple"
          label={
            fav
              ? 'No hay favoritos que mostrar'
              : only
                ? 'Sin señales disponibles'
                : 'No encontramos ese canal'
          }
        />
      ) : (
        <div className="channels" ref={grid}>
          {visible.slice(0, limit).map((c,index) => (
            <div className={'channel' + (playableStation(c) ? ' ready' : '') + (c.off ? ' off' : '')} key={c.channelCode}>
              <button
                aria-label={(playableStation(c) ? 'Ver en vivo ' : 'Ficha de ') + c.name + (c.off ? ', sin señal' : '')}
                onPointerEnter={() => scheduleChannelPreload(c)}
                onFocus={() => scheduleChannelPreload(c)}
                onKeyDown={e=>{
                  if(e.key!=='ArrowDown'&&e.key!=='ArrowUp')return
                  e.preventDefault()
                  const next=(index+(e.key==='ArrowDown'?1:-1)+visible.length)%visible.length
                  if(next>=limit)extend(next+36)
                  requestAnimationFrame(()=>grid.current?.children[next]?.querySelector('button')?.focus())
                }}
                onClick={() => {
                  if (playableStation(c)) {
                    if (c === current) document.querySelector('main')?.scrollTo({ top: 0 })
                    else tuneRoute(stationLink(c.channelCode))
                    elevatePlayer()
                  } else set(c)
                }}
              >
                <Art item={c} />
                <span className="channelName">
                  <strong>{c.name}</strong>
                  {playableStation(c) && <span className="signal">{c === current ? 'Seleccionado' : c.off ? 'Sin señal' : 'En vivo'}</span>}
                </span>
                {playableStation(c) && <Icon name="play" variant="solid" size={19} />}
              </button>
              <button
                className="icon"
                aria-label={'Favorito ' + c.name}
                aria-pressed={favorites.includes(c.channelCode)}
                onClick={() => favorite(c.channelCode)}
              >
                <Icon name="heart" variant={favorites.includes(c.channelCode) ? 'solid' : 'duo'} />
              </button>
            </div>
          ))}
        </div>
      )}
      {visible.length > limit && (
        <div ref={sentinel} className="liveCount" role="status">Cargando más canales…</div>
      )}
      {selected && (
        <Modal title={selected.name} close={() => set(null)}>
          <Art item={selected} />
          <p>
            Este canal aparece en la guía de Xuper, pero aún no tiene una señal de vídeo disponible en
            Xstream.
          </p>
          <button className="btn primary" onClick={() => favorite(selected.channelCode)}>
            <Icon name="heart" />
            {favorites.includes(selected.channelCode) ? 'Quitar de favoritos' : 'Añadir a favoritos'}
          </button>
        </Modal>
      )}
    </div>
  )
}
