// A swap slot (M1-51), as greenware-unity imports it: the slot's own skinned mesh, a GameObject named for the slot
// beside the asset's own, bound to the same bones. This marks it and keeps what the sidecar says of it. Show or hide
// the slot with its GameObject's SetActive.
using UnityEngine;

namespace Greenware
{
    public class GreenwareSwapSlot : MonoBehaviour
    {
        public string slot;  // the slot's name, which is its node's
        public string[] groups;

        public static int SetVisible(GameObject root, string slot, bool visible)
        {
            int count = 0;
            foreach (var mark in root.GetComponentsInChildren<GreenwareSwapSlot>(true))
                if (mark.slot == slot)
                {
                    mark.gameObject.SetActive(visible);
                    count++;
                }
            return count;
        }
    }
}
