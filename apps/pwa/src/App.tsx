import Install from './Install'
import AccountLink from './AccountLink'
import { enrich } from './catalog'
import { Select } from './Select'
import { useState, useEffect, useRef } from 'react'

import { type Settings, type Progress, type Item, defaults } from './catalog'
import { Logo, Icon, Avatar, AppState, useApp, Modal, later } from './ui'
import Home from './Home'
import { Viewer, viewerRoutes } from './Viewer'
import { replaceRoute } from './navigation'
const Browse = later(() => import('./Browse').then((m) => m.Browse))
const Live = later(() => import('./Browse').then((m) => m.Live))
const Details = later(() => import('./Details').then((m) => m.default))
const Brand = later(() => import('./Brand').then((m) => m.default))
function useLocal<T>(key: string, initial: T) {
  const [value, set] = useState<T>(() => {
    try {
      return (
        JSON.parse(localStorage.getItem('xs.1.' + key) || 'null') ?? initial
      )
    } catch {
      return initial
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem('xs.1.' + key, JSON.stringify(value))
    } catch {
      window.dispatchEvent(new Event('quota'))
    }
  }, [value, key])
  return [value, set] as const
}
const pages = [
  ['', 'Inicio', 'house'],
  ['catalogo', 'Catálogo', 'squares-four'],
  ['tv', 'TV en vivo', 'television-simple'],
  ['lista', 'Mi lista', 'bookmark'],
]
function Header({ route, scrolled, unread }: { route: string; scrolled: boolean; unread: number }) {
  const { settings, configure } = useApp()
  const [open, set] = useState(false)
  const links = pages.map(([slug, label, icon]) => (
    <a
      key={slug}
      href={'#/' + slug}
      onKeyDown={(e)=>{
        if(!['ArrowLeft','ArrowRight'].includes(e.key)||e.altKey||e.metaKey||e.ctrlKey)return
        e.preventDefault()
        const siblings=Array.from(e.currentTarget.parentElement!.querySelectorAll('a'))
        const target=siblings[(siblings.indexOf(e.currentTarget)+(e.key==='ArrowRight'?1:-1)+siblings.length)%siblings.length]
        target.focus({preventScroll:true})
        replaceRoute(target.hash)
      }}
      aria-current={
        route === slug ||
        (slug === 'catalogo' && ['coleccion', 'buscar'].includes(route))
          ? 'page'
          : undefined
      }
    >
      <Icon name={icon} size={24} />
      {slug === 'tv' && <i />}
      {label}
    </a>
  ))
  return (
    <>
      <header className={scrolled || route ? 'solid' : ''}>
        <div className="wrap bar">
          <Logo />
          <nav aria-label="Principal">{links}</nav>
          <div className="tools">
            <Install />
            <a href="#/buscar" className="icon" aria-label="Buscar">
              <Icon name="magnifying-glass" size={26} />
            </a>
            <button
              className="icon bell"
              aria-label={unread ? 'Notificaciones, ' + unread + ' sin leer' : 'Notificaciones'}
              onClick={() => {
                set(true)
                configure({ ...settings, watched: true })
              }}
            >
              <Icon name="bell" size={25} />
              {(unread > 0 || !settings.watched) && <i />}
            </button>
            <a href="#/perfiles" className="profile" aria-label="Cambiar perfil o abrir Mi cuenta">
              <Avatar index={settings.avatar} />
              <Icon name="caret-down" size={16} />
            </a>
          </div>
        </div>
      </header>
      <nav className="bottom" aria-label="Navegación móvil">
        {links}
      </nav>
      {open && (
        <Modal title="Notificaciones" close={() => set(false)}>
          <a
            className="news"
            href="#/coleccion/estrenos"
            onClick={() => set(false)}
          >
            <Icon name="film-strip" size={31} />
            <span>
              <strong>Nuevas incorporaciones</strong>Superman, Mickey 17 y cinco
              títulos más en el catálogo.
            </span>
            <Icon name="caret-right" />
          </a>
          <a className="news" href="#/avisos" onClick={() => set(false)}>
            <Icon name="bell" size={31} />
            <span><strong>Avisos de cuenta</strong>{unread ? unread + ' sin leer, con las respuestas de soporte.' : 'Mensajes de tu cuenta y respuestas de soporte.'}</span>
            <Icon name="caret-right" />
          </a>
          <a className="news" href="#/cuenta" onClick={() => set(false)}>
            <Icon name="device-mobile" size={31} />
            <span>
              <strong>Personaliza tu perfil</strong>Elige el idioma y la calidad
              de reproducción.
            </span>
            <Icon name="caret-right" />
          </a>
        </Modal>
      )}
    </>
  )
}
function Footer() {
  const [section, set] = useState('')
  const { history, track } = useApp()
  return (
    <footer className="wrap">
      <div className="foot">
        <Logo />
        <div>
          <a href="#/cuenta">Mi cuenta</a>
          <button onClick={() => set('Ayuda')}>Ayuda</button>
          <button onClick={() => set('Privacidad')}>Privacidad</button>
          <a href="#/marca">Marca</a>
        </div>
        <small>© 2026 Xstream</small>
      </div>
      {section && (
        <Modal title={section} close={() => set('')}>
          {section === 'Ayuda' ? (
            <>
              <h3>Instalar Xstream</h3>
              <p>
                En Safari, abre Compartir y elige Añadir a pantalla de inicio.
                En Chrome, abre el menú y selecciona Instalar aplicación.
              </p>
              <h3>Si el vídeo no arranca</h3>
              <p>
                Comprueba tu conexión y elige 720p. La versión Full HD puede
                tardar más de un minuto. La guía de TV identifica con «En vivo»
                los canales con señal conectada.
              </p>
            </>
          ) : (
            <>
              <p>
                El perfil es local. Mi lista y el historial se sincronizan con
                tu cuenta. Cualquier persona con acceso al dispositivo puede
                verlos. Las búsquedas y solicitudes de vídeo se envían al
                servidor de Xstream y las carátulas pueden cargarse desde
                servidores externos.
              </p>
              {history.length > 0 && (
                <button
                  className="btn secondary"
                  onClick={() => {
                    track(null)
                    set('')
                  }}
                >
                  Borrar historial
                </button>
              )}
            </>
          )}
        </Modal>
      )}
    </footer>
  )
}
function Account() {
  const { settings, configure, toast, list, history, track, favorites } =
    useApp()
  const [draft, edit] = useState(settings),
    [confirm, set] = useState(false)
  return (
    <div className="wrap page account">
      <h1>Mi perfil</h1>
      <div className="accountGrid">
        <aside>
          <Avatar index={settings.avatar} />
          <h2>{settings.name}</h2>
          <p>Perfil local · Este dispositivo</p>
          <a href="#/acceso">Administrar mi cuenta</a>
          <a href="#/lista">
            Mi lista <b>{list.length}</b>
          </a>
          <a href="#/tv/favoritos">
            Canales favoritos <b>{favorites.length}</b>
          </a>
          <button disabled={!history.length} onClick={() => set(true)}>
            Borrar historial <Icon name="trash" />
          </button>
        </aside>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (!draft.name.trim()) return
            configure({
              ...draft,
              watched: settings.watched,
              name: draft.name.trim(),
            })
            toast('Cambios guardados')
          }}
        >
          <h2>Personalizar perfil</h2>
          <label>
            Nombre
            <input
              value={draft.name}
              required
              maxLength={25}
              onChange={(e) => edit({ ...draft, name: e.target.value })}
            />
          </label>
          <div className="avatars">
            {[0, 1, 2, 3].map((index) => (
              <button
                key={index}
                type="button"
                aria-label={'Avatar ' + (index + 1)}
                aria-pressed={draft.avatar === index}
                onClick={() => edit({ ...draft, avatar: index })}
              >
                <Avatar index={index} />
              </button>
            ))}
          </div>
          <h2>Reproducción</h2>
          <Select
            caption
            label="Calidad de películas"
            value="720"
            set={(quality) => edit({ ...draft, quality })}
            options={{ '720': 'HD · 720p' }}
          />
          <Select
            caption
            label="Audio preferido"
            value={draft.language}
            set={(language) => edit({ ...draft, language })}
            options={{ es: 'Español', en: 'Inglés', auto: 'Predeterminado' }}
          />
          <label className="check">
            <input
              type="checkbox"
              checked={draft.subs}
              onChange={(e) => edit({ ...draft, subs: e.target.checked })}
            />
            Activar subtítulos cuando estén disponibles
          </label>
          <button disabled={!draft.name.trim()} className="btn primary">
            Guardar cambios
          </button>
        </form>
      </div>
      {confirm && (
        <Modal title="¿Borrar historial?" close={() => set(false)}>
          <p>Se borrará el historial de todos los dispositivos de tu cuenta.</p>
          <div className="buttons">
            <button className="btn secondary" onClick={() => set(false)}>
              Cancelar
            </button>
            <button
              className="btn primary"
              onClick={() => {
                track(null)
                set(false)
                toast('Historial eliminado')
              }}
            >
              Borrar
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}
function currentLocation() {
  const pair = location.pathname.match(/^\/vincular\/([A-Za-z0-9_-]{24})\/?$/)
  return location.hash || (pair ? '#/vincular/' + pair[1] : '#/')
}

export default function App() {
  const lastBrowse = useRef('#/catalogo')
  const [path, navigate] = useState(currentLocation),
    [scrolled, change] = useState(false)
  const [, route, slug, episode] = path.split('?')[0].split('/')
  const [opening,setOpening]=useState(()=>currentLocation()==='#/')
  const viewerRoute=opening&&!route?'perfiles':route
  const [settings, configure] = useLocal<Settings>('profile', defaults),
    [list, setList] = useState<Item[]>([]),
    [favorites, setFavorites] = useState<string[]>([]),
    [history, setHistory] = useState<Progress[]>([]),
    [unread, setUnread] = useState(0)
  const [message, show] = useState(''),
    timer = useRef(0)
  // Envíos de progreso fallidos seguidos. Hay uno cada seis segundos de vídeo: un fallo suelto lo
  // corrige el siguiente, y si se repite se avisa una sola vez hasta que vuelva a guardarse.
  const unsaved = useRef(0)
  const main = useRef<HTMLElement>(null),
    positions = useRef(new Map<string, number>())
  function toast(s: string) {
    show(s)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => show(''), 2900)
  }
  useEffect(() => {
    // El catálogo y la TV no hacen falta para abrir el inicio: llegan justo después.
    Browse.warm()
    Live.warm()
    const offlineUnavailable = () =>
      toast('No se pudo activar el modo sin conexión.')
    window.addEventListener('offlineUnavailable', offlineUnavailable)
    const onHash = (e: HashChangeEvent) => {
      setOpening(false)
      const oldPath = new URL(e.oldURL).hash || '#/'
      if (
        location.hash.startsWith('#/titulo/') &&
        !/^#\/(ver|titulo)\//.test(oldPath)
      )
        lastBrowse.current = oldPath
      positions.current.set(oldPath, main.current?.scrollTop || 0)
      navigate(currentLocation())
    }
    const quota = () =>
      toast('No se pudieron guardar los cambios en este dispositivo.')
    window.addEventListener('quota', quota)
    window.addEventListener('hashchange', onHash)
    return () => {
      window.removeEventListener('offlineUnavailable', offlineUnavailable)
      window.removeEventListener('hashchange', onHash)
      window.removeEventListener('quota', quota)
    }
  }, [])
  useEffect(() => {
    const y =
      route === 'ver' || (route === 'tv' && slug && slug !== 'favoritos')
        ? 0
        : positions.current.get(path) || 0
    main.current!.scrollTop = y
    change(y > 32)
    const restore = new ResizeObserver(() => {
      if (
        main.current &&
        main.current.scrollHeight > y + main.current.clientHeight
      ) {
        main.current.scrollTop = y
        restore.disconnect()
      }
    })
    if (y && main.current?.firstElementChild)
      restore.observe(main.current.firstElementChild)
    const id = setTimeout(() => restore.disconnect(), 1500)
    document.title =
      'Xstream · ' +
      (pages.find((p) => p[0] === viewerRoute)?.[1] ||
        (
          {
            buscar: 'Buscar',
            perfiles: '¿Quién está viendo?',
            bienvenida: 'Bienvenida',
            ayuda: 'Ayuda y configuración',
            recuperar: 'Recuperar contraseña',
            diagnostico: 'Comprobar conexión',
            actualizacion: 'Actualización',
            mantenimiento: 'Mantenimiento',
            limite: 'Límite de pantallas',
            cuenta: 'Mi cuenta',
            seguridad: 'Seguridad', acceso: 'Iniciar sesión', registro: 'Crear cuenta',
            pago: 'Revisar pago', planes: 'Planes', ajustes: 'Preferencias de TV', avisos: 'Avisos', pedidos: 'Pedidos',
            marca: 'Marca',
            titulo: 'Detalles',
            ver: 'Reproductor',
          } as Record<string, string>
        )[viewerRoute] ||
        'Colección')
    return () => {
      clearTimeout(id)
      restore.disconnect()
    }
  }, [path, route, slug, viewerRoute])
  useEffect(() => {
    let active: AbortController | null = null
    const sync = async () => {
      if (document.hidden) return
      active?.abort()
      const ac = (active = new AbortController())
      try {
        const res = await fetch('/api/v1/accounts/library', {
          signal: ac.signal,
          cache: 'no-store',
        })
        if (res.status === 401) {
          setList([])
          setHistory([])
          setUnread(0)
          return
        }
        if (!res.ok) return
        const data = await res.json()
        if (!ac.signal.aborted) {
          setList(data.list.map(enrich))
          setUnread(data.unread ?? 0)
          setHistory(
            data.history.map((p: Progress) => ({ ...p, item: enrich(p.item) })),
          )
        }
      } catch {
        /* keep the current screen while the connection recovers */
      }
    }
    sync()
    window.addEventListener('accountchange', sync)
    document.addEventListener('visibilitychange', sync)
    return () => {
      active?.abort()
      window.removeEventListener('accountchange', sync)
      document.removeEventListener('visibilitychange', sync)
    }
  }, [route === 'lista'])
  // No avisa de los fallos, lo decide quien llama: el reproductor escribe solo cada pocos segundos.
  async function writeLibrary(data: object, clear = false) {
    try {
      const r = await fetch(
        '/api/v1/accounts/library' + (clear ? '/clear' : ''),
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
          keepalive: true,
        },
      )
      if (r.status === 401) {
        window.dispatchEvent(new Event('accountchange'))
        return 'signin'
      }
      return r.ok ? 'saved' : 'failed'
    } catch {
      return 'failed'
    }
  }
  async function save(v: Item) {
    const found = list.some((x) => x.contentId === v.contentId)
    const result = await writeLibrary({ content: v.contentId, favorite: !found })
    if (result !== 'saved') {
      toast(
        result === 'signin'
          ? 'Inicia sesión para guardar títulos en Mi lista.'
          : 'No se pudo sincronizar tu lista.',
      )
      return
    }
    setList((old) =>
      found
        ? old.filter((x) => x.contentId !== v.contentId)
        : [v, ...old.filter((x) => x.contentId !== v.contentId)],
    )
    toast(found ? 'Eliminado de Mi lista' : 'Añadido a Mi lista')
  }
  useEffect(() => {
    if (route !== 'tv') return
    let active: AbortController | undefined
    const sync = async () => {
      active?.abort()
      const ac = active = new AbortController()
      if (document.hidden) return
      try {
        const r = await fetch('/api/v1/tv/favorites', {cache:'no-store', signal:ac.signal})
        const data = r.ok ? await r.json() : null
        if (!ac.signal.aborted) setFavorites(data?.channels || [])
      } catch { /* A temporary outage should not interrupt playback. */ }
    }
    sync()
    window.addEventListener('accountchange',sync)
    document.addEventListener('visibilitychange',sync)
    return () => {
      active?.abort()
      window.removeEventListener('accountchange',sync)
      document.removeEventListener('visibilitychange',sync)
    }
  },[route])
  async function favorite(key: string) {
    const present = !favorites.includes(key)
    try {
      const result = await fetch('/api/v1/tv/favorites', {
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({code:key,present})
      })
      if (!result.ok) throw Error()
      setFavorites(old => present ? [key,...old.filter(k=>k!==key)] : old.filter(k=>k!==key))
      toast(present ? 'Canal guardado en tu cuenta' : 'Canal eliminado de favoritos')
    } catch { toast('No se pudo guardar el cambio en tu cuenta.') }
  }
  function track(p: Progress | null) {
    if (p)
      void writeLibrary({
        content: p.item.contentId,
        position: Math.round(p.time * 1000),
        duration: Math.round(p.duration * 1000),
        episode: p.episode,
      }).then((result) => {
        if (result === 'saved') unsaved.current = 0
        else if (result === 'failed' && ++unsaved.current === 2)
          toast('No se pudo guardar tu progreso.')
      })
    else
      void writeLibrary({}, true).then((result) => {
        if (result === 'failed') toast('No se pudo sincronizar tu lista.')
      })
    setHistory((old) => {
      if (!p) return []
      const rest = old.filter((x) => x.item.contentId !== p.item.contentId)
      return p.time >= p.duration - 5 ? rest : [p, ...rest].slice(0, 24)
    })
  }
  return (
    <AppState.Provider
      value={{
        settings,
        configure,
        toast,
        save,
        list,
        favorites,
        favorite,
        history,
        track,
      }}
    >
      <Header route={route} scrolled={scrolled} unread={unread} />
      <main ref={main} onScroll={(e) => change(e.currentTarget.scrollTop > 32)}>
        <div key={route === 'tv' ? 'tv' : path} className="screen">
          {viewerRoutes.includes(viewerRoute) ? (
            <Viewer route={viewerRoute} slug={slug} done={()=>{setOpening(false);if(route)replaceRoute('#/')}}/>
          ) : route === 'tv' ? (
            <AccountLink playback>
              <Live
                favoritesOnly={slug === 'favoritos'}
                channelId={slug || ''}
              />
            </AccountLink>
          ) : [
              'cuenta', 'seguridad', 'planes', 'pago', 'ajustes', 'avisos', 'pedidos',
              'vincular',
              'acceso',
              'registro',
              'escanear',
            ].includes(route) ? (
            <AccountLink
              section={route}
              plan={slug}
              code={route === 'vincular' ? slug : undefined}
              register={route === 'registro'}
              scan={route === 'escanear'}
            />
          ) : route === 'perfil' ? (
            <AccountLink>
              <Account />
            </AccountLink>
          ) : route === 'marca' ? (
            <Brand />
          ) : ['catalogo', 'buscar', 'lista', 'coleccion'].includes(route) ? (
            <Browse route={route} slug={slug} />
          ) : route === 'ver' ? (
            <AccountLink playback>
              <Details
                back={lastBrowse.current}
                id={slug}
                watching
                episode={Math.max(1, Number(episode) || 1)}
              />
            </AccountLink>
          ) : route === 'titulo' ? (
            <Details
              back={lastBrowse.current}
              id={slug}
              watching={false}
              episode={Math.max(1, Number(episode) || 1)}
            />
          ) : (
            <Home />
          )}
        </div>
        {!viewerRoutes.includes(viewerRoute)&&<Footer />}
      </main>
      {message && (
        <div role="status" className="toast">
          <Icon
            name={message.startsWith('No ') ? 'warning-circle' : 'check-circle'}
          />
          {message}
          <button
            className="icon"
            aria-label="Cerrar aviso"
            onClick={() => show('')}
          >
            <Icon name="x" size={16} />
          </button>
        </div>
      )}
    </AppState.Provider>
  )
}
