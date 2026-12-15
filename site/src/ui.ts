export function pick<T extends HTMLElement = HTMLElement>(s: string, root: ParentNode = document) {
  const el = root.querySelector<T>(s)
  if (!el) throw Error('Missing control '+s)
  return el
}
export function safe(value: string) {
  const e = document.createElement('span')
  e.textContent = value
  return e.innerHTML.replaceAll('"', '&quot;')
}
let timer = 0
export function notify(text: string) {
  const label = pick('#notice')
  const host = Array.from(document.querySelectorAll('dialog[open]')).at(-1) ?? document.body
  host.appendChild(label)
  label.textContent = text
  label.classList.add('show')
  clearTimeout(timer)
  timer = window.setTimeout(() => {
    label.classList.remove('show')
    document.body.appendChild(label)
  }, 2100)
}
export async function copy(text: string, kind = 'Command') {
  try {
    await navigator.clipboard.writeText(text)
    notify(`${kind} copied`)
  } catch {
    const dialog = document.createElement('dialog')
    dialog.className = 'panel'
    dialog.innerHTML = `<button class="circle dismiss" aria-label="Close">×</button><p>Select and copy the ${kind.toLowerCase()}</p><textarea readonly></textarea>`
    document.body.appendChild(dialog)
    const code = pick<HTMLTextAreaElement>('textarea', dialog)
    code.value = text
    dialog.showModal()
    code.select()
    pick('button', dialog).onclick = () => dialog.close()
    dialog.onclose = () => dialog.remove()
  }
}
