"""Does the sequence of zones a track visited resemble a patrol route? Supporting context only - never proof of identity."""
from __future__ import annotations


def route_match(visited: list[str], checkpoints: list[str], need: int = 3) -> bool:
    """True when `need` consecutive checkpoints of the route appear, in order, in the visited zones."""
    if len(checkpoints) < need or len(visited) < need:
        return False
    for i in range(len(checkpoints) - need + 1):
        it = iter(visited)
        if all(z in it for z in checkpoints[i:i + need]):
            return True
    return False
