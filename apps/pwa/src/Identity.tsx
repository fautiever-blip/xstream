import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Icon } from './ui'
import { call } from './api'
import './identity.css'

export type Held = { state: string; ticket: string }
type Session = { id: string; agent: string | null; since: number; seen: number | null; current: boolean }
type Safety = { email: string | null; secondStep: boolean; spare: number; sessions: Session[] }

/** Una petición a la vez, con su aviso. */
export function useTask() {
  const [busy, wait] = useState(false)
  const [notice, say] = useState('')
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
  return { busy, notice, say, perform }
}

const values = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault()
  const data = new FormData(event.currentTarget)
  return (name: string) => String(data.get(name) ?? '')
}

export function PasswordField({ label = 'Contraseña', name = 'password', fresh = false }) {
  const [show, reveal] = useState(false)
  return (
    <label>
      {label}
      <div className="secret">
        <input
          name={name}
          required
          minLength={fresh ? 12 : undefined}
          maxLength={128}
          type={show ? 'text' : 'password'}
          autoComplete={fresh ? 'new-password' : 'current-password'}
        />
        <button
          type="button"
          onClick={() => reveal(!show)}
          aria-label={show ? 'Ocultar contraseña' : 'Ver contraseña'}
        >
          <Icon name={show ? 'eye-slash' : 'eye'} />
        </button>
      </div>
      {fresh && <small>Al menos 12 caracteres. Tres palabras seguidas sirven.</small>}
    </label>
  )
}

export function EmailField({ value }: { value?: string }) {
  return (
    <label>
      Correo electrónico
      <input
        name="email"
        type="email"
        autoComplete="email"
        required
        maxLength={254}
        defaultValue={value}
        placeholder="nombre@correo.com"
      />
    </label>
  )
}

/** El código que llega por correo, y pedir otro cuando pasa un rato. */
export function EmailCode({ held, say }: { held: Held; say: (text: string) => void }) {
  const [left, count] = useState(45)
  useEffect(() => {
    if (!left) return
    const timer = window.setTimeout(() => count(left - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [left])
  return (
    <>
      <label>
        Código de seis cifras
        <input
          name="code"
          className="idCode"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{6}"
          maxLength={6}
          required
          autoFocus
          placeholder="000000"
        />
      </label>
      <button
        type="button"
        className="idSwitch"
        disabled={left > 0}
        onClick={() => {
          count(45)
          call('accounts/code', { ticket: held.ticket })
            .then(() => say('Te hemos enviado otro código.'))
            .catch((e: Error) => say(e.message))
        }}
      >
        {left ? 'Enviar otro código en ' + left + ' s' : 'Enviar otro código'}
      </button>
    </>
  )
}

export function Notice({ text }: { text: string }) {
  const box = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    box.current?.scrollIntoView({ block: 'nearest' })
  }, [text])
  return text ? (
    <p className="idNotice" role="status" ref={box}>
      {text}
    </p>
  ) : null
}

/** Recuperar la contraseña con un código de correo, o con el enlace que da el administrador. */
export function Recovery({ link = '' }: { link?: string }) {
  const { busy, notice, say, perform } = useTask()
  const [email, setEmail] = useState('')
  const [held, hold] = useState<Held | null>(link ? { state: 'link', ticket: link } : null)
  const [done, finish] = useState(false)
  return (
    <section className="identity wrap">
      <div className="idIntro">
        <img src="/symbol.svg" alt="" width="66" height="56" />
        <h1>Recupera tu cuenta</h1>
        <p>Elige una contraseña nueva. Se cerrarán las sesiones abiertas y tendrás que volver a vincular tus teles.</p>
      </div>
      <div className="idPanel" aria-busy={busy}>
        {done ? (
          <>
            <Icon name="check-circle" size={66} />
            <h2>Contraseña cambiada</h2>
            <p>Ya puedes entrar con la nueva.</p>
            <a className="btn primary" href="#/acceso">
              Iniciar sesión
            </a>
          </>
        ) : !held ? (
          <>
            <h2>¿Cuál es tu correo?</h2>
            <form
              onSubmit={(e) => {
                const field = values(e)
                perform(async () => {
                  const address = field('email').trim()
                  hold(await call<Held>('accounts/recover', { email: address }))
                  setEmail(address)
                })
              }}
            >
              <EmailField value={email} />
              <button className="btn primary" disabled={busy}>
                {busy ? 'Un momento…' : 'Enviarme un código'}
              </button>
            </form>
            <p>¿Tu cuenta no tiene correo? Escribe a quien te dio el acceso y te pasará un enlace para entrar.</p>
            <a className="idSwitch" href="#/acceso">
              Volver al acceso
            </a>
          </>
        ) : (
          <>
            <h2>Contraseña nueva</h2>
            {!link && (
              <p>
                Si <strong>{email}</strong> tiene una cuenta, le ha llegado un código. Mira también en correo no deseado.
              </p>
            )}
            <form
              onSubmit={(e) => {
                const field = values(e)
                perform(async () => {
                  await call('accounts/reset', {
                    ticket: held.ticket,
                    code: field('code'),
                    password: field('password'),
                  })
                  finish(true)
                  window.dispatchEvent(new Event('accountchange'))
                })
              }}
            >
              {!link && <EmailCode held={held} say={say} />}
              <PasswordField label="Contraseña nueva" fresh />
              <button className="btn primary" disabled={busy}>
                {busy ? 'Un momento…' : 'Cambiar contraseña'}
              </button>
            </form>
            {!link && (
              <button className="idSwitch" onClick={() => hold(null)}>
                Usar otro correo
              </button>
            )}
          </>
        )}
        <Notice text={notice} />
      </div>
    </section>
  )
}

const moment = new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' })

/** Correo, contraseña, verificación en dos pasos y sesiones de la propia cuenta. */
export function Security({ signedOut }: { signedOut: (text: string) => void }) {
  const { busy, notice, say, perform } = useTask()
  const [data, setData] = useState<Safety>()
  const [view, open] = useState<'' | 'email' | 'password' | 'on' | 'off'>('')
  const [held, hold] = useState<Held | null>(null)
  const [setup, start] = useState<{ secret: string; qr: string } | null>(null)
  const [spare, keep] = useState<string[]>([])
  const load = () => call<Safety>('accounts/security').then(setData)
  useEffect(() => {
    load().catch((e: Error) => say(e.message))
  }, [])
  function back() {
    open('')
    hold(null)
    start(null)
    keep([])
    say('')
  }
  function form(action: (field: (name: string) => string) => Promise<void>, button: string, children: ReactNode) {
    return (
      <>
        <form
          onSubmit={(e) => {
            const field = values(e)
            perform(() => action(field))
          }}
        >
          {children}
          <button className="btn primary" disabled={busy}>
            {busy ? 'Un momento…' : button}
          </button>
        </form>
        <button className="idSwitch" onClick={back}>
          Cancelar
        </button>
      </>
    )
  }
  const done = async (text: string) => {
    await load()
    back()
    say(text)
  }

  let body: ReactNode
  if (!data) body = <p>Cargando…</p>
  else if (view === 'email')
    body = held ? (
      <>
        <h2>Confirma tu correo</h2>
        <p>Te hemos enviado un código. Mira también en correo no deseado.</p>
        {form(
          async (field) => {
            await call('accounts/verify', { ticket: held.ticket, code: field('code') })
            await done('Correo confirmado.')
            window.dispatchEvent(new Event('accountchange'))
          },
          'Confirmar',
          <EmailCode held={held} say={say} />,
        )}
      </>
    ) : (
      <>
        <h2>{data.email ? 'Cambiar correo' : 'Añadir correo'}</h2>
        {form(
          async (field) =>
            hold(await call<Held>('accounts/email', { email: field('email').trim(), password: field('password') })),
          'Enviarme un código',
          <>
            <EmailField />
            <PasswordField label="Tu contraseña" />
          </>,
        )}
      </>
    )
  else if (view === 'password')
    body = (
      <>
        <h2>Cambiar contraseña</h2>
        <p>Se cerrarán todas las sesiones y se desconectarán los televisores.</p>
        {form(
          async (field) => {
            await call('accounts/password', { current: field('current'), new: field('password') })
            signedOut('Contraseña actualizada. Vuelve a iniciar sesión.')
          },
          'Actualizar contraseña',
          <>
            <PasswordField label="Contraseña actual" name="current" />
            <PasswordField label="Contraseña nueva" fresh />
          </>,
        )}
      </>
    )
  else if (spare.length)
    body = (
      <>
        <h2>Guarda estos códigos</h2>
        <p>Si pierdes el celular, cada uno te deja entrar una vez. No volveremos a enseñarlos.</p>
        <ul className="idSpare">
          {spare.map((code) => (
            <li key={code}>{code}</li>
          ))}
        </ul>
        <button
          className="btn secondary"
          onClick={() =>
            navigator.clipboard
              .writeText(spare.join('\n'))
              .then(() => say('Códigos copiados.'))
              .catch(() => say('No se pudieron copiar. Apúntalos.'))
          }
        >
          Copiar códigos
        </button>
        <button className="btn primary" onClick={() => perform(() => done('Verificación en dos pasos activada.'))}>
          Ya los guardé
        </button>
      </>
    )
  else if (view === 'on' && setup)
    body = (
      <>
        <h2>Escanea el código</h2>
        <p>Ábrelo con Google Authenticator, Authy o la aplicación que uses, y escribe el código que te dé.</p>
        <img className="idQr" src={setup.qr} alt="Código QR para tu aplicación de verificación" />
        <p>
          ¿No puedes escanearlo? Escribe esta clave: <code>{setup.secret.match(/.{4}/g)?.join(' ')}</code>
        </p>
        {form(
          async (field) => keep((await call<{ spare: string[] }>('accounts/second-step-confirm', { code: field('code') })).spare),
          'Activar',
          <label>
            Código de la aplicación
            <input name="code" className="idCode" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required placeholder="000000" />
          </label>,
        )}
      </>
    )
  else if (view === 'on' || view === 'off')
    body = (
      <>
        <h2>{view === 'on' ? 'Activar verificación en dos pasos' : 'Quitar verificación en dos pasos'}</h2>
        <p>
          {view === 'on'
            ? 'Al entrar se pedirá también un código de una aplicación de tu celular. Aunque alguien sepa tu contraseña, no podrá entrar.'
            : 'Volverá a bastar la contraseña para entrar en tu cuenta.'}
        </p>
        {form(
          async (field) => {
            const password = field('password')
            if (view === 'on') start(await call('accounts/second-step/start', { password }))
            else {
              await call('accounts/second-step/stop', { password })
              await done('Verificación en dos pasos quitada.')
            }
          },
          view === 'on' ? 'Continuar' : 'Quitar',
          <PasswordField label="Tu contraseña" />,
        )}
      </>
    )
  else
    body = (
      <>
        <h2>Seguridad</h2>
        <div className="idRow">
          <Icon name="envelope" />
          <div>
            <strong>Correo</strong>
            <small>{data.email || 'Añádelo para poder recuperar tu cuenta'}</small>
          </div>
          <button onClick={() => open('email')}>{data.email ? 'Cambiar' : 'Añadir'}</button>
        </div>
        <div className="idRow">
          <Icon name="shield-check" />
          <div>
            <strong>Verificación en dos pasos</strong>
            <small>{data.secondStep ? 'Activa · Quedan ' + data.spare + ' códigos de reserva' : 'Desactivada'}</small>
          </div>
          <button onClick={() => open(data.secondStep ? 'off' : 'on')}>{data.secondStep ? 'Quitar' : 'Activar'}</button>
        </div>
        <div className="idRow">
          <Icon name="key" />
          <div>
            <strong>Contraseña</strong>
          </div>
          <button onClick={() => open('password')}>Cambiar</button>
        </div>
        <h3>Navegadores con tu cuenta abierta</h3>
        {data.sessions.map((s) => (
          <div className="idRow" key={s.id}>
            <Icon name={/iPhone|iPad|Android/.test(s.agent || '') ? 'device-mobile' : 'desktop'} />
            <div>
              <strong>{s.agent || 'Navegador sin identificar'}</strong>
              <small>{s.current ? 'Este navegador' : 'Última vez: ' + moment.format((s.seen || s.since) * 1000)}</small>
            </div>
            {!s.current && (
              <button
                disabled={busy}
                onClick={() =>
                  perform(async () => {
                    await call('accounts/sessions/' + s.id + '/close', {})
                    await load()
                  })
                }
              >
                Cerrar
              </button>
            )}
          </div>
        ))}
        {data.sessions.length > 2 && (
          <button
            className="btn secondary"
            disabled={busy}
            onClick={() =>
              perform(async () => {
                await call('accounts/sessions/others/close', {})
                await load()
                say('Se han cerrado las demás sesiones.')
              })
            }
          >
            Cerrar todas las demás
          </button>
        )}
        <a className="idSwitch" href="#/cuenta">
          Volver a mi cuenta
        </a>
      </>
    )
  return (
    <>
      {body}
      <Notice text={notice} />
    </>
  )
}
