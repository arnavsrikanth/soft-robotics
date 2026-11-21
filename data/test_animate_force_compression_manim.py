"""Run with the isolated ManimGL environment; no rendering required."""
import sys
import unittest
from pathlib import Path
import numpy as np

# ManimGL initializes configuration at import time and parses its own CLI.
original_argv = sys.argv[:]
sys.argv = ["manimgl", "--config_file", str(Path(__file__).with_name("manim_mesh_config.yml"))]
try:
    import animate_force_compression_manim as scene
finally:
    sys.argv = original_argv


class ManimDataTests(unittest.TestCase):
    def test_curves_match_fitted_models(self):
        df, fitted, scores, meta = scene.load_results(scene.ROOT/"results")
        x, curves = scene.curve_samples(df, fitted, meta)
        self.assertEqual(list(curves), list(scene.MODELS))
        for model in scene.MODELS:
            np.testing.assert_allclose(curves[model], scene.predict_force(1-x/meta["height_mm"], fitted[model], model))
            self.assertEqual(curves[model][0], 0)
            self.assertTrue(np.isfinite(scores[model]))

    def test_horizontal_reveal_and_exact_endpoint(self):
        x = np.linspace(0, 25, 800)
        y = x**2
        for fraction in (0, .25, .5, 1):
            xx, yy = scene.reveal_samples(x, y, fraction)
            self.assertGreaterEqual(len(xx), 2)
            self.assertAlmostEqual(xx[-1], 25*fraction)
            self.assertTrue(np.all(np.diff(xx) >= 0))
            np.testing.assert_allclose(yy, np.interp(xx, x, y))
        xx, yy = scene.reveal_samples(x, y, 1)
        np.testing.assert_allclose(xx, x)
        np.testing.assert_allclose(yy, y)

    def test_four_panel_order_and_duration(self):
        self.assertEqual(list(scene.MODELS), ["neo_hookean", "mooney_rivlin", "yeoh", "ogden"])
        self.assertEqual(scene.Timing().duration*30, 360)


if __name__ == "__main__":
    unittest.main()
