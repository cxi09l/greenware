// A project owns the parent and two painted slots on a single imported child.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Greenware;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class UnityChoices
{
    static Task<GameObject> Load(string folder, GameObject previous = null) =>
        GreenwareBundle.Import(folder, JsonUtility.FromJson<Sidecar>(
            File.ReadAllText(GreenwareBundle.SidecarPath(folder))), previous);

    static GreenwareMaterials.Slot Slot(GameObject root, string name) =>
        root.GetComponent<GreenwareMaterials>().slots.Single(s => s.slot == name);

    static Material Drawn(GreenwareMaterials.Slot s) => s.renderer.sharedMaterials[s.index];

    static void Assign(GreenwareMaterials.Slot s, Material material)
    {
        var materials = s.renderer.sharedMaterials;
        materials[s.index] = material;
        s.renderer.sharedMaterials = materials;
    }

    static void Paint(GameObject root, string name, string folder)
    {
        var material = new Material(Shader.Find("Standard"));
        AssetDatabase.CreateAsset(material, folder + "/" + name + ".mat");
        Assign(Slot(root, name), material);
    }

    static bool Painted(GameObject root, string folder, string plain) =>
        AssetDatabase.GetAssetPath(Drawn(Slot(root, "base"))) == folder + "/base.mat" &&
        AssetDatabase.GetAssetPath(Drawn(Slot(root, "trim"))) == folder + "/trim.mat" &&
        Slot(root, plain).bound != null && Drawn(Slot(root, plain)) == Slot(root, plain).bound;

    static GameObject Reopen(string path)
    {
        if (!EditorSceneManager.SaveScene(UnityEngine.SceneManagement.SceneManager.GetActiveScene(), path))
            throw new IOException("Could not save the test scene.");
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        return EditorSceneManager.OpenScene(path).GetRootGameObjects().Single().transform.GetChild(0).gameObject;
    }

    public static async void Run()
    {
        var folder = AssetDatabase.GUIDToAssetPath(AssetDatabase.CreateFolder("Assets", "Choices" + Guid.NewGuid().ToString("N")));
        int exit = 1;
        try
        {
            var args = Environment.GetCommandLineArgs();
            int start = Array.IndexOf(args, "-choices") + 1;
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var parent = new GameObject("Installation");
            parent.transform.position = new Vector3(3, 4, 5);
            var placed = await Load(args[start]);
            placed.transform.SetParent(parent.transform, false);
            Paint(placed, "base", folder);
            Paint(placed, "trim", folder);
            var path = folder + "/Placed.unity";
            placed = Reopen(path);
            parent = placed.transform.parent.gameObject;
            var scene = placed.scene;
            var renderer = Slot(placed, "trim").renderer;
            var mesh = GreenwareBundle.Of(renderer).mesh;
            var meshes = new HashSet<Mesh>(Resources.FindObjectsOfTypeAll<Mesh>());
            var report = new Dictionary<string, object> { ["engine"] = Application.unityVersion };

            // Rename a painted slot in a real revision. Then simulate two saved records claiming its place.
            var cap = Slot(placed, "cap");
            var saved = cap.place;
            foreach (var name in new[] { "missing", "source" })
            {
                if (name == "source") cap.place = Slot(placed, "trim").place;
                try
                {
                    await Load(args[start + (name == "missing" ? 1 : 2)], placed);
                    throw new Exception("Accepted " + name);
                }
                catch (InvalidOperationException e) { report[name] = e.Message; }
                finally { cap.place = saved; }
                if (scene.rootCount != 1 || parent.transform.childCount != 1 || placed.transform.parent != parent.transform ||
                    placed.transform.position != new Vector3(3, 4, 5) || Slot(placed, "trim").renderer != renderer ||
                    GreenwareBundle.Of(renderer).mesh != mesh || !Painted(placed, folder, "cap") ||
                    Resources.FindObjectsOfTypeAll<Mesh>().Any(m => m.name == mesh.name && !meshes.Contains(m)))
                    throw new Exception("Changed the old placement or left a partial import after " + name);
            }
            report["original"] = (double)GreenwareBundle.LevelBounds(placed).size.x;

            // The public helper must check both choices before drawing either on an ambiguous destination.
            var candidate = await Load(args[start + 2]);
            var record = candidate.GetComponent<GreenwareMaterials>();
            var before = record.slots.Select(Drawn).ToArray();
            void Refuse(string name, Action restore)
            {
                try
                {
                    GreenwareBinding.KeepChoices(placed, record);
                    throw new Exception("Accepted " + name);
                }
                catch (InvalidOperationException e) { report[name] = e.Message; }
                finally { restore(); }
                if (!before.SequenceEqual(record.slots.Select(Drawn)) || !Painted(placed, folder, "cap"))
                    throw new Exception("Changed a placement before refusing " + name);
            }

            var tip = Slot(candidate, "tip");
            var trim = Slot(candidate, "trim");
            var oldTrim = Slot(placed, "trim");
            var place = tip.place;
            tip.place = trim.place;
            Refuse("destination", () => tip.place = place);

            var tipAddress = (tip.renderer, tip.index);
            (tip.renderer, tip.index) = (trim.renderer, trim.index);
            Refuse("alias", () => (tip.renderer, tip.index) = tipAddress);
            var capAddress = (cap.renderer, cap.index);
            (cap.renderer, cap.index) = (oldTrim.renderer, oldTrim.index);
            Refuse("source_alias", () => (cap.renderer, cap.index) = capAddress);
            var trimAddress = (trim.renderer, trim.index);
            var oldBase = Slot(placed, "base");
            (trim.renderer, trim.index) = (oldBase.renderer, oldBase.index);
            Refuse("outside", () => (trim.renderer, trim.index) = trimAddress);
            var oldAddress = (oldTrim.renderer, oldTrim.index);
            (oldTrim.renderer, oldTrim.index) = (trim.renderer, trim.index);
            Refuse("source_outside", () => (oldTrim.renderer, oldTrim.index) = oldAddress);
            var nested = trim.renderer.gameObject.AddComponent<GreenwareMaterials>();
            Refuse("nested", () => UnityEngine.Object.DestroyImmediate(nested));
            var duplicate = placed.AddComponent<GreenwareMaterials>();
            Refuse("duplicate", () => UnityEngine.Object.DestroyImmediate(duplicate));
            var index = oldTrim.index;
            oldTrim.index = -1;
            Refuse("invalid_index", () => oldTrim.index = index);
            report["atomic"] = before.SequenceEqual(record.slots.Select(Drawn));

            // Model the role temporarily using the very material the game chose. A rebind
            // without that mapping and another revision must both retain the explicit choice.
            var chosen = Drawn(oldTrim);
            trim.bound = chosen;
            Assign(trim, chosen);
            GreenwareBinding.KeepChoices(placed, record);
            GreenwareBinding.Bind(record);
            var again = await Load(args[start + 2], candidate);
            report["coincident"] = Drawn(trim) == chosen && Drawn(Slot(again, "trim")) == chosen;
            Assign(trim, null);
            GreenwareBinding.Bind(record);
            var omitted = await Load(args[start + 1], candidate);
            report["cleared"] = Drawn(trim) == trim.plain && trim.plain != null &&
                Drawn(Slot(omitted, "base")) == Drawn(oldBase) && Drawn(Slot(omitted, "rim")) == Slot(omitted, "rim").plain;
            UnityEngine.Object.DestroyImmediate(omitted);
            UnityEngine.Object.DestroyImmediate(again);
            UnityEngine.Object.DestroyImmediate(candidate);

            // Only the unpainted cap was renamed. Adopt the wider child after checking both objects.
            var revised = await Load(args[start + 2], placed);
            GreenwareBinding.Bind(revised.GetComponent<GreenwareMaterials>());
            report["preserved"] = scene.rootCount == 2 && Painted(placed, folder, "cap") && Painted(revised, folder, "tip");
            revised.transform.SetParent(parent.transform, false);
            UnityEngine.Object.DestroyImmediate(placed);
            revised = Reopen(path);
            report["reopened"] = revised.transform.position == new Vector3(3, 4, 5) && Painted(revised, folder, "tip");
            report["revised"] = (double)GreenwareBundle.LevelBounds(revised).size.x;
            File.WriteAllText(args[start + 3], GreenwareJson.Write(report));
            exit = 0;
        }
        catch (Exception e) { Debug.LogException(e); }
        finally
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            AssetDatabase.DeleteAsset(folder);
            EditorApplication.Exit(exit);
        }
    }
}
