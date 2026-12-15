import { icon } from './icons'
import { pick } from './ui'

declare const __FILM__: null | { landscape: string, portrait: string, seconds: number }

export function cinema() {
  const film = __FILM__
  if (!film) return
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'text-link'
  button.id = 'watch'
  button.setAttribute('aria-haspopup', 'dialog')
  button.innerHTML = icon('play') + ' Watch the film'
  pick('footer a[href="#content"]').before(button)
  const dialog = pick<HTMLDialogElement>('#cinema')
  const player = pick<HTMLVideoElement>('video', dialog)
  const fallback = pick<HTMLAnchorElement>('a', dialog)
  const time = Math.round(film.seconds)
  pick('time', dialog).textContent = Math.floor(time / 60) + ':' + String(time % 60).padStart(2, '0')
  button.onclick = () => {
    // Keep the selected camera through rotations and fullscreen. Never fetch the second movie.
    const tall = matchMedia('(orientation: portrait)').matches
    dialog.classList.toggle('portrait', tall)
    fallback.hidden = true
    player.src = fallback.href = '/film/' + (tall ? film.portrait : film.landscape)
    dialog.showModal()
    void player.play().catch(() => { /* Native controls remain available if autoplay is blocked. */ })
  }
  player.onerror = () => { if (dialog.open && player.error) fallback.hidden = false }
  pick('button', dialog).onclick = () => dialog.close()
  dialog.onclick = e => {
    if (e.target !== dialog) return
    const b = dialog.getBoundingClientRect()
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom)
      dialog.close()
  }
  dialog.onclose = () => {
    if (dialog.open) return
    player.pause()
    player.removeAttribute('src')
    player.load()
    fallback.removeAttribute('href')
  }
  window.addEventListener('pagehide', () => dialog.close())
  window.addEventListener('hashchange', () => dialog.close())
}
