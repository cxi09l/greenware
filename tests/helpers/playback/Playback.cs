using System;
using System.Collections.Generic;

using System.IO;
using System.Linq;
using System.Threading.Tasks;
using UnityEditor;
using UnityEngine;

namespace Greenware
{
    public static class Playback
    {
        public static void Run()
        {
            string dir = Environment.GetEnvironmentVariable("GREENWARE_PLAYBACK");
            Task task = Sample(dir);
            void Tick()
            {
                if (!task.IsCompleted) return;
                EditorApplication.update -= Tick;
                if (task.IsFaulted) Debug.LogException(task.Exception);
                EditorApplication.Exit(task.Status == TaskStatus.RanToCompletion ? 0 : 1);
            }
            EditorApplication.update += Tick;
        }

        static string Points(GameObject root)
        {
            var points = new List<string>();
            var mesh = new Mesh();
            foreach (var renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                renderer.BakeMesh(mesh, true);
                var pose = Matrix4x4.TRS(renderer.transform.position, renderer.transform.rotation, Vector3.one);
                foreach (var v in mesh.vertices)
                {
                    var p = pose.MultiplyPoint3x4(v);
                    points.Add(FormattableString.Invariant($"[{-p.x:R},{-p.z:R},{p.y:R}]"));
                }
            }
            UnityEngine.Object.DestroyImmediate(mesh);
            return "[" + string.Join(",", points) + "]";
        }

        static async Task Sample(string dir)
        {
            var rows = new List<string>();
            foreach (var bits in new[] { "8", "16" })
            {
                var root = await GreenwareBundle.Import(Path.Combine(dir, bits));
                var anim = root.GetComponentInChildren<Animation>(true);
                var row = new List<string>();
                foreach (var name in new[] { "bend", "lift" })
                {
                    var clip = anim.GetClip(name);
                    clip.SampleAnimation(anim.gameObject, 0f);
                    if (name == "bend") row.Add("\"rest\":" + Points(root));
                    clip.SampleAnimation(anim.gameObject, .25f);
                    var first = Points(root);
                    clip.SampleAnimation(anim.gameObject, .5f);
                    row.Add("\"" + name + "\":[" + first + "," + Points(root) + "]");
                    clip.SampleAnimation(anim.gameObject, 0f);
                }
                rows.Add("\"" + bits + "\":{" + string.Join(",", row) + "}");
            }
            File.WriteAllText(Path.Combine(dir, "unity.json"), "{" + string.Join(",", rows) + "}");
        }
    }
}
