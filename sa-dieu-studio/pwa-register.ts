const canUseSW = 'serviceWorker' in navigator
if (canUseSW && (location.protocol === 'https:' || location.hostname === 'localhost')) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((error) => {
      console.warn('[Sa Dieu Studio] Service worker registration failed:', error)
    })
  })
}
