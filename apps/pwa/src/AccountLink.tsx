import {
  useState,
  useEffect,
  useRef,
  type FormEvent,
  type ReactNode,
} from 'react'
import { Icon, Avatar, Loader } from './ui'
import './identity.css'
import { Membership, AccountSettings } from './Membership'

export type Account = { username: string; entitled: boolean; plan?: string; expires?: string }
type TV = {
  id: number
  platform: string
  name: string
  last_seen: number | null
}
type LinkInfo = { platform: string; expires: number }
const platform = (s: string) =>
  s === 'android-tv' ? 'Android TV' : s === 'roku' ? 'Roku' : 'Xstream'
const codeFormat = /^[a-zA-Z0-9_-]{24}$/

async function call<T = unknown>(path: string, body?: object): Promise<T> {
  const r = await fetch('/api/v1/' + path, {
    method: body ? 'POST' : 'GET',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await r.json().catch(() => null)
  if (!r.ok || !data)
    throw new Error(
      typeof data?.detail === 'string'
        ? data.detail
        : r.status === 422
          ? 'Revisa los datos e inténtalo de nuevo.'
          : 'No se pudo conectar con Xstream.',
    )
  return data
}

function fromQR(value: string) {
  try {
    const url = new URL(value)
    if (
      url.origin !== location.origin ||
      url.search ||
      url.hash ||
      url.username ||
      url.password
    )
      return ''
    return url.pathname.match(/^\/vincular\/([A-Za-z0-9_-]{24})\/?$/)?.[1] || ''
  } catch {
    return ''
  }
}

function Scanner({ exit }: { exit: () => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const [notice, say] = useState(
    'Escanea el QR de Vincular TV o de un plan en Membresía.',
  )
  const [manual, set] = useState('')
  function accept(value: string) {
    const route = value.startsWith(location.origin + '/') ? value.slice(location.origin.length) : ''
    const plan = route.match(/^\/(?:suscripcion\.html)?(#\/pago\/(?:casa|premium|individual))$/)
    if (plan) {
      location.hash = plan[1]
      return true
    }
    const code = fromQR(value)
    if (!code) {
      say('Este QR no pertenece a Xstream. Escanea el código de la TV.')
      return false
    }
    location.hash = '#/vincular/' + code
    return true
  }
  useEffect(() => {
    let stopped = false,
      stream: MediaStream | undefined,
      timer = 0
    const camera = video.current!
    const canvas = document.createElement('canvas')
    const ctx = canvas.getContext('2d', { willReadFrequently: true })!
    async function start() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: 'environment' } },
          audio: false,
        })
        if (stopped) {
          stream.getTracks().forEach((t) => t.stop())
          return
        }
        camera.srcObject = stream
        await camera.play()
        const { default: decode } = await import('jsqr')
        function scan() {
          if (stopped) return
          if (camera.videoWidth && camera.videoHeight) {
            const s = Math.min(
              1,
              800 / Math.max(camera.videoWidth, camera.videoHeight),
            )
            canvas.width = Math.round(camera.videoWidth * s)
            canvas.height = Math.round(camera.videoHeight * s)
            ctx.drawImage(camera, 0, 0, canvas.width, canvas.height)
            const result = decode(
              ctx.getImageData(0, 0, canvas.width, canvas.height).data,
              canvas.width,
              canvas.height,
            )
            if (result && accept(result.data)) return
          }
          timer = window.setTimeout(scan, 230)
        }
        scan()
      } catch {
        stream?.getTracks().forEach((t) => t.stop())
        if (!stopped)
          say(
            'No pudimos abrir la cámara. Usa la cámara del celular o pega el enlace del QR.',
          )
      }
    }
    start()
    return () => {
      stopped = true
      clearTimeout(timer)
      stream?.getTracks().forEach((t) => t.stop())
      camera.srcObject = null
    }
  }, [])
  return (
    <>
      <h2>Escanea el QR de tu TV</h2>
      <div className="lens">
        <video ref={video} playsInline muted autoPlay />
        <i />
      </div>
      <p role="status">{notice}</p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          accept(manual.trim())
        }}
      >
        <label>
          Enlace del QR
          <input
            value={manual}
            type="url"
            inputMode="url"
            onChange={(e) => set(e.target.value)}
            placeholder="https://ogcorps.com/vincular/…"
            required
          />
        </label>
        <button className="btn primary">Continuar</button>
      </form>
      <button onClick={exit}>Cancelar</button>
    </>
  )
}

let cachedAccount: Account | null | undefined

/** Si la cuenta puede reproducir. Lo recuerda, y así el reproductor no espera a comprobarlo. */
export async function signedIn() {
  if (cachedAccount === undefined) {
    const r = await fetch('/api/v1/accounts/me', { credentials: 'same-origin', cache: 'no-store' }).catch(() => null)
    const data: Account | null | undefined = r?.ok ? await r.json().catch(() => undefined) : undefined
    // Mientras tanto se pudo entrar o salir de la cuenta: manda lo más reciente.
    if (cachedAccount === undefined && data) cachedAccount = data
  }
  return Boolean(cachedAccount?.entitled)
}

export default function AccountLink({
  section = '',
  plan = '',
  code = '',
  children,
  playback = false,
  register = false,
  scan = false,
}: {
  section?: string
  plan?: string
  code?: string
  children?: ReactNode
  playback?: boolean
  register?: boolean
  scan?: boolean
}) {
  const [account, setAccount] = useState<Account | null | undefined>(() => cachedAccount)
  const [summary, setSummary] = useState('')
  useEffect(() => {
    if (section !== 'pago' || !plan) return
    const ac = new AbortController()
    fetch('/api/v1/tv/plans', {signal: ac.signal}).then(r => r.json()).then(data => {
      const p = data.items.find((p: {id:string})=> p.id === plan)
      if (p && !ac.signal.aborted) setSummary(p.name + ' · USD ' + p.price.replace('.',',') + ' al mes')
    }).catch(() => {})
    return () => ac.abort()
  }, [section,plan])
  const [devices, list] = useState<TV[]>([])
  const [info, link] = useState<LinkInfo>()
  const [notice, say] = useState('')
  const [busy, wait] = useState(false)
  const [mode, select] = useState(
    register ? 'register' : scan ? 'scan' : 'login',
  )
  const [show, reveal] = useState(false)
  const [pending, confirm] = useState<number | null>(null)
  const [unavailable, failed] = useState(false)
  const generation = useRef(0)
  async function refresh() {
    const g = ++generation.current
    try {
      const r = await fetch('/api/v1/accounts/me', {
        credentials: 'same-origin',
        cache: 'no-store',
      })
      if (g !== generation.current) return
      if (r.status === 401) {
        cachedAccount = null
        setAccount(null)
        list([])
        return
      }
      if (!r.ok) throw Error()
      const data = await r.json()
      if (g !== generation.current) return
      cachedAccount = data
      setAccount(data)
      if (!children && !code && ['cuenta', 'acceso', 'escanear', 'registro'].includes(section)) {
        const tvs = await call<{ items: TV[] }>('accounts/devices')
        if (g === generation.current) list(tvs.items)
      }
    } catch {
      if (g === generation.current) {
        say('Sin conexión con la cuenta. Vuelve a intentarlo.')
        setAccount(null)
      }
    }
  }
  useEffect(() => {
    refresh()
    const onFocus = () => {
      if (document.visibilityState === 'visible') refresh()
    }
    window.addEventListener('pageshow', onFocus)
    document.addEventListener('visibilitychange', onFocus)
    if (code) {
      if (codeFormat.test(code))
        call<LinkInfo>('roku-links/' + code)
          .then(link)
          .catch(() => failed(true))
      else failed(true)
    }
    return () => {
      generation.current++
      window.removeEventListener('pageshow', onFocus)
      document.removeEventListener('visibilitychange', onFocus)
    }
  }, [code])
  function change(v: string) {
    select(v)
    say('')
    reveal(false)
    confirm(null)
  }
  async function perform(action: () => Promise<void>) {
    if (busy) return
    wait(true)
    say('')
    try {
      await action()
    } catch (e) {
      say(e instanceof Error ? e.message : 'Inténtalo de nuevo.')
    } finally {
      wait(false)
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const username = String(fields.get('username') || '').trim()
    const password = String(fields.get('password') || '')
    perform(async () => {
      if (mode === 'register' && password !== fields.get('confirm'))
        throw Error('Las contraseñas no coinciden.')
      if (mode === 'register') {
        await call('accounts/register', { username, password })
        change('pending')
        location.hash='#/bienvenida/registro'
      } else {
        await call('accounts/login', { username, password })
        window.dispatchEvent(new Event('accountchange'))
        await refresh()
        if (mode !== 'scan') change('account')
      }
    })
  }
  function logout() {
    perform(async () => {
      await call('accounts/logout', {})
      cachedAccount = null
      window.dispatchEvent(new Event('accountchange'))
      generation.current++
      setAccount(null)
      list([])
      change('login')
    })
  }
  if (account === undefined) return <Loader label="Comprobando sesión" />
  if (children && account?.entitled) return <>{children}</>
  if (section === 'planes' || (section === 'pago' && account))
    return <Membership account={account} plan={section === 'pago' ? plan || 'invalid' : ''} logout={logout} />
  if (account && ['ajustes', 'avisos', 'pedidos'].includes(section))
    return <AccountSettings section={section} call={call} />
  const creating = mode === 'register'
  const tv = platform(info?.platform || '')
  const headline = section === 'pago' ? 'Confirma tu cuenta' : code
    ? 'Conecta tu TV'
    : playback
      ? 'Continúa viendo'
      : account
        ? 'Mi cuenta'
        : 'Tu cuenta Xstream'
  const intro = section === 'pago' ? 'Tu selección se conservará al iniciar sesión. Vista previa sin cobros.' : code
    ? 'Comprueba el dispositivo antes de autorizarlo.'
    : playback
      ? 'Inicia sesión para reproducir este contenido.'
      : 'Usa la misma cuenta en la web, en tu celular y en el televisor.'
  const submitButton = (t: string) => (
    <button disabled={busy} className="btn primary">
      {busy ? 'Un momento…' : t}
    </button>
  )
  return (
    <section className="identity wrap">
      <div className="idIntro">
        <img src="/symbol.svg" alt="" width="66" height="56" />
        <h1>{headline}</h1>
        {summary && <h2>{summary}</h2>}
        <p>{intro}</p>
        <div className="idDevices">
          <Icon name="device-mobile" size={32} />
          <b />
          <Icon name="television-simple" size={42} />
        </div>
      </div>
      <div className="idPanel" aria-busy={busy}>
        {mode === 'done' ? (
          <>
            <Icon name="check-circle" size={66} />
            <h2>Televisor autorizado</h2>
            <p>
              Tu {tv} se conectará en unos segundos. Ya puedes volver al
              televisor.
            </p>
            <a className="btn primary" href="/#/acceso">
              Ver dispositivos
            </a>
          </>
        ) : unavailable ? (
          <>
            <h2>Código no disponible</h2>
            <p>
              El enlace venció o ya se usó. Abre Vincular TV otra vez para
              generar un QR nuevo.
            </p>
            <a href="/#/escanear" className="btn primary">
              Escanear otro QR
            </a>
          </>
        ) : !account ? (
          mode === 'pending' ? (
            <>
              <Icon name="clock-counter-clockwise" size={50} />
              <h2>Registro recibido</h2>
              <p>
                El administrador debe activar tu cuenta y tu plan. Después
                podrás iniciar sesión y vincular la TV.
              </p>
              <button className="btn primary" onClick={() => change('login')}>
                Volver al acceso
              </button>
            </>
          ) : (
            <>
              <h2>{creating ? 'Crear cuenta' : 'Iniciar sesión'}</h2>
              <form key={mode} onSubmit={submit}>
                <label>
                  Usuario
                  <input
                    name="username"
                    autoCapitalize="none"
                    autoComplete="username"
                    pattern="[a-zA-Z0-9_.\-]{3,32}"
                    title="De 3 a 32 letras, números, puntos, guiones o guiones bajos"
                    required
                    placeholder="Tu usuario"
                    maxLength={32}
                  />
                </label>
                <label>
                  Contraseña
                  <div className="secret">
                    <input
                      name="password"
                      required
                      minLength={creating ? 10 : 8}
                      maxLength={128}
                      type={show ? 'text' : 'password'}
                      autoComplete={
                        creating ? 'new-password' : 'current-password'
                      }
                      placeholder={
                        creating ? 'Al menos 10 caracteres' : 'Tu contraseña'
                      }
                    />
                    <button
                      type="button"
                      onClick={() => reveal(!show)}
                      aria-label={
                        show ? 'Ocultar contraseña' : 'Ver contraseña'
                      }
                    >
                      <Icon name={show ? 'eye-slash' : 'eye'} />
                    </button>
                  </div>
                </label>
                {creating && (
                  <>
                    <label>
                      Confirmar contraseña
                      <input
                        type="password"
                        required
                        name="confirm"
                        autoComplete="new-password"
                      />
                    </label>
                    <small>
                      El administrador activará tu cuenta y la suscripción.
                    </small>
                  </>
                )}
                {submitButton(creating ? 'Registrarme' : 'Entrar')}
              </form>
              {!creating&&<a className="idSwitch" href="#/recuperar">¿Olvidaste tu contraseña?</a>}
              <a className="idSwitch" href="#/ayuda">Ayuda y configuración</a>
              <button
                disabled={busy}
                className="idSwitch"
                onClick={() => change(creating ? 'login' : 'register')}
              >
                {creating ? 'Ya tengo cuenta' : 'Crear una cuenta'}
              </button>
            </>
          )
        ) : !account.entitled ? (
          <>
            <h2>Plan pendiente</h2>
            <a className="btn primary" href="#/planes">Consultar planes</a>
            <p>
              Hola, {account.username}. Contacta al administrador para activar
              tu suscripción.
            </p>
            <button onClick={logout}>Cerrar sesión</button>
          </>
        ) : code ? (
          <>
            <Icon name="television-simple" size={60} />
            <h2>Vincular {tv}</h2>
            <p>
              Se usará la cuenta <strong>{account.username}</strong>. Autoriza
              solo el código que aparece ahora en tu propio televisor.
            </p>
            <button
              className="btn primary"
              disabled={!info || busy}
              onClick={() =>
                perform(async () => {
                  await call('roku-links/' + code + '/approve', {})
                  change('done')
                })
              }
            >
              Autorizar {tv}
            </button>
            <button onClick={logout}>Usar otra cuenta</button>
            <a href="/#/acceso">Cancelar</a>
          </>
        ) : mode === 'scan' ? (
          <Scanner exit={() => change('account')} />
        ) : mode === 'password' ? (
          <>
            <h2>Cambiar contraseña</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const f = new FormData(e.currentTarget)
                perform(async () => {
                  await call('accounts/password', {
                    current: f.get('current'),
                    new: f.get('new'),
                  })
                  setAccount(null)
                  window.dispatchEvent(new Event('accountchange'))
                  change('login')
                  say('Contraseña actualizada. Vuelve a iniciar sesión.')
                })
              }}
            >
              <label>
                Contraseña actual
                <input
                  required
                  type="password"
                  name="current"
                  autoComplete="current-password"
                />
              </label>
              <label>
                Nueva contraseña
                <input
                  required
                  type="password"
                  minLength={12}
                  maxLength={128}
                  placeholder="Mínimo 12 caracteres"
                  name="new"
                  autoComplete="new-password"
                />
              </label>
              <small>
                Se cerrarán las sesiones y se desconectarán los televisores.
              </small>
              {submitButton('Actualizar contraseña')}
            </form>
            <button onClick={() => change('account')}>Cancelar</button>
          </>
        ) : mode === 'help' ? (
          <>
            <h2>Ayuda y comentarios</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const f = new FormData(e.currentTarget)
                perform(async () => {
                  await call('accounts/feedback', { message: f.get('message') })
                  change('account')
                  say('Comentario enviado.')
                })
              }}
            >
              <label>
                Cuéntanos qué ocurrió
                <textarea required name="message" maxLength={400} />
              </label>
              {submitButton('Enviar comentario')}
            </form>
            <button onClick={() => change('account')}>Cancelar</button>
          </>
        ) : (
          <>
            <div className="idUser">
              <Avatar />
              <div>
                <h2>{account.username}</h2>
                <small>{account.plan || 'Suscripción'} · Activa{account.expires && ' hasta ' + account.expires}</small>
              </div>
            </div>
            <nav className="accountShortcuts" aria-label="Servicios de cuenta">
              {[['planes','crown','Membresía'],['pedidos','receipt','Pedidos'],['ajustes','shield-check','PIN y TV'],['avisos','bell','Avisos']].map(([url, icon, title]) =>
                <a key={url} href={'#/'+url}><Icon name={icon} size={25}/>{title}</a>)}
            </nav>
            <button className="btn primary" onClick={() => change('scan')}>
              <Icon name="corners-out" /> Escanear QR de la TV
            </button>
            <h3>Dispositivos vinculados</h3>
            {!devices.length && <p>Aún no has vinculado un televisor.</p>}
            {devices.map((d) => (
              <div className="idRow" key={d.id}>
                <Icon name="television-simple" />
                <div>
                  <strong>{platform(d.platform)}</strong>
                  <small>
                    {d.last_seen
                      ? new Date(d.last_seen * 1000).toLocaleString('es')
                      : 'Conectado'}
                  </small>
                </div>
                {pending === d.id ? (
                  <>
                    <button
                      disabled={busy}
                      onClick={() =>
                        perform(async () => {
                          await call('accounts/devices/' + d.id + '/revoke', {})
                          await refresh()
                          confirm(null)
                        })
                      }
                    >
                      Confirmar
                    </button>
                    <button onClick={() => confirm(null)} aria-label="Cancelar">
                      <Icon name="x" />
                    </button>
                  </>
                ) : (
                  <button onClick={() => confirm(d.id)}>Desvincular</button>
                )}
              </div>
            ))}
            <div className="idLinks">
              <a href="#/perfiles">Cambiar perfil</a>
              <a href="#/ayuda">Ayuda y configuración</a>
              <a href="#/diagnostico">Comprobar conexión</a>
              <a href="#/perfil">Editar perfil</a>
              <button onClick={() => change('password')}>
                Cambiar contraseña
              </button>
              <button onClick={() => change('help')}>Ayuda</button>
              <button disabled={busy} onClick={logout}>
                Cerrar sesión
              </button>
            </div>
          </>
        )}
        {notice && (
          <p className="idNotice" role="status">
            {notice}
          </p>
        )}
      </div>
    </section>
  )
}
