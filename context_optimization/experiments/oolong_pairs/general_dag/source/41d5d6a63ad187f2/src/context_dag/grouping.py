"""Group independent tasks when they need overlapping context artifacts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence


def pair_by_shared_context(requirements: Sequence[frozenset[str]],
                           artifact_sizes: Mapping[str, int]) -> tuple[tuple[int, ...], ...]:
    """Greedily pair tasks to avoid repeating the largest shared artifacts.

    Each task index appears once. A pair saves one copy of every artifact in the
    intersection of its requirements. Ties are resolved by input order.
    """
    if any(size < 0 for size in artifact_sizes.values()):
        raise ValueError("artifact sizes must be nonnegative")
    unknown = set().union(*requirements) - artifact_sizes.keys() if requirements else set()
    if unknown:
        raise KeyError(f"unknown artifact keys: {sorted(unknown)}")
    remaining = list(range(len(requirements)))
    groups: list[tuple[int, ...]] = []
    while len(remaining) >= 2:
        best = max(
            ((sum(artifact_sizes[key] for key in requirements[i] & requirements[j]), i, j)
             for pos, i in enumerate(remaining) for j in remaining[pos + 1:]),
            key=lambda choice: (choice[0], -choice[1], -choice[2]),
        )
        _, i, j = best
        groups.append((i, j))
        remaining.remove(i)
        remaining.remove(j)
    if remaining:
        groups.append((remaining[0],))
    return tuple(groups)
