// Run in batch mode: imports a bundle with greenware-unity, reads it back into a receipt, draws a picture.
//   Unity -batchmode -projectPath <p> -executeMethod Greenware.MatrixReceipt.Run
//         -greenwareBundle <bundle> -greenwareOut <out> -logFile <log>
// The editor keeps ticking while glTFast loads; the method exits the editor itself when done, after
// writing error.txt if anything failed.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;

namespace Greenware
{
    public static class MatrixReceipt
    {
        static string _out;
        static Task _job;
        static int _waitFrames;

        public static void Run()
        {
            var args = Environment.GetCommandLineArgs();
            string Arg(string name) => args[Array.IndexOf(args, name) + 1];
            var bundle = Arg("-greenwareBundle");
            _out = Arg("-greenwareOut");
            Directory.CreateDirectory(_out);
            // glTF's colours are linear; a project in Gamma space would draw them too light.
            if (PlayerSettings.colorSpace != ColorSpace.Linear)
                PlayerSettings.colorSpace = ColorSpace.Linear;
            _job = Work(bundle);
            EditorApplication.update += Tick;
        }

        static void Tick()
        {
            if (!_job.IsCompleted) return;
            EditorApplication.update -= Tick;
            if (_job.IsFaulted)
            {
                File.WriteAllText(Path.Combine(_out, "error.txt"), _job.Exception.ToString());
                EditorApplication.Exit(1);
                return;
            }
            EditorApplication.Exit(0);
        }

        static async Task Work(string bundle)
        {
            var t0 = DateTime.UtcNow;
            Sidecar verified = null;
            Action<Sidecar> sidecar = data => verified = data;
            var root = await GreenwareBundle.Import(bundle, sidecar);
            var receipt = ReadBack(root);
            var names = root.GetComponent<GreenwareParts>().entries.Select(p =>
                Str(p.id.ToString(CultureInfo.InvariantCulture)) + ":" + Str(p.group));
            receipt.Append(",\n  \"part_names\": {" + string.Join(",", names) + "}");
            // Each GLB the importer loaded, hashed inside Unity (GreenwareBundle.Loaded).
            receipt.Append(",\n  \"loaded\": [" + string.Join(", ", GreenwareBundle.Loaded.Select(f =>
                "{\"file\": " + Str(f.file) + ", \"sha256\": " + Str(f.sha256) + ", \"bytes\": "
                + f.bytes.ToString(CultureInfo.InvariantCulture) + "}")) + "]");
            var renderer = Picture(root, Path.Combine(_out, "picture.png"), out var restFrame);
            var sheet = SheetViews(root);
            // Always there, null when no views were asked: the matrix knows this importer takes part (M2-08).
            receipt.Append(",\n  \"sheet_views\": " + (sheet ?? "null"));
            receipt.Append(",\n  \"sheet_light\": " + (_sheetLight ?? "null"));
            if (_farPictures != null) receipt.Append(",\n  \"far_pictures\": " + _farPictures);
            var clip = verified.skeleton?.clip;
            if (clip != null && !string.IsNullOrEmpty(clip.name))
                receipt.Append(",\n  \"skin\": " + Skin(root, clip, verified.levels.Length));
            var swapMarks = root.transform.GetChild(0).GetComponentsInChildren<GreenwareSwapSlot>(true);
            if (swapMarks.Length > 0 && clip != null)
            {
                // With swap slots (M1-51), a second picture: the first slot shown, every other hidden, at the test
                // clip's last sample, the combined pose.
                var level0 = root.transform.GetChild(0).gameObject;
                var anim = level0.GetComponentInChildren<Animation>(true);
                var played = anim.GetClip(clip.name);
                var at = clip.samples_s[clip.samples_s.Length - 1];
                played.SampleAnimation(anim.gameObject, (float)at);
                foreach (var m in swapMarks.Skip(1)) m.gameObject.SetActive(false);
                Picture(root, Path.Combine(_out, "slots.png"), out _, restFrame, posed: true);
                foreach (var m in swapMarks) m.gameObject.SetActive(true);
                played.SampleAnimation(anim.gameObject, 0f);
                receipt.Append(",\n  \"slots_picture\": {\"file\": \"slots.png\", \"shown\": [" + Str(swapMarks[0].slot)
                               + "], \"hidden\": " + List(swapMarks.Skip(1).Select(m => m.slot)) + ", \"at_s\": " + Num(at) + "}");
            }
            receipt.Append(",\n  \"picture\": \"picture.png\"");
            receipt.Append(",\n  \"renderer\": " + Str(renderer));
            receipt.Append(",\n  \"timing_s\": " + Num((DateTime.UtcNow - t0).TotalSeconds));
            receipt.Append("\n}\n");
            File.WriteAllText(Path.Combine(_out, "receipt.json"), receipt.ToString());
        }

        static string Num(double v) => v.ToString("R", CultureInfo.InvariantCulture);
        static string Str(string s) => "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
        static string Vec(Vector3 v) => "[" + Num(v.x) + ", " + Num(v.y) + ", " + Num(v.z) + "]";
        static string List(IEnumerable<string> items) => "[" + string.Join(", ", items.Select(Str)) + "]";

        static StringBuilder ReadBack(GameObject root)
        {
            var levels = new List<string>();
            var objects = new List<string>();
            Bounds? level0 = null;
            var group = root.GetComponent<LODGroup>();
            var lods = group != null ? group.GetLODs() : null;
            // The levels come first; the "collision" object, holding Greenware's colliders, is not one.
            var levelCount = Enumerable.Range(0, root.transform.childCount)
                .Count(k => GreenwareBundle.Meshes(root.transform.GetChild(k).gameObject).Count > 0);
            for (var i = 0; i < levelCount; i++)
            {
                var holder = root.transform.GetChild(i).gameObject;
                var wasActive = holder.activeSelf;
                holder.SetActive(true);
                var triangles = 0;
                var materials = new List<string>();
                var uvSets = new List<string>();
                Bounds? bounds = null;
                // With far levels, each level as the LODGroup holds it, so a level in the wrong slot shows.
                var filters = lods != null
                    ? (i < lods.Length ? lods[i].renderers.Select(GreenwareBundle.Of).ToList() : new List<GreenwareBundle.LevelMesh>())
                    : GreenwareBundle.Meshes(holder);
                foreach (var mf in filters)
                {
                    var mesh = mf.mesh;
                    for (var s = 0; s < mesh.subMeshCount; s++)
                        triangles += (int)(mesh.GetIndexCount(s) / 3);
                    foreach (var name in SlotNames(mf.renderer))
                        if (!materials.Contains(name)) materials.Add(name);
                    for (var c = 0; c < 8; c++)
                    {
                        var attr = VertexAttribute.TexCoord0 + c;
                        if (mesh.HasVertexAttribute(attr))
                            uvSets.Add("UV" + c + ":" + mesh.GetVertexAttributeFormat(attr) + "x" + mesh.GetVertexAttributeDimension(attr));
                    }
                    // From the vertices in their world places: a turned object's renderer box would overshoot.
                    foreach (var v in mesh.vertices)
                    {
                        var p = mf.transform.TransformPoint(v);
                        bounds = bounds.HasValue ? Encapsulate(bounds.Value, new Bounds(p, Vector3.zero)) : new Bounds(p, Vector3.zero);
                    }
                }
                holder.SetActive(wasActive);
                var b = bounds ?? new Bounds();
                if (i == 0) level0 = b;
                // Level 0's corners are the receipt's own `corners`; every far level carries its own, from the LOD slot.
                levels.Add("{\"level\": " + i + ", \"triangles\": " + triangles + ", \"materials\": " + List(materials)
                           + (i > 0 ? ", \"corners\": " + Corners(filters, i) : "") + "}");
                objects.Add("{\"name\": " + Str(holder.name) + ", \"type\": \"mesh\", \"level\": " + i + ", \"triangles\": " + triangles
                            + ", \"bounds\": {\"min\": " + Vec(b.min) + ", \"max\": " + Vec(b.max) + "}, \"materials\": " + List(materials)
                            + ", \"uv_sets\": " + List(uvSets) + "}");
            }
            var l0 = level0 ?? new Bounds();
            var sb = new StringBuilder();
            sb.Append("{\n  \"receipt\": \"receipt-1\",\n  \"engine\": \"unity\"");
            sb.Append(",\n  \"engine_version\": " + Str(Application.unityVersion));
            sb.Append(",\n  \"importer\": " + Str(GreenwareBundle.Importer + ", glTFast " + GltfastVersion()));
            sb.Append(",\n  \"asset\": " + Str(root.name));
            sb.Append(",\n  \"levels\": [" + string.Join(", ", levels) + "]");
            sb.Append(",\n  \"objects\": [" + string.Join(", ", objects) + "]");
            sb.Append(",\n  \"bounds\": {\"min\": " + Vec(l0.min) + ", \"max\": " + Vec(l0.max) + "}");
            sb.Append(",\n  \"corners\": " + Corners(root.transform.GetChild(0).gameObject));
            var twoSided = Enumerable.Range(0, levelCount).SelectMany(i => TwoSided(root.transform.GetChild(i).gameObject))
                .Distinct().OrderBy(name => name, System.StringComparer.Ordinal).ToList();
            sb.Append(",\n  \"two_sided\": " + List(twoSided));
            sb.Append(",\n  \"materials\": " + Materials(root));
            sb.Append(",\n  \"bound\": " + Bound(root));
            sb.Append(",\n  \"role_list\": " + RoleList());
            sb.Append(",\n  \"joints\": " + Joints(root.transform.GetChild(0).gameObject));
            sb.Append(",\n  \"sockets\": " + Sockets(root.transform.GetChild(0).gameObject));
            if (lods != null)
            {
                var heights = lods.Take(lods.Length - 1).Select(l => Num(l.screenRelativeTransitionHeight));
                sb.Append(",\n  \"switch\": {\"view\": {\"lines\": " + GreenwareBundle.ViewLines + ", \"fov_deg\": "
                          + Num(GreenwareBundle.ViewFovDeg) + "}, \"unit\": \"relative_height\", \"values\": ["
                          + string.Join(", ", heights) + "], \"size_m\": " + Num(group.size) + ", \"lod_bias\": "
                          + Num(QualitySettings.lodBias) + ", \"last_height\": " + Num(lods[lods.Length - 1].screenRelativeTransitionHeight) + "}");
            }
            sb.Append(",\n  \"color_space\": " + Str(QualitySettings.activeColorSpace.ToString()));
            var gameplay = root.GetComponent<GreenwareGameplay>();
            sb.Append(",\n  \"collision\": " + Collision(root));
            sb.Append(",\n  \"names\": " + Names(root, levelCount));
            sb.Append(",\n  \"gameplay\": " + Gameplay(root, gameplay));
            var pieces = root.GetComponentsInChildren<GreenwareDamage>(true);
            if (pieces.Length > 0)
            {
                string Shown()
                {
                    var rows = Enumerable.Range(0, levelCount).Select(i => List(root.transform.GetChild(i)
                        .GetComponentsInChildren<GreenwareDamage>(true)
                        .Where(p => p.gameObject.activeSelf && p.GetComponentInChildren<Renderer>() != null)
                        .Select(p => p.state))).Distinct().ToArray();
                    return rows.Single();
                }
                var history = new List<string> { Shown() };
                var names = pieces.Select(p => p.state).Distinct().ToList();
                names.Add(names.First());
                var attached = new GameObject("attached");
                attached.transform.SetParent(root.transform, false);
                try
                {
                    attached.AddComponent<GreenwareParts>();
                    var independent = new GameObject("separate piece");
                    independent.transform.SetParent(attached.transform, false);
                    independent.AddComponent<GreenwareDamage>().state = "child_only";
                    foreach (var state in names)
                    {
                        GreenwareDamage.SetState(root, state);
                        if (!independent.activeSelf) throw new Exception("Changed a separate prop's damage state");
                        history.Add(Shown());
                    }
                }
                finally { UnityEngine.Object.DestroyImmediate(attached); }
                sb.Append(",\n  \"damage\": [" + string.Join(", ", history) + "]");
            }
            sb.Append(",\n  \"skipped\": " + List(gameplay != null ? gameplay.projectNamespaces.Select(n => "project:" + n) : new string[0]));
            return sb;
        }

        static string Named(string name, string parent) =>
            "{\"name\": " + Str(name) + ", \"parent\": " + (parent == null ? "null" : Str(parent)) + "}";

        // The nearest Transform above `t` that a thing rides on: a bone, a moving part's, or the asset's own.
        static string RidesOn(Transform t, GameObject root)
        {
            var bones = new HashSet<Transform>(root.GetComponentsInChildren<SkinnedMeshRenderer>(true).SelectMany(r => r.bones));
            for (var p = t.parent; p != null && p != root.transform; p = p.parent)
                if (bones.Contains(p) || p.GetComponent<GreenwareJoint>() != null) return p.name;
            return root.name;
        }

        // The names Unity holds after the import, from its own GameObjects and materials (M2-08): the asset's object
        // and each moving part's, each with its parent; each renderer's materials, over every level (a project's own
        // is named by its slot, as elsewhere in the receipt); each attachment point and each collider, with what it
        // rides on.
        static string Names(GameObject root, int levelCount)
        {
            var level0 = root.transform.GetChild(0).gameObject;
            var nodes = new List<string> { Named(root.name, null) };
            foreach (var j in level0.GetComponentsInChildren<GreenwareJoint>(true))
                nodes.Add(Named(j.name, j.transform.parent != null ? j.transform.parent.name : null));
            var slots = new List<string>();
            for (var i = 0; i < levelCount; i++)
                foreach (var r in root.transform.GetChild(i).GetComponentsInChildren<Renderer>(true))
                    foreach (var name in SlotNames(r))
                        if (name != "" && !slots.Contains(name)) slots.Add(name);
            var attachments = level0.GetComponentsInChildren<GreenwareAttachment>(true)
                .Select(a => Named(a.name, a.transform.parent != null ? a.transform.parent.name : null));
            var colliders = root.GetComponentsInChildren<GreenwareCollider>(true)
                .Select(c => Named(c.gameObject.name, RidesOn(c.transform, root)));
            return "{\"nodes\": [" + string.Join(", ", nodes) + "], \"slots\": " + List(slots)
                   + ", \"attachments\": [" + string.Join(", ", attachments) + "], \"colliders\": ["
                   + string.Join(", ", colliders) + "]}";
        }

        static readonly Vector3[] Signs = { new Vector3(-1, -1, -1), new Vector3(-1, -1, 1), new Vector3(-1, 1, -1), new Vector3(-1, 1, 1),
                                            new Vector3(1, -1, -1), new Vector3(1, -1, 1), new Vector3(1, 1, -1), new Vector3(1, 1, 1) };

        // Each of Greenware's colliders as Unity holds it, in the world: a box's eight corners, a capsule's two
        // sphere centres and radius, a hull mesh's corners; and its bounds as the physics engine reports them.
        static string Collision(GameObject root)
        {
            Physics.SyncTransforms();
            var shapes = new List<string>();
            foreach (var mark in root.GetComponentsInChildren<GreenwareCollider>(true))
            {
                var collider = mark.GetComponent<Collider>();
                var t = mark.transform;
                var entry = "{\"group\": " + Str(mark.group) + ", \"shape\": " + Str(mark.shape) + ", \"type\": " + Str(collider.GetType().Name)
                            + ", \"name\": " + Str(mark.gameObject.name) + ", \"surface\": " + Str(mark.surface) + ", \"bounds\": {\"min\": " + Vec(collider.bounds.min)
                            + ", \"max\": " + Vec(collider.bounds.max) + "}";
                if (root.GetComponentsInChildren<SkinnedMeshRenderer>(true).Any(r => r.bones.Contains(t.parent)))
                    entry += ", \"bone\": " + Str(t.parent.name);
                if (t.parent.GetComponent<GreenwareJoint>() != null)
                    entry += ", \"node\": " + Str(t.parent.name);
                if (collider is BoxCollider box)
                    entry += ", \"corners\": [" + string.Join(", ", Signs.Select(sg => Vec(t.TransformPoint(box.center + Vector3.Scale(sg, box.size / 2))))) + "]";
                else if (collider is CapsuleCollider capsule)
                {
                    var axis = capsule.direction == 0 ? Vector3.right : capsule.direction == 1 ? Vector3.up : Vector3.forward;
                    var half = capsule.height / 2 - capsule.radius;
                    entry += ", \"ends\": [" + Vec(t.TransformPoint(capsule.center - axis * half)) + ", "
                             + Vec(t.TransformPoint(capsule.center + axis * half)) + "], \"radius\": " + Num(capsule.radius * t.lossyScale.x);
                }
                else if (collider is MeshCollider mesh)
                {
                    // Its corners as given, and how far the furthest stands out of the shape Unity's physics made of them.
                    var points = mesh.sharedMesh.vertices.Select(v => t.TransformPoint(v)).ToArray();
                    entry += ", \"points\": [" + string.Join(", ", points.Select(Vec)) + "], \"cooked_off_m\": "
                             + Num(CookedOff(mesh, points));
                }
                shapes.Add(entry + "}");
            }
            return "[" + string.Join(", ", shapes) + "]";
        }

        // How far, in metres, the furthest of these corners stands out of the collider's own flat sides, or -1 when a
        // ray misses it (M1-42). A ray from outside each corner to their middle gives the side it meets. Not
        // Collider.ClosestPoint: on hulls of 60 corners and more it answers with a place millimetres away for some
        // corners the shape does hold.
        static float CookedOff(MeshCollider collider, Vector3[] corners)
        {
            var middle = corners.Aggregate(Vector3.zero, (a, b) => a + b) / corners.Length;
            var reach = corners.Max(p => Vector3.Distance(p, middle));
            var sides = new List<RaycastHit>();
            foreach (var p in corners)
            {
                if (!collider.Raycast(new Ray(middle + (p - middle).normalized * reach * 2, middle - p), out var hit, reach * 3))
                    return -1;
                sides.Add(hit);
            }
            return Mathf.Max(0, corners.Max(p => sides.Max(s => Vector3.Dot(s.normal, p - s.point))));
        }

        // The gameplay data Unity keeps: colliders natively, the rest as data on the asset's GreenwareGameplay.
        static string Gameplay(GameObject root, GreenwareGameplay g)
        {
            var parts = new List<string>();
            var kept = new List<string>();
            if (root.GetComponentsInChildren<GreenwareCollider>(true).Length > 0) kept.Add("\"collision\": \"native\"");
            if (g != null)
            {
                if (g.surfaceGroups.Length > 0)
                {
                    parts.Add("\"surface\": {" + string.Join(", ", g.surfaceGroups.Select((k, i) => Str(k) + ": " + Str(g.surfaceNames[i]))) + "}");
                    kept.Add("\"surface\": \"data\"");
                }
                if (g.hasMass) { parts.Add("\"mass_kg\": " + Num(g.massKg)); kept.Add("\"mass_kg\": \"data\""); }
                if (g.projectNamespaces.Length > 0) { parts.Add("\"project\": " + g.projectJson); kept.Add("\"project\": \"data\""); }
            }
            parts.Add("\"kept\": {" + string.Join(", ", kept) + "}");
            return "{" + string.Join(", ", parts) + "}";
        }

        static Bounds Encapsulate(Bounds a, Bounds b) { a.Encapsulate(b); return a; }

        // Each moving part: its parent, pivot and stored limits, and its corners and those of the parts on it,
        // moved by its GreenwareJoint to each limit.
        // Each attachment point's transform: the object it rides in, its place and its own axes, in the world.
        static string Sockets(GameObject level0)
        {
            var found = new List<GreenwareAttachment>(level0.GetComponentsInChildren<GreenwareAttachment>(true));
            found.Sort((a, b) => string.CompareOrdinal(a.name, b.name));
            var items = new List<string>();
            foreach (var a in found)
            {
                var t = a.transform;
                items.Add("{\"name\": " + Str(t.name) + ", \"type\": \"Transform\", \"parent\": " + Str(t.parent.name)
                          + ", \"position\": " + Vec(t.position) + ", \"axes\": [" + Vec(t.right) + ", " + Vec(t.up) + ", "
                          + Vec(t.forward) + "]}");
            }
            return "[" + string.Join(", ", items) + "]";
        }

        static string Joints(GameObject level0)
        {
            var items = new List<string>();
            foreach (var j in level0.GetComponentsInChildren<GreenwareJoint>(true))
            {
                var moved = new List<string>();
                foreach (var at in new[] { j.limits.x, j.limits.y })
                {
                    j.MoveTo(at);
                    moved.Add("{\"at\": " + Num(at) + ", \"corners\": " + Corners(j.gameObject) + ", \"sockets\": " + Sockets(level0) + ", \"collision\": " + Collision(j.gameObject) + "}");
                }
                j.MoveTo(0f);
                items.Add("{\"node\": " + Str(j.name) + ", \"parent\": " + Str(j.transform.parent.name) + ", \"kind\": " + Str(j.kind)
                          + ", \"limits\": [" + Num(j.limits.x) + ", " + Num(j.limits.y) + "], \"pivot\": " + Vec(j.transform.position)
                          + ", \"moved\": [" + string.Join(", ", moved) + "]}");
            }
            return "[" + string.Join(", ", items) + "]";
        }

        // Each of a renderer's materials, by its name, or its slot's where the project's own is bound there (M1-12).
        static string[] SlotNames(Renderer r)
        {
            var slots = SlotsOf(r);
            return r.sharedMaterials.Select((m, i) => m == null ? "" : Project(slots, i, m) ? slots[i].slot : m.name).ToArray();
        }

        static GreenwareMaterials.Slot[] SlotsOf(Renderer r) =>
            r.GetComponentInParent<GreenwareMaterials>(true).slots.Where(s => s.renderer == r).OrderBy(s => s.index).ToArray();

        static bool Project(GreenwareMaterials.Slot[] slots, int i, Material m) => i < slots.Length && m != slots[i].plain;

        // What each slot draws with, over every level: the path and GUID of the project's own material, or the GLB's plain one.
        static string Bound(GameObject root)
        {
            var found = new SortedDictionary<string, List<string>>(StringComparer.Ordinal);
            foreach (var r in root.GetComponentsInChildren<Renderer>(true))
            {
                var slots = SlotsOf(r);
                var drawn = r.sharedMaterials;
                for (var i = 0; i < drawn.Length && i < slots.Length; i++)
                {
                    var entry = drawn[i] == null ? "{\"id\": null, \"from\": \"none\"}"
                        : "{\"id\": " + Str(Id(drawn[i])) + ", \"from\": \"" + (Project(slots, i, drawn[i]) ? "project" : "greenware") + "\"}";
                    if (!found.ContainsKey(slots[i].slot)) found[slots[i].slot] = new List<string>();
                    if (!found[slots[i].slot].Contains(entry)) found[slots[i].slot].Add(entry);
                }
            }
            return "{" + string.Join(", ", found.Select(f => Str(f.Key) + ": [" + string.Join(", ", f.Value) + "]")) + "}";
        }

        // Only distinguish objects within this editor session. Neither handle persists across imports.
        static string SessionId(UnityEngine.Object value)
        {
#if UNITY_6000_4_OR_NEWER
            return value.GetEntityId().ToString();
#else
            return value.GetInstanceID().ToString(CultureInfo.InvariantCulture);
#endif
        }

        // A material by its file and GUID, or, for one only in memory, its name and Unity's id for it in this run.
        static string Id(Material m)
        {
            var path = AssetDatabase.GetAssetPath(m);
            return path != "" ? path + " " + AssetDatabase.AssetPathToGUID(path) : m.name + " #" + SessionId(m);
        }

        // The project's own materials by role, as the importer reads them from its list.
        static string RoleList()
        {
            var table = AssetDatabase.LoadAssetAtPath<GreenwareRoles>(GreenwareBinding.RolesPath);
            var entries = table != null ? table.entries : Array.Empty<GreenwareRoles.Entry>();
            // The importer takes a role's first entry, even one whose material is missing.
            return "{" + string.Join(", ", entries.GroupBy(e => e.role).Select(g => g.First()).Where(e => e.material != null)
                .Select(e => Str(e.role) + ": " + Str(Id(e.material)))) + "}";
        }

        // Each material's settings as its glTFast material holds them, over every level (M1-04).
        static string Materials(GameObject root)
        {
            var items = new List<string>();
            var seen = new HashSet<string>();
            foreach (var r in root.GetComponentsInChildren<Renderer>(true))
                foreach (var (name, m) in SlotNames(r).Zip(r.sharedMaterials, (n, m) => (n, m)))
                    if (m != null && seen.Add(name))
                        items.Add(Str(name) + ": " + MaterialSettings(m));
            return "{" + string.Join(", ", items) + "}";
        }

        static string MaterialSettings(Material m)
        {
            var fields = new List<string>();
            var notRead = new List<string>();
            var shader = m.shader != null ? m.shader.name : "no shader";
            void Missing(string field, string prop) => notRead.Add(Str(field) + ": " + Str("the shader " + shader + " has no " + prop));
            // glTFast's own factors: metallicFactor and roughnessFactor (not Unity's smoothness).
            if (m.HasProperty("metallicFactor")) fields.Add("\"metallic\": " + Num(m.GetFloat("metallicFactor")));
            else Missing("metallic", "metallicFactor");
            if (m.HasProperty("roughnessFactor")) fields.Add("\"roughness\": " + Num(m.GetFloat("roughnessFactor")));
            else if (m.HasProperty("_Smoothness")) fields.Add("\"roughness\": " + Num(1.0 - m.GetFloat("_Smoothness")));  // smoothness = 1 - roughness
            else Missing("roughness", "roughnessFactor");
            // glTFast stores baseColorFactor in gamma space: turned back to linear here. Alpha is not encoded.
            if (m.HasProperty("baseColorFactor"))
            {
                var c = m.GetVector("baseColorFactor");
                fields.Add("\"base_color\": [" + Num(Mathf.GammaToLinearSpace(c.x)) + ", " + Num(Mathf.GammaToLinearSpace(c.y)) + ", "
                           + Num(Mathf.GammaToLinearSpace(c.z)) + ", " + Num(c.w) + "]");
            }
            else Missing("base_color", "baseColorFactor");
            if (m.HasProperty("emissiveFactor") && m.IsKeywordEnabled("_EMISSION"))
            {
                var lit = m.GetVector("emissiveFactor");
                fields.Add("\"emission\": [" + Num(lit.x) + ", " + Num(lit.y) + ", " + Num(lit.z) + "]");
            }
            // _Mode is glTFast's StandardShaderMode: 0 opaque, 1 cut-out, 2 fade and 3 transparent (both blend).
            if (m.HasProperty("_Mode"))
            {
                var mode = Mathf.RoundToInt(m.GetFloat("_Mode"));
                var name = mode == 0 ? "OPAQUE" : mode == 1 ? "MASK" : mode == 2 || mode == 3 ? "BLEND" : "mode " + mode;
                fields.Add("\"alpha_mode\": " + Str(name));
                if (mode == 1)
                {
                    if (m.HasProperty("alphaCutoff")) fields.Add("\"alpha_cutoff\": " + Num(m.GetFloat("alphaCutoff")));
                    else Missing("alpha_cutoff", "alphaCutoff");
                }
            }
            else
            {
                Missing("alpha_mode", "_Mode");
                Missing("alpha_cutoff", "_Mode");
            }
            if (m.HasProperty("baseColorTexture"))
            {
                var t = m.GetTexture("baseColorTexture");
                fields.Add("\"base_map\": " + (t != null ? "true" : "false"));
                if (t != null) fields.Add("\"base_map_size\": [" + t.width + ", " + t.height + "]");
            }
            else Missing("base_map", "baseColorTexture");
            // The shader samples the metal-and-roughness picture only with _METALLICGLOSSMAP on.
            if (m.HasProperty("metallicRoughnessTexture"))
            {
                var t = m.GetTexture("metallicRoughnessTexture");
                var bound = t != null && m.IsKeywordEnabled("_METALLICGLOSSMAP");
                fields.Add("\"mr_map\": " + (bound ? "true" : "false"));
                if (bound) fields.Add("\"mr_map_size\": [" + t.width + ", " + t.height + "]");
            }
            else Missing("mr_map", "metallicRoughnessTexture");
            // glTFast can keep a texture on a material with the shader
            // feature switched off. In that case the map is not being used.
            void Detail(string prop, string keyword, string name, string factor, string value)
            {
                if (!m.HasProperty(prop))
                {
                    Missing(name, prop);
                    Missing(value, factor);
                    return;
                }
                var t = m.GetTexture(prop);
                if (t == null) return;
                fields.Add(Str(name) + ": " + (m.IsKeywordEnabled(keyword) ? "true" : "false"));
                fields.Add(Str(name + "_size") + ": [" + t.width + ", " + t.height + "]");
                if (m.HasProperty(factor)) fields.Add(Str(value) + ": " + Num(m.GetFloat(factor)));
                else Missing(value, factor);
            }
            Detail("normalTexture", "_NORMALMAP", "normal_map", "normalTexture_scale", "normal_scale");
            Detail("occlusionTexture", "_OCCLUSION", "occlusion_map", "occlusionTexture_strength", "occlusion_strength");
            fields.Add("\"shader\": " + Str(shader));
            if (notRead.Count > 0) fields.Add("\"not_read\": {" + string.Join(", ", notRead) + "}");
            return "{" + string.Join(", ", fields) + "}";
        }

        // The materials of level 0 that draw both faces: glTFast marks them doubleSidedGI and turns their
        // culling off, where the shader has a culling property.
        static List<string> TwoSided(GameObject level)
        {
            var names = new List<string>();
            foreach (var r in level.GetComponentsInChildren<Renderer>(true))
                foreach (var (name, m) in SlotNames(r).Zip(r.sharedMaterials, (n, m) => (n, m)))
                {
                    var cullOff = (m.HasProperty("_CullMode") && m.GetFloat("_CullMode") == 0f)
                                  || (m.HasProperty("_Cull") && m.GetFloat("_Cull") == 0f);
                    if ((m.doubleSidedGI || cullOff) && !names.Contains(name)) names.Add(name);
                }
            names.Sort(System.StringComparer.Ordinal);
            return names;
        }

        // Level 0's triangles as Unity holds them, corner by corner, in world space.
        static string Corners(GameObject level0) => Corners(GreenwareBundle.Meshes(level0), 0);

        // A level's triangles as Unity holds them, corner by corner, and each triangle's material: the renderer's
        // material for its submesh.
        static string Corners(IEnumerable<GreenwareBundle.LevelMesh> filters, int level)
        {
            var pos = new List<string>();
            var nrm = new List<string>();
            var material = new List<string>();
            List<string> color = null;
            var uv = new Dictionary<int, List<string>>();
            foreach (var mf in filters)
            {
                var mesh = mf.mesh;
                var t = mf.transform;
                var renderer = mf.renderer;
                var bound = renderer != null ? SlotNames(renderer) : new string[0];
                var verts = mesh.vertices;
                var normals = mesh.normals;
                var colors = mesh.HasVertexAttribute(VertexAttribute.Color) ? mesh.colors : null;
                if (colors != null && color == null)
                    color = Enumerable.Repeat("[1,1,1,1]", pos.Count).ToList();
                var sets = new Dictionary<int, List<Vector2>>();
                for (var c = 0; c < 5; c++)
                {
                    if (!mesh.HasVertexAttribute(VertexAttribute.TexCoord0 + c)) continue;
                    var list = new List<Vector2>();
                    mesh.GetUVs(c, list);
                    sets[c] = list;
                    if (!uv.ContainsKey(c)) uv[c] = new List<string>();
                }
                for (var s = 0; s < mesh.subMeshCount; s++)
                {
                    var name = s < bound.Length ? bound[s] : "";
                    for (var k = 0; k < mesh.GetIndexCount(s) / 3; k++)
                        material.Add(Str(name));
                    foreach (var i in mesh.GetIndices(s))
                    {
                        pos.Add(Vec(t.TransformPoint(verts[i])));
                        nrm.Add(Vec(t.TransformDirection(normals[i]).normalized));
                        if (color != null)
                        {
                            var c = colors != null ? colors[i] : Color.white;
                            color.Add("[" + Num(c.r) + "," + Num(c.g) + "," + Num(c.b) + "," + Num(c.a) + "]");
                        }
                        foreach (var kv in sets)
                            uv[kv.Key].Add("[" + Num(kv.Value[i].x) + ", " + Num(kv.Value[i].y) + "]");
                    }
                }
            }
            var uvJson = string.Join(", ", uv.Select(kv => "\"" + kv.Key + "\": [" + string.Join(", ", kv.Value) + "]"));
            // glTFast turns glTF's V (down) into Unity's (up) on every UV set; the importer turns the value
            // sets (1 to 3) back, so only UV0 is reported V-up.
            return "{\"level\": " + level + ", \"position\": [" + string.Join(", ", pos) + "], \"normal\": [" + string.Join(", ", nrm)
                   + "], \"uv\": {" + uvJson + "}, \"uv0_v_up\": true, \"material\": [" + string.Join(", ", material) + "]"
                   + (color == null ? "" : ", \"color\": [" + string.Join(", ", color) + "]") + "}";
        }

        // The skeleton and the skin as Unity bends them (M0-20): each bone's parent and head at rest, every vertex of
        // the skinned mesh at rest, then at each sample time of the test clip, with the clip sampled on the level
        // (AnimationClip.SampleAnimation) and the mesh baked by Unity's own skinning (SkinnedMeshRenderer.BakeMesh),
        // the vertices and the bones' heads again, in the world. The level is put back at the clip's rest after.
        static string Skin(GameObject root, SidecarClip wanted, int levels)
        {
            var first = root.transform.GetChild(0).gameObject;
            var anim = first.GetComponentInChildren<Animation>(true);
            var far = new List<string>();
            for (int k = 1; k < levels; k++)
            {
                var level = root.transform.GetChild(k).gameObject;
                far.Add(SkinLevel(level, wanted, anim, "\"level\": " + k + ", "));
            }
            return SkinLevel(first, wanted, anim, levels == 1 ? "" : "\"far\": [" + string.Join(", ", far) + "], ");
        }

        static string SkinLevel(GameObject level0, SidecarClip wanted, Animation anim, string extra)
        {
            var renderers = level0.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            if (renderers.Length == 0 || anim == null)
                throw new InvalidOperationException("the bundle has a skeleton but glTFast made no skinned mesh or Animation");
            var clip = anim.GetClip(wanted.name);
            if (clip == null)
                throw new InvalidOperationException("no clip " + wanted.name + " on the level's Animation");
            // glTFast may split a skin into multiple renderers for different vertex layouts.
            var joints = renderers.SelectMany(renderer => renderer.bones).Distinct().ToArray();
            var baked = new Mesh();
            string Verts(bool sample)
            {
                var positions = new List<string>();
                foreach (var renderer in renderers)
                {
                    var t = renderer.transform;
                    var mesh = renderer.sharedMesh;
                    var transform = t.localToWorldMatrix;
                    if (sample)
                    {
                        renderer.BakeMesh(baked, true);
                        mesh = baked;
                        // BakeMesh applies the renderer's scale.
                        transform = Matrix4x4.TRS(t.position, t.rotation, Vector3.one);
                    }
                    positions.AddRange(mesh.vertices.Select(v => Vec(transform.MultiplyPoint3x4(v))));
                }
                return "[" + string.Join(", ", positions) + "]";
            }
            string Heads() => "{" + string.Join(", ", joints.Select(b => Str(b.name) + ": " + Vec(b.position))) + "}";
            var bones = joints.Select(b => "{\"name\": " + Str(b.name) + ", \"parent\": " + Str(b.parent.name)
                                        + ", \"head\": " + Vec(b.position) + "}");
            var rest = Verts(false);
            var poses = new List<string>();
            foreach (var at in wanted.samples_s)
            {
                clip.SampleAnimation(anim.gameObject, (float)at);
                var objects = "";
                if (level0.GetComponentInChildren<GreenwareAttachment>(true) != null)
                    objects += ", \"sockets\": " + Sockets(level0);
                if (level0.GetComponentInChildren<GreenwareCollider>(true) != null)
                    objects += ", \"collision\": " + Collision(level0);
                poses.Add("{\"at\": " + Num(at) + ", \"position\": " + Verts(true) + ", \"bones\": " + Heads() + objects + "}");
            }
            clip.SampleAnimation(anim.gameObject, 0f);
            UnityEngine.Object.DestroyImmediate(baked);
            var swaps = SwapSlots(level0, renderers);
            return "{" + extra + swaps + "\"skinned_by\": \"engine\", \"clip\": {\"name\": " + Str(clip.name) + ", \"legacy\": "
                   + (clip.legacy ? "true" : "false") + ", \"length_s\": " + Num(clip.length) + ", \"quality\": "
                   + Str(string.Join(", ", renderers.Select(renderer => renderer.quality.ToString()).Distinct())) + "}, \"bones\": [" + string.Join(", ", bones) + "], \"rest\": {\"position\": "
                   + rest + "}, \"poses\": [" + string.Join(", ", poses) + "]}";
        }

        // Each swap slot as Unity holds it (M1-51): its GameObject, the bones its renderers are bound to (the skeleton
        // by its root bone), in binding order, and its triangles; and whether SetActive(false) hides it alone, and
        // SetActive(true) shows again what was shown. Empty for an asset with none; else the receipt's `slots` and
        // `skeleton`, with a comma after.
        static string SwapSlots(GameObject level0, SkinnedMeshRenderer[] renderers)
        {
            var marked = level0.GetComponentsInChildren<GreenwareSwapSlot>(true);
            bool[] Shown() => renderers.Select(r => r.enabled && r.gameObject.activeInHierarchy).ToArray();
            string Root(SkinnedMeshRenderer r) => r.rootBone != null ? r.rootBone.name + " #" + SessionId(r.rootBone) : "";
            var rows = new List<string>();
            foreach (var m in marked)
            {
                var own = m.GetComponentsInChildren<SkinnedMeshRenderer>(true);
                var before = Shown();
                m.gameObject.SetActive(false);
                var hidden = Shown();
                m.gameObject.SetActive(true);
                var after = Shown();
                var hides = true;
                for (var i = 0; i < renderers.Length; i++)
                    hides &= own.Contains(renderers[i]) ? !hidden[i] : hidden[i] == before[i];
                var shows = after.SequenceEqual(before) && own.All(r => before[System.Array.IndexOf(renderers, r)]);
                var roots = own.Select(Root).Distinct().ToArray();
                var tris = own.Sum(r => r.sharedMesh.triangles.Length / 3);
                rows.Add("{\"name\": " + Str(m.slot) + ", \"object\": " + Str(m.name) + ", \"skeleton\": "
                         + (roots.Length == 1 ? Str(roots[0]) : "[" + string.Join(", ", roots.Select(Str)) + "]")
                         + ", \"joints\": [" + string.Join(", ", own[0].bones.Select(b => Str(b.name))) + "], \"triangles\": " + tris
                         + ", \"hides\": " + (hides ? "true" : "false") + ", \"shows\": " + (shows ? "true" : "false") + "}");
            }
            var body = renderers.Select(Root).Distinct().ToArray();
            var ranges = renderers.Select(r => {
                var m = r.GetComponentInParent<GreenwareSwapSlot>(true);
                return "{\"slot\": " + (m == null ? "null" : Str(m.slot)) + ", \"count\": " + r.sharedMesh.vertexCount + "}";
            });
            return "\"vertex_ranges\": [" + string.Join(", ", ranges) + "], \"slots\": [" + string.Join(", ", rows) + "], \"skeleton\": "
                   + (body.Length == 1 ? Str(body[0]) : "[" + string.Join(", ", body.Select(Str)) + "]") + ", ";
        }

        static string GltfastVersion()
        {
            var info = UnityEditor.PackageManager.PackageInfo.FindForAssembly(typeof(GLTFast.GltfImport).Assembly);
            return info != null ? info.version : "unknown";
        }

        [Serializable] class SheetView { public string name; public float[] eye; public float[] target; public float[] up; public float height; public float far; }
        [Serializable] class SheetSky { public float[] up; public float[] horizon; public float[] down; }
        [Serializable] class SheetLight { public float[] sun_colour; public float sun_lambert; public float sky_diffuse; public SheetSky sky; }
        [Serializable] class SheetFar { public string view; public int[] levels; public string file; }
        [Serializable] class SheetSpec { public int size; public string file; public int level; public float[] sun; public SheetLight light; public SheetView[] views; public SheetFar far; }
        static string _farPictures;  // each far level's picture, drawn alone through the front view (M1-13)

        static string _sheetLight;  // how Unity lit the sheet's views, for the receipt

        // A linear colour as Unity's colour settings take it: in a Linear project they are sRGB-encoded.
        static Color Lin(float[] c) => new Color(c[0], c[1], c[2]).gamma;

        // A lamp straight overhead and one underneath span the linear and quadratic
        // terms in y. Evaluate Unity's basis once to match its normalization at all
        // three anchors. The constant term then fixes the horizon.
        static SphericalHarmonicsL2 SheetAmbient(SheetSky sky)
        {
            var beam = new SphericalHarmonicsL2();
            beam.AddDirectionalLight(Vector3.down, Color.white, 1);
            var basis = new Color[3];
            beam.Evaluate(new[] {Vector3.up, Vector3.down, Vector3.right}, basis);
            float up = basis[0].r, down = basis[1].r, side = basis[2].r;
            var h = V(sky.horizon);
            var sum = (V(sky.up) + V(sky.down) - 2*h) / (up + down - 2*side);
            var difference = (V(sky.up) - V(sky.down)) / (up - down);
            Color Linear(Vector3 v) => new Color(v.x, v.y, v.z);
            var ambient = new SphericalHarmonicsL2();
            ambient.AddAmbientLight(Linear(h - sum*side));
            ambient.AddDirectionalLight(Vector3.down, Linear((sum + difference)*.5f), 1);
            ambient.AddDirectionalLight(Vector3.up, Linear((sum - difference)*.5f), 1);
            return ambient;
        }

        // Fill the comparison's reflection probe
        // from the same sky curve so the editor skybox cannot tint dark paint.
        static Cubemap SheetReflection(SheetLight light)
        {
            const int size = 32;
            var cube = new Cubemap(size, TextureFormat.RGBAHalf, true);
            try
            {
                var horizon = V(light.sky.horizon);
                var slope = (V(light.sky.up) - V(light.sky.down)) * .5f;
                var curve = (V(light.sky.up) + V(light.sky.down)) * .5f - horizon;
                // The three sky terms already include look-1's diffuse multiplier.
                // Use them directly if an older sheet did not declare it.
                var diffuse = light.sky_diffuse > 0 ? light.sky_diffuse : 1f;
                var pixels = new Color[size*size];
                for (int f = 0; f < 6; f++)
                {
                    var face = (CubemapFace)f;
                    for (int y = 0; y < size; y++)
                    for (int x = 0; x < size; x++)
                    {
                        float u = (2*x+1f)/size-1, v = (2*y+1f)/size-1;
                        float height = face == CubemapFace.PositiveY ? 1 : face == CubemapFace.NegativeY ? -1 : -v;
                        float t = height / Mathf.Sqrt(1 + u*u + v*v);
                        var rgb = (horizon + (slope + curve*t)*t) / diffuse;
                        pixels[y*size+x] = new Color(rgb.x, rgb.y, rgb.z, 1f);
                    }
                    cube.SetPixels(pixels, face);
                }
                cube.Apply();
                return cube;
            }
            catch
            {
                UnityEngine.Object.DestroyImmediate(cube);
                throw;
            }
        }

        // Temporarily use the sun, sky and neutral display transform of look-1.
        static void WithSheetLights(Light sun, SheetLight light, Action draw)
        {
            if (light == null || light.sky == null || light.sky.up == null)
            {
                draw();
                return;
            }
            var mode = RenderSettings.ambientMode;
            var oldAmbient = RenderSettings.ambientProbe;
            var linear = GraphicsSettings.lightsUseLinearIntensity;
            var source = RenderSettings.defaultReflectionMode;
            var texture = RenderSettings.customReflectionTexture;
            var intensity = RenderSettings.reflectionIntensity;
            var probe = SheetReflection(light);
            try
            {
                GraphicsSettings.lightsUseLinearIntensity = true;
                // In Unity a matte surface returns albedo times intensity at normal incidence.
                sun.intensity = light.sun_lambert;
                sun.color = Lin(light.sun_colour);
                sun.shadows = LightShadows.Soft;
                RenderSettings.defaultReflectionMode = DefaultReflectionMode.Custom;
                RenderSettings.customReflectionTexture = probe;
                RenderSettings.reflectionIntensity = 1;
                RenderSettings.ambientMode = AmbientMode.Custom;
                RenderSettings.ambientProbe = SheetAmbient(light.sky);
                _sheetLight = "{\"sun\": \"a directional light of intensity sun_lambert, linear intensity, soft shadows\", "
                            + "\"sky\": \"Ambient probe and reflections from the up, horizon and down terms\", "
                            + "\"tone\": \"look-1 neutral from HDR\", \"samples\": 4}";
                draw();
            }
            finally
            {
                GraphicsSettings.lightsUseLinearIntensity = linear;
                RenderSettings.defaultReflectionMode = source;
                RenderSettings.customReflectionTexture = texture;
                RenderSettings.reflectionIntensity = intensity;
                RenderSettings.ambientProbe = oldAmbient;
                RenderSettings.ambientMode = mode;
                UnityEngine.Object.DestroyImmediate(probe);
                if (mode != AmbientMode.Custom) DynamicGI.UpdateEnvironment();
            }
        }

        static Vector3 V(float[] a) => new Vector3(a[0], a[1], a[2]);

        // The built-in pipeline writes a linear HDR image. Use look-1's neutral display transform
        // on each sample before averaging. Quantise only after applying the display transfer.
        static Color Neutral(Color c)
        {
            var v = Vector3.Max(Vector3.zero, new Vector3(c.r, c.g, c.b));
            var low = Mathf.Min(v.x, Mathf.Min(v.y, v.z));
            v -= Vector3.one * (low < .08f ? low - 6.25f * low * low : .04f);
            var high = Mathf.Max(v.x, Mathf.Max(v.y, v.z));
            if (high > .76f)
            {
                var shoulder = 1f - .0576f / (high - .52f);
                v = Vector3.Lerp(Vector3.one * shoulder, v * (shoulder / high), 1f / (1f + .15f * (high - shoulder)));
            }
            return new Color(v.x, v.y, v.z, c.a);
        }

        // Unity can silently resolve a four-sample target at a lower quality level.
        // Render the four look-1 sample positions explicitly, accumulating in linear light.
        static readonly Vector2[] Samples =
        {
            new Vector2(-1, 3), new Vector2(3, 1), new Vector2(-3, -1), new Vector2(1, -3)
        };

        static void WriteView(Camera cam, RenderTexture rt, SheetView v, string path)
        {
            int size = rt.width;
            cam.orthographicSize = v.height / 2;
            cam.nearClipPlane = Mathf.Max(1e-4f, v.far * 1e-5f);
            cam.farClipPlane = v.far;
            var eye = V(v.eye);
            cam.transform.position = eye;
            cam.transform.LookAt(V(v.target), V(v.up));
            var prior = RenderTexture.active;
            var raw = new Texture2D(size, size, TextureFormat.RGBAFloat, false, true);
            var png = new Texture2D(size, size, TextureFormat.RGBA32, false);
            try
            {
                var sum = new Color[size*size];
                cam.Render(); // finish the level switch before reading its first sample
                foreach (var s in Samples)
                {
                    cam.transform.position = eye + (cam.transform.right * s.x + cam.transform.up * s.y)
                        * (v.height / (8*size));
                    cam.Render();
                    RenderTexture.active = rt;
                    raw.ReadPixels(new Rect(0, 0, size, size), 0, 0, false);
                    var colours = raw.GetPixels();
                    for (int i = 0; i < sum.Length; i++) sum[i] += Neutral(colours[i]);
                }
                for (int i = 0; i < sum.Length; i++)
                {
                    var value = sum[i] / Samples.Length;
                    // Match the strict majority at the half-covered boundary.
                    value.a = Mathf.Ceil(Mathf.Clamp01(value.a)*255f-.5f)/255f;
                    sum[i] = value.gamma;
                }
                png.SetPixels(sum);
                png.Apply();
                File.WriteAllBytes(Path.Combine(_out, path), png.EncodeToPNG());
            }
            finally
            {
                RenderTexture.active = prior;
                UnityEngine.Object.DestroyImmediate(raw);
                UnityEngine.Object.DestroyImmediate(png);
            }
        }

        // The review sheet's side views, with the sheet's camera and sun as Greenware gives them in Unity's frame
        // (sheet-views.json, M2-08): orthographic, level 0 alone, on a clear background (alpha kept).
        static string SheetViews(GameObject root)
        {
            _farPictures = null;
            var ask = Path.Combine(_out, "sheet-views.json");
            if (!File.Exists(ask)) return null;
            var spec = JsonUtility.FromJson<SheetSpec>(File.ReadAllText(ask));
            var group = root.GetComponent<LODGroup>();
            _sheetLight = null;
            // Picture releases its temporary light before this call. The comparison
            // owns its own sun and never takes over a similarly named game object.
            var sun = new GameObject("gw_sheet_sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            var toward = V(spec.sun);
            sun.transform.rotation = Quaternion.LookRotation(-toward, Mathf.Abs(toward.y) < 0.99f ? Vector3.up : Vector3.forward);
            var cam = new GameObject("gw_sheet_camera").AddComponent<Camera>();
            var rt = new RenderTexture(spec.size, spec.size, 24, RenderTextureFormat.ARGBFloat, RenderTextureReadWrite.Linear);
            var items = new List<string>();
            try
            {
                if (group != null) group.ForceLOD(spec.level);
                cam.orthographic = true;
                cam.clearFlags = CameraClearFlags.SolidColor;
                cam.backgroundColor = Color.clear;
                cam.allowMSAA = false;
                cam.allowHDR = true;
                cam.targetTexture = rt;
                WithSheetLights(sun, spec.light, () =>
                {
                    Action<SheetView, string> draw = (v, file) => WriteView(cam, rt, v, file);
                    foreach (var v in spec.views)
                    {
                        var file = spec.file.Replace("{}", v.name);
                        draw(v, file);
                        items.Add(Str(v.name) + ": " + Str(file));
                    }
                    if (group != null && spec.far != null && spec.far.levels != null && spec.far.levels.Length > 0)
                    {
                        var front = spec.views.First(v => v.name == spec.far.view);
                        var far = new List<string>();
                        foreach (var k in spec.far.levels)
                        {
                            group.ForceLOD(k);
                            var file = spec.far.file.Replace("{}", k.ToString(CultureInfo.InvariantCulture));
                            draw(front, file);
                            far.Add(Str(k.ToString(CultureInfo.InvariantCulture)) + ": " + Str(file));
                        }
                        _farPictures = "{" + string.Join(", ", far) + "}";
                    }
                });
            }
            finally
            {
                cam.targetTexture = null;
                rt.Release();
                UnityEngine.Object.DestroyImmediate(rt);
                UnityEngine.Object.DestroyImmediate(cam.gameObject);
                UnityEngine.Object.DestroyImmediate(sun.gameObject);
                if (group != null) group.ForceLOD(-1);
            }
            return "{" + string.Join(", ", items) + "}";
        }

        // Keep the earlier frame so poses compare pixel for pixel. In edit mode SampleAnimation moves
        // bones immediately but rendering may still show the previous pose. Bake the visible meshes.
        public static string Picture(GameObject root, string path, out Bounds framed, Bounds? frame = null, bool posed = false)
        {
            var level0 = root.transform.GetChild(0).gameObject;
            var rends = level0.GetComponentsInChildren<Renderer>();
            var b = rends[0].bounds;
            foreach (var r in rends) b.Encapsulate(r.bounds);
            if (frame.HasValue) b = frame.Value;
            framed = b;
            var stand = new List<GameObject>();
            var hidden = new List<SkinnedMeshRenderer>();
            if (posed)
                foreach (var smr in level0.GetComponentsInChildren<SkinnedMeshRenderer>())
                {
                    if (!smr.enabled) continue;
                    var baked = new Mesh();
                    smr.BakeMesh(baked, true);
                    var go = new GameObject("gw_posed_" + smr.name);
                    go.transform.SetPositionAndRotation(smr.transform.position, smr.transform.rotation);
                    go.AddComponent<MeshFilter>().sharedMesh = baked;
                    go.AddComponent<MeshRenderer>().sharedMaterials = smr.sharedMaterials;
                    smr.enabled = false;
                    hidden.Add(smr);
                    stand.Add(go);
                }
            var radius = Mathf.Max(0.05f, b.extents.magnitude);
            // front-right and above: in Unity's frame (through glTFast) the front is +Z and the right is +X
            var dir = new Vector3(0.55f, 0.6f, 1.0f).normalized;
            var cam = new GameObject("gw_camera").AddComponent<Camera>();
            cam.fieldOfView = 39.6f;
            cam.transform.position = b.center + dir * radius * 3.2f;
            cam.transform.LookAt(b.center);
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.35f, 0.38f, 0.42f);
            var sun = new GameObject("gw_sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.1f;
            sun.transform.rotation = Quaternion.Euler(50, 145, 0);
            RenderSettings.ambientMode = AmbientMode.Flat;
            RenderSettings.ambientLight = new Color(0.32f, 0.33f, 0.36f);
            var rt = new RenderTexture(512, 512, 24, RenderTextureFormat.ARGB32);
            cam.targetTexture = rt;
            cam.Render();
            cam.Render();
            RenderTexture.active = rt;
            var tex = new Texture2D(512, 512, TextureFormat.RGB24, false);
            tex.ReadPixels(new Rect(0, 0, 512, 512), 0, 0);
            tex.Apply();
            RenderTexture.active = null;
            File.WriteAllBytes(path, tex.EncodeToPNG());
            foreach (var go in stand)
            {
                UnityEngine.Object.DestroyImmediate(go.GetComponent<MeshFilter>().sharedMesh);
                UnityEngine.Object.DestroyImmediate(go);
            }
            foreach (var smr in hidden) smr.enabled = true;
            UnityEngine.Object.DestroyImmediate(cam.gameObject);
            UnityEngine.Object.DestroyImmediate(sun.gameObject);
            rt.Release();
            return SystemInfo.graphicsDeviceType + " " + SystemInfo.graphicsDeviceName;
        }
    }
}
