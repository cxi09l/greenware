import { icon } from './icons'
import { pick } from './ui'

const engines = [
  ['three.js', 'Replace a model in a running scene.',
    'Load the revision with the previous instance. Keep your placed model attached while the helper checks the replacement. Swap only after the new one is ready.',
    'Try a missing texture first. The placed instance should still be on screen.'],
  ['Godot', 'Bring a revision back into a saved scene.',
    'Use the editor add-on to place your asset. Assign a material override, save the scene and reopen it before applying the revision.',
    'Check the owner, material override and joint pose again after saving.'],
  ['Roblox Studio', 'Inspect the mesh in a local place.',
    'Start with the editable model in an unpublished place. Save, reopen and use the restore helper before comparing the mesh at rest.',
    'Studio uses a separate workflow. Animated character playback is not verified here.'],
  ['Blender', 'Keep the work you do in the scene.',
    'Import the full build with the add-on. Try painting the placed object or adjusting the rig, then save, reopen and update the collection.',
    'Check the painted region and the edited pose in the saved file.'],
  ['Unity', 'Revise a placed instance.',
    'Use the editor package with glTFast. Assign a project material to an asset role and pass the placed instance into the update.',
    'Reopen the scene and check the role override and transform.'],
  ['Unreal', 'Revise an asset across a level.',
    'Use the editor Python helper with the full build. Place the same static mesh twice, change a placement, save and reopen.',
    'After the revision, check both instances, their shared mesh and the changed placement.'],
  ['s&box', 'Inspect a static ModelDoc export.',
    'Generate the ModelDoc files, open them in a scratch project and compile the model in the editor.',
    'This is an experimental static export. Verify the compiled result in the editor.'],
]

export function enginesPanel() {
  const list = pick('.destinations')
  list.replaceChildren()
  function select(index: number) {
    const [name, title, instructions, test] = engines[index]
    list.querySelectorAll('button').forEach((b,i) => b.setAttribute('aria-pressed', String(index === i)))
    pick('.handover').innerHTML = `<div class="mono">${name} &nbsp; / &nbsp; Revision check</div>
      <h3>${title}</h3><p>${instructions}</p>
      <div class="test">${icon('check')}<span>${test}</span></div>`
  }
  engines.forEach(([name], i) => {
    const b = document.createElement('button')
    b.textContent = name
    b.onclick = () => select(i)
    list.append(b)
  })
  select(0)
}
