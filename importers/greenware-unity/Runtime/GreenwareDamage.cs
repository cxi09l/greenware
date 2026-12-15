using System;
using System.Linq;
using UnityEngine;

namespace Greenware
{
    // One marker per interchangeable mesh per level. State changes leave the frame and collision alone.
    public class GreenwareDamage : MonoBehaviour
    {
        public string state;

        public static GreenwareDamage[] Pieces(GameObject root)
        {
            var owner = root.GetComponent<GreenwareParts>();
            if (owner == null) throw new ArgumentException("Select the imported asset root.", nameof(root));
            return root.GetComponentsInChildren<GreenwareDamage>(true)
                .Where(p => p.GetComponentInParent<GreenwareParts>(true) == owner).ToArray();
        }

        public static void SetState(GameObject root, string state)
        {
            var pieces = Pieces(root);
            if (string.IsNullOrEmpty(state) || !pieces.Any(p => p.state == state))
                throw new ArgumentException("Unknown damage state. Use a name from gameplay.damage.", nameof(state));
            foreach (var piece in pieces) piece.gameObject.SetActive(piece.state == state);
        }
    }
}
