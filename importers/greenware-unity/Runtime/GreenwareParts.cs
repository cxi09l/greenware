using System;
using UnityEngine;

namespace Greenware
{
    // The shader's numeric part channel indexes the authored identities kept on the imported root.
    public class GreenwareParts : MonoBehaviour
    {
        [Serializable]
        public class Entry
        {
            public int id;
            public string group;
        }

        public Entry[] entries = Array.Empty<Entry>();
    }
}
