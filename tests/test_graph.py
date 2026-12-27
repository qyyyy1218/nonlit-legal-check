import json
import unittest
from itertools import repeat

from lztcore.graph import Entity, Holding, demo, trace


class GraphTests(unittest.TestCase):
    nodes = [Entity(k, "同名") for k in "ABCD"]

    def view(self, edges, **options):
        return trace(self.nodes, edges, "A", as_of="2024-02-29", **options)

    def test_demo(self):
        data = json.loads(json.dumps(demo(), allow_nan=False))
        for way, ends in (("up", ["D", "A"]), ("down", ["A", "D"])):
            rows = data[way]["paths"]
            self.assertEqual(len(rows), 6)
            self.assertEqual(rows[1]["ids"], [ends[0], "B", ends[1]])
            self.assertEqual(rows[1]["ratio"], "0.2")
            self.assertEqual(rows[4]["ids"], [ends[0], "C", ends[1]])
            self.assertIsNone(rows[4]["ratio"])
            self.assertEqual([r["cycle"] for r in rows], [False, False, True]*2)
            self.assertIsNone(rows[2]["ratio"])

    def test_snapshot_total(self):
        edges = [Holding("B", "A", 6000), Holding("C", "A", 4000),
                 Holding("D", "A"), Holding("B", "C", 10000),
                 Holding("D", "A", 1, end="2024-02-28"),
                 Holding("D", "A", 1, start="2024-03-01")]
        self.assertEqual(len(self.view(edges)["paths"]), 4)
        for way in ("up", "down"):
            with self.assertRaisesRegex(ValueError, "exceed"):
                self.view([Holding("B", "D", 6000), Holding("C", "D", 4001),
                           Holding("A", "D")], direction=way)

    def test_dates_and_precision(self):
        edges = [Holding("B", "A", 1, end="2024-02-29"),
                 Holding("C", "B", 1, start="2024-02-29")]
        self.assertEqual(self.view(edges)["paths"][1]["ratio"], "0.00000001")
        for start in ("2023-02-29", "20240229", "2024-03-01"):
            with self.assertRaises(ValueError):
                self.view([Holding("B", "A", 1, start, "2024-02-29")])

    def test_invalid(self):
        for value in (0, -1, True, 1.0, 10001):
            with self.assertRaises(ValueError):
                self.view([Holding("B", "A", value)])
        for edges in ([Holding("X", "A")], [Holding("B", "A")]*2):
            with self.assertRaises(ValueError):
                self.view(edges)
        with self.assertRaises(ValueError):
            trace(self.nodes*2, [], "A", as_of="2024-01-01")

    def test_bounds(self):
        edges = [Holding("C", "A"), Holding("B", "A"), Holding("A", "B")]
        self.assertEqual(self.view(edges, max_depth=1)["limits"], ["depth"])
        self.assertEqual(self.view(edges, max_steps=2)["limits"], ["steps"])
        exact = self.view(edges, max_steps=3)
        self.assertFalse(exact["truncated"])
        self.assertEqual(exact, self.view(reversed(edges)))
        self.assertTrue(self.view([Holding("A", "A")])["paths"][0]["cycle"])
        for opts in ({"max_depth": 33}, {"max_steps": 10001}, {"max_steps": False}):
            with self.assertRaises(ValueError):
                self.view([], **opts)
        with self.assertRaises(ValueError):
            self.view(repeat(Holding("A", "B", end="2023-01-01")))
