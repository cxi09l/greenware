// Binds a project's own materials to the assets Greenware imports, by role (M1-12; see README.md): the asset at
// RolesPath names them.
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Greenware
{
    public static class GreenwareBinding
    {
        public const string RolesPath = "Assets/GreenwareRoles.asset";

        // The name a project maps a role by: the role, and <role>_TwoSided where both faces are drawn. (The same names
        // as importers/shared/greenware_roles.py.)
        public static string RoleMaterialName(string role, bool twoSided)
        {
            if (twoSided) return role + "_TwoSided";
            return role.EndsWith("_TwoSided", StringComparison.OrdinalIgnoreCase)
                   || role.EndsWith("_OneSided", StringComparison.OrdinalIgnoreCase) ? role + "_OneSided" : role;
        }

        // Each slot's role name in one GLB, by the slot's name: glTFast keeps no extras, so from the GLB's own JSON.
        public static Dictionary<string, string> SlotRoles(byte[] glb, Dictionary<string, Vector4> lights = null) =>
            SlotRoles(BundleSnapshot.GlbJson(glb), lights);

        internal static Dictionary<string, string> SlotRoles(Dictionary<string, object> doc, Dictionary<string, Vector4> lights)
        {
            var found = new Dictionary<string, string>();
            if (!doc.TryGetValue("materials", out var materials)) return found;
            foreach (Dictionary<string, object> m in (List<object>)materials)
            {
                var slot = (string)m["name"];
                var role = m.TryGetValue("extras", out var e) && ((Dictionary<string, object>)e).TryGetValue("greenware_role", out var r)
                    ? (string)r : slot;
                found[slot] = RoleMaterialName(role, m.TryGetValue("doubleSided", out var both) && (bool)both);
                if (lights != null && m.TryGetValue("emissiveFactor", out var rgb))
                {
                    var colour = (List<object>)rgb;
                    float power = 1;
                    if (m.TryGetValue("extensions", out var extensions)
                        && ((Dictionary<string, object>)extensions).TryGetValue("KHR_materials_emissive_strength", out var ext)
                        && ((Dictionary<string, object>)ext).TryGetValue("emissiveStrength", out var strength))
                        power = Convert.ToSingle(strength);
                    lights[slot] = new Vector4(Convert.ToSingle(colour[0]) * power, Convert.ToSingle(colour[1]) * power,
                                               Convert.ToSingle(colour[2]) * power, 1);
                }
            }
            return found;
        }

        public static IEnumerable<GreenwareMaterials.Slot> Slots(GameObject holder, int level, Dictionary<string, string> roles,
                                                                 Dictionary<string, Vector4> lights = null)
        {
            foreach (var renderer in holder.GetComponentsInChildren<Renderer>(true))
            {
                var joint = renderer.GetComponentInParent<GreenwareJoint>(true);
                var clothing = renderer.GetComponentInParent<GreenwareSwapSlot>(true);
                var damage = renderer.GetComponentInParent<GreenwareDamage>(true);
                var drawn = renderer.sharedMaterials;
                for (var i = 0; i < drawn.Length; i++)
                {
                    var slot = drawn[i] != null ? drawn[i].name : "";
                    // Set the full linear HDR product, even when glTFast has already applied the extension.
                    // Only the GLB's freshly created materials are here. Project bindings come later.
                    if (lights != null && lights.TryGetValue(slot, out var emission))
                    {
                        if (!drawn[i].HasProperty("emissiveFactor"))
                            throw new InvalidOperationException("The shader for " + slot + " needs glTFast's emissiveFactor");
                        drawn[i].SetVector("emissiveFactor", emission);
                        drawn[i].EnableKeyword("_EMISSION");
                    }
                    yield return new GreenwareMaterials.Slot
                    {
                        renderer = renderer, index = i, slot = slot,
                        place = level + "/" + (joint != null ? joint.name : "") + "/" +
                                (damage != null ? "damage/" + damage.state + "/" : "") +
                                (clothing != null ? "slot/" + clothing.slot + "/" : "") + slot,
                        role = roles.TryGetValue(slot, out var role) ? role : slot, plain = drawn[i], bound = drawn[i],
                    };
                }
            }
        }

        // A valid slot can be empty after a choice was cleared or a material deleted.
        static bool Drawn(GreenwareMaterials.Slot s, out Material material)
        {
            var drawn = s.renderer != null ? s.renderer.sharedMaterials : Array.Empty<Material>();
            bool present = s.index >= 0 && s.index < drawn.Length;
            material = present ? drawn[s.index] : null;
            return present;
        }

        static bool Chosen(GreenwareMaterials.Slot s, Material material) =>
            material != null && (s.transferred || material != s.bound);

        static void Draw(GreenwareMaterials.Slot s, Material material)
        {
            var drawn = s.renderer.sharedMaterials;
            if (s.index < 0 || s.index >= drawn.Length) return;
            drawn[s.index] = material;
            s.renderer.sharedMaterials = drawn;
        }

        // Binds the project's materials to an asset Import gave. Call it again when the roles change. A role with no
        // material keeps the asset's own plain one, and is in `unmapped`; a material the project put on it itself stays.
        public static void Bind(GreenwareMaterials asset)
        {
            var table = AssetDatabase.LoadAssetAtPath<GreenwareRoles>(RolesPath);
            var entries = table != null ? table.entries : Array.Empty<GreenwareRoles.Entry>();
            var unmapped = new SortedSet<string>(StringComparer.Ordinal);
            foreach (var s in asset.slots)
            {
                if (!Drawn(s, out var now) || Chosen(s, now) ||
                    s.renderer.GetComponentInParent<GreenwareMaterials>(true) != asset) continue;
                var mine = Array.Find(entries, e => e.role == s.role).material;
                if (mine == null) unmapped.Add(s.role);
                s.transferred = false;
                s.bound = mine != null ? mine : s.plain;
                Draw(s, s.bound);
            }
            asset.unmapped = unmapped.ToArray();
            if (unmapped.Count > 0 && table != null)  // a project with no list is not using roles
                Debug.Log("greenware: " + asset.name + ": no material in " + RolesPath + " for "
                          + string.Join(", ", unmapped.Select(r => Array.Exists(entries, e => e.role == r) ? r + " (its material is missing)" : r))
                          + ": the asset's own plain ones are kept", asset);
        }

        // Puts the materials the project chose itself on the asset as placed before onto the same asset imported again.
        // One placed before Greenware kept its record has none to read: it is said, and nothing comes across.
        public static void KeepChoices(GameObject previous, GreenwareMaterials asset)
        {
            var records = previous.GetComponents<GreenwareMaterials>();
            if (records.Length == 0)
            {
                Debug.LogWarning("greenware: " + previous.name + " was imported before Greenware kept which materials are its own, "
                                 + "so the materials put on it are not brought across: put them on " + asset.name + " again", asset);
                return;
            }
            var record = records[0];
            if (records.Length != 1 || asset == record || asset.GetComponents<GreenwareMaterials>().Length != 1)
                throw new InvalidOperationException("Material records for " + previous.name +
                    " are ambiguous. Use two separate placements with one GreenwareMaterials component each" +
                    " or import separately and assign the materials again.");
            // Match each override exactly once, including its level and moving part. Check the
            // whole transfer before drawing anything, even when called on an existing object.
            var original = record.slots.ToLookup(s => s.place);
            var replacement = asset.slots.ToLookup(s => s.place);
            var oldAddresses = record.slots.ToLookup(s => (s.renderer, s.index));
            var newAddresses = asset.slots.ToLookup(s => (s.renderer, s.index));
            var choices = new List<(GreenwareMaterials.Slot slot, Material material)>();
            foreach (var s in record.slots)
            {
                bool present = Drawn(s, out var material);
                InvalidOperationException Refuse(string problem) => new InvalidOperationException(
                    "Cannot keep " + (material != null ? material.name : "the material") + " on " + previous.name +
                    ". Material slot " + s.slot + " (" + s.place + ") is " + problem +
                    ". Restore a unique matching slot or import separately and assign the material again.");

                if (!present) throw Refuse("missing");
                if (s.renderer.GetComponentInParent<GreenwareMaterials>(true) != record)
                    throw Refuse("outside the previous placement");
                if (!Chosen(s, material)) continue;
                var matches = replacement[s.place];
                var target = matches.FirstOrDefault();
                if (original[s.place].Count() != 1 || oldAddresses[(s.renderer, s.index)].Count() != 1 ||
                    matches.Count() > 1 || target != null && newAddresses[(target.renderer, target.index)].Count() != 1)
                    throw Refuse("ambiguous");
                if (string.IsNullOrEmpty(s.place) || target == null || target.slot != s.slot || !Drawn(target, out _))
                    throw Refuse("missing");
                if (target.renderer.GetComponentInParent<GreenwareMaterials>(true) != asset)
                    throw Refuse("outside the replacement");
                choices.Add((target, material));
            }
            foreach (var choice in choices)
            {
                Draw(choice.slot, choice.material);
                choice.slot.transferred = true;
            }
        }

        [MenuItem("Greenware/Roles")]
        static void Roles()
        {
            if (AssetDatabase.LoadAssetAtPath<GreenwareRoles>(RolesPath) == null)
                AssetDatabase.CreateAsset(ScriptableObject.CreateInstance<GreenwareRoles>(), RolesPath);
            Selection.activeObject = AssetDatabase.LoadAssetAtPath<GreenwareRoles>(RolesPath);
        }

        [MenuItem("Greenware/Bind materials by role")]
        static void BindAll()
        {
            foreach (var asset in UnityEngine.Object.FindObjectsByType<GreenwareMaterials>(FindObjectsInactive.Include, FindObjectsSortMode.None))
            {
                Bind(asset);
                EditorSceneManager.MarkSceneDirty(asset.gameObject.scene);
            }
        }
    }
}
