// M1-51 in Unity, for tests/engines/test_swap_slots_engines.py, which puts this file in a scratch project's
// Assets/Editor.
//   Unity -batchmode -projectPath <project> -executeMethod UnitySwapSlots.Run -slotsPhase <phase> -slotsBundle <bundle>
//         -slotsOut <folder> -slotsAt <seconds>
// place  - imports the skier through greenware-unity into an empty scene and places it away from the origin; plays the
//          common armature (the level's Animation) with both jackets shown, hides jacket_b, plays it on to the test
//          clip's combined pose; records each skinned renderer and draws the picture; saves Assets/SwapSlots.unity.
// reopen - a new process: opens that scene, plays the armature to the same pose and records the same things.
// <folder>/<phase>.json is the record, <folder>/<phase>.png the picture.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Greenware;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class UnitySwapSlots
{
    const string Saved = "Assets/SwapSlots.unity";
    static readonly Vector3 Place = new Vector3(-0.75f, 0f, 0.25f);  // the program's (0.75, -0.25, 0) in Unity's frame
    static Task<Dictionary<string, object>> _job;
    static string _phase, _bundle, _out;
    static float _at;

    public static void Run()
    {
        var args = Environment.GetCommandLineArgs();
        string Arg(string name) => args[Array.IndexOf(args, name) + 1];
        _phase = Arg("-slotsPhase");
        _bundle = Arg("-slotsBundle");
        _out = Arg("-slotsOut");
        _at = float.Parse(Arg("-slotsAt"), CultureInfo.InvariantCulture);
        if (PlayerSettings.colorSpace != ColorSpace.Linear) PlayerSettings.colorSpace = ColorSpace.Linear;
        _job = _phase == "place" ? PlaceIt() : Reopen();
        EditorApplication.update += Tick;
    }

    static void Tick()
    {
        if (!_job.IsCompleted) return;
        EditorApplication.update -= Tick;
        var result = _job.IsFaulted ? new Dictionary<string, object> { ["error"] = _job.Exception.ToString() } : _job.Result;
        File.WriteAllText(Path.Combine(_out, _phase + ".json"), GreenwareJson.Write(result));
        EditorApplication.Exit(_job.IsFaulted ? 1 : 0);
    }

    static async Task<Dictionary<string, object>> PlaceIt()
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var sidecar = JsonUtility.FromJson<Sidecar>(File.ReadAllText(GreenwareBundle.SidecarPath(_bundle)));
        var root = await GreenwareBundle.Import(_bundle, sidecar);
        root.transform.position = Place;
        var marks = root.GetComponentsInChildren<GreenwareSwapSlot>(true);
        Play(root, _at / 2);  // the armature playing, both jackets shown
        foreach (var m in marks) m.gameObject.SetActive(m.slot != "jacket_b");
        var result = Record(root);
        if (!EditorSceneManager.SaveScene(scene, Saved)) throw new IOException("the scene was not saved");
        return result;
    }

    static Task<Dictionary<string, object>> Reopen()
    {
        EditorSceneManager.OpenScene(Saved, OpenSceneMode.Single);
        var root = UnityEngine.Object.FindObjectsByType<GreenwareParts>(FindObjectsInactive.Include, FindObjectsSortMode.None)
            .Single().gameObject;
        return Task.FromResult(Record(root));
    }

    static void Play(GameObject root, float at)
    {
        var level0 = root.transform.GetChild(0).gameObject;
        var anim = level0.GetComponentInChildren<Animation>(true);
        var sidecar = JsonUtility.FromJson<Sidecar>(File.ReadAllText(GreenwareBundle.SidecarPath(_bundle)));
        var clip = anim.GetClip(sidecar.skeleton.clip.name);
        if (clip == null) throw new InvalidOperationException("no clip " + sidecar.skeleton.clip.name + " on the placed skier");
        clip.SampleAnimation(anim.gameObject, at);
    }

    static List<object> Local(Transform root, Matrix4x4 toWorld, Vector3[] points) =>
        points.Select(v => (object)Vec(root.InverseTransformPoint(toWorld.MultiplyPoint3x4(v)))).ToList();

    static List<object> Vec(Vector3 v) => new List<object> { (double)v.x, (double)v.y, (double)v.z };

    static string PathOf(Transform t, Transform root) =>
        t == root ? root.name : PathOf(t.parent, root) + "/" + t.name;

    static Dictionary<string, object> Record(GameObject root)
    {
        Play(root, _at);
        var objects = new List<object>();
        var baked = new Mesh();
        foreach (var smr in root.transform.GetChild(0).GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            var mark = smr.GetComponentInParent<GreenwareSwapSlot>(true);
            var t = smr.transform;
            smr.BakeMesh(baked, true);  // Unity's own skinning, of the bones as the clip has just put them
            objects.Add(new Dictionary<string, object>
            {
                ["object"] = smr.gameObject.name,
                ["slot"] = mark != null ? mark.slot : null,
                ["mesh"] = smr.sharedMesh.name,
                ["visible"] = smr.enabled && smr.gameObject.activeInHierarchy,
                ["skeleton"] = smr.rootBone != null ? PathOf(smr.rootBone, root.transform) : "",
                ["joints"] = smr.bones.Select(b => (object)b.name).ToList(),
                ["rest"] = Local(root.transform, t.localToWorldMatrix, smr.sharedMesh.vertices),
                ["posed"] = Local(root.transform, Matrix4x4.TRS(t.position, t.rotation, Vector3.one), baked.vertices),
            });
        }
        UnityEngine.Object.DestroyImmediate(baked);
        MatrixReceipt.Picture(root, Path.Combine(_out, _phase + ".png"), out _, null, posed: true);
        return new Dictionary<string, object>
        {
            ["engine"] = Application.unityVersion,
            ["pid"] = (double)System.Diagnostics.Process.GetCurrentProcess().Id,
            ["at"] = (double)_at,
            ["placed"] = Vec(root.transform.position),
            ["objects"] = objects,
        };
    }
}
