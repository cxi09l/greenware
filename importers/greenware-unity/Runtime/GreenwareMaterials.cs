// An asset's material slots, as greenware-unity imports them, on the asset's object (M1-12). Unity keeps one material
// a slot, so each remembers the GLB's own plain material and the one Greenware last put there: a slot drawing any
// other material is the project's own choice, and stays.
using System;
using UnityEngine;

namespace Greenware
{
    public class GreenwareMaterials : MonoBehaviour
    {
        [Serializable]
        public class Slot
        {
            public Renderer renderer;
            public int index;  // in the renderer's sharedMaterials
            public string place;  // the slot's level, moving part and name, to find it in the same asset imported again
            public string slot;
            public string role;  // the name a project maps
            public Material plain;
            public Material bound;
            // A transferred choice can equal the current role material. Keep that intent across saves.
            [HideInInspector] public bool transferred;
        }

        public Slot[] slots = Array.Empty<Slot>();
        public string[] unmapped = Array.Empty<string>();  // the roles the project has no material for
    }
}
