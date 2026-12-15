using System;
using System.IO;
using System.Linq;
using Greenware;
using UnityEditor;
using UnityEngine;

public static class OutfitLevels
{
    static GreenwareSwapSlot[] Coats(GameObject root, string name) =>
        root.GetComponentsInChildren<GreenwareSwapSlot>(true).Where(m => m.slot == name).ToArray();

    static Sidecar Read(string dir) =>
        JsonUtility.FromJson<Sidecar>(File.ReadAllText(GreenwareBundle.SidecarPath(dir)));

    public static async void Run()
    {
        try
        {
            var args = Environment.GetCommandLineArgs();
            var input = Array.IndexOf(args, "-outfits") + 1;
            var old = await GreenwareBundle.Import(args[input], Read(args[input]));
            var near = Coats(old, "short_coat")[0];
            var renderer = near.GetComponentInChildren<SkinnedMeshRenderer>();
            var paint = new Material(renderer.sharedMaterial);
            renderer.sharedMaterial = paint;
            near.gameObject.SetActive(false);
            if (GreenwareSwapSlot.SetVisible(old, "long_coat", false) != 2) throw new Exception("old count");
            var next = await GreenwareBundle.Import(args[input + 1], Read(args[input + 1]), old);
            var shortCoats = Coats(next, "short_coat");
            var longCoats = Coats(next, "long_coat");
            if (!shortCoats.Select(m => m.gameObject.activeSelf).SequenceEqual(new[]{false, true, false}) ||
                longCoats.Length != 3 || longCoats.Any(m => m.gameObject.activeSelf))
                throw new Exception("visibility changed across levels");
            if (shortCoats[0].GetComponentInChildren<SkinnedMeshRenderer>(true).sharedMaterial != paint ||
                longCoats[0].GetComponentInChildren<SkinnedMeshRenderer>(true).sharedMaterial == paint)
                throw new Exception("lost or transferred project paint");
            if (GreenwareSwapSlot.SetVisible(next, "short_coat", true) != 3 || near.gameObject.activeSelf)
                throw new Exception("toggle changed original");
            if (next.GetComponentsInChildren<Animation>(true).Length != 1 ||
                next.GetComponentsInChildren<SkinnedMeshRenderer>(true).Select(m => m.rootBone).Distinct().Count() != 1)
                throw new Exception("duplicate rig");
            Debug.Log("revised outfits");
            EditorApplication.Exit(0);
        }
        catch (Exception e)
        {
            Debug.LogException(e);
            EditorApplication.Exit(1);
        }
    }
}
