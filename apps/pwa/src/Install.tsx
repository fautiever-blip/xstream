import { useEffect, useState } from 'react'
import { Icon, Modal } from './ui'

type Prompt = Event & { prompt(): Promise<void>; userChoice: Promise<{ outcome: string }> }
const standalone = () =>
  matchMedia('(display-mode: standalone)').matches ||
  !!(navigator as Navigator & { standalone?: boolean }).standalone
const apple =
  /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
let pending: Prompt | undefined
window.addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault()
  pending = e as Prompt
})

export default function Install() {
  const [hidden, hide] = useState(standalone)
  const [open, show] = useState(false)
  const [installed, found] = useState(false)
  const [copy, copied] = useState(false)
  useEffect(() => {
    const finish = () => {
      hide(true)
      show(false)
      pending = undefined
    }
    const device = navigator as Navigator & {
      getInstalledRelatedApps?(): Promise<{ platform: string }[]>
    }
    device
      .getInstalledRelatedApps?.()
      .then((results) => {
        if (results.some((r) => r.platform === 'webapp')) found(true)
      })
      .catch(() => {})
    const channel = 'BroadcastChannel' in window ? new BroadcastChannel('xstream-plans') : null
    if (channel && standalone()) {
      channel.onmessage = ({ data }) => {
        if (typeof data === 'string' && /^#\/pago\/(individual|casa|premium)$/.test(data)) {
          location.hash = data
          channel.postMessage('received')
        }
      }
    } else if (channel && /^#\/pago\/(individual|casa|premium)$/.test(location.hash)) {
      channel.onmessage = ({ data }) => {
        if (data === 'received') found(true)
      }
      channel.postMessage(location.hash)
    }
    window.addEventListener('appinstalled', finish)
    return () => {
      channel?.close()
      window.removeEventListener('appinstalled', finish)
    }
  }, [])
  if (hidden) return null
  async function install() {
    if (pending && !installed) {
      const prompt = pending
      pending = undefined
      try {
        await prompt.prompt()
        if ((await prompt.userChoice).outcome === 'accepted') hide(true)
        return
      } catch {
        /* Fall through to the device's manual steps. */
      }
    }
    show(true)
  }
  return (
    <>
      <button
        className="installApp"
        onClick={install}
        aria-label={installed ? 'Abrir Xstream' : 'Instalar Xstream'}
      >
        <Icon name={installed ? 'device-mobile' : 'download-simple'} size={19} />
        <span>{installed ? 'Abrir' : 'Instalar'}</span>
      </button>
      {open && (
        <Modal title={installed ? 'Abrir Xstream' : 'Instalar Xstream'} close={() => show(false)}>
          <div className="installHelp">
            <img src="/app-192.png" width="64" height="64" alt="" />
            {installed ? (
              <>
                <p>
                  Xstream ya está instalada. Si el navegador permanece abierto, abre la app desde la
                  pantalla de inicio.
                </p>
                <a href={location.href} target="_blank" rel="noopener" className="btn primary">
                  Abrir en la app
                </a>
              </>
            ) : apple ? (
              <ol>
                <li>Abre esta página en Safari.</li>
                <li>Pulsa Compartir en la barra del navegador.</li>
                <li>Elige Añadir a pantalla de inicio y confirma con Añadir.</li>
              </ol>
            ) : (
              <ol>
                <li>Abre el menú de tu navegador.</li>
                <li>Elige Instalar Xstream o Añadir a pantalla de inicio.</li>
                <li>
                  Confirma la instalación. Si no aparece la opción, prueba desde Chrome o Edge.
                </li>
              </ol>
            )}
            <button
              className="btn secondary"
              onClick={async () => {
                const url = location.hash.startsWith('#/pago/')
                  ? location.href
                  : location.origin + '/'
                try {
                  if (navigator.share) await navigator.share({ title: 'Xstream', url })
                  else {
                    await navigator.clipboard.writeText(url)
                    copied(true)
                  }
                } catch {
                  /* Closing the native share sheet is fine. */
                }
              }}
            >
              <Icon name="share-network" />
              {copy ? 'Enlace copiado' : 'Compartir enlace'}
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
