let hasUnsavedForm = false
let updatePending = false

export function setHasUnsavedForm(hasUnsaved: boolean): void {
  hasUnsavedForm = hasUnsaved
  if (!hasUnsavedForm && updatePending) {
    window.location.reload()
  }
}

export function registerServiceWorker(): void {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return

  let hasControlledPage = Boolean(navigator.serviceWorker.controller)
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (!hasControlledPage) {
      hasControlledPage = true
      return
    }
    if (hasUnsavedForm) {
      updatePending = true
      return
    }
    window.location.reload()
  })

  void navigator.serviceWorker
    .register('/sw.js')
    .then((registration) => {
      const checkForUpdate = () => {
        void registration.update().catch((error: unknown) => {
          console.error('Nie udało się sprawdzić aktualizacji PWA.', error)
        })
      }
      window.addEventListener('focus', checkForUpdate)
      window.setInterval(checkForUpdate, 60 * 60 * 1000)
    })
    .catch((error: unknown) => {
      console.error('Nie udało się zarejestrować service workera.', error)
    })
}
