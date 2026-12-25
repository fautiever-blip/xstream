import { useState, useRef, useEffect } from 'react'
import { getFeatured } from './api'
import { selection, title, getVod, preloadDetailsChunk, preloadMedia, type Item } from './catalog'
import { canPlayHevc, preloadHlsEngine } from './hls'
import { Icon, Notice, Save, Meta, Shelf, detail, play, useApp, Banner } from './ui'
export const collections: Record<string, { label: string; items: typeof selection }> = {
  tendencias: {
    label: 'Tendencias ahora',
    items: [1, 2, 3, 4, 5, 6, 10, 11, 8, 12, 7, 9, 13].map((i) => selection[i]),
  },
  series: { label: 'Series imprescindibles', items: selection.slice(14, 25) },
  estrenos: { label: 'Nuevas incorporaciones', items: selection.slice(38, 45).reverse() },
}
function Dune() {
  return (
    <svg viewBox="0 0 432 110" className="dune" role="img" aria-label="Dune Parte dos">
      <g fill="none" stroke="currentColor" strokeWidth="4.2">
        <path d="M1 4h20a31 31 0 0 1 0 62H1M111 3v30a33 33 0 0 0 66 0V3M238 68V37a33 33 0 0 1 66 0v31M421 4h-24a31 31 0 0 0 0 62h24" />
      </g>
      <path fill="currentColor" d="m339 35 62-2 31 2-31 2Z" />
      <text
        x="220"
        y="107"
        fontSize="17"
        fontWeight="600"
        textAnchor="middle"
        letterSpacing="10"
        fill="currentColor"
      >
        PARTE DOS
      </text>
    </svg>
  )
}
function Hero() {
  const [page, set] = useState(0),
    start = useRef([0, 0])
  const v = selection[page],
    change = (n: number) => set((page + n + 3) % 3)
  return (
    <section
      aria-label="Destacados"
      className={'hero hero' + page}
      onTouchStart={(e) => {
        start.current = [e.touches[0].clientX, e.touches[0].clientY]
      }}
      onTouchEnd={(e) => {
        const dx = e.changedTouches[0].clientX - start.current[0]
        if (
          Math.abs(dx) > 55 &&
          Math.abs(dx) > Math.abs(e.changedTouches[0].clientY - start.current[1]) * 1.5
        )
          change(dx < 0 ? 1 : -1)
      }}
    >
      <Banner key={v.contentId} item={v} className="heroImg" />
      <div className="heroInner wrap">
        <div className="feature" key={v.name} aria-live="polite">
          <h1>
            <a href={detail(v)} aria-label={'Detalles de ' + title(v)}>
              {page === 0 ? <Dune /> : title(v)}
            </a>
          </h1>
          <Meta v={v} />
          <p>{v.description}</p>
          <div className="buttons">
            <a
              className="btn primary"
              href={play(v)}
              onPointerEnter={() => {
                preloadDetailsChunk()
                preloadHlsEngine().catch(() => {})
                preloadMedia('vod', v.contentId, { episode: 1, hevc: canPlayHevc() })
              }}
              onFocus={() => {
                preloadDetailsChunk()
                preloadHlsEngine().catch(() => {})
              }}
            >
              <Icon name="play" variant="solid" size={22} />
              Reproducir
            </a>
            <Save v={v} />
          </div>
        </div>
        <div className="slides">
          <button className="icon round" aria-label="Destacado anterior" onClick={() => change(-1)}>
            <Icon name="caret-left" />
          </button>
          <div className="dots">
            {selection.slice(0, 3).map((item, i) => (
              <button
                key={i}
                aria-label={'Mostrar ' + title(item)}
                aria-pressed={page === i}
                onClick={() => set(i)}
              >
                <i />
              </button>
            ))}
          </div>
          <button className="icon round" aria-label="Siguiente destacado" onClick={() => change(1)}>
            <Icon name="caret-right" />
          </button>
        </div>
      </div>
    </section>
  )
}
function Shelves() {
  const [rows, setRows] = useState<{ label: string; items: Item[]; href: string }[]>([])
  const [stale, setStale] = useState(''),
    [attempt, retry] = useState(0)
  useEffect(() => {
    const ac = new AbortController()
    const cached = {
      fresh: attempt > 0,
      onStale: (e: Error) => setStale(e.message + ' Mostrando el catálogo guardado.'),
    }
    setStale('')
    Promise.allSettled([
      getVod({ type: 'movie', sort: 'recent', limit: 18 }, ac.signal, cached),
      getVod({ type: 'teleplay', sort: 'recent', limit: 18 }, ac.signal, cached),
      getVod({ genre: 'Animation', sort: 'recent', limit: 18 }, ac.signal, cached),
      getFeatured(ac.signal, cached),
    ]).then(([m, s, a, f]) => {
      if (ac.signal.aborted) return
      const next: { label: string; items: Item[]; href: string }[] = []
      if (f.status === 'fulfilled' && f.value.items.length)
        next.push({ label: 'Destacados', items: f.value.items, href: '#/catalogo' })
      if (m.status === 'fulfilled')
        next.push({ label: 'Películas', items: m.value.items, href: '#/catalogo?type=movie' })
      if (s.status === 'fulfilled')
        next.push({ label: 'Series', items: s.value.items, href: '#/catalogo?type=teleplay' })
      if (a.status === 'fulfilled')
        next.push({ label: 'Animación', items: a.value.items, href: '#/catalogo?genre=Animation' })
      setRows(next)
    })
    return () => ac.abort()
  }, [attempt])
  return (
    <>
      {stale && <Notice retry={() => retry(attempt + 1)}>{stale}</Notice>}
      {rows.map((r) => (
        <Shelf key={r.label} label={r.label} items={r.items} href={r.href} />
      ))}
    </>
  )
}

export default function Home() {
  const { history } = useApp()
  return (
    <>
      <Hero />
      <div className="wrap homeRows">
        {history.length > 0 && (
          <Shelf label="Seguir viendo" items={history.map((h) => h.item)} progress={history} />
        )}
        <Shelves />
        <a href="#/tv" className="liveBanner">
          <Icon name="broadcast" size={54} />
          <span>
            <strong>TV en vivo</strong>Explora la guía de canales
          </span>
          <Icon name="arrow-right" size={26} />
        </a>
      </div>
    </>
  )
}
