"""Bounded point-in-time ownership paths. No I/O or lookups."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class Entity:
    id: str
    name: str


@dataclass(frozen=True)
class Holding:
    owner: str
    company: str
    bps: Optional[int] = None
    start: Optional[str] = None
    end: Optional[str] = None


def _day(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("expected YYYY-MM-DD")
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return day


def _text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 256 or not value.strip():
        raise ValueError("expected a nonblank label of at most 256 characters")
    return value


def _ratio(product, depth):
    if product is None:
        return None
    digits = str(product).zfill(4 * depth + 1)
    return (digits[:1] + "." + digits[1:]).rstrip("0").rstrip(".")


def trace(entities, holdings, root, *, as_of, direction="up",
          max_depth=8, max_steps=1000):
    """Return simple path prefixes and cycle witnesses for one snapshot."""
    if direction not in ("up", "down"):
        raise ValueError("direction must be up or down")
    for value, cap in ((max_depth, 32), (max_steps, 10000)):
        if type(value) is not int or not 1 <= value <= cap:
            raise ValueError("invalid traversal limit")
    day = _day(as_of)
    names = {}
    for node in entities:
        if len(names) >= 10000 or _text(node.id) in names:
            raise ValueError("too many entities or duplicate ID")
        names[node.id] = _text(node.name)
    if _text(root) not in names:
        raise ValueError("unknown root")

    links = defaultdict(list)
    active = set()
    known = defaultdict(int)
    for index, edge in enumerate(holdings):
        if index >= 50000:
            raise ValueError("too many holdings")
        if _text(edge.owner) not in names or _text(edge.company) not in names:
            raise ValueError("unknown endpoint")
        bps = edge.bps
        if bps is not None and (type(bps) is not int or not 1 <= bps <= 10000):
            raise ValueError("expected 1..10000 basis points or None")
        first = date.min if edge.start is None else _day(edge.start)
        last = date.max if edge.end is None else _day(edge.end)
        if first > last:
            raise ValueError("reversed dates")
        if not first <= day <= last:
            continue
        pair = edge.owner, edge.company
        if pair in active:
            raise ValueError("ambiguous active holding")
        active.add(pair)
        if bps is not None:
            known[edge.company] += bps
            if known[edge.company] > 10000:
                raise ValueError("known direct holdings exceed 10000 bps")
        src, dst = pair if direction == "down" else pair[::-1]
        links[src].append((dst, bps))
    for neighbors in links.values():
        neighbors.sort()

    rows = []
    limits = set()

    def walk(path, weights, product):
        neighbors = links.get(path[-1], ())
        if len(weights) == max_depth:
            if neighbors:
                limits.add("depth")
            return
        for target, weight in neighbors:
            if len(rows) >= max_steps:
                limits.add("steps")
                return
            cycle = target in path
            ids = path + [target]
            shares = weights + [weight]
            total = None if product is None or weight is None else product * weight
            rows.append({"ids": ids, "bps": shares, "cycle": cycle,
                         "ratio": None if cycle else _ratio(total, len(shares))})
            if not cycle:
                walk(ids, shares, total)
                if "steps" in limits:
                    return

    walk([root], [], 1)
    return {"root": root, "direction": direction, "as_of": as_of,
            "names": names, "paths": rows, "truncated": bool(limits),
            "limits": sorted(limits)}


def demo():
    """Two views of one fictional snapshot."""
    nodes = [Entity("A", "虚构甲"), Entity("B", "虚构乙"),
             Entity("C", "虚构乙"), Entity("D", "虚构丁")]
    edges = [Holding("A", "B", 5000), Holding("A", "C"),
             Holding("B", "D", 4000), Holding("C", "D", 3000),
             Holding("D", "A", 1000, "2025-01-01"),
             Holding("A", "D", 500, end="2024-12-31")]
    return {way: trace(nodes, edges, root, as_of="2025-06-30", direction=way)
            for way, root in (("up", "D"), ("down", "A"))}
