# Mesh compression model comparison

## ManimGL version (3Blue1Brown)

`animate_force_compression_manim.py` defines the native vector scene
`ForceCompressionComparison`. It reads and validates the existing results through
the existing loader without refitting or editing either original script. All four
panels animate together with the same 1.5 s axes fade, 2.5 s point reveal, 5 s
horizontal curve reveal, and 3 s completed hold. It uses plain Pango text, so no
LaTeX installation is required. The white background, colors, shared scales and
R² values match the Matplotlib presentation.

Install **ManimGL**, not Manim Community, into a separate Python 3.12 environment:

```powershell
py -3.12 -m venv .venv-manim
.\.venv-manim\Scripts\python.exe -m pip install -r requirements-manim.txt
.\.venv-manim\Scripts\python.exe -m manimlib animate_force_compression_manim.py ForceCompressionComparison -w --config_file manim_mesh_config.yml --file_name force_compression_manim
```

Run from this folder. The configuration writes the 1920×1080, 30 fps H.264/yuv420p
video to `results/force_compression_manim.mp4`, preserving the Matplotlib video.
FFmpeg/libx264 must be on PATH, and an OpenGL context must be available. Use the
`MESH_RESULTS` environment variable to select another fitted-results directory;
the output remains controlled by the Manim configuration.

The verified environment uses ManimGL 1.7.2, setuptools 80.9.0 (for pkg_resources),
and PyGLM 2.7.3. `requirements-manim-lock.txt` records every installed version.
The local Python 3.12 executable used to create the environment was the bundled
Codex runtime; the `py -3.12` example is for systems with the Python launcher.
Windows restricted processes may block native dependencies or FFmpeg; the render
was performed through the approved unrestricted execution route without changing
security settings.

Preview the completed frame by adding `-s` and using a different `--file_name`.
Run the data/curve checks with:

```powershell
.\.venv-manim\Scripts\python.exe -m unittest -v test_animate_force_compression_manim.py
```

ManimGL reference: https://github.com/3b1b/manim

## Animated comparison

Run the separate animation script after generating the model results:

```powershell
.\.venv\Scripts\python.exe animate_force_compression.py
```

This reads the saved fitted coefficients and observations without refitting or
changing the original PNG script. It writes `results/force_compression_animation.mp4`:
1920×1080, 30 fps, H.264/yuv420p, with all models in a synchronized 2×2 grid.
The 12-second sequence fades in axes for 1.5 seconds, reveals points from left to
right for 2.5 seconds, draws curves for 5 seconds, and holds the final plots with
training R² for 3 seconds. Axis scales are fixed and identical across panels.

FFmpeg with the libx264 encoder must be on PATH. No additional Python packages
beyond the analysis requirements are needed. Run `--help` for `--results`,
`--output`, `--fps`, `--width`, `--height`, and `--axes-duration`,
`--points-duration`, `--curve-duration`, `--hold-duration`. Durations are seconds;
video dimensions must be even and at least 640 pixels. The source CSV hash,
processed observations, saved predictions and R² are validated before encoding.
If results are missing, inconsistent or stale, rerun `compare_models.py` first.
The video retains data provenance in its metadata without adding plot labels.

Animation tests:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_animate_force_compression.py
```

## Static plots and fitting

`compare_models.py` reads `data.csv`, checks its contents, fits neo-Hookean and
two-parameter Mooney–Rivlin, third-order Yeoh, and one-term Ogden models, and exports
calculation tables and PNG plots. Every model has separate force and residual plots. Force plots show training R² calculated over individual force observations.
The input CSV and Excel workbooks are never edited.

**The current CSV contains simulated data generated for illustration.** Its blank
column is ignored; exported observations restore a `provenance` column. The
default provenance is `simulated`. Do not interpret its CV, confidence intervals,
or model fits as experimental validation.

## Run in PowerShell

From this folder, set up an isolated Python environment once:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run the analysis (defaults: local `data.csv`, 43 mm unloaded height, no area,
500 bootstrap samples, seed 673, outputs in `results/`):

```powershell
.\.venv\Scripts\python.exe compare_models.py
```

For a stress comparison, supply the **actual unloaded loaded-footprint area** in
mm². For example, only if that area is 1,600 mm²:

```powershell
.\.venv\Scripts\python.exe compare_models.py --area-mm2 1600
```

The script supports `--csv`, `--output`, `--height-mm`, `--area-mm2`,
`--bootstrap`, `--seed`, and `--provenance`. Relative paths are resolved from the
working directory; default input/output paths are relative to the script.
When replacing the example with real observations, explicitly pass
`--provenance experimental`. If a `Data type` column exists, all its labels must
match the selected provenance; analyze measured and simulated data separately.

Run verification:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_compare_models.py
```

## Input contract

One observation per row, with these case-sensitive headers:

| Column | Meaning |
| --- | --- |
| `Target load (g)` | Target gram readout; used to group repeats, not as measured force |
| `Repeat` | Positive integer; unique within target load |
| `Force readout (g)` | Actual gram readout; converted using 9.81 m/s² |
| `dH (mm)` | Compression displacement; must agree with H0 − h within 0.011 mm |
| `h (mm)` | Measured loaded height; 0 < h ≤ H0 |

Optional `Force (N)` and `K (N/mm)` columns are checked against recomputed
values, allowing 0.0051 rounding error. They are not fitting inputs. A missing
or inconsistent derived value is reported. Missing raw inputs, nonfinite values,
duplicate repeat IDs, inconsistent geometry and unidentifiable design matrices
stop analysis. Groups other than five repeats are reported; sample SD/CV require
at least two observations. CV is undefined for zero mean dH.

The current height and dH columns are redundant (`h + dH = 43 mm`); they are not
independent measurements of deformation. No force-zero or H0 calibration point
is present. For real tests, record specimen ID, cycle ID, time, loading direction,
H0, footprint dimensions, platen conditions, and how height/force were measured.
Multiple specimens/cycles require expanded observation keys and cluster-aware
validation rather than reusing repeat IDs.

## Calculation and modeling choices

- Compression magnitudes are positive: λ = h/H0, strain = dH/H0,
  F = gram readout × 0.00981 N, and nominal stress = F/A0.
- Neo-Hookean: `F = (A0*mu)*(lambda**-2 - lambda)`.
- Mooney–Rivlin:
  `F = 2*(A0*C10 + A0*C01/lambda)*(lambda**-2 - lambda)`.
- Neo-Hookean and Mooney–Rivlin coefficients are fitted by nonnegative linear least squares in **force space**.
  Although nonlinear in stretch, these equations are linear in the coefficients.
  Nonnegative C10/C01 is a conservative modeling choice, not the complete set
  of admissible hyperelastic materials. A boundary fit is reported explicitly.
- Yeoh uses `q = lambda**2 + 2/lambda - 3` and
  `F = 2*A0*(lambda**-2-lambda)*(C10 + 2*C20*q + 3*C30*q**2)`.
  C10 is nonnegative; C20 and C30 can be signed. All three are fitted linearly.
- One-term Ogden uses the Abaqus convention:
  `F = 2*(A0*mu)/alpha*(lambda**(-alpha/2-1)-lambda**(alpha-1))`.
  The amplitude A0*mu is nonnegative. The exponent alpha is dimensionless and
  searched over [-20,20] using an 81-point scan followed by refinement in each
  sampled local basin. The alpha=0 limit is evaluated continuously. The amplitude
  is solved exactly at each exponent (variable projection). Search-boundary hits
  are reported. This bounded search cannot establish global uniqueness outside
  its bounds. The dimensionless alpha is not divided by area.
- All fits are checked for positive compressive force and nonnegative incremental
  stiffness between zero and maximum observed compression. This is not a complete
  material stability test. Polynomial extrapolation may turn over. Inversion
  follows the first branch from zero compression, with lambda in [0.005,1].
  Missing inverse predictions are counted and make displacement RMSE unavailable;
  they are not silently excluded. Held-out force RMSE remains available.
- Without area, only `A0_mu`, `A0_C10`, `A0_C01`, in N, can be identified.
  An area in mm² converts them to μ/C10/C01 in N/mm² (MPa). Supplying area
  changes the stress scale, not the fitted force curve.
- Both assume an isotropic, incompressible body under uniaxial stress with free
  lateral expansion. A porous mesh, friction, buckling or contact may violate
  those conditions. Treat coefficients as effective structural descriptions,
  not constituent-polymer properties. Secant K = F/dH is not a modulus.
- The fit treats measured stretch as exact. Because these tests are load
  controlled, the script also inverts each fitted model at actual applied force
  to report displacement residuals. This is a diagnostic, not a displacement-
  optimized or errors-in-variables fit. Unknown sensor uncertainties preclude
  justified uncertainty weighting.
- Leave-one-target-load-out validation refits on five load levels and predicts
  the sixth. End-load folds involve extrapolation. This tests the extra
  Mooney–Rivlin parameter more usefully than training RMSE alone.
- Reproducible 95% percentile bootstrap intervals resample repeats independently
  **within each load**. They are conditional on those load levels. For simulated
  data they describe simulated spread, not experimental confidence. Specimen/
  cycle dependence cannot be assessed from the current CSV.
- Report sample CV as `100 * std(dH, ddof=1) / mean(dH)`. Five repeats per
  condition provide limited precision for estimating real variability.

The formulation follows the uniaxial nominal-stress expression in
[Abaqus hyperelastic material documentation](https://docs.software.vt.edu/abaqusv2025/English/SIMACAEMATRefMap/simamat-c-hyperelastic.htm).

## Outputs

| File in `results/` | Contents |
| --- | --- |
| `report.md` | Methods, assumptions, metrics, parameter intervals, CV and warnings |
| `processed_observations.csv` | Recomputed quantities, provenance, predictions and residuals |
| `batch_statistics.csv` | Mean force, mean dH, sample SD and CV by target load |
| `model_parameters.csv` | Coefficients, bootstrap interval endpoints and bound flags |
| `model_metrics.csv` | Training RMSE/MAE/R², held-out-load errors and design condition number |
| `held_out_load_predictions.csv` | Held-out force and displacement predictions for each observation |
| `bootstrap_parameters.csv` | Parameter values and units for all bootstrap samples; alpha is dimensionless |
| `run_metadata.json` | Input SHA-256, settings, package versions and validation notes |
| `force_compression_neo_hookean.png`, `force_compression_mooney_rivlin.png` | Separate fits with training R² |
| `force_compression_yeoh.png` | Individual data and the Yeoh fit |
| `force_compression_ogden.png` | Individual data and the one-term Ogden fit |
| `residuals_neo_hookean.png`, `residuals_mooney_rivlin.png` | Separate force and displacement residuals |
| `residuals_yeoh.png`, `residuals_ogden.png` | Separate residual plots for the new models |
| `repeatability.png` | Mean ± sample SD, individual repeats and CV against 10% |
| `stress_stretch_neo_hookean.png`, `stress_stretch_mooney_rivlin.png`, `stress_stretch_yeoh.png`, `stress_stretch_ogden.png` | Stress plots; only with `--area-mm2` |

Outputs are overwritten on rerun; use `--output` to retain separate analyses.
No PDFs are generated. Obsolete PDFs with these analysis output names are removed
from the chosen output folder on rerun; unrelated files are preserved.
Stress plots from a previous area-enabled run are removed if rerunning in the
same output folder without area, to avoid stale results. The report labels the
data provenance and the force-fitting objective.
