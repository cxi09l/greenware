const paths = {
  left: 'M15 5l-7 7 7 7',
  right: 'M9 5l7 7-7 7',
  up: 'M5 19 19 5M6 5h13v13',
  down: 'm5 5 14 14M6 19h13V6',
  arrow: 'M3 12h18m-8-8 8 8-8 8',
  close: 'M5 5l14 14M5 19 19 5',
  expand: 'M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5',
  switch: 'M3 8h17l-4-4m5 12H4l4 4',
  pause: 'M8 5v14m8-14v14',
  play: 'M6 4v16l13-8Z',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  code: 'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  copy: 'M8 8h12v13H8zM4 16V3h11',
  reset: 'M3 10a9 9 0 1 1 1 7M3 4v6h6',
  check: 'M3 13l6 6L21 5',
  sound: 'M3 9h4l6-5v16l-6-5H3zm13 0q3 3 0 6m3-9q6 6 0 12',
  help: 'M8 9q.5-4 4.5-4T16 9c0 3-4 3-4 6m0 3v1',
  chart: 'M4 20V10m8 10V4m8 16v-7',
} as const

export function icon(name: keyof typeof paths) {
  return `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[name]}"/></svg>`
}

export function setIcons() {
  document.querySelectorAll<HTMLElement>('i[data-icon]').forEach(el => {
    el.outerHTML = icon(el.dataset.icon as keyof typeof paths)
  })
}
