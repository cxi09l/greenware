// An attachment point, as greenware-unity imports it: an empty child transform, socket_<name>, of the object its
// part rides in, so it moves with that part. This marks it and keeps what the sidecar says of it.
using UnityEngine;

namespace Greenware
{
    public class GreenwareAttachment : MonoBehaviour
    {
        public string attachment;  // the attachment point's name, without socket_
        public string role;
        public int part;
    }
}
