// A moving part's joint, as greenware-unity imports it: a slide (metres) along `axis`, or a hinge (degrees)
// about it, in this transform's own frame, from limits.x to limits.y; 0 is the pose as drawn. Unity's frame
// is glTF's with X reflected, which turns a rotation's sense, so a hinge's axis is stored turned round: then
// Quaternion.AngleAxis(angle, axis) turns the part the way the bundle says.
using UnityEngine;

namespace Greenware
{
    public class GreenwareJoint : MonoBehaviour
    {
        public string kind;
        public Vector3 axis;
        public Vector2 limits;
        public Vector3 restPosition;
        public Quaternion restRotation = Quaternion.identity;

        // Moves the part `amount` from its pose as drawn: metres along a slide, degrees about a hinge.
        public void MoveTo(float amount)
        {
            if (kind == "slide")
            {
                transform.localPosition = restPosition + restRotation * (axis * amount);
                transform.localRotation = restRotation;
            }
            else
            {
                transform.localPosition = restPosition;
                transform.localRotation = restRotation * Quaternion.AngleAxis(amount, axis);
            }
        }
    }
}
