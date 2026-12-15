// A fresh editor with no matrix wrapper. Check for leaked objects as well as an exception.
using System;
using System.Collections.Generic;
using System.IO;
using System.Threading.Tasks;
using Greenware;
using UnityEditor;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class UnityFailedBundle
{
    static async Task<GameObject> Load(string path, GameObject previous = null)
    {
        var text = File.ReadAllText(GreenwareBundle.SidecarPath(path));
        return await GreenwareBundle.Import(path, JsonUtility.FromJson<Sidecar>(text), previous);
    }

    public static async void Run()
    {
        try
        {
            var args = Environment.GetCommandLineArgs();
            var dir = args[Array.IndexOf(args, "-previewCases") + 1];
            var good = Path.Combine(dir, "ready");
            var placed = await Load(good);
            placed.transform.position = Vector3.right * 13;
            var mesh = placed.GetComponentInChildren<MeshRenderer>();
            var scene = SceneManager.GetActiveScene();
            int count = scene.rootCount;
            var result = new Dictionary<string, object> { ["ready"] = mesh != null };
            foreach (var folder in new[] { "renamed", "broken", "overfull" })
            {
                try
                {
                    await Load(Path.Combine(dir, folder), placed);
                    result[folder] = "accepted";
                }
                catch (InvalidDataException e) { result[folder] = e.Message; }
                result[folder + "_loads"] = (double)GreenwareBundle.Loaded.Count;
            }
            result["preserved"] = scene.rootCount == count && placed.transform.position.x == 13
                && mesh != null && placed.GetComponentInChildren<MeshRenderer>() == mesh;
            var again = await Load(good, placed);
            result["again"] = again.GetComponentInChildren<MeshRenderer>() != null;
            File.WriteAllText(Path.Combine(dir, "result.json"), GreenwareJson.Write(result));
            EditorApplication.Exit(0);
        }
        catch (Exception e)
        {
            Debug.LogException(e);
            EditorApplication.Exit(1);
        }
    }
}
