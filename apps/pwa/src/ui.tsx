import { createContext, useContext, useState, useEffect, useRef } from 'react'
import type { ComponentProps, ComponentType, ReactNode } from 'react'
import { base, byId, title, series, tags, preloadDetailsChunk, preloadMedia, type Item, type Settings, type Progress } from './catalog'
import { canPlayHevc, preloadHlsEngine } from './hls'
import { images, reduced, shown, type Shape } from './artwork'
type State = {
  list: Item[]
  save: (v: Item) => void
  settings: Settings
  configure: (s: Settings) => void
  toast: (s: string) => void
  history: Progress[]
  track: (p: Progress | null) => void
  favorites: string[]
  favorite: (s: string) => void
}
export const AppState = createContext<State>(null!)
export const useApp = () => useContext(AppState)
const strokes: Record<string, string> = {
  plus: 'M4 12h16M12 4v16',
  x: 'M5 5l14 14M5 19 19 5',
  check: 'm4 12 5 5L20 6',
  'caret-down': 'm5 9 7 7 7-7',
  'caret-left': 'm15 5-7 7 7 7',
  'caret-right': 'm9 5 7 7-7 7',
  'arrow-left': 'M20 12H4m7-7-7 7 7 7',
  'arrow-right': 'M4 12h16m-7-7 7 7-7 7',
}
export function Icon({
  name,
  size = 22,
  variant = 'duo',
  sample = false,
}: {
  name: string
  size?: number
  variant?: string
  sample?: boolean
}) {
  if (sample)
    return (
      <svg aria-hidden width={size} height={size}>
        <use href={'/icons.svg#' + name + '-' + variant} />
      </svg>
    )
  if (strokes[name])
    return (
      <svg
        width={size}
        height={size}
        aria-hidden
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d={strokes[name]} />
      </svg>
    )
  if (['check-circle', 'warning-circle'].includes(name))
    return (
      <svg aria-hidden width={size} height={size} viewBox="0 0 24 24">
        <path fill="currentColor" opacity=".17" d="M1 1h22v16l-6 6H1Z" />
        <path d="M1 1h22v16l-6 6H1Z" stroke="currentColor" fill="none" />
        <path
          strokeWidth="2"
          stroke="currentColor"
          fill="none"
          d={name === 'check-circle' ? 'm6 12 4 4 8-9' : 'M12 5v9m0 2v2'}
        />
      </svg>
    )
  return (
    <svg aria-hidden width={size} height={size}>
      <use href={'/icons.svg#' + name + '-' + variant} />
    </svg>
  )
}
export function Logo() {
  return (
    <a href="#/" aria-label="Xstream, inicio" className="logo">
      <img width="197" height="50" src="/logo.svg" alt="" />
    </a>
  )
}
export function Avatar({ index = 0 }: { index?: number }) {
  return (
    <svg className="avatar" viewBox="0 0 60 60" aria-hidden>
      <path fill={['#d71339', '#4d60bd', '#158174', '#d57d25'][index]} d="M0 0h60v60H0z" />
      <path fill="#150f1b" d="M7 60 9 12l15 10q6-2 12 0l15-10 2 48" />
      <path fill="#352737" d="m8 60 1-47 8 15-4 20 15 12M52 60l-1-47-8 15 4 20-15 12" />
      <path fill="#fff" d="M15 34q14 0 11 8-9 2-11-8m30 0q-14 0-11 8 9 2 11-8" />
      <path fill="#ff6c80" d="m27 45 3 3 3-3" />
    </svg>
  )
}
export function Loader({ label = 'Cargando' }: { label?: string }) {
  return (
    <div className="loader" role="status">
      <svg width="48" height="44" viewBox="0 0 56 48">
        <path d="M5 44 50 4M5 4l45 40" fill="none" stroke="currentColor" strokeWidth="10" />
      </svg>
      {label}
    </div>
  )
}
export function Modal({
  title: heading,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={heading}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div className="modal">
        <div className="heading">
          <h2>{heading}</h2>
          <button aria-label="Cerrar" className="icon" onClick={close}>
            <Icon name="x" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}
export function Empty({
  icon = 'magnifying-glass',
  label,
  children,
}: {
  icon?: string
  label: string
  children?: ReactNode
}) {
  return (
    <div className="empty" role="status">
      <Icon name={icon} size={38} />
      <h3>{label}</h3>
      {children}
    </div>
  )
}
export function Notice({ children, retry }: { children: ReactNode; retry: () => void }) {
  return (
    <div className="notice" role="alert">
      <Icon name="warning-circle" />
      <span>{children}</span>
      <button onClick={retry}>Reintentar</button>
    </div>
  )
}
/**
 * Un componente que se descarga aparte del arranque y se pinta en cuanto llega. Con lazy(), React
 * deja el cargador 300 ms como mínimo, aunque `warm` ya lo haya traído.
 */
export function later<P extends object>(load: () => Promise<ComponentType<P>>, waiting: ReactNode = <Loader />) {
  let ready: ComponentType<P> | undefined
  const get = () => load().then((component) => (ready = component))
  function Later(props: P) {
    const [Component, show] = useState(() => ready)
    const [failed, fail] = useState(false)
    useEffect(() => {
      if (!Component)
        get().then(
          (component) => show(() => component),
          () => fail(true),
        )
    }, [])
    if (Component) return <Component {...props} />
    // Tras publicar otra versión, una pestaña abierta puede pedir un archivo que ya no existe.
    return failed ? (
      <Empty icon="warning-circle" label="No se pudo abrir esta pantalla">
        <button className="btn primary" onClick={() => location.reload()}>
          Reintentar
        </button>
      </Empty>
    ) : (
      waiting
    )
  }
  return Object.assign(Later, { warm: () => void get().catch(() => {}) })
}
const uncopied = new Set<string>()
/** Pide la copia que cubre el hueco y, si el servidor aún no la tiene, el original. */
export function Picture({
  shape,
  original,
  src,
  onError,
  ...props
}: ComponentProps<'img'> & { src: string; shape?: Shape; original?: number }) {
  const [, missing] = useState('')
  const copies = shape && !uncopied.has(src) ? reduced(src, shape, base, original) : undefined
  return (
    <img
      key={copies}
      {...props}
      srcSet={copies}
      src={src}
      onError={(event) => {
        if (!copies) return onError?.(event)
        uncopied.add(src)
        missing(src)
      }}
    />
  )
}
// Ancho de una tarjeta. «auto» usa el hueco real donde el navegador lo admite.
const card =
  'auto, (min-width: 1200px) 14vw, (min-width: 1024px) 17vw, (min-width: 768px) 21vw, (min-width: 480px) 29vw, 44vw'
export function Art({
  item,
  sizes = card,
  original,
}: {
  item: Parameters<typeof images>[0]
  sizes?: string
  original?: number
}) {
  const [index, set] = useState(0),
    url = images(
      'contentId' in item && !item.posterList?.length ? (byId.get(item.contentId) ?? item) : item,
      'icon',
    )[index]
  return (
    <div className="art">
      {url ? (
        <Picture
          key={url}
          // Hay copia de la primera imagen de cada título; de los logos de canales, no.
          shape={'contentId' in item && !index ? 'tall' : undefined}
          original={original}
          sizes={sizes}
          loading="lazy"
          decoding="async"
          alt=""
          src={url}
          onError={() => set(index + 1)}
        />
      ) : (
        <div className="missing">
          <img src="/symbol.svg" alt="" />
          {item.name}
        </div>
      )}
    </div>
  )
}
export function Banner({ item, className }: { item: Item; className: string }) {
  const [index, set] = useState(0)
  const url = images(item, 'poster')[index]
  return url ? (
    <img
      key={url}
      className={className}
      alt=""
      fetchPriority="high"
      decoding="async"
      src={url}
      onLoad={(event) => shown.set(item.contentId, event.currentTarget.currentSrc)}
      onError={() => set(index + 1)}
    />
  ) : null
}
export function Save({ v }: { v: Item }) {
  const { list, save } = useApp(),
    active = list.some((x) => x.contentId === v.contentId)
  return (
    <button className="btn secondary" aria-pressed={active} onClick={() => save(v)}>
      <Icon name={active ? 'check' : 'plus'} size={22} />
      {active ? 'En mi lista' : 'Mi lista'}
    </button>
  )
}
export function Score({ v }: { v: Item }) {
  return v.score ? (
    <span className="score">
      <Icon name="star" size={17} variant="solid" />
      {Number(v.score).toFixed(1)}
    </span>
  ) : null
}
export function Meta({ v }: { v: Item }) {
  const duration = series(v) ? episodesLabel(v) : v.duration
  return (
    <div className="meta">
      <Score v={v} />
      {v.releaseTime && <span>{v.releaseTime.slice(0, 4)}</span>}
      {duration && <span>{duration}</span>}
      <span className="genre">
        {tags(v).includes('Ciencia ficción')
          ? 'Ciencia ficción'
          : tags(v)[0] || (series(v) ? 'Serie' : 'Película')}
      </span>
      <b className="quality">HD</b>
    </div>
  )
}
function episodesLabel(v: Item) {
  return v.updateCount ? v.updateCount + ' episodios' : 'Serie'
}
export const detail = (v: Item) => '#/titulo/' + encodeURIComponent(v.contentId)
export const play = (v: Item, ep = 1) => '#/ver/' + encodeURIComponent(v.contentId) + '/' + ep
export function Card({ v, progress }: { v: Item; progress?: Progress }) {
  const { save, list } = useApp(),
    active = list.some((x) => x.contentId === v.contentId),
    timer = useRef(0)
  function warm() {
    preloadDetailsChunk()
    preloadHlsEngine().catch(() => {})
    if (!progress) return
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      preloadMedia('vod', v.contentId, { episode: progress.episode, hevc: canPlayHevc() })
    }, 220)
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return (
    <article className="card">
      <a
        href={progress ? play(v, progress.episode) : detail(v)}
        aria-label={title(v)}
        onPointerEnter={warm}
        onFocus={warm}
        onPointerLeave={() => window.clearTimeout(timer.current)}
      >
        <div className="cover">
          <Art item={v} />
          <span className="hoverPlay">
            <Icon name="play" size={32} variant="solid" />
          </span>
          {progress && (
            <div
              className="progress"
              style={{ width: (progress.time / progress.duration) * 100 + '%' }}
            />
          )}
        </div>
        <h3>{title(v)}</h3>
        <div className="sub">
          <Score v={v} />
          {progress
            ? (series(v) ? 'Ep. ' + progress.episode + ' · ' : '') +
              Math.floor(progress.time / 60) +
              ' min'
            : [v.releaseTime?.slice(0, 4), series(v) ? 'Serie' : 'Película'].filter(Boolean).join(' · ')}
        </div>
      </a>
      <button
        className="quick icon"
        aria-label={(active ? 'Quitar de mi lista ' : 'Añadir a mi lista ') + title(v)}
        onClick={() => save(v)}
      >
        <Icon name={active ? 'check' : 'plus'} />
      </button>
    </article>
  )
}
export function Shelf({
  label,
  items,
  href,
  progress,
}: {
  label: string
  items: Item[]
  href?: string
  progress?: Progress[]
}) {
  const row = useRef<HTMLDivElement>(null)
  const [bounds, set] = useState([true, false])
  function update() {
    const el = row.current!
    set([el.scrollLeft < 2, el.scrollWidth - el.clientWidth - el.scrollLeft < 3])
  }
  useEffect(() => {
    const watch = new ResizeObserver(update)
    watch.observe(row.current!)
    return () => watch.disconnect()
  }, [items])
  function move(n: number) {
    const el = row.current!
    el.scrollBy({ left: n * el.clientWidth, behavior: 'smooth' })
  }
  return (
    <section className="shelf">
      <div className="heading">
        <h2>{label}</h2>
        <div className="actions">
          {href && (
            <a className="more" href={href}>
              Ver todo <Icon name="caret-right" size={16} />
            </a>
          )}
        </div>
      </div>
      <div className="rail">
        <div className="row" ref={row} onScroll={update}>
          {items.map((v, i) => (
            <Card key={v.contentId} v={v} progress={progress?.[i]} />
          ))}
        </div>
        {[-1, 1].map(
          (n, i) =>
            !bounds[i] && (
              <button
                key={n}
                aria-label={(n === 1 ? 'Siguientes en ' : 'Anteriores en ') + label}
                className={'railButton icon side' + i}
                onClick={() => move(n)}
              >
                <Icon name={i ? 'caret-right' : 'caret-left'} size={26} />
              </button>
            ),
        )}
      </div>
    </section>
  )
}
