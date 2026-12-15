// One of Greenware's collision shapes, as greenware-unity imports it: a child of the asset's "collision" object,
// holding a BoxCollider, a CapsuleCollider or a convex MeshCollider. This marks it with its group and surface.
using UnityEngine;

namespace Greenware
{
    public class GreenwareCollider : MonoBehaviour
    {
        public string group;
        public string shape;  // box, capsule or hull
        public string surface;  // the group's surface name, or empty
    }
}
