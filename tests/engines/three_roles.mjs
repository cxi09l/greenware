// The role-binding steps in three.js (M1-12), run by tests/test_role_bindings.py in Node and by
// tests/engines/test_role_bindings.py in Chrome. run(base) gives a report: after each step, what each asset's slots draw
// with, level by level (a project material's name, or null for the GLB's own plain one), and the roles nobody mapped.
import { MeshStandardMaterial, ObjectLoader, SkinnedMesh } from "three";
import { bindRoles, loadBundle } from "../../importers/greenware-three/index.js";

export function materials(colours) {
  return Object.fromEntries(Object.entries(colours).map(([name, rgb]) => {
    const m = new MeshStandardMaterial({ name });
    m.color.setRGB(...rgb);
    m.uuid = `project ${name}`;
    return [name, m];
  }));
}

export async function run(base, colours) {
  const mine = materials(colours);
  const roles = Object.fromEntries(Object.entries(mine).filter(([name]) => !name.startsWith("other")));
  const names = new Map(Object.values(mine).map((m) => [m, m.name]));
  const steps = {}, said = [];
  console.info = (text) => said.push(text);
  const load = (name, options) => loadBundle(`${base}${name}/`, `${name}.gw.json`, options);
  const drawn = (root) => root.children.filter((c) => "greenwareLevel" in c.userData).map((level) => {
    const out = {};
    // The asset's own plain material is null; any material neither it nor one of the project's is named as wrong.
    level.traverse((o) => {
      if (!o.isMesh) return;
      const s = o.userData.greenwareSlot;
      out[s.slot] = o.material?.uuid === s.plain ? null : names.get(o.material) ?? `wrong ${o.material?.name}`;
    });
    return out;
  });
  const keep = (step, placed) => {
    steps[step] = Object.fromEntries(placed.map((r) => [r.name, { levels: drawn(r), unmapped: r.userData.greenwareUnmapped }]));
  };
  const slot = (root, name) => {
    let found;
    root.traverse((o) => { if (!found && o.isMesh && o.userData.greenwareSlot.slot === name) found = o; });
    return found;
  };

  let kit = await load("kit");
  keep("nothing_mapped", [kit]);
  steps.said_without_roles = [...said];
  bindRoles(kit, roles);
  keep("mapped_after", [kit]);
  const others = [await load("cousin", { roles }), await load("upper", { roles })];
  keep("shared", [kit, ...others]);

  slot(kit, "post").material = mine.other;  // the project's own choice on this one placed asset
  bindRoles(kit, roles);
  const copy = kit.clone();
  keep("chosen", [kit]);
  said.length = 0;
  kit = await load("kit", { roles, previous: kit });
  keep("imported_again", [kit]);
  steps.said = [...said];

  for (const r of [kit, copy, ...others]) bindRoles(r, { ...roles, metal: mine.other_metal });
  keep("changed", [kit, ...others]);
  keep("changed_copy", [copy]);

  const { metal, ...fewer } = roles;
  for (const r of [kit, copy, ...others]) bindRoles(r, fewer);
  keep("gone", [kit, ...others]);
  keep("gone_copy", [copy]);
  slot(kit, "post").material = undefined;  // the choice undone
  bindRoles(kit, roles);
  keep("choice_cleared", [kit]);
  // Saved as JSON and loaded again: every material a copy; the project's and the asset's own are found again.
  const back = new ObjectLoader().parse(JSON.parse(JSON.stringify(kit.toJSON())));
  bindRoles(back, { ...roles, metal: mine.other_metal });
  keep("loaded_back", [back]);
  try {
    bindRoles(kit, { ...roles, metal: "metal.png" });
  } catch (e) {
    steps.refused = e.message;
  }

  const figure = await load("figure", { roles });
  keep("skinned", [figure]);
  figure.traverse((o) => { if (o.isMesh && !(o instanceof SkinnedMesh)) throw new Error(`${o.name} is not skinned`); });
  return steps;
}
