// Compile the imported SubGraphAssets themselves, including their port wiring.
// This test does not provide its own implementation of any of the three effects.
using System;
using System.Collections;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class GreenwareStrip
{
    static object Field(object owner, string name)
    {
        return owner.GetType().GetField(name, BindingFlags.Public | BindingFlags.NonPublic |
            BindingFlags.Instance).GetValue(owner);
    }

    static string Graph(string title, StringBuilder declarations, string inputs, string output)
    {
        string path = "Assets/Shaders/" + title + ".shadersubgraph";
        var graph = AssetDatabase.LoadMainAssetAtPath(path);
        if (graph == null || graph.GetType().Name != "SubGraphAsset" || !(bool)Field(graph, "isValid"))
            throw new InvalidDataException("No valid subgraph at " + path);
        string name = (string)Field(graph, "functionName");
        string bindings = (string)Field(graph, "inputStructName");
        bool seen = false;
        foreach (var pair in (IEnumerable)Field(graph, "functions"))
        {
            var code = (string)Field(pair, "value");
            declarations.AppendLine(code);
            if (code.Contains(name)) seen = true;
        }
        if (!seen) throw new InvalidDataException("Graph has no generated function " + name);
        return bindings + " input" + output + " = (" + bindings + ")0;\n" +
               name + "(" + inputs + ", input" + output + ", " + output + ");\n";
    }

    public static void Run()
    {
        try
        {
            if (!SystemInfo.supportsComputeShaders) throw new Exception("Compute is unavailable");
            var args = Environment.GetCommandLineArgs();
            string folder = args[Array.IndexOf(args, "-greenwareStrip")+1];
            var declarations = new StringBuilder();
            declarations.AppendLine("#pragma kernel Probe");
            declarations.AppendLine("#include \"Shaders/Greenware.hlsl\"");
            string motion = Graph("GreenwareMotion", declarations, "p,d,c", "move");
            string tint = Graph("GreenwareTint", declarations, "p,d,c,a,b", "rgb");
            declarations.AppendLine(@"
StructuredBuffer<float4> Cases;
RWStructuredBuffer<float4> Sampled;
[numthreads(1,1,1)]
void Probe(uint3 id : SV_DispatchThreadID)
{
    uint k = 5*id.x;
    float4 p = Cases[k], d = Cases[k+1], c = Cases[k+2], a = Cases[k+3], b = Cases[k+4];
    float3 move, rgb;");
            declarations.AppendLine(motion);
            declarations.AppendLine(tint);
            declarations.AppendLine(@"
    Sampled[2*id.x] = float4(move,1);
    Sampled[2*id.x+1] = float4(rgb,1);
}");
            const string path = "Assets/GreenwareReadback.compute";
            File.WriteAllText(path, declarations.ToString().Replace("$precision","float"));
            File.Copy(path, Path.Combine(folder, "compiled.compute"), true);
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
            var shader = AssetDatabase.LoadAssetAtPath<ComputeShader>(path);
            int kernel = shader.FindKernel("Probe");
            byte[] data = File.ReadAllBytes(Path.Combine(folder,"fields.bin"));
            int n = data.Length/80;
            float[] source = new float[20*n], result = new float[8*n];
            Buffer.BlockCopy(data, 0, source, 0, data.Length);
            using (var cases = new ComputeBuffer(5*n,16))
            using (var sampled = new ComputeBuffer(2*n,16))
            {
                cases.SetData(source);
                shader.SetBuffer(kernel, "Cases", cases);
                shader.SetBuffer(kernel, "Sampled", sampled);
                shader.Dispatch(kernel,n,1,1);
                sampled.GetData(result);
            }
            using (var file = new BinaryWriter(File.Create(Path.Combine(folder,"samples.bin"))))
                foreach (float x in result) file.Write(x);
            File.WriteAllText(Path.Combine(folder,"unity.txt"), Application.unityVersion + " " + SystemInfo.graphicsDeviceType);
            EditorApplication.Exit(0);
        }
        catch(Exception e)
        {
            Debug.LogException(e);
            EditorApplication.Exit(1);
        }
    }
}
