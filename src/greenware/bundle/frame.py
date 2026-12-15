"""The program's frame (metres, Z up, front -Y) and glTF's (metres, Y up, front +Z).

program (x, y, z) -> glTF (x, z, -y): a rotation of -90 degrees about X, so winding is unchanged and
the asset's right (+X) stays +X in glTF.
"""
import numpy as np

TO_GLTF = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])


def to_gltf(v: np.ndarray) -> np.ndarray:
    return v @ TO_GLTF.T


def from_gltf(v: np.ndarray) -> np.ndarray:
    return v @ TO_GLTF
