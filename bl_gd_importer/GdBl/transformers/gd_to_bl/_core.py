import bpy
from typing import Iterable

from ._transformers import GdToBlSession, BlToGdSession, GdToBlTransformer, GdToBlTransformerSet, BlToGdTransformer, BlToGdTransformerSet

from . import (
    nodes, 
    properties,
) 


def make_gd_to_bl(extras : Iterable[GdToBlTransformerSet] = tuple()): 
    return GdToBlSession([
        # nodes.gd_to_bl,
        properties.gd_to_bl,
        *extras,
    ])

def make_bl_to_gd(extras : Iterable[BlToGdTransformerSet] = tuple()):
    return BlToGdSession([
        # nodes.bl_to_gd,
        properties.bl_to_gd,
        *extras,
    ])