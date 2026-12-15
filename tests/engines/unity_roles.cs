// The role-binding steps in Unity (M1-12), for tests/engines/test_role_bindings.py, which puts this file in a scratch
// project's Assets/Editor.
//   Unity -batchmode -projectPath <project> -executeMethod UnityRoles.Run -rolesPhase <phase> -rolesOut <folder>
// place  - the steps of three_roles.mjs, then the scene saved as Assets/Placed.unity.
// reopen - a fresh process, after a material's file was deleted: the scene opened, then bound again.
// <folder>/args.json holds the bundles' folders and the materials' names and colours; <folder>/<phase>.json the report.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Greenware;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class UnityRoles
{
    static Task _job;
    static string _out, _phase;
    static readonly Dictionary<string, object> Steps = new Dictionary<string, object>();
    static readonly Dictionary<string, Material> Mine = new Dictionary<string, Material>();
    static readonly Dictionary<string, string> Files = new Dictionary<string, string>();
    static Dictionary<string, object> _bundles, _colours;

    public static void Run()
    {
        var args = Environment.GetCommandLineArgs();
        _phase = args[Array.IndexOf(args, "-rolesPhase") + 1];
        _out = args[Array.IndexOf(args, "-rolesOut") + 1];
        var given = (Dictionary<string, object>)GreenwareJson.Parse(File.ReadAllText(Path.Combine(_out, "args.json")));
        _bundles = (Dictionary<string, object>)given["bundles"];
        _colours = (Dictionary<string, object>)given["materials"];
        PlayerSettings.colorSpace = ColorSpace.Linear;
        Steps["names"] = ((List<object>)given["roles"]).ConvertAll(r => (object)new List<object> {
            GreenwareBinding.RoleMaterialName((string)r, false), GreenwareBinding.RoleMaterialName((string)r, true) });
        _job = _phase == "place" ? Place() : Reopen();
        EditorApplication.update += Tick;
    }

    static void Tick()
    {
        if (!_job.IsCompleted) return;
        EditorApplication.update -= Tick;
        if (_job.IsFaulted) Steps["error"] = _job.Exception.ToString();
        File.WriteAllText(Path.Combine(_out, _phase + ".json"), GreenwareJson.Write(Steps));
        EditorApplication.Exit(_job.IsFaulted ? 1 : 0);
    }

    static async Task<GreenwareMaterials> Import(string asset, GameObject previous = null)
    {
        var bundle = (string)_bundles[asset];
        var sidecar = JsonUtility.FromJson<Sidecar>(File.ReadAllText(GreenwareBundle.SidecarPath(bundle)));
        var root = await GreenwareBundle.Import(bundle, sidecar, previous);
        return root.GetComponent<GreenwareMaterials>();
    }

    static void Make(string name)
    {
        var rgb = ((List<object>)_colours[name]).ConvertAll(c => (float)(double)c);
        var m = new Material(Shader.Find("Standard")) { color = new Color(rgb[0], rgb[1], rgb[2]).gamma };
        m.SetFloat("_Glossiness", 0.2f);
        if (!Files.ContainsKey(name)) Files[name] = "Assets/Materials/" + name + "_" + Files.Count + ".mat";  // Windows cannot hold leaf.mat and Leaf.mat
        AssetDatabase.CreateAsset(m, Files[name]);
        Mine[name] = m;
    }

    static void Map(string role = null, Material material = null)
    {
        var table = AssetDatabase.LoadAssetAtPath<GreenwareRoles>(GreenwareBinding.RolesPath);
        if (table == null)  // the menu command makes it
        {
            Steps["roles_menu"] = EditorApplication.ExecuteMenuItem("Greenware/Roles");
            table = AssetDatabase.LoadAssetAtPath<GreenwareRoles>(GreenwareBinding.RolesPath);
        }
        table.entries = Mine.Keys.Where(n => !n.StartsWith("other"))
            .Select(n => new GreenwareRoles.Entry { role = n, material = n == role ? material : Mine[n] }).ToArray();
        EditorUtility.SetDirty(table);
        AssetDatabase.SaveAssets();
    }

    static List<object> Drawn(GreenwareMaterials asset)
    {
        var levels = new SortedDictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);
        foreach (var s in asset.slots)
        {
            var level = s.place.Split('/')[0];
            if (!levels.ContainsKey(level)) levels[level] = new Dictionary<string, object>();
            var m = s.renderer.sharedMaterials[s.index];
            var name = m == null ? "nothing" : m.name;
            levels[level][s.slot] = m != null && m == s.plain ? null : name.Contains("_") ? name.Substring(0, name.LastIndexOf('_')) : name;
        }
        return levels.Values.Cast<object>().ToList();
    }

    static void Keep(string step, params GreenwareMaterials[] placed)
    {
        Steps[step] = placed.ToDictionary(a => a.name, a => (object)new Dictionary<string, object>
        {
            ["levels"] = Drawn(a), ["unmapped"] = a.unmapped.Cast<object>().ToList(),
        });
    }

    static void Choose(GreenwareMaterials asset, string slot, Material material)
    {
        var s = asset.slots.First(x => x.slot == slot);
        var drawn = s.renderer.sharedMaterials;
        drawn[s.index] = material;
        s.renderer.sharedMaterials = drawn;
    }

    static async Task Place()
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        AssetDatabase.CreateFolder("Assets", "Materials");
        foreach (var name in _colours.Keys) Make(name);

        var kit = await Import("kit");
        Keep("nothing_mapped", kit);
        Map();
        GreenwareBinding.Bind(kit);
        Keep("mapped_after", kit);
        var cousin = await Import("cousin");
        var upper = await Import("upper");
        Keep("shared", kit, cousin, upper);

        Choose(kit, "post", Mine["other"]);  // the project's own choice on this one placed asset
        GreenwareBinding.Bind(kit);
        Keep("chosen", kit);
        var again = await Import("kit", kit.gameObject);
        UnityEngine.Object.DestroyImmediate(kit.gameObject);
        kit = again;
        Keep("imported_again", kit);

        // An asset placed before Greenware kept its record, imported again: said, and nothing comes across.
        var older = (await Import("upper")).gameObject;
        UnityEngine.Object.DestroyImmediate(older.GetComponent<GreenwareMaterials>());
        var newer = await Import("upper", older);
        UnityEngine.Object.DestroyImmediate(older);
        UnityEngine.Object.DestroyImmediate(newer.gameObject);

        Map("metal", Mine["other_metal"]);
        Steps["bind_menu"] = EditorApplication.ExecuteMenuItem("Greenware/Bind materials by role");  // every asset in the scene
        Keep("changed", kit, cousin, upper);
        Map();
        foreach (var a in new[] { kit, cousin, upper }) GreenwareBinding.Bind(a);
        AssetDatabase.CreateFolder("Assets", "Moved");
        Steps["move"] = AssetDatabase.MoveAsset(Files["bark"], "Assets/Moved/bark_moved.mat");
        GreenwareBinding.Bind(kit);
        Keep("moved", kit);
        AssetDatabase.DeleteAsset(Files["metal"]);
        foreach (var a in new[] { kit, cousin, upper }) GreenwareBinding.Bind(a);
        Keep("gone", kit, cousin, upper);
        Make("metal");
        Map();
        Choose(kit, "post", null);  // the choice undone
        GreenwareBinding.Bind(kit);
        Keep("choice_cleared", kit);
        var figure = await Import("figure");
        if (figure.slots.Any(s => !(s.renderer is SkinnedMeshRenderer))) throw new Exception("the figure is not skinned");
        Keep("skinned", figure);
        UnityEngine.Object.DestroyImmediate(figure.gameObject);

        Choose(kit, "post", Mine["other"]);
        foreach (var a in new[] { kit, cousin, upper }) GreenwareBinding.Bind(a);
        Keep("saved", kit, cousin, upper);
        Steps["ids"] = Mine.ToDictionary(m => m.Key, m => (object)(AssetDatabase.GetAssetPath(m.Value) + " "
            + AssetDatabase.AssetPathToGUID(AssetDatabase.GetAssetPath(m.Value))));
        AssetDatabase.SaveAssets();
        if (!EditorSceneManager.SaveScene(scene, "Assets/Placed.unity")) throw new IOException("the scene was not saved");
    }

    static Task Reopen()
    {
        EditorSceneManager.OpenScene("Assets/Placed.unity");
        var placed = UnityEngine.Object.FindObjectsByType<GreenwareMaterials>(FindObjectsInactive.Include, FindObjectsSortMode.None);
        Keep("reopened", placed);
        foreach (var a in placed) GreenwareBinding.Bind(a);
        Keep("bound_again", placed);
        return Task.CompletedTask;
    }
}
