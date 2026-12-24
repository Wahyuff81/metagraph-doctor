import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from metagraph_doctor import diagnose, gini, hhi, load_neurons, top_share

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(name):
    return load_neurons(json.loads((EXAMPLES / name).read_text()))


class TestMetrics(unittest.TestCase):
    def test_hhi_single_holder(self):
        self.assertEqual(hhi([100.0]), 1.0)

    def test_hhi_equal(self):
        self.assertAlmostEqual(hhi([1, 1, 1, 1]), 0.25)

    def test_gini_equal_is_zero(self):
        self.assertAlmostEqual(gini([5, 5, 5]), 0.0)

    def test_top_share(self):
        self.assertAlmostEqual(top_share([50, 30, 20], 1), 0.5)


class TestDiagnose(unittest.TestCase):
    def test_healthy_example_scores_high(self):
        neurons, meta = load("synthetic-metagraph.json")
        report = diagnose(neurons, meta)
        self.assertGreaterEqual(report.score, 85)
        self.assertEqual(report.grade, "A")

    def test_unhealthy_example_scores_low(self):
        neurons, meta = load("unhealthy-metagraph.json")
        report = diagnose(neurons, meta)
        self.assertLess(report.score, 50)
        self.assertTrue(any(f.severity == "bad" for f in report.findings))

    def test_alias_fields(self):
        neurons, _ = load_neurons(
            [{"uid": 0, "S": 10, "I": 0.5, "validator_permit": False}])
        self.assertEqual(neurons[0]["stake"], 10)
        self.assertEqual(neurons[0]["incentive"], 0.5)

    def test_columnar_shape(self):
        neurons, _ = load_neurons(
            {"hotkeys": ["a", "b"], "stake": [1, 2], "incentive": [0.1, 0.2]})
        self.assertEqual(len(neurons), 2)

    def test_bad_shape_raises(self):
        with self.assertRaises(ValueError):
            load_neurons({"nope": 1})


if __name__ == "__main__":
    unittest.main()
