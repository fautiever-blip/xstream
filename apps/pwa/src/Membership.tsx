import { useEffect, useState } from 'react'
import { Icon, Loader, Modal } from './ui'
import type { Account } from './AccountLink'
import './membership.css'
import visa from './paymarks/visa.svg'
import mastercard from './paymarks/mastercard.svg'
import amex from './paymarks/american-express.svg'
import paypal from './paymarks/paypal.svg'
import apple from './paymarks/apple-pay.svg'
import google from './paymarks/google-pay.svg'
import play from './paymarks/google-play.svg'

type Plan = { id: string; name: string; price: string; quality: string; screens: number }
const money = (p: Plan) => 'USD ' + p.price.replace('.', ',')
const screens = (p: Plan) => (p.screens === 1 ? '1 pantalla' : p.screens + ' pantallas simultáneas')
const marks = ['user-circle', 'house', 'crown']
const paymentMethods = [
  { name: 'Tarjeta', src: '' },
  { name: 'PayPal', src: paypal },
  { name: 'Apple Pay', src: apple },
  { name: 'Google Pay', src: google },
  { name: 'Google Play', src: play },
]

function Back({ plans = false }) {
  return (
    <a className="memberBack" href={plans ? '#/planes' : '#/cuenta'}>
      <Icon name="arrow-left" size={18} />
      {plans ? 'Cambiar plan' : 'Mi cuenta'}
    </a>
  )
}

export function Membership({
  account,
  plan,
  logout,
}: {
  account: Account | null
  plan: string
  logout: () => void
}) {
  const [items, set] = useState<Plan[]>()
  const [method, select] = useState(0)
  const [review, show] = useState(false)
  const [demo, fill] = useState(false)
  useEffect(() => {
    const ac = new AbortController()
    fetch('/api/v1/tv/plans', { signal: ac.signal, cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((data) => set(data.items || []))
      .catch(() => {
        if (!ac.signal.aborted) set([])
      })
    return () => ac.abort()
  }, [])
  if (!items) return <Loader label="Consultando planes" />
  const p = items.find((item) => item.id === plan)
  if (!items.length || (plan && !p))
    return (
      <section className="member wrap">
        <Back plans={!!plan} />
        <h1>{items.length ? 'Plan no disponible' : 'No se pudieron cargar los planes'}</h1>
        <button className="btn secondary" onClick={() => location.reload()}>
          Reintentar
        </button>
      </section>
    )
  if (!p || !account)
    return (
      <section className="member wrap">
        <Back />
        <div className="memberTitle">
          <h1>Elige tu plan</h1>
          <span className="demoChip">Vista previa · Sin cobros</span>
        </div>
        <p>Una cuenta para ver Xstream en tu TV, celular y navegador.</p>
        <div className="plansGrid">
          {items.map((item, i) => {
            const current = account?.entitled && item.name === account.plan
            return (
              <article key={item.id} className={current ? 'myPlan' : ''}>
                <div className="memberTitle">
                  <Icon name={marks[i] || 'crown'} size={40} />
                  {current && <b>Plan actual</b>}
                </div>
                <h2>{item.name}</h2>
                <strong>
                  {money(item)} <small>/ mes</small>
                </strong>
                <div>
                  <Icon name="television-simple" />
                  {item.quality}
                </div>
                <div>
                  <Icon name="devices" />
                  {screens(item)}
                </div>
                <a
                  href={'#/pago/' + item.id}
                  className={'btn ' + (current ? 'secondary' : 'primary')}
                >
                  {current ? 'Revisar plan' : 'Elegir ' + item.name}
                  <Icon name="arrow-right" size={18} />
                </a>
              </article>
            )
          })}
        </div>
        <p>La calidad depende del contenido, el dispositivo y tu conexión.</p>
      </section>
    )
  const chosen = paymentMethods[method]
  return (
    <section className="member wrap">
      <Back plans />
      <div className="memberTitle">
        <h1>Revisar pago</h1>
        <span className="demoChip">Vista previa · Sin cobros</span>
      </div>
      <div className="checkout">
        <aside>
          <div className="planSummary">
            <div>
              <Icon name="crown" size={28} /> SUSCRIPCIÓN MENSUAL
            </div>
            <h2>{p.name}</h2>
            <p>
              {p.quality} · {screens(p)}
            </p>
            <div className="planCost">
              Total mensual <strong>{money(p)}</strong>
            </div>
          </div>
          <div className="payAccount">
            <Icon name="user-circle" size={34} />
            <div>
              <small>Cuenta de Xstream</small>
              <strong>{account.username}</strong>
            </div>
            <button onClick={logout}>Cambiar</button>
          </div>
        </aside>
        <div className="billing">
          <h2>Método de pago</h2>
          <p>Solo se utilizan datos de ejemplo. No introduzcas datos reales.</p>
          <div className="payMethods" role="group" aria-label="Método de pago">
            {paymentMethods.map(({ name, src }, i) => (
              <button key={name} aria-pressed={method === i} onClick={() => select(i)}>
                {src ? <img src={src} alt="" /> : <Icon name="credit-card" size={29} />}
                {name}
              </button>
            ))}
          </div>
          {method === 0 ? (
            <div className="billFields">
              <label className="fullField">
                Número de tarjeta
                <span className="cardDigits">
                  <input
                    readOnly
                    autoComplete="off"
                    placeholder="0000 0000 0000 0000"
                    value={demo ? '•••• •••• •••• 4242' : ''}
                  />
                  <span>
                    {[
                      [visa, 'Visa'],
                      [mastercard, 'Mastercard'],
                      [amex, 'American Express'],
                    ].map(([src, name]) => (
                      <img key={name} src={src} alt={name} />
                    ))}
                  </span>
                </span>
              </label>
              <label>
                Vencimiento
                <input readOnly placeholder="MM / AA" value={demo ? '12 / 30' : ''} />
              </label>
              <label>
                Seguridad
                <input readOnly placeholder="CVV" value={demo ? '•••' : ''} />
              </label>
            </div>
          ) : (
            <div className="walletPreview">
              <img src={chosen.src} alt="" />
              <div>
                <strong>{chosen.name}</strong>
                <p>
                  {chosen.name === 'Google Play'
                    ? 'La compra se gestionaría desde la app Android.'
                    : 'La autorización se completaría en ' + chosen.name + '.'}{' '}
                  Esta opción es ilustrativa.
                </p>
              </div>
            </div>
          )}
          <h2>Datos de facturación</h2>
          <div className="billFields">
            {[
              'Nombre completo',
              'Correo electrónico',
              'Dirección',
              'Ciudad',
              'Código postal',
              'Estado o provincia',
              'País',
            ].map((field, i) => (
              <label key={field} className={i === 2 ? 'fullField' : ''}>
                {field}
                <input
                  readOnly
                  placeholder={
                    [
                      'Nombre y apellidos',
                      'nombre@ejemplo.com',
                      'Calle y número',
                      'Ciudad',
                      '00000',
                      'Región',
                      'País',
                    ][i]
                  }
                  value={
                    demo
                      ? [
                          'Alex García',
                          'alex@example.com',
                          'Avenida Central 120',
                          'Monterrey',
                          '64000',
                          'Nuevo León',
                          'México',
                        ][i]
                      : ''
                  }
                />
              </label>
            ))}
          </div>
          <button className="sampleData" onClick={() => fill(!demo)}>
            {demo ? 'Quitar ejemplo' : 'Mostrar datos de ejemplo'}
          </button>
          <button className="btn primary" onClick={() => show(true)}>
            Revisar · {money(p)} <Icon name="arrow-right" size={19} />
          </button>
        </div>
      </div>
      {review && (
        <Modal title="Resumen del plan" close={() => show(false)}>
          <div className="installHelp">
            <h3>
              {p.name} · {money(p)} al mes
            </h3>
            <p>
              {account.username} · {chosen.name}
            </p>
            <p>
              Esta es una demostración. No se realizó ningún cargo ni se modificó tu suscripción.
            </p>
            <button className="btn primary" onClick={() => show(false)}>
              Volver al pago
            </button>
          </div>
        </Modal>
      )}
    </section>
  )
}

type Settings = {
  parental: boolean
  prefs: string
  notifications: { id: number; title: string; body: string; read: number }[]
}
const choices = [
  ['Audio', 'Español', 'Inglés', 'Portugués'],
  ['Subtítulos', 'Sí', 'No'],
  ['Idioma de subtítulos', 'Español', 'Inglés', 'Portugués'],
  ['Tamaño', 'Normal', 'Grande', 'Pequeño'],
  ['Estilo', 'Blanco', 'Amarillo', 'Fondo negro'],
  ['Pantalla', 'Normal', '16:9', '4:3'],
]
export function AccountSettings({
  section,
  call,
}: {
  section: string
  call: <T>(path: string, body?: object) => Promise<T>
}) {
  const [data, set] = useState<Settings>()
  const [message, say] = useState('')
  const [busy, wait] = useState(false)
  const [pin, changePin] = useState('')
  const [confirm, confirmPin] = useState('')
  const refresh = () => call<Settings>('accounts/settings').then(set)
  useEffect(() => {
    refresh().catch(() => say('No se pudieron cargar tus preferencias.'))
  }, [])
  async function save(kind: string, value = '') {
    wait(true)
    try {
      const response = await call<{ message: string }>('tv/change', { kind, value })
      await refresh()
      say(response.message)
      if (kind === 'read') window.dispatchEvent(new Event('accountchange'))
    } catch (e) {
      say(e instanceof Error ? e.message : 'Inténtalo de nuevo.')
    } finally {
      wait(false)
      changePin('')
      confirmPin('')
    }
  }
  if (section === 'pedidos')
    return (
      <section className="member wrap accountSettings">
        <Back />
        <h1>Mis pedidos</h1>
        <article>
          <Icon name="receipt" size={38} />
          <h2>Historial de pagos</h2>
          <p>
            El historial de facturas aún no está conectado. Las vistas previas de planes no generan
            pedidos.
          </p>
          <a className="btn secondary" href="#/planes">
            Ver planes
          </a>
        </article>
      </section>
    )
  return (
    <section className="member wrap accountSettings">
      <Back />
      <h1>{section === 'avisos' ? 'Avisos de cuenta' : 'PIN y preferencias de TV'}</h1>
      {message && (
        <div className="settingMessage" role="status">
          {message}
        </div>
      )}
      {!data ? (
        !message && <Loader />
      ) : section === 'avisos' ? (
        <>
          {data.notifications.some((n) => !n.read) && (
            <button className="btn secondary" disabled={busy} onClick={() => save('read')}>
              Marcar como leídos
            </button>
          )}
          {!data.notifications.length && (
            <article>
              <Icon name="bell" size={38} />
              <h2>Todo al día</h2>
              <p>Aquí recibirás los avisos de tu cuenta.</p>
            </article>
          )}
          {data.notifications.map((n) => (
            <article key={n.id}>
              <h2>
                {n.title}
                {!n.read && ' · Nuevo'}
              </h2>
              <p>{n.body}</p>
            </article>
          ))}
        </>
      ) : (
        <>
          <article>
            <h2>Control parental · {data.parental ? 'Activo' : 'Sin PIN'}</h2>
            <p>
              {data.parental
                ? 'Introduce el PIN actual para eliminarlo y cerrar el acceso privado en tus televisores.'
                : 'Crea un PIN de cuatro cifras para acceder al área privada de la TV.'}
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (!data.parental && pin !== confirm) say('Los PIN no coinciden.')
                else save('pin', pin)
              }}
            >
              <div className="billFields">
                {(data.parental ? ['PIN actual'] : ['Nuevo PIN', 'Repetir PIN']).map((label, i) => (
                  <label key={label}>
                    {label}
                    <input
                      type="password"
                      autoComplete="new-password"
                      inputMode="numeric"
                      pattern="[0-9]{4}"
                      maxLength={4}
                      required
                      value={i ? confirm : pin}
                      onChange={(e) =>
                        (i ? confirmPin : changePin)(e.target.value.replace(/\D/g, ''))
                      }
                    />
                  </label>
                ))}
              </div>
              <button className="btn secondary" disabled={busy}>
                {data.parental ? 'Eliminar PIN' : 'Crear PIN'}
              </button>
            </form>
          </article>
          <article>
            <h2>Reproducción en TV</h2>
            <p>
              Los cambios se guardan en tu cuenta. Las pistas disponibles dependen de cada título.
            </p>
            <div className="billFields">
              {choices.map(([label, ...options], i) => (
                <label key={label}>
                  {label}
                  <select
                    disabled={busy}
                    value={data.prefs[i]}
                    onChange={(e) => save('pref', String(i) + e.target.value)}
                  >
                    {options.map((o, j) => (
                      <option value={j} key={o}>
                        {o}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
          </article>
        </>
      )}
    </section>
  )
}
