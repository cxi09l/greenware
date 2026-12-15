// Exercise the public importer on its own, in one empty editor scene.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Greenware;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class UnityFirstLoad
{
    public static async void Run()
    {
        try
        {
            var args = Environment.GetCommandLineArgs();
            int start = Array.IndexOf(args, "-firstCases") + 1;
            var dir = args[start];
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var meshes = new HashSet<Mesh>(Resources.FindObjectsOfTypeAll<Mesh>());
            var report = new Dictionary<string, object> { ["engine"] = Application.unityVersion };
            foreach (var name in args[start + 1].Split(','))
            {
                string message = "accepted";
                try { await GreenwareBundle.Import(Path.Combine(dir, name)); }
                catch (InvalidDataException e) { message = e.Message; }
                report[name] = new Dictionary<string, object>
                {
                    ["message"] = message,
                    ["roots"] = (double)scene.rootCount,
                    ["loads"] = (double)GreenwareBundle.Loaded.Count,
                    ["new_meshes"] = (double)Resources.FindObjectsOfTypeAll<Mesh>().Count(m => !meshes.Contains(m))
                };
            }

            foreach (var name in new[] { "good", "runtime" })
            {
                // An older script can pass metadata read before a rebuild. Only the verified sidecar is current.
                var stale = new Sidecar { asset = "old", levels = Array.Empty<SidecarLevel>() };
                var root = await GreenwareBundle.Import(Path.Combine(dir, name), name == "good" ? stale : null);
                var levels = root.GetComponent<LODGroup>().GetLODs();
                report[name] = new Dictionary<string, object>
                {
                    ["asset"] = root.name,
                    ["roots"] = (double)scene.rootCount,
                    ["levels"] = (double)levels.Length,
                    ["draws_all"] = levels.All(l => l.renderers.Any(r => GreenwareBundle.Of(r).mesh.vertexCount > 0)),
                    ["widths"] = levels.Select((_, i) => (object)(double)GreenwareBundle.LevelBounds(
                        root.transform.GetChild(i).gameObject).size.x).ToList(),
                    ["loaded"] = GreenwareBundle.Loaded.Select(f => (object)new Dictionary<string, object>
                    {
                        ["file"] = f.file, ["sha256"] = f.sha256, ["bytes"] = (double)f.bytes
                    }).ToList()
                };
                UnityEngine.Object.DestroyImmediate(root);
            }
            File.WriteAllText(Path.Combine(dir, "unity.json"), GreenwareJson.Write(report));
            EditorApplication.Exit(0);
        }
        catch (Exception e)
        {
            Debug.LogException(e);
            EditorApplication.Exit(1);
        }
    }
}
