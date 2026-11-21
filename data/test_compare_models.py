"""Physics and data-contract checks; run with python -m unittest -v."""
import argparse
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

import compare_models as cm


class ModelTests(unittest.TestCase):
    def test_recovers_known_coefficients_and_inverts_force(self):
        stretch = np.linspace(.45, .98, 40)
        for model, coefficients in [("neo_hookean", [12.3]), ("mooney_rivlin", [4.2, 1.7]),
                                    ("yeoh", [5.0, -.1, .03]), ("ogden", [12., 4.5])]:
            with self.subTest(model=model):
                force = cm.predict_force(stretch, coefficients, model)
                fitted = cm.fit(stretch, force, model)
                np.testing.assert_allclose(fitted, coefficients, rtol=1e-6)
                recovered = cm.predict_displacement(force, fitted, model, 43)
                np.testing.assert_allclose(recovered, 43*(1-stretch), atol=1e-6)

    def test_zero_deformation_and_nested_models(self):
        stretch = np.array([1.0, .8, .5])
        nh = cm.design(stretch, "neo_hookean") @ [10.0]
        mr = cm.design(stretch, "mooney_rivlin") @ [5.0, 0.0]
        self.assertEqual(nh[0], 0)
        np.testing.assert_allclose(nh, mr)
        np.testing.assert_allclose(nh, cm.predict_force(stretch, [5., 0., 0.], "yeoh"))
        np.testing.assert_allclose(nh, cm.predict_force(stretch, [10., 2.], "ogden"))
        np.testing.assert_allclose(cm.ogden_basis(stretch, 0), cm.ogden_basis(stretch, 1e-6), atol=1e-5)
        self.assertTrue(np.all(np.diff(nh) > 0))


class DataTests(unittest.TestCase):
    def setUp(self):
        self.source = Path(__file__).with_name("data.csv")
        self.df, _ = cm.load_data(self.source, 43, "simulated")

    def test_current_batches_and_geometry(self):
        summary = cm.batches(self.df)
        self.assertEqual(len(self.df), 30)
        self.assertTrue((summary.n == 5).all())
        np.testing.assert_allclose(summary.cv_dH_percent,
            [4.189279397, 5.200715373, 4.899402827, 4.340182267, 4.907832314, 5.358999195], atol=1e-8)
        self.assertTrue((summary.cv_dH < .1).all())
        np.testing.assert_allclose(self.df.stretch+self.df.compression_strain, 1)

    def test_rejects_invalid_observations(self):
        raw = pd.read_csv(self.source)
        cases = []
        bad = raw.copy(); bad.loc[0, "h (mm)"] = 40; cases.append(bad)
        bad = raw.copy(); bad.loc[0, "Force readout (g)"] = np.nan; cases.append(bad)
        cases.append(pd.concat([raw, raw.iloc[[0]]], ignore_index=True))
        bad = raw.copy(); bad["Data type"] = "experimental"; cases.append(bad)
        with tempfile.TemporaryDirectory() as tmp:
            for i, bad in enumerate(cases):
                with self.subTest(case=i):
                    path = Path(tmp)/"bad.csv"
                    bad.to_csv(path, index=False)
                    with self.assertRaises(ValueError):
                        cm.load_data(path, 43, "simulated")

    def test_validation_reproducibility_and_parameter_bounds(self):
        args = argparse.Namespace(seed=673, bootstrap=25, height_mm=43, area_mm2=None)
        fitted, params, metrics, boot, cv = cm.analyze(self.df.copy(), args)
        self.assertEqual(len(cv), 120)
        self.assertEqual(cv.groupby(["model", "held_out_load_g"]).size().tolist(), [5]*24)
        self.assertTrue(np.isfinite(metrics[["force_rmse_N", "held_out_load_force_rmse_N"]]).all().all())
        for _, row in metrics.iterrows():
            self.assertEqual(bool(np.isnan(row.dH_rmse_mm)), row.unavailable_displacement_predictions > 0)
            self.assertEqual(bool(np.isnan(row.held_out_load_dH_rmse_mm)), row.unavailable_held_out_displacements > 0)
        constrained = params[~params.parameter.isin(["A0_C20", "A0_C30", "alpha"])]
        self.assertTrue((constrained.estimate >= 0).all())
        second = cm.analyze(self.df.copy(), args)
        pd.testing.assert_frame_equal(boot, second[3])
        # Held-out predictions must agree with a fit excluding the entire load.
        for model in cm.MODELS:
            heldout = cv[(cv.model == model) & (cv.held_out_load_g == 6000)]
            train = self.df[self.df["Target load (g)"] != 6000]
            test = self.df[self.df["Target load (g)"] == 6000]
            p = cm.fit(train.stretch, train.force_N, model)
            np.testing.assert_allclose(heldout.predicted_force_N, cm.predict_force(test.stretch, p, model))
        # Area does not alter the fitted forces; it only scales stress parameters.
        args.area_mm2 = 1600
        with_area = cm.analyze(self.df.copy(), args)
        for model in cm.MODELS:
            np.testing.assert_allclose(fitted[model], with_area[0][model])
        area_params = with_area[1]
        for model, names in cm.MODELS.items():
            for name in names:
                rows = area_params[area_params.model == model].set_index("parameter")
                if name == "alpha":
                    self.assertEqual(rows.loc[name, "units"], "dimensionless")
                    continue
                self.assertAlmostEqual(rows.loc[name, "estimate"]/1600,
                                       rows.loc[name.removeprefix("A0_"), "estimate"])

    def test_area_enabled_cli_and_input_preservation(self):
        original = self.source.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                result = cm.main(["--csv", str(self.source), "--output", tmp,
                                  "--area-mm2", "1600", "--bootstrap", "20"])
            self.assertEqual(result, 0)
            out = Path(tmp)
            processed = pd.read_csv(out/"processed_observations.csv")
            np.testing.assert_allclose(processed.nominal_compressive_stress_MPa,
                                       processed.force_N/1600, rtol=1e-8)
            expected = ["repeatability"] + [f"{kind}_{model}" for model in cm.MODELS
                         for kind in ("force_compression", "residuals", "stress_stretch")]
            for name in expected:
                self.assertGreater((out/f"{name}.png").stat().st_size, 1000)
            self.assertFalse((out/"force_compression.png").exists())
            self.assertFalse(list(out.glob("*.pdf")))
            # Reusing this output without area must remove the stale stress view.
            with contextlib.redirect_stdout(io.StringIO()):
                cm.main(["--csv", str(self.source), "--output", tmp, "--bootstrap", "20"])
            self.assertFalse((out/"stress_stretch.png").exists())
            self.assertFalse((out/"stress_stretch.pdf").exists())
        self.assertEqual(original, self.source.read_bytes())


if __name__ == "__main__":
    unittest.main()
