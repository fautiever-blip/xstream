// History.replaceState no emite hashchange. Notificar al enrutador sin apilar canales.
export function replaceRoute(hash: string) {
  if (hash === location.hash) return
  const oldURL = location.href
  history.replaceState(history.state, '', hash)
  window.dispatchEvent(new HashChangeEvent('hashchange', { oldURL, newURL: location.href }))
}
export function tuneRoute(hash: string) {
  if (/^#\/tv\/[^/]+/.test(location.hash) && location.hash !== '#/tv/favoritos') replaceRoute(hash)
  else {
    const oldURL = location.href
    history.pushState({ fromGuide: true }, '', hash)
    window.dispatchEvent(new HashChangeEvent('hashchange', { oldURL, newURL: location.href }))
  }
}
export function leaveGuidePlayer() {
  if (history.state?.fromGuide) history.back()
  else replaceRoute('#/tv')
}
