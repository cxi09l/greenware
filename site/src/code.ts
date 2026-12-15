// Progressive enhancement for /code/ walkthrough pages and 404.
// All content, source excerpts, links and downloads work with JavaScript disabled.
import './base.css'
import './code.css'
import { copy } from './ui'

document.querySelectorAll<HTMLButtonElement>('[data-copy-text]').forEach(button => {
  button.hidden = false
  button.onclick = () => {
    const text = button.dataset.copyText
    if (text) void copy(text, button.dataset.copyKind || 'Command')
  }
})

const filter = document.querySelector<HTMLLabelElement>('.part-filter')
if (filter) {
  const search = filter.querySelector('input')!
  const count = filter.querySelector('output')!
  const parts = Array.from(document.querySelectorAll<HTMLDetailsElement>('details.part'))
  const records = parts.map(part => {
    const code = part.querySelector('code')!.textContent!
    const button = part.querySelector<HTMLButtonElement>('[data-copy-file]')!
    button.hidden = false
    button.onclick = () => void copy(code, 'Code')
    return { part, text: (part.querySelector('summary')!.textContent + ' ' + code).toLowerCase() }
  })
  function update() {
    const query = search.value.trim().toLowerCase()
    let found = 0
    for (const { part, text } of records) {
      part.hidden = !text.includes(query)
      if (!part.hidden) found++
    }
    count.value = found + ' / ' + parts.length
  }
  function reveal() {
    const part = parts.find(el => '#' + el.id === location.hash)
    if (!part) return
    search.value = ''
    update()
    part.open = true
    part.scrollIntoView()
  }
  filter.hidden = false
  search.oninput = update
  update()
  window.addEventListener('hashchange', reveal)
  reveal()
}
