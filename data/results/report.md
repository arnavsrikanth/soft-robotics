# Mesh model comparison

Input: `data.csv`. Provenance: **simulated**. 30 observations; 6 loading conditions.

Simulated results demonstrate the workflow; they do not establish experimental repeatability, material properties, or model validity.

Unloaded height: 43 mm. Reference area not supplied: only area-scaled coefficients (N) are identifiable.

Ogden (one term) has the lowest held-out-load force RMSE under the chosen bounds; inspect residuals and parameter uncertainty before choosing a model.

## Method

Force = gram reading × 0.001 × 9.81; dH = H0 − h; stretch λ = h/H0. Positive values denote compression. Nominal stress, when area is known, is F/A0 (N/mm² = MPa).

Neo-Hookean: F = (A0 μ)(λ⁻² − λ). Mooney–Rivlin: F = 2(A0 C10 + A0 C01/λ)(λ⁻² − λ).

All models minimize unweighted squared force residuals. Neo-Hookean and Mooney–Rivlin use nonnegative least squares. These conservative coefficient bounds are a modeling choice, not a general stability theorem. The models assume isotropic incompressibility and free lateral expansion; porous mesh geometry and platen friction can violate these assumptions. Fitted parameters describe the effective structure.

Yeoh: q = λ² + 2/λ − 3; F = 2A0(λ⁻²−λ)(C10 + 2C20 q + 3C30 q²). C10 is nonnegative; C20 and C30 may be signed. Ogden (one term, Abaqus convention): F = 2(A0 μ)/α [λ^(−α/2−1) − λ^(α−1)]. μ is nonnegative; α is searched over [−20,20], including its continuous zero limit. An 81-point exponent scan identifies local basins, each refined by bounded nonlinear scalar optimization; amplitude is solved exactly at each exponent. Bootstrap intervals and Jacobian condition numbers indicate sensitivity, but do not prove uniqueness.

Force positivity and incremental stiffness are checked between zero and maximum observed compression. These are diagnostics, not a full material stability test. Displacement inversion follows the first branch from zero compression, searching λ in [0.005,1]; unavailable roots are marked missing and counted. Missing roots make the corresponding displacement RMSE unavailable rather than silently dropping observations.

Load-controlled tests primarily vary in displacement. Displacement residuals are therefore also reported by inverting each fitted force model at the actual applied force. The fitting objective still treats measured stretch as exact; force fitting is not an errors-in-variables estimate.

Parameter intervals: 500 stratified bootstrap resamples, sampling five repeats (or the observed count) within each load; seed 673. These percentile intervals are conditional on the measured load levels and error assumptions. Simulated intervals are illustrative. If repeats share a specimen/cycle, independence is unverified; use specimen/cycle resampling when those IDs are available. Nonnegative bounds truncate bootstrap intervals; a zero-width interval at zero is not evidence that the physical coefficient is known exactly.

Validation holds out all observations at one target load and refits on the remaining loads. The lowest/highest held-out loads test extrapolation. Mooney–Rivlin has an extra fitted parameter; judge it using held-out-load errors, residuals and boundary behavior, not training error alone.

## Fit results

| metric | neo_hookean | mooney_rivlin | yeoh | ogden |
| --- | --- | --- | --- | --- |
| fitted_parameters | 1 | 2 | 3 | 2 |
| active_parameters | 1 | 1 | 3 | 2 |
| positive_force_in_fitted_range | True | True | True | True |
| monotone_force_in_fitted_range | True | True | True | True |
| unavailable_displacement_predictions | 0 | 0 | 0 | 0 |
| unavailable_held_out_displacements | 0 | 0 | 5 | 0 |
| force_rmse_N | 6.4163 | 6.4163 | 2.7779 | 6.0735 |
| force_mae_N | 5.8795 | 5.8795 | 1.7563 | 5.606 |
| force_R_squared | 0.86127 | 0.86127 | 0.974 | 0.8757 |
| dH_rmse_mm | 2.5486 | 2.5486 | 0.90255 | 2.4051 |
| held_out_load_force_rmse_N | 7.6188 | 7.6188 | 9.3039 | 7.0987 |
| held_out_load_dH_rmse_mm | 2.6701 | 2.6701 | Unavailable | 2.5214 |
| design_or_jacobian_condition_number | 1 | 18.205 | 58.09 | 19.798 |

## Parameters

| model | parameter | estimate | units | bootstrap_2_5_percent | bootstrap_97_5_percent | at_lower_bound | at_search_bound |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neo_hookean | A0_mu | 12.834 | N | 11.972 | 14.085 | False | False |
| mooney_rivlin | A0_C10 | 6.417 | N | 5.9862 | 7.0425 | False | False |
| mooney_rivlin | A0_C01 | 0 | N | 0 | 0 | True | False |
| yeoh | A0_C10 | 10.256 | N | 9.7306 | 10.836 | False | False |
| yeoh | A0_C20 | -1.7407 | N | -2.6139 | -1.1356 | False | False |
| yeoh | A0_C30 | 0.183 | N | 0.015511 | 0.44783 | False | False |
| ogden | A0_mu | 12.583 | N | 11.791 | 13.789 | False | False |
| ogden | alpha | 1.1439 | dimensionless | 1.098 | 1.2682 | False | False |

## Batch statistics

| Target load (g) | n | mean_force_N | mean_dH_mm | sd_dH_mm | cv_dH | cv_dH_percent | cv_below_10_percent | provenance |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1000 | 5 | 9.81 | 5.97 | 0.2501 | 0.041893 | 4.1893 | True | simulated |
| 1500 | 5 | 14.715 | 8.426 | 0.43821 | 0.052007 | 5.2007 | True | simulated |
| 2000 | 5 | 19.62 | 10.64 | 0.5213 | 0.048994 | 4.8994 | True | simulated |
| 3000 | 5 | 29.43 | 14.982 | 0.65025 | 0.043402 | 4.3402 | True | simulated |
| 4500 | 5 | 44.145 | 21.416 | 1.0511 | 0.049078 | 4.9078 | True | simulated |
| 6000 | 5 | 58.86 | 24.174 | 1.2955 | 0.05359 | 5.359 | True | simulated |

## Validation notes

- Ignored empty unnamed CSV column(s).
- CSV lacks provenance labels; all rows explicitly treated as simulated for this run.
- No unloaded observation: H0 and the force zero cannot be independently checked.
- Missing footprint area: stress/material coefficients unavailable; force comparison remains valid as a structural fit.
- mooney_rivlin: A0_C01 reached the zero lower bound. The data do not support that additional nonnegative term under this objective.
- yeoh: some displacement inversions are unavailable; see counts in model_metrics.csv.
- K is secant structural stiffness F/dH, not a material modulus or tangent stiffness.
- No specimen/cycle/time/loading-direction metadata: hysteresis, creep, recovery and independence of repeats cannot be assessed from this CSV.

Formulation reference: [Abaqus hyperelastic material documentation](https://docs.software.vt.edu/abaqusv2025/English/SIMACAEMATRefMap/simamat-c-hyperelastic.htm).

See run_metadata.json for input hash, settings, package versions and reproducibility information.
