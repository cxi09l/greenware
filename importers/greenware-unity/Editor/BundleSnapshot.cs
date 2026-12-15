// Read all the bytes before creating anything in the editor. A later publication can replace
// the files while glTFast is busy, so hand it these same buffers, including the far levels.
using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;
using JsonObject = System.Collections.Generic.Dictionary<string, object>;

namespace Greenware
{
    static class BundleSnapshot
    {
        internal sealed class Level
        {
            public byte[] bytes;
            public string sha256;
            public Dictionary<string, string> roles;
            public readonly Dictionary<string, Vector4> lights = new Dictionary<string, Vector4>();
        }

        static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);

        static InvalidDataException Bad(string reason) =>
            new InvalidDataException("BAD_BUNDLE: " + reason + ". Restore the whole bundle or rebuild it.");

        static object Field(object value, params string[] keys)
        {
            foreach (var key in keys)
                if (!(value is JsonObject obj) || !obj.TryGetValue(key, out value)) return null;
            return value;
        }

        static byte[] LocalFile(string path)
        {
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw Bad(Path.GetFileName(path) + " is a filesystem link");
            return File.ReadAllBytes(path);
        }

        static string Digest(byte[] data)
        {
            using var sha = SHA256.Create();
            return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").ToLowerInvariant();
        }

        internal static JsonObject GlbJson(byte[] data)
        {
            int length = data.Length < 20 ? 0 : BitConverter.ToInt32(data, 12);
            if (length <= 0 || length > data.Length - 28 || BitConverter.ToInt32(data, 0) != 0x46546C67 ||
                BitConverter.ToInt32(data, 4) != 2 || BitConverter.ToInt32(data, 8) != data.Length ||
                BitConverter.ToInt32(data, 16) != 0x4E4F534A ||
                BitConverter.ToInt32(data, 20 + length) != data.Length - 28 - length ||
                BitConverter.ToInt32(data, 24 + length) != 0x004E4942)
                throw Bad("expected a GLB with JSON and binary data");
            if (!(GreenwareJson.Parse(Utf8.GetString(data, 20, length)) is JsonObject doc))
                throw Bad("expected a GLB document");
            foreach (var key in new[] { "buffers", "images" })
            {
                if (!doc.TryGetValue(key, out var entries)) continue;
                if (!(entries is List<object> resources)) throw Bad("expected a list of GLB " + key);
                foreach (var entry in resources)
                    if (!(entry is JsonObject resource) || resource.ContainsKey("uri"))
                        throw Bad("the GLB must contain its own buffers and images");
            }
            return doc;
        }

        internal static (Sidecar, JsonObject, Level[]) Read(string folder)
        {
            string reading = "sidecar";
            try
            {
                var path = GreenwareBundle.SidecarPath(folder);
                var name = Path.GetFileName(path);
                reading = name;
                var raw = LocalFile(path);
                var text = Utf8.GetString(raw);
                if (!(GreenwareJson.Parse(text) is JsonObject side)) throw Bad("expected a sidecar");
                GreenwareBundle.RefuseFailed(side);
                GreenwareBundle.CheckValues(side);
                var sidecar = JsonUtility.FromJson<Sidecar>(text);
                var asset = sidecar.asset;
                var inventory = asset + ".files.json";
                if (asset == null || !Regex.IsMatch(asset, @"\A[A-Za-z][A-Za-z0-9_-]{0,63}\z") ||
                    name != asset + ".gw.json" || Field(side, "greenware") as string != "sidecar-1" ||
                    Field(side, "files") as string != inventory || sidecar.levels == null || sidecar.levels.Length == 0)
                    throw Bad("the sidecar name, format, file inventory or levels are invalid");
                reading = inventory;
                var index = GreenwareJson.Parse(Utf8.GetString(LocalFile(Path.Combine(folder, inventory))));
                var digest = Digest(raw);
                if (Field(index, "greenware") as string != "files-1" || Field(index, "asset") as string != asset ||
                    !(Field(index, "files") is JsonObject files) || Field(files, name) as string != digest)
                    throw Bad("the sidecar differs from its file inventory");

                var levels = new Level[sidecar.levels.Length];
                for (int i = 0; i < levels.Length; i++)
                {
                    var file = i == 0 ? asset + ".glb" : asset + "." + i + ".glb";
                    if (sidecar.levels[i]?.file != file) throw Bad("expected " + file + " at level " + i);
                    reading = file;
                    var level = new Level { bytes = LocalFile(Path.Combine(folder, file)) };
                    level.sha256 = Digest(level.bytes);
                    if (Field(files, file) as string != level.sha256) throw Bad(file + " differs from its file inventory");
                    var doc = GlbJson(level.bytes);
                    var link = Field(doc, "asset", "extras", "greenware");
                    if (Field(link, "sidecar") as string != name || Field(link, "sha256") as string != digest)
                        throw Bad(file + " points to a different sidecar");
                    level.roles = GreenwareBinding.SlotRoles(doc, level.lights);
                    levels[i] = level;
                }
                return (sidecar, side, levels);
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException || e is FormatException ||
                                      e is ArgumentException || e is OverflowException || e is IndexOutOfRangeException ||
                                      e is InvalidCastException || e is KeyNotFoundException)
            {
                throw new InvalidDataException("BAD_BUNDLE: missing or invalid " + reading
                    + ". Restore the whole bundle or rebuild it.", e);
            }
        }
    }
}
