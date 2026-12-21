import { useState } from 'react'
import type { FormEvent } from 'react'

const authOrigin = (import.meta.env.VITE_XSTREAM_SECURE_ORIGIN || '').replace(/\/$/, '')
const sessionKey = 'xs.1.account'
type Account = { session: string; username: string }

function storedAccount(): Account | null {
  try { return JSON.parse(sessionStorage.getItem(sessionKey) || 'null') as Account | null }
  catch { return null }
}

async function send(path: string, data?: object, session?: string) {
  const res = await fetch(authOrigin + '/api/v1/' + path, {
    method: 'POST', cache: 'no-store',
    headers: {
      'Content-Type': 'application/json',
      ...(session ? { Authorization: 'Bearer ' + session } : {}),
    },
    body: JSON.stringify(data || {}),
  })
  const result = await res.json()
  if (!res.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Comprueba los datos.')
  return result
}

export default function AccountLink({ code = '' }) {
  const [account, setAccount] = useState(storedAccount)
  const [create, setCreate] = useState(false)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [notice, setNotice] = useState('')
  const validQR = /^[A-Za-z0-9_-]{24}$/.test(code)
  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form))
    setBusy(true)
    setNotice('')
    try {
      if (create) {
        await send('accounts/register', data)
        setNotice('Cuenta solicitada. El administrador debe activarla antes de vincular el Roku.')
        setCreate(false)
      } else {
        const next = await send('accounts/login', data)
        sessionStorage.setItem(sessionKey, JSON.stringify(next))
        setAccount(next)
      }
      form.reset()
    } catch (error) { setNotice((error as Error).message) }
    finally { setBusy(false) }
  }
  async function approve() {
    if (!account || !validQR) return
    setBusy(true)
    try {
      await send('roku-links/' + code + '/approve', undefined, account.session)
      setDone(true)
      setNotice('Roku vinculado. Vuelve al televisor.')
    } catch (error) { setNotice((error as Error).message) }
    finally { setBusy(false) }
  }
  return (
    <div className="wrap page account" style={{ maxWidth: 600 }}>
      <h1>{code ? 'Vincular Roku' : 'Cuenta de Xstream'}</h1>
      {code && !validQR ? <p role="alert">Escanea un código nuevo desde el Roku.</p> : account ? (
        <form onSubmit={e => { e.preventDefault(); void approve() }}>
          <p>Sesión iniciada como {account.username}.</p>
          {validQR && !done && <button className="btn primary" disabled={busy}>Autorizar este Roku</button>}
          <button type="button" className="btn secondary" onClick={() => {
            sessionStorage.removeItem(sessionKey)
            setAccount(null)
            setNotice('')
          }}>Cerrar sesión</button>
        </form>
      ) : (
        <form onSubmit={login}>
          <label>Usuario<input name="username" autoComplete="username" autoCapitalize="none" minLength={3} maxLength={32} required /></label>
          <label>Clave<input name="password" type="password" autoComplete={create ? 'new-password' : 'current-password'} minLength={create ? 10 : 8} maxLength={128} required /></label>
          <button className="btn primary" disabled={busy}>{create ? 'Registrarme' : 'Entrar'}</button>
          <button type="button" className="btn secondary" onClick={() => { setCreate(!create); setNotice('') }}>
            {create ? 'Ya tengo cuenta' : 'Crear una cuenta'}
          </button>
        </form>
      )}
      <p role="status">{notice}</p>
    </div>
  )
}
