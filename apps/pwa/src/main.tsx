import { createRoot } from 'react-dom/client'
import '@fontsource-variable/sora'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/outfit'
import './style.css'
import App from './App'
import { preconnect } from './api'
try {
  localStorage.removeItem('xs.1.deviceKey')
  sessionStorage.removeItem('xs.1.account')
} catch { /* Private browsing can deny storage. */ }
preconnect()
document.addEventListener('contextmenu', (event) => {
  if (event.target instanceof Element && event.target.closest('a,button,img,svg')) event.preventDefault()
})
document.addEventListener('click', (event) => {
  if (
    location.hash &&
    event.target instanceof Element &&
    event.target.closest('a')?.hash === location.hash
  )
    document.querySelector('main')?.scrollTo({ top: 0 })
})
createRoot(document.getElementById('root')!).render(<App />)
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker
      .register('/sw.js', { updateViaCache: 'none' })
      .catch(() => window.dispatchEvent(new Event('offlineUnavailable')))
  })
}
