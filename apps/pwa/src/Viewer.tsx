import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Avatar, Icon, Modal, useApp } from './ui'
import { defaults, type Settings } from './catalog'
import { canPlayHevc } from './hls'
import { call } from './api'
import { version } from '../package.json'
import './viewer.css'

type Profile = Settings & { id: string; genres?: string[] }
const storage = 'xs.viewer.profiles'
function loadProfiles(settings: Settings): Profile[] {
  const first = { ...settings, id: 'main' }
  try {
    const saved = JSON.parse(localStorage.getItem(storage) || 'null')
    if (
      Array.isArray(saved?.list) &&
      saved.list.length &&
      saved.list.every((p: Profile) => typeof p?.name === 'string' && typeof p.id === 'string')
    )
      return saved.list.map((p: Profile) =>
        p.id === saved.active ? { ...p, ...settings, id: p.id } : p,
      )
  } catch {
    /* El almacenamiento es opcional. */
  }
  return [first]
}
// Permite recorrer las filas y columnas con un mando en el navegador de TV.
function moveFocus(e: React.KeyboardEvent<HTMLElement>) {
  if (
    !['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key) ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey
  )
    return
  const focused = e.target
  if (
    !(focused instanceof HTMLElement) ||
    focused.closest('input, textarea, dialog, [role=dialog]')
  )
    return
  const vertical = e.key === 'ArrowUp' || e.key === 'ArrowDown'
  const direction = e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 1
  const center = (el: HTMLElement) => {
    const box = el.getBoundingClientRect()
    return vertical
      ? [box.y + box.height / 2, box.x + box.width / 2]
      : [box.x + box.width / 2, box.y + box.height / 2]
  }
  const [start, cross] = center(focused)
  let best = Infinity
  let next: HTMLElement | undefined
  for (const el of e.currentTarget.querySelectorAll<HTMLElement>(
    'button:enabled,a[href],input:enabled',
  )) {
    const [end, other] = center(el)
    const distance = direction * (end - start)
    const score = distance + 2 * Math.abs(other - cross)
    if (distance > 5 && score < best && el.offsetWidth) {
      best = score
      next = el
    }
  }
  if (next) {
    e.preventDefault()
    next.focus()
  }
}
function surface(kicker: string, title: string, sub: string, children: ReactNode) {
  return (
    <section className="viewer wrap" onKeyDown={moveFocus}>
      <div className="viewerInner">
        <div className="viewerKicker">{kicker}</div>
        <h1>{title}</h1>
        <p>{sub}</p>
        {children}
      </div>
    </section>
  )
}
export function Profiles({ done }: { done: () => void }) {
  const { settings, configure, toast } = useApp()
  const [list, setList] = useState(() => loadProfiles(settings))
  const [manage, managing] = useState(false)
  const [draft, edit] = useState<Profile>()
  const [remove, confirm] = useState(false)
  const [error, warn] = useState('')
  function save(next: Profile[], active: Profile) {
    setList(next)
    const { id, genres, ...preferences } = active
    configure(preferences)
    try {
      localStorage.setItem(storage, JSON.stringify({ active: id, list: next }))
    } catch {
      toast('No se pudieron guardar los perfiles en este dispositivo.')
    }
  }
  function apply(next: Profile[]) {
    const active =
      next.find((p) => p.name === settings.name) || next.find((p) => p.id === draft?.id) || next[0]
    save(next, active)
    edit(undefined)
    confirm(false)
    warn('')
  }
  return surface(
    'Perfiles',
    manage ? 'Administrar perfiles' : '¿Quién está viendo?',
    manage
      ? 'Cambia el nombre y el avatar de cada perfil.'
      : 'Elige un perfil de este dispositivo para empezar.',
    <>
      <div className="viewerProfiles">
        {list.map((p, i) => (
          <button
            key={p.id}
            autoFocus={!i}
            onClick={() => {
              if (manage) edit(p)
              else {
                save(list, p)
                done()
              }
            }}
          >
            <span>
              <Avatar index={p.avatar} />
              {manage && (
                <b>
                  <Icon name="pencil-simple" />
                </b>
              )}
            </span>
            <strong>{p.name}</strong>
          </button>
        ))}
        {list.length < 5 && (
          <button
            onClick={() =>
              edit({
                ...defaults,
                name: '',
                avatar: list.length % 4,
                id: crypto.randomUUID?.() ?? String(Date.now()),
              })
            }
          >
            <span className="addAvatar">
              <Icon name="plus" size={46} />
            </span>
            <strong>Añadir perfil</strong>
          </button>
        )}
      </div>
      <div className="viewerActions">
        <button
          className={'btn ' + (manage ? 'primary' : 'secondary')}
          onClick={() => managing(!manage)}
        >
          <Icon name={manage ? 'check' : 'pencil-simple'} />
          {manage ? 'Listo' : 'Administrar perfiles'}
        </button>
        {!manage && (
          <a className="btn secondary" href="#/cuenta">
            <Icon name="user-circle" />
            Mi cuenta
          </a>
        )}
      </div>
      <a className="viewerHelp" href="#/ayuda">
        Ayuda y configuración <Icon name="caret-right" size={16} />
      </a>
      {draft && (
        <Modal
          title={
            remove
              ? '¿Eliminar este perfil?'
              : list.some((p) => p.id === draft.id)
                ? 'Editar perfil'
                : 'Añadir perfil'
          }
          close={() => {
            edit(undefined)
            confirm(false)
            warn('')
          }}
        >
          {remove ? (
            <>
              <p>Se eliminará {draft.name} de este dispositivo.</p>
              <button
                className="btn primary"
                onClick={() => apply(list.filter((p) => p.id !== draft.id))}
              >
                Eliminar perfil
              </button>
            </>
          ) : (
            <form
              className="viewerForm"
              onSubmit={(e) => {
                e.preventDefault()
                const p = { ...draft, name: draft.name.trim() }
                if (
                  !p.name ||
                  list.some((x) => x.id !== p.id && x.name.toLowerCase() === p.name.toLowerCase())
                )
                  return warn('Usa un nombre distinto para cada perfil.')
                apply(
                  list.some((x) => x.id === p.id)
                    ? list.map((x) => (x.id === p.id ? p : x))
                    : [...list, p],
                )
              }}
            >
              <div className="viewerIcons">
                {[0, 1, 2, 3].map((n) => (
                  <button
                    type="button"
                    key={n}
                    aria-label={'Avatar ' + (n + 1)}
                    aria-pressed={draft.avatar === n}
                    onClick={() => edit({ ...draft, avatar: n })}
                  >
                    <Avatar index={n} />
                  </button>
                ))}
              </div>
              <label>
                Nombre del perfil
                <input
                  required
                  maxLength={22}
                  value={draft.name}
                  onChange={(e) => edit({ ...draft, name: e.target.value })}
                />
              </label>
              {error && <p role="alert">{error}</p>}
              <button className="btn primary">Guardar perfil</button>
              {list.length > 1 && list.some((x) => x.id === draft.id) && (
                <button type="button" onClick={() => confirm(true)}>
                  Eliminar perfil
                </button>
              )}
            </form>
          )}
        </Modal>
      )}
    </>,
  )
}

function Welcome({ registered }: { registered: boolean }) {
  const { settings, configure } = useApp()
  const [step, setStep] = useState(0)
  const [genres, choose] = useState<string[]>(
    () => loadProfiles(settings).find((p) => p.name === settings.name)?.genres || [],
  )
  const [language, lang] = useState(settings.language)
  const options = [
    'Acción',
    'Comedia',
    'Drama',
    'Anime',
    'Familia',
    'Documentales',
    'Terror',
    'Ciencia ficción',
  ]
  const languages = [
    ['es', 'Español'],
    ['en', 'Inglés'],
    ['auto', 'Original'],
  ]
  function advance() {
    if (step === 1) {
      configure({ ...settings, language })
      try {
        const saved = JSON.parse(localStorage.getItem(storage) || 'null')
        const id = saved?.active || 'main'
        const list = loadProfiles(settings).map((p) =>
          p.id === id ? { ...p, language, genres } : p,
        )
        localStorage.setItem(storage, JSON.stringify({ active: id, list }))
      } catch {
        /* Continuar aunque el navegador no permita persistencia. */
      }
    }
    setStep(step + 1)
  }
  return surface(
    'Bienvenida · Paso ' + (step + 1) + ' de 3',
    ['¿Qué te gusta ver?', '¿En qué idioma?', 'Lleva Xstream a tu TV'][step],
    [
      'Elige tus géneros favoritos. Puedes cambiar esta selección más adelante.',
      'Elige el audio que prefieres cuando haya varias pistas.',
      'Abre Mi cuenta en tu TV y selecciona Vincular TV. Escanea el QR con tu celular cuando la cuenta esté activa.',
    ][step],
    <>
      {registered && (
        <p role="status">
          Cuenta creada. El administrador debe activar tu cuenta y tu plan antes de reproducir.
        </p>
      )}
      <div className="viewerSteps">
        {[0, 1, 2].map((i) => (
          <i key={i} className={i <= step ? 'on' : ''} />
        ))}
      </div>
      {step < 2 ? (
        <div className="viewerChoices">
          {(step === 0 ? options.map((g) => [g, g]) : languages).map(([key, title]) => {
            const checked = step === 0 ? genres.includes(key) : language === key
            return (
              <button
                key={key}
                aria-pressed={checked}
                onClick={() =>
                  step === 0
                    ? choose(checked ? genres.filter((g) => g !== key) : [...genres, key])
                    : lang(key)
                }
              >
                <Icon name={checked ? 'check-circle' : step ? 'speaker-high' : 'film-slate'} />
                {title}
              </button>
            )
          })}
        </div>
      ) : (
        <Icon name="television-simple" size={90} />
      )}
      <div className="viewerActions">
        {step > 0 && (
          <button className="btn secondary" onClick={() => setStep(step - 1)}>
            Atrás
          </button>
        )}
        {step < 2 ? (
          <button className="btn primary" onClick={advance}>
            Continuar <Icon name="arrow-right" />
          </button>
        ) : (
          <>
            <a className="btn primary" href="#/escanear">
              Escanear QR
            </a>
            <a className="btn secondary" href="#/">
              Más tarde
            </a>
          </>
        )}
      </div>
    </>,
  )
}

function Recovery() {
  const [step, next] = useState(0)
  const [email, setEmail] = useState('')
  const [msg, say] = useState('')
  return surface(
    'Acceso · Simulación',
    ['Recuperar contraseña', 'Verifica tu correo', 'Nueva contraseña', 'Verificación completada'][
      step
    ],
    [
      'Usa un correo de ejemplo. No se enviará ningún mensaje.',
      'Código de prueba para ' + email + ' · 123456',
      'Usa una contraseña de ejemplo de al menos 8 caracteres.',
      'La prueba terminó. Tu contraseña real sigue igual.',
    ][step],
    step === 3 ? (
      <a href="#/acceso" className="btn primary">
        Volver al acceso
      </a>
    ) : (
      <form
        className="viewerForm viewerPanel"
        key={step}
        onSubmit={(e) => {
          e.preventDefault()
          const data = new FormData(e.currentTarget)
          if (step === 1 && data.get('otp') !== '123456')
            return say('Código incorrecto. Prueba con 123456.')
          if (step === 2 && data.get('password') !== data.get('repeat'))
            return say('Las contraseñas no coinciden.')
          say('')
          next(step + 1)
        }}
      >
        {step === 0 ? (
          <label>
            Correo electrónico
            <input
              required
              type="email"
              autoComplete="off"
              value={email}
              placeholder="nombre@example.com"
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
        ) : step === 1 ? (
          <label>
            Código de seis dígitos
            <input
              name="otp"
              inputMode="numeric"
              autoComplete="off"
              pattern="[0-9]{6}"
              maxLength={6}
              required
              placeholder="000000"
            />
          </label>
        ) : (
          <>
            <label>
              Contraseña de prueba
              <input
                name="password"
                autoComplete="new-password"
                type="password"
                required
                minLength={8}
              />
            </label>
            <label>
              Confirmar contraseña
              <input
                name="repeat"
                autoComplete="new-password"
                type="password"
                required
                minLength={8}
              />
            </label>
          </>
        )}
        {msg && <p role="status">{msg}</p>}
        <button className="btn primary">
          {['Continuar', 'Verificar código', 'Simular cambio'][step]}
        </button>
        {step === 1 && (
          <button type="button" onClick={() => say('Código de prueba renovado · 123456')}>
            Reenviar código
          </button>
        )}
        {step ? (
          <button
            type="button"
            onClick={() => {
              say('')
              next(step - 1)
            }}
          >
            Atrás
          </button>
        ) : (
          <a href="#/acceso">Volver al acceso</a>
        )}
      </form>
    ),
  )
}

function Diagnostics() {
  const [result, set] = useState('')
  const [attempt, retry] = useState(0)
  const [sent, send] = useState(false)
  useEffect(() => {
    const ac = new AbortController()
    const start = performance.now()
    const timeout = window.setTimeout(() => ac.abort(), 6000)
    let active = true
    fetch('/logo.svg', { cache: 'no-store', signal: ac.signal })
      .then(async (r) => {
        if (!r.ok) throw Error()
        await r.arrayBuffer()
        if (active) set(Math.round(performance.now() - start) + ' ms')
      })
      .catch(() => {
        if (active) set('Sin respuesta')
      })
      .finally(() => window.clearTimeout(timeout))
    return () => {
      active = false
      ac.abort()
      window.clearTimeout(timeout)
    }
  }, [attempt])
  return surface(
    'Ayuda · Reproducción',
    'Comprobar conexión',
    'Medimos la respuesta del servidor de recursos de Xstream desde este dispositivo.',
    <div className="viewerPanel" aria-live="polite">
      <div>
        <Icon name="speedometer" />
        Latencia de red <strong>{result || 'Midiendo…'}</strong>
      </div>
      <div>
        <Icon name="film-strip" />
        Códec compatible <strong>{canPlayHevc() ? 'HEVC' : 'H.264'}</strong>
      </div>
      <div>
        <Icon name="devices" />
        Aplicación <strong>PWA · {version}</strong>
      </div>
      <button
        className="btn primary"
        disabled={!result}
        onClick={() => {
          set('')
          send(false)
          retry(attempt + 1)
        }}
      >
        Volver a comprobar
      </button>
      <button className="btn secondary" disabled={!result || sent} onClick={() => send(true)}>
        Enviar a soporte · Simulación
      </button>
      {sent && <p>Diagnóstico preparado en este dispositivo. No se ha enviado.</p>}
      <a href="#/ayuda">Volver a Ayuda</a>
    </div>,
  )
}
const screens = [
  ['perfiles', 'user-circle', 'Cambiar perfil'],
  ['bienvenida', 'heart', 'Preferencias de bienvenida'],
  ['recuperar', 'key', 'Recuperar contraseña'],
  ['diagnostico', 'speedometer', 'Comprobar conexión'],
  ['actualizacion', 'download-simple', 'Actualización disponible'],
  ['actualizacion/obligatoria', 'warning-circle', 'Actualización obligatoria'],
  ['mantenimiento', 'gear', 'Mantenimiento'],
  ['limite', 'devices', 'Límite de pantallas'],
]
export const viewerRoutes = ['ayuda', ...screens.map(([id]) => id.split('/')[0])]
export function Viewer({ route, slug, done }: { route: string; slug?: string; done: () => void }) {
  const [device, disconnect] = useState('')
  if (route === 'perfiles') return <Profiles done={done} />
  if (route === 'bienvenida') return <Welcome registered={slug === 'registro'} />
  if (route === 'recuperar') return <Recovery />
  if (route === 'diagnostico') return <Diagnostics />
  if (route === 'limite')
    return surface(
      'Plan Casa · Vista previa',
      'Límite de pantallas alcanzado',
      'Ya hay dos reproducciones activas. Elige cuál detener o mejora tu plan.',
      <div className="viewerPanel">
        {device ? (
          <p role="status">
            Simulación completada con {device}. No se desconectó ningún dispositivo.
          </p>
        ) : (
          ['Roku · Sala', 'Android TV · Habitación'].map((name, i) => (
            <div key={name}>
              <Icon name="television-simple" />
              <span>
                {name}
                <small>{i ? 'Serie · Episodio 3' : 'TV en vivo'}</small>
              </span>
              <button className="btn secondary" onClick={() => disconnect(name)}>
                Desconectar y ver aquí
              </button>
            </div>
          ))
        )}
        <a className="btn primary" href="#/planes">
          Mejorar plan
        </a>
        <a href="#/ayuda">Volver</a>
      </div>,
    )
  if (route === 'actualizacion' || route === 'mantenimiento') {
    const maintenance = route === 'mantenimiento',
      required = slug === 'obligatoria'
    return surface(
      'Xstream · Vista previa',
      maintenance
        ? 'Volvemos pronto'
        : required
          ? 'Actualiza para continuar'
          : 'Hay una nueva versión',
      maintenance
        ? 'Estamos realizando tareas de mantenimiento. Vuelve a intentarlo en unos minutos.'
        : 'Versión instalada · ' +
            version +
            '. ' +
            (required
              ? 'Esta actualización es necesaria para reproducir.'
              : 'Puedes instalar la nueva versión cuando quieras.'),
      <div className="viewerActions">
        <button className="btn primary" onClick={() => location.reload()}>
          {maintenance ? 'Reintentar' : 'Recargar aplicación'}
        </button>
        <a href={required || maintenance ? '#/ayuda' : '#/'} className="btn secondary">
          {required || maintenance ? 'Salir de la vista previa' : 'Más tarde'}
        </a>
      </div>,
    )
  }
  return surface(
    'Mi cuenta',
    'Ayuda y configuración',
    'Perfiles, reproducción y vistas previas del servicio.',
    <div className="viewerChoices helpChoices">
      {screens.map(([key, icon, title]) => (
        <a href={'#/' + key} key={key}>
          <Icon name={icon} />
          {title}
          <Icon name="caret-right" size={17} />
        </a>
      ))}
    </div>,
  )
}

const reasons = ['No carga', 'Audio/Subtítulos desfasados', 'Mala calidad', 'Episodio incorrecto', 'Otro problema']
export function Report({
  contentId,
  episode,
  title,
}: {
  contentId: string
  episode?: number
  title: string
}) {
  const [info, show] = useState<{ codec?: string; startup_ms?: number } | null>(null)
  const [reason, choose] = useState('')
  const [state, set] = useState<'' | 'sending' | 'sent'>('')
  const [error, say] = useState('')
  function close() {
    show(null)
    choose('')
    set('')
    say('')
  }
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const message = String(new FormData(e.currentTarget).get('message'))
    set('sending')
    say('')
    try {
      await call('accounts/feedback', {
        reason,
        message,
        // Un canal sin clave se identifica por un código que la API no admite: va sin él.
        content: /^[\w-]{1,128}$/.test(contentId) ? contentId : '',
        episode,
        ...info,
      })
      set('sent')
    } catch (e) {
      set('')
      say(e instanceof Error ? e.message : 'No se pudo enviar. Inténtalo de nuevo.')
    }
  }
  return (
    <>
      <button
        className="viewerReport"
        onClick={() => {
          const data = document.querySelector('video')?.dataset
          show({ codec: data?.codec, startup_ms: Number(data?.startupMs) || undefined })
        }}
      >
        <Icon name="warning-circle" size={19} />
        Reportar problema
      </button>
      {info && (
        <Modal title="Reportar problema" close={close}>
          {state === 'sent' ? (
            <div className="viewerForm">
              <p role="status">Gracias por avisar. Verás la respuesta en Avisos de cuenta.</p>
              <button className="btn primary" autoFocus onClick={close}>
                Listo
              </button>
            </div>
          ) : (
            <form className="viewerForm" onSubmit={send}>
              <strong>
                {title}
                {episode ? ' · Episodio ' + episode : ''}
              </strong>
              <div className="viewerReasons" role="group" aria-label="Qué ocurre">
                {reasons.map((text) => (
                  <button
                    type="button"
                    className="btn secondary"
                    key={text}
                    aria-pressed={reason === text}
                    onClick={() => choose(text)}
                  >
                    {text}
                  </button>
                ))}
              </div>
              <label>
                Cuéntanos más (opcional)
                <textarea name="message" maxLength={400} rows={3} />
              </label>
              <small>
                Enviaremos también el título
                {info.codec ? ', el códec (' + info.codec + ')' : ''}
                {info.startup_ms ? ', lo que tardó en arrancar' : ''} y tu navegador.
              </small>
              {error && <p role="alert">{error}</p>}
              <button className="btn primary" disabled={!reason || state === 'sending'}>
                {state === 'sending' ? 'Enviando…' : 'Enviar reporte'}
              </button>
            </form>
          )}
        </Modal>
      )}
    </>
  )
}
