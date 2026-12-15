// A project's own materials for Greenware's roles (M1-12): one asset, at Assets/GreenwareRoles.asset. A role is named
// as the asset's program says it ("bark"), or "leaf_TwoSided" for a role drawn from both sides.
using System;
using UnityEngine;

namespace Greenware
{
    public class GreenwareRoles : ScriptableObject
    {
        [Serializable]
        public struct Entry
        {
            public string role;
            public Material material;
        }

        public Entry[] entries = Array.Empty<Entry>();
    }
}
