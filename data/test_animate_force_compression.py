"""Animation phase, saved-result integrity, and final-curve tests."""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

import animate_force_compression as anim

ROOT = Path(__file__).parent


class AnimationTests(unittest.TestCase):
    def test_phase_boundaries(self):
        timing = anim.Timing()
        self.assertEqual(timing.duration, 12)
        for t, expected in [(0, (0,0,0)), (1.5,(1,0,0)), (4,(1,1,0)),
                            (6.5,(1,1,.5)), (9,(1,1,1)), (12,(1,1,1))]:
            np.testing.assert_allclose(timing.progress(t), expected)

    def test_seekable_frame_states_and_final_curves(self):
        before = {p: hashlib.sha256(p.read_bytes()).digest() for p in
                  (ROOT/"compare_models.py", ROOT/"data.csv")}
        df, fitted, scores, meta = anim.load_results(ROOT/"results")
        fig, movie, update, panels = anim.create_animation(df, fitted, scores, meta, anim.Timing())
        try:
            self.assertEqual(len(panels), 4)
            self.assertEqual(tuple(np.round(fig.get_size_inches()*fig.dpi).astype(int)), (1920,1080))
            update(0)
            self.assertTrue(all(a.get_alpha() == 0 for p in panels for a in p["axes_artists"]))
            self.assertTrue(all(not p["score"].get_visible() for p in panels))
            update(45)  # Axes complete, points have not started.
            self.assertTrue(all(np.all(p["dots"].get_alpha() == 0) for p in panels))
            update(120)  # Points complete; no curve yet.
            self.assertTrue(all(len(p["line"].get_xdata()) == 0 for p in panels))
            self.assertTrue(all(np.all(p["dots"].get_alpha() > 0) for p in panels))
            update(195)
            np.testing.assert_allclose(panels[0]["line"].get_xdata()[-1], df.displacement_mm.max()/2)
            update(270)
            for p in panels:
                x, y = p["line"].get_data()
                np.testing.assert_allclose(y, anim.predict_force(1-x/meta["height_mm"], fitted[p["model"]], p["model"]))
                self.assertTrue(p["score"].get_visible())
                self.assertIn(f"{scores[p['model']]:.4f}", p["score"].get_text())
            self.assertEqual(len({p["ax"].get_xlim() for p in panels}), 1)
            self.assertEqual(len({p["ax"].get_ylim() for p in panels}), 1)
            update(0)  # Rewinding must restore blank state.
            self.assertTrue(all(len(p["line"].get_xdata()) == 0 for p in panels))
            fig.canvas.draw()
            movie._draw_was_started = True  # This test deliberately does not encode.
        finally:
            plt.close(fig)
        for path, digest in before.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), digest)

    def test_missing_stale_or_inconsistent_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            with self.assertRaisesRegex(ValueError, "Rerun compare_models.py"):
                anim.load_results(target)
            for name in ("run_metadata.json", "model_parameters.csv", "model_metrics.csv", "processed_observations.csv"):
                shutil.copyfile(ROOT/"results"/name, target/name)
            metadata = json.loads((target/"run_metadata.json").read_text())
            metadata["input_sha256"] = "stale"
            (target/"run_metadata.json").write_text(json.dumps(metadata))
            with self.assertRaisesRegex(ValueError, "changed"):
                anim.load_results(target)
            shutil.copyfile(ROOT/"results"/"run_metadata.json", target/"run_metadata.json")
            path = target/"model_parameters.csv"
            parameters = anim.pd.read_csv(path)
            parameters.loc[0, "estimate"] *= 2
            parameters.to_csv(path, index=False)
            with self.assertRaisesRegex(ValueError, "disagree"):
                anim.load_results(target)


if __name__ == "__main__":
    unittest.main()
