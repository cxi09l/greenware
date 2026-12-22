declare const __WAITING__: string[]

/** The command that copies an example, or nothing while the version on PyPI lacks it. */
export const copyCommand = (id: string) =>
  __WAITING__.includes(id.replace('example:', '').split('/')[0]) ? '' : `greenware examples --copy ${id} --out programs`

export const waitingNote = 'This example comes with the next Greenware release. Until then, read or download it on GitHub.'
