// An asset's gameplay data, as greenware-unity imports it, on the asset's object. Unity's colliders hold the
// collision; the rest has no single native place without a project's own physic materials and rigidbodies, so it
// is kept here as data for the project's systems: a surface name for each group, the mass, and the project's own
// data as the sidecar's JSON, which Greenware carries without reading.
using UnityEngine;

namespace Greenware
{
    public class GreenwareGameplay : MonoBehaviour
    {
        public string[] surfaceGroups = new string[0];
        public string[] surfaceNames = new string[0];  // surfaceNames[i] is surfaceGroups[i]'s surface
        public bool hasMass;
        public double massKg;
        public string[] projectNamespaces = new string[0];
        public string projectJson = "";  // {namespace: data}, as JSON
    }
}
