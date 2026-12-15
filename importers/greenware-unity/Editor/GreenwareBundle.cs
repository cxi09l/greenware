// Brings a Greenware bundle into Unity on glTFast. glTFast already turns glTF's right-handed frame into
// Unity's left-handed one by reflecting X, once; Greenware adds no second reflection. Every level becomes a
// child of one GameObject named after the asset. With far levels, that GameObject's LODGroup holds them, each
// level's transition height set by the sidecar's pixel rule at ViewLines. A moving part (a slide or a hinge) arrives as its own
// GameObject, a child of its parent's, its origin at the joint, with a GreenwareJoint holding the joint in
// Unity's frame.
// Collision and gameplay data (M0-19): an object named "collision", after the levels, holds one child per shape,
// each with a GreenwareCollider and Unity's own collider: a BoxCollider turned with the box, a CapsuleCollider along
// its own Y (Unity's height is the whole capsule: the sidecar's length between the sphere centres, plus twice the
// radius), or a convex MeshCollider on a mesh of the hull's corners. The asset's GreenwareGameplay keeps the surface
// names, the mass and the project's own data as data. Program (x, y, z) is Unity (-x, z, -y): a mirror, so a box's
// third axis turns round, which leaves the box the same.
// A skinned asset (M0-20) arrives as glTFast makes it with Legacy animation: a SkinnedMeshRenderer on the asset's
// root node, four bones a vertex, the bones its children's tree, and an Animation on the level holding the test
// clip, `test`.
// A project's own materials are bound by role (M1-12): see GreenwareBinding.
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using GLTFast;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Greenware
{
    public static class GreenwareBundle
    {
        public const string Importer = "greenware-unity 0.0.0";
        // The view the pixel rule is turned into transition heights for: 1080 lines. (Its 60 degree field of
        // view matters only for distances, which Unity's screen-relative heights do not need.)
        public const int ViewLines = 1080;
        public const double ViewFovDeg = 60.0;
        // Each GLB's name, SHA-256 and length from the exact bytes glTFast received. Empty on refusal.
        public static readonly List<(string file, string sha256, long bytes)> Loaded =
            new List<(string file, string sha256, long bytes)>();

        public static string SidecarPath(string bundleDir)
        {
            var paths = Directory.GetFiles(bundleDir, "*.gw.json");
            if (paths.Length == 0) throw new FileNotFoundException("no sidecar (*.gw.json) in the bundle");
            if (paths.Length != 1) throw new InvalidDataException("BAD_BUNDLE: expected just one sidecar (*.gw.json)");
            return paths[0];
        }

        // JsonUtility cannot distinguish a missing list from null or an empty list. Read the
        // marker from the same dictionary used for project data, before creating anything.
        internal static void RefuseFailed(Dictionary<string, object> side)
        {
            if (!side.TryGetValue("failed", out var marker)) return;
            const string damaged = "BAD_BUNDLE: damaged failed-build marker. Rebuild from the original program.";
            if (!(marker is List<object> rows) || rows.Count == 0) throw new InvalidDataException(damaged);
            var messages = new List<string>();
            foreach (var entry in rows)
            {
                if (!(entry is Dictionary<string, object> row) ||
                    !row.TryGetValue("target", out var key) || string.IsNullOrEmpty(key as string) ||
                    !row.TryGetValue("message", out var message) || string.IsNullOrEmpty(message as string))
                    throw new InvalidDataException(damaged);
                messages.Add((string)message);
            }
            var asset = side.TryGetValue("asset", out var name) ? name as string : "this bundle";
            throw new InvalidDataException("FAILED_BUNDLE: " + asset + " is what a build drew when it missed its targets: "
                + string.Join("; ", messages) + ". Review with picture or measure, then build again after fixing the targets.");
        }

        internal static void CheckValues(Dictionary<string, object> side)
        {
            if (!side.TryGetValue("values", out var fields)) return;
            if (!(fields is Dictionary<string, object> layout))
                throw new InvalidDataException("BAD_BUNDLE: values must be a dictionary. Rebuild from the original program.");
            var last = 3;
            if (side.TryGetValue("behaviours", out var behaviours) && behaviours is List<object> all)
                foreach (var item in all)
                    if (item is Dictionary<string, object> d && d.TryGetValue("name", out var n) && n as string == "level_slide")
                        last = 4;
            var used = new HashSet<(int, string)>();
            foreach (var field in layout)
                if (!(field.Value is Dictionary<string, object> row) || !row.TryGetValue("set", out var index)
                        || !(index is double id) || id != (int)id || id < 1 || id > last
                        || !row.TryGetValue("channel", out var value) || !(value is string ch)
                        || (ch != "x" && ch != "y") || !used.Add(((int)id, ch)))
                    throw new InvalidDataException("BAD_BUNDLE: no usable value channel for " + field.Key
                        + ". Rebuild from the original program.");
        }

        [MenuItem("Greenware/Import bundle...")]
        static async void ImportFromMenu()
        {
            var file = EditorUtility.OpenFilePanel("Greenware bundle", "", "json");
            if (file == "") return;
            var root = await Import(Path.GetDirectoryName(file));
            EditorSceneManager.MarkSceneDirty(root.scene);
        }

        // Keep the sidecar argument for existing scripts. Always use the copy checked with this generation.
        public static Task<GameObject> Import(string bundleDir, Sidecar sidecar = null, GameObject previous = null) =>
            Import(bundleDir, receiveSidecar: null, previous: previous);

        // A reader that also inspects the clip needs the exact sidecar from this import.
        // The folder may already hold a different generation when glTFast finishes.
        internal static async Task<GameObject> Import(string bundleDir, System.Action<Sidecar> receiveSidecar,
                                                      GameObject previous = null)
        {
            Loaded.Clear();
            var (sidecar, side, levels) = BundleSnapshot.Read(bundleDir);
            var states = side.TryGetValue("gameplay", out var data) && data is Dictionary<string, object> fields &&
                         fields.TryGetValue("damage", out var defs)
                ? ((List<object>)defs).Cast<Dictionary<string, object>>().ToArray()
                : new Dictionary<string, object>[0];
            string selected = previous == null ? null : GreenwareDamage.Pieces(previous)
                .FirstOrDefault(p => p.gameObject.activeSelf)?.state;
            if (selected != null && !states.Any(s => (string)s["name"] == selected))
                throw new IOException("The active damage state was removed. Keep the previous placement or import separately.");
            var root = new GameObject(sidecar.asset);
            var imports = new List<GltfImport>();
            var hulls = new List<Mesh>();
            try
            {
                var slots = new List<GreenwareMaterials.Slot>();
                root.AddComponent<GreenwareParts>().entries = sidecar.parts ?? System.Array.Empty<GreenwareParts.Entry>();
                for (var i = 0; i < sidecar.levels.Length; i++)
                {
                    var levelName = i == 0 ? sidecar.asset : sidecar.asset + "_L" + i;
                    var holder = new GameObject(levelName);
                    holder.transform.SetParent(root.transform, false);
                    // The default defer agent needs play mode (DontDestroyOnLoad); in the editor, load uninterrupted.
                    var gltf = new GltfImport(deferAgent: new UninterruptedDeferAgent());
                    imports.Add(gltf);
                    var settings = new ImportSettings { GenerateMipMaps = false, AnimationMethod = AnimationMethod.Legacy };
                    var level = levels[i];
                    if (!await gltf.Load(level.bytes, importSettings: settings))
                        throw new IOException("glTFast could not load " + sidecar.levels[i].file);
                    if (!await gltf.InstantiateMainSceneAsync(holder.transform))
                        throw new IOException("glTFast could not instantiate " + sidecar.levels[i].file);
                    RestoreValues(holder);
                    foreach (var smr in holder.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                        smr.quality = SkinQuality.Bone4;  // the bundle's four bones a vertex, whatever the quality settings
                    AddJoints(holder, sidecar);
                    AddSwapSlots(holder, sidecar, i > 0);
                    foreach (var state in states)
                    {
                        var node = holder.GetComponentsInChildren<Transform>(true).SingleOrDefault(t => t.name == (string)state["node"]);
                        if (node == null || node.GetComponentInChildren<Renderer>(true) == null)
                            throw new IOException("Missing damage mesh " + state["node"] + ". Rebuild the bundle.");
                        node.gameObject.AddComponent<GreenwareDamage>().state = (string)state["name"];
                    }
                    slots.AddRange(GreenwareBinding.Slots(holder, i, level.roles, level.lights));
                    if (i == 0) AddAttachments(holder, sidecar);  // attachment points are level 0's
                    if (i > 0 && side.ContainsKey("skeleton"))
                        ShareRig(root.transform.GetChild(0).gameObject, holder);
                    holder.SetActive(i == 0 || sidecar.levels.Length > 1);
                }
                if (sidecar.levels.Length > 1) AddLevelGroup(root, sidecar);
                AddGameplay(root, side, hulls);
                if (states.Length > 0) GreenwareDamage.SetState(root, selected ?? (string)states[0]["name"]);
                var materials = root.AddComponent<GreenwareMaterials>();
                materials.slots = slots.ToArray();
                GreenwareBinding.Bind(materials);
                if (previous != null)
                {
                    GreenwareBinding.KeepChoices(previous, materials);
                    var seen = new Dictionary<(int, string), bool>();
                    foreach (var mark in previous.GetComponentsInChildren<GreenwareSwapSlot>(true))
                        seen[(Level(previous, mark), mark.slot)] = mark.gameObject.activeSelf;
                    foreach (var mark in root.GetComponentsInChildren<GreenwareSwapSlot>(true))
                        if (seen.TryGetValue((Level(root, mark), mark.slot), out var state) ||
                            seen.TryGetValue((0, mark.slot), out state)) mark.gameObject.SetActive(state);
                }
                receiveSidecar?.Invoke(sidecar);
                for (int i = 0; i < levels.Length; i++)
                    Loaded.Add((sidecar.levels[i].file, levels[i].sha256, levels[i].bytes.LongLength));
                return root;
            }
            catch
            {
                // Only the rejected import owns these resources. The project's materials
                // and the previous placement can still be in use elsewhere in the scene.
                if (root != null) Object.DestroyImmediate(root);
                foreach (var hull in hulls) Object.DestroyImmediate(hull);
                foreach (var gltf in imports) gltf.Dispose();
                throw;
            }
        }

        static int Level(GameObject root, GreenwareSwapSlot marker)
        {
            var holder = marker.transform;
            while (holder.parent != null && holder.parent != root.transform) holder = holder.parent;
            return holder.GetSiblingIndex();
        }

        // The first Legacy animation remains active when its renderer is hidden. Renderers keep
        // their own bind matrix order and follow the corresponding transforms on the first rig.
        static void ShareRig(GameObject first, GameObject level)
        {
            var original = first.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var copies = level.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var bones = original.SelectMany(m => m.bones).Distinct().ToDictionary(b => b.name);
            var local = new HashSet<Transform>(copies.SelectMany(m => m.bones));
            if (bones.Count == 0 || bones.Count != local.Count ||
                local.Any(b => !bones.TryGetValue(b.name, out var keep) ||
                    b.localPosition != keep.localPosition || b.localRotation != keep.localRotation))
                throw new IOException("The far level needs the same bones as full detail. Rebuild the asset.");
            foreach (var renderer in copies)
            {
                renderer.bones = renderer.bones.Select(b => bones[b.name]).ToArray();
                renderer.rootBone = original[0].rootBone;
            }
            foreach (var controller in level.GetComponentsInChildren<Animation>(true))
                Object.DestroyImmediate(controller);
            foreach (var joint in local.Where(b => !local.Contains(b.parent)).ToArray())
            {
                if (joint.GetComponentInChildren<Renderer>(true) != null)
                    throw new IOException("Unexpected renderer inside the far level's skeleton.");
                Object.DestroyImmediate(joint.gameObject);
            }
        }

        static Vector3 U(object p)
        {
            var v = (List<object>)p;
            return new Vector3(-(float)(double)v[0], (float)(double)v[2], -(float)(double)v[1]);
        }

        static void AddGameplay(GameObject root, Dictionary<string, object> side, List<Mesh> hulls)
        {
            if (!side.TryGetValue("gameplay", out var g) || !(g is Dictionary<string, object> gameplay) || gameplay.Count == 0)
                return;
            var surface = gameplay.TryGetValue("surface", out var sv) ? (Dictionary<string, object>)sv : new Dictionary<string, object>();
            if (gameplay.TryGetValue("collision", out var cv) && ((List<object>)cv).Count > 0)
            {
                var holder = new GameObject("collision");
                holder.transform.SetParent(root.transform, false);
                foreach (Dictionary<string, object> s in (List<object>)cv)
                {
                    var group = (string)s["group"];
                    var shape = (string)s["shape"];
                    var go = new GameObject(group);
                    go.transform.SetParent(holder.transform, false);
                    var mark = go.AddComponent<GreenwareCollider>();
                    mark.group = group;
                    mark.shape = shape;
                    mark.surface = surface.TryGetValue(group, out var name) ? (string)name : "";
                    if (shape == "box")
                    {
                        var axes = (List<object>)s["axes"];
                        var x = U(axes[0]).normalized;
                        var y = Vector3.ProjectOnPlane(U(axes[1]), x).normalized;
                        go.transform.localPosition = U(s["center"]);
                        go.transform.localRotation = Quaternion.LookRotation(Vector3.Cross(x, y), y);
                        var size = (List<object>)s["size"];
                        go.AddComponent<BoxCollider>().size = new Vector3((float)(double)size[0], (float)(double)size[1], (float)(double)size[2]);
                    }
                    else if (shape == "capsule")
                    {
                        go.transform.localPosition = U(s["center"]);
                        go.transform.localRotation = Quaternion.FromToRotation(Vector3.up, U(s["axis"]).normalized);
                        var capsule = go.AddComponent<CapsuleCollider>();
                        capsule.direction = 1;
                        capsule.radius = (float)(double)s["radius"];
                        capsule.height = (float)((double)s["length"] + 2.0 * (double)s["radius"]);
                    }
                    else if (shape == "hull")
                    {
                        var points = (List<object>)s["points"];
                        var vertices = new Vector3[points.Count];
                        for (var i = 0; i < points.Count; i++) vertices[i] = U(points[i]);
                        var triangles = new List<int>();
                        for (var i = 1; i < vertices.Length - 1; i++) triangles.AddRange(new[] { 0, i, i + 1 });  // a fan: the hull needs only the corners
                        var mesh = new Mesh();
                        hulls.Add(mesh);
                        mesh.name = "collision_" + group;
                        mesh.vertices = vertices;
                        mesh.triangles = triangles.ToArray();
                        var collider = go.AddComponent<MeshCollider>();
                        collider.convex = true;
                        collider.sharedMesh = mesh;
                    }
                    else throw new IOException("collision shape " + shape + " is not one this importer knows");
                    if (s.TryGetValue("bone", out var boneName))
                    {
                        var bone = root.GetComponentsInChildren<SkinnedMeshRenderer>(true)
                            .SelectMany(r => r.bones).FirstOrDefault(b => b.name == (string)boneName);
                        if (bone == null) throw new IOException("missing collision bone " + boneName);
                        go.transform.SetParent(bone, true);
                    }
                    else if (s.TryGetValue("node", out var jointName))
                    {
                        var joint = root.transform.GetChild(0).GetComponentsInChildren<GreenwareJoint>(true)
                            .FirstOrDefault(j => j.name == (string)jointName);
                        if (joint == null) throw new IOException("missing collider joint " + jointName);
                        go.transform.SetParent(joint.transform, true);
                    }
                }
            }
            var data = root.AddComponent<GreenwareGameplay>();
            var groups = new List<string>(surface.Keys);
            groups.Sort(string.CompareOrdinal);
            data.surfaceGroups = groups.ToArray();
            data.surfaceNames = groups.ConvertAll(k => (string)surface[k]).ToArray();
            if (gameplay.TryGetValue("mass_kg", out var mass)) { data.hasMass = true; data.massKg = (double)mass; }
            if (gameplay.TryGetValue("project", out var project))
            {
                var namespaces = new List<string>(((Dictionary<string, object>)project).Keys);
                namespaces.Sort(string.CompareOrdinal);
                data.projectNamespaces = namespaces.ToArray();
                data.projectJson = GreenwareJson.Write(project);
            }
        }

        // A level's mesh as Unity holds it: on a MeshFilter, or on a SkinnedMeshRenderer for a skinned asset
        // (M0-20), with the transform it is drawn from (at rest, for a skinned mesh) and its renderer.
        public struct LevelMesh
        {
            public Mesh mesh;
            public Transform transform;
            public Renderer renderer;
        }

        public static LevelMesh Of(Renderer r)
        {
            var skinned = r as SkinnedMeshRenderer;
            var mesh = skinned != null ? skinned.sharedMesh : r.GetComponent<MeshFilter>().sharedMesh;
            return new LevelMesh { mesh = mesh, transform = r.transform, renderer = r };
        }

        public static List<LevelMesh> Meshes(GameObject go)
        {
            var found = new List<LevelMesh>();
            foreach (var mf in go.GetComponentsInChildren<MeshFilter>(true))
                found.Add(new LevelMesh { mesh = mf.sharedMesh, transform = mf.transform, renderer = mf.GetComponent<MeshRenderer>() });
            foreach (var smr in go.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                found.Add(Of(smr));
            return found;
        }

        // Level 0's box from its vertices in their world places: a turned renderer's own box would overshoot.
        public static Bounds LevelBounds(GameObject holder)
        {
            Bounds? b = null;
            foreach (var lm in Meshes(holder))
                foreach (var v in lm.mesh.vertices)
                {
                    var p = lm.transform.TransformPoint(v);
                    if (b.HasValue) { var e = b.Value; e.Encapsulate(p); b = e; } else b = new Bounds(p, Vector3.zero);
                }
            return b ?? new Bounds();
        }

        // One LODGroup over every level. Its size is level 0's largest side; level k shows while its detail
        // draws at least the sidecar's pixels on a screen ViewLines tall, so its transition height is
        // detail_px * size / (ViewLines * detail_m). The last level never culls.
        static void AddLevelGroup(GameObject root, Sidecar sidecar)
        {
            var group = root.AddComponent<LODGroup>();
            group.fadeMode = LODFadeMode.None;
            group.animateCrossFading = false;
            var box = LevelBounds(root.transform.GetChild(0).gameObject);
            var size = Mathf.Max(box.size.x, Mathf.Max(box.size.y, box.size.z));
            var lods = new LOD[sidecar.levels.Length];
            for (var i = 0; i < lods.Length; i++)
            {
                var height = i < lods.Length - 1
                    ? sidecar.@switch.detail_px * size / (ViewLines * sidecar.levels[i].detail_m)
                    : 0.0;
                lods[i] = new LOD((float)height, root.transform.GetChild(i).GetComponentsInChildren<Renderer>(true));
            }
            group.SetLODs(lods);
            group.localReferencePoint = root.transform.InverseTransformPoint(box.center);
            group.size = size;
        }

        // Each joint on its node's GameObject. The sidecar's axis is in the program's frame (Z up); glTF's is
        // (x, z, -y) and Unity's reflects glTF's X: (-x, z, -y). The reflection turns a rotation's sense, so a
        // hinge's axis is stored negated, (x, -z, y), and a positive angle still turns the way the bundle says.
        // Each attachment point is the empty child transform glTFast made of its node, marked.
        static void AddAttachments(GameObject holder, Sidecar sidecar)
        {
            if (sidecar.attachments == null) return;
            var all = holder.GetComponentsInChildren<Transform>(true);
            foreach (var a in sidecar.attachments)
            {
                var node = System.Array.Find(all, t => t.name == a.node);
                if (node == null || node.childCount > 0 || node.GetComponent<MeshFilter>() != null)
                    throw new IOException("the level has no empty node " + a.node);
                var marker = node.gameObject.AddComponent<GreenwareAttachment>();
                marker.attachment = a.name;
                marker.role = a.role;
                marker.part = a.part;
            }
        }

        // Each swap slot (M1-51) arrives from glTFast as a root of the level's glTF scene, a GameObject named for the slot
        // holding its skinned mesh on the level's bones: it is marked, so a game finds it by name or by its marker.
        static void AddSwapSlots(GameObject holder, Sidecar sidecar, bool far)
        {
            if (sidecar.slots == null) return;
            var all = holder.GetComponentsInChildren<Transform>(true);
            foreach (var s in sidecar.slots)
            {
                var node = System.Array.Find(all, t => t.name == s.node && t.GetComponentInChildren<SkinnedMeshRenderer>(true) != null);
                if (far && node == null) continue; // a dropped slot
                if (node == null || node.GetComponentInChildren<SkinnedMeshRenderer>(true) == null)
                    throw new IOException("the level has no skinned swap slot " + s.node);
                var marker = node.gameObject.AddComponent<GreenwareSwapSlot>();
                marker.slot = s.name;
                marker.groups = s.groups;
            }
        }

        static void AddJoints(GameObject holder, Sidecar sidecar)
        {
            if (sidecar.joints == null) return;
            var all = holder.GetComponentsInChildren<Transform>(true);
            foreach (var j in sidecar.joints)
            {
                var node = System.Array.Find(all, t => t.name == j.node);
                if (node == null) throw new IOException("the level has no node " + j.node);
                var joint = node.gameObject.AddComponent<GreenwareJoint>();
                joint.kind = j.kind;
                var slideAxis = new Vector3((float)-j.axis[0], (float)j.axis[2], (float)-j.axis[1]);
                joint.axis = j.kind == "slide" ? slideAxis : -slideAxis;
                joint.limits = new Vector2((float)j.limits[0], (float)j.limits[1]);
                joint.restPosition = node.localPosition;
                joint.restRotation = node.localRotation;
            }
        }

        // glTFast turns every UV set's V upside down (v' = 1 - v), as textures want. Greenware's named values
        // in UV sets 1 to 4 are not texture coordinates. Turn them back so shaders read the stored values.
        static void RestoreValues(GameObject holder)
        {
            var seen = new System.Collections.Generic.HashSet<Mesh>();
            foreach (var lm in Meshes(holder))
            {
                var mesh = lm.mesh;
                if (mesh == null || !seen.Add(mesh)) continue;
                var uvs = new System.Collections.Generic.List<Vector2>();
                for (var set = 1; set <= 4; set++)
                {
                    if (!mesh.HasVertexAttribute(UnityEngine.Rendering.VertexAttribute.TexCoord0 + set)) continue;
                    mesh.GetUVs(set, uvs);
                    for (var k = 0; k < uvs.Count; k++) uvs[k] = new Vector2(uvs[k].x, 1f - uvs[k].y);
                    mesh.SetUVs(set, uvs);
                }
            }
        }
    }

    [System.Serializable]
    public class SidecarLevel { public string file; public int triangles; public double detail_m; }

    [System.Serializable]
    public class SidecarSwitch { public double detail_px; }

    [System.Serializable]
    public class SidecarJoint
    {
        public int part;
        public string node;
        public string parent;
        public string kind;
        public double[] axis;
        public double[] limits;
        public double[] pivot;
    }

    [System.Serializable]
    public class SidecarAttachment
    {
        public string name;
        public string node;
        public int part;
        public string role;
        public string parent;
        public double[] position;
    }

    [System.Serializable]
    public class SidecarClip { public string name; public double[] samples_s; }

    [System.Serializable]
    public class SidecarSkeleton { public SidecarClip clip; }

    [System.Serializable]
    public class SidecarSwapSlot { public string name; public string node; public string[] groups; }

    [System.Serializable]
    public class Sidecar
    {
        public string asset;
        public SidecarLevel[] levels;
        public GreenwareParts.Entry[] parts;
        public SidecarSwitch @switch;
        public SidecarJoint[] joints;
        public SidecarAttachment[] attachments;
        public SidecarSkeleton skeleton;  // M0-20; JsonUtility makes an empty one when the sidecar has none
        public SidecarSwapSlot[] slots;  // M1-51
    }
}
