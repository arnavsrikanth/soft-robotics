"""Compare incompressible uniaxial mesh models; compression is positive.

Force fits identify A0*mu or A0*Cij. An area is required to infer stress
coefficients. These are effective structure parameters, not polymer properties.
"""
from __future__ import annotations

import argparse
import io
import hashlib
import json
import platform
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy
from scipy.optimize import brentq, nnls, lsq_linear, minimize_scalar

MODELS = {"neo_hookean": ["A0_mu"], "mooney_rivlin": ["A0_C10", "A0_C01"],
          "yeoh": ["A0_C10", "A0_C20", "A0_C30"], "ogden": ["A0_mu", "alpha"]}
REQUIRED = ["Target load (g)", "Repeat", "Force readout (g)", "dH (mm)", "h (mm)"]
SOURCE = "https://docs.software.vt.edu/abaqusv2025/English/SIMACAEMATRefMap/simamat-c-hyperelastic.htm"
COLORS = {"neo_hookean": "#2563eb", "mooney_rivlin": "#dc2626"}
LABELS = {"neo_hookean": "Neo-Hookean", "mooney_rivlin": "Mooney–Rivlin"}
COLORS.update(yeoh="#059669", ogden="#9333ea")
LABELS.update(yeoh="Yeoh", ogden="Ogden (one term)")


def design(stretch, model):
    """Positive compressive nominal-force basis, linear in coefficients."""
    stretch = np.asarray(stretch, dtype=float)
    g = stretch ** -2 - stretch
    if model == "neo_hookean":
        return g[:, None]
    if model == "mooney_rivlin":
        return np.column_stack((2*g, 2*g/stretch))
    if model == "yeoh":
        q = stretch**2 + 2/stretch - 3
        return np.column_stack((2*g, 4*g*q, 6*g*q*q))
    raise ValueError(f"No linear coefficient matrix for {model}.")


def ogden_basis(stretch, alpha):
    """Abaqus one-term convention, including the removable alpha=0 limit."""
    log_lam = np.log(np.asarray(stretch, dtype=float))
    if abs(alpha) < 1e-7:
        return -3*log_lam*np.exp(-log_lam)
    return 2*np.exp(-log_lam)*(np.expm1(-alpha*log_lam/2)-np.expm1(alpha*log_lam))/alpha


def predict_force(stretch, parameters, model):
    if model == "ogden":
        return parameters[0]*ogden_basis(stretch, parameters[1])
    return design(stretch, model) @ parameters


def fit(stretch, force, model):
    if model == "ogden":
        # Variable projection: solve the positive amplitude exactly at each alpha,
        # search multiple alpha basins, then refine every sampled local minimum.
        force = np.asarray(force)
        def projected(alpha):
            basis = ogden_basis(stretch, alpha)
            amplitude = max(0., float(basis@force/(basis@basis)))
            return float(np.sum((amplitude*basis-force)**2)), amplitude
        grid = np.linspace(-20, 20, 81)
        errors = [projected(a)[0] for a in grid]
        candidates = [(-20., errors[0]), (20., errors[-1])]
        for i in range(1, len(grid)-1):
            if errors[i] <= errors[i-1] and errors[i] <= errors[i+1]:
                result = minimize_scalar(lambda a: projected(a)[0],
                                         bounds=(grid[i-1], grid[i+1]), method="bounded",
                                         options={"xatol": 1e-9})
                if not result.success:
                    raise RuntimeError("Ogden exponent optimization did not converge.")
                candidates.append((result.x, result.fun))
        alpha, _ = min(candidates, key=lambda item: item[1])
        return np.array([projected(alpha)[1], alpha])
    if model == "yeoh":
        result = lsq_linear(design(stretch, model), force,
                            bounds=([0, -np.inf, -np.inf], [np.inf]*3), tol=1e-12)
        if not result.success:
            raise RuntimeError("Yeoh coefficient optimization did not converge.")
        return result.x
    return nnls(design(stretch, model), force)[0]


def predict_displacement(force, parameters, model, height):
    if parameters[0] <= 0:
        raise ValueError("Cannot invert a zero-stiffness model.")
    def invert(f):
        if f == 0:
            return 0.0
        # Follow the first branch from the unloaded configuration. A polynomial
        # may turn over; unavailable roots remain explicit rather than fabricated.
        grid = np.linspace(1., .005, 1000)
        values = predict_force(grid, parameters, model)-f
        crossings = np.flatnonzero(values[:-1]*values[1:] <= 0)
        if not len(crossings):
            return np.nan
        i = crossings[0]
        lam = brentq(lambda x: float(predict_force([x], parameters, model)[0])-f,
                     grid[i+1], grid[i], xtol=1e-12)
        return height*(1-lam)
    return np.array([invert(f) for f in force])


def load_data(path, height, provenance):
    df = pd.read_csv(path)
    df.columns = df.columns.str.strip()
    issues = []
    unnamed = [c for c in df if c.startswith("Unnamed:")]
    for c in unnamed:
        if df[c].notna().any():
            raise ValueError(f"Unnamed column {c} contains data; name it before analysis.")
    if unnamed:
        df = df.drop(columns=unnamed)
        issues.append("Ignored empty unnamed CSV column(s).")
    if not set(REQUIRED).issubset(df.columns):
        raise ValueError(f"Missing required columns: {sorted(set(REQUIRED)-set(df.columns))}")
    if df.empty:
        raise ValueError("CSV contains no observations.")
    for c in REQUIRED:
        df[c] = pd.to_numeric(df[c], errors="raise")
        if not np.isfinite(df[c]).all():
            raise ValueError(f"Missing/nonfinite numeric value in {c}.")
    if df.duplicated(["Target load (g)", "Repeat"]).any():
        raise ValueError("Duplicate target-load/repeat IDs; add specimen/cycle IDs before combining tests.")
    if (df["Repeat"] < 1).any() or (df["Repeat"] % 1 != 0).any():
        raise ValueError("Repeat IDs must be positive integers.")
    for c in ["Target load (g)", "Force readout (g)"]:
        if (df[c] < 0).any():
            raise ValueError(f"Negative compression load in {c}.")
    if (df["h (mm)"] <= 0).any() or (df["dH (mm)"] < 0).any() or (df["h (mm)"] > height).any():
        raise ValueError("Require 0 < h <= H0 and 0 <= dH < H0.")
    if not np.allclose(df["h (mm)"]+df["dH (mm)"], height, atol=0.011, rtol=0):
        raise ValueError("Height and dH do not sum to the supplied unloaded height (0.011 mm tolerance).")
    df["force_N"] = df["Force readout (g)"]*0.00981
    df["displacement_mm"] = height-df["h (mm)"]
    df["stretch"] = df["h (mm)"]/height
    df["compression_strain"] = 1-df["stretch"]
    df["secant_stiffness_N_per_mm"] = np.divide(
        df["force_N"], df["displacement_mm"],
        out=np.full(len(df), np.nan), where=df["displacement_mm"].to_numpy() > 0)
    for supplied, computed, tolerance in [("Force (N)", "force_N", .0051),
                                          ("K (N/mm)", "secant_stiffness_N_per_mm", .0051)]:
        if supplied in df:
            v = pd.to_numeric(df[supplied], errors="coerce").to_numpy()
            if np.any(~np.isfinite(v)) or np.any(np.abs(v-df[computed]) > tolerance):
                issues.append(f"Supplied {supplied} has missing/inconsistent values; calculations use recomputed values.")
    if "Data type" in df:
        kinds = df["Data type"].fillna("").str.lower().str.strip()
        if not (kinds == provenance).all():
            raise ValueError("Data type labels disagree with --provenance; analyze each provenance separately.")
    else:
        issues.append(f"CSV lacks provenance labels; all rows explicitly treated as {provenance} for this run.")
    df["provenance"] = provenance
    counts = df.groupby("Target load (g)").size()
    if not (counts == 5).all():
        issues.append("Some loading conditions do not contain five repeats.")
    if (counts < 2).any():
        issues.append("Sample SD/CV unavailable for groups with fewer than two observations.")
    if not (df["Force readout (g)"] == 0).any():
        issues.append("No unloaded observation: H0 and the force zero cannot be independently checked.")
    if df["Target load (g)"].nunique() < 3:
        raise ValueError("Need at least three distinct load levels for grouped validation.")
    if np.linalg.matrix_rank(design(df["stretch"], "mooney_rivlin")) < 2:
        raise ValueError("Insufficient distinct deformations to identify both Mooney–Rivlin coefficients.")
    return df.sort_values(["Target load (g)", "Repeat"]).reset_index(drop=True), issues


def batches(df):
    groups = df.groupby("Target load (g)", sort=True)
    result = groups.agg(n=("displacement_mm", "size"), mean_force_N=("force_N", "mean"),
                        mean_dH_mm=("displacement_mm", "mean"), sd_dH_mm=("displacement_mm", "std"))
    result["cv_dH"] = result.sd_dH_mm/result.mean_dH_mm.replace(0, np.nan)
    result["cv_dH_percent"] = 100*result.cv_dH
    result["cv_below_10_percent"] = result.cv_dH.map(lambda x: bool(x < .1) if np.isfinite(x) else None)
    result["provenance"] = df.provenance.iloc[0]
    return result.reset_index()


def analyze(df, args):
    rng = np.random.default_rng(args.seed)
    groups = [g.index.to_numpy() for _, g in df.groupby("Target load (g)")]
    samples = [np.concatenate([rng.choice(g, len(g), replace=True) for g in groups])
               for _ in range(args.bootstrap)]
    lam, force = df.stretch.to_numpy(), df.force_N.to_numpy()
    fitted, parameters, metrics, bootrows, cvrows = {}, [], [], [], []
    for model, names in MODELS.items():
        coefficients = fit(lam, force, model)
        fitted[model] = coefficients
        predicted = predict_force(lam, coefficients, model)
        disp = predict_displacement(force, coefficients, model, args.height_mm)
        residual = force-predicted
        df[f"{model}_predicted_force_N"] = predicted
        df[f"{model}_force_residual_N"] = residual
        df[f"{model}_predicted_dH_mm"] = disp
        df[f"{model}_dH_residual_mm"] = df.displacement_mm-disp
        boot = np.array([fit(lam[ix], force[ix], model) for ix in samples])
        for j, name in enumerate(names):
            low, high = np.quantile(boot[:, j], [.025, .975])
            at_bound = (abs(coefficients[j]) < 1e-8 if name not in ("A0_C20", "A0_C30", "alpha")
                        else abs(coefficients[j]) >= 20-1e-5 if name == "alpha" else False)
            row = dict(model=model, parameter=name, estimate=coefficients[j], units="dimensionless" if name == "alpha" else "N",
                       bootstrap_2_5_percent=low, bootstrap_97_5_percent=high,
                       at_lower_bound=bool(at_bound and name != "alpha"), at_search_bound=bool(at_bound and name == "alpha"))
            parameters.append(row)
            if args.area_mm2 is not None and name != "alpha":
                parameters.append(dict(row, parameter=name.removeprefix("A0_"), units="MPa (N/mm^2)",
                                       estimate=coefficients[j]/args.area_mm2,
                                       bootstrap_2_5_percent=low/args.area_mm2,
                                       bootstrap_97_5_percent=high/args.area_mm2))
        for b, sample in enumerate(boot):
            bootrows.extend(dict(model=model, sample=b, parameter=name, value=value,
                                 units="dimensionless" if name == "alpha" else "N")
                            for name, value in zip(names, sample))
        for target in np.unique(df["Target load (g)"]):
            test = (df["Target load (g)"] == target).to_numpy()
            p = fit(lam[~test], force[~test], model)
            f_pred = predict_force(lam[test], p, model)
            d_pred = predict_displacement(force[test], p, model, args.height_mm)
            for ix, fp, dp in zip(np.flatnonzero(test), f_pred, d_pred):
                cvrows.append(dict(model=model, held_out_load_g=target, repeat=df.loc[ix, "Repeat"],
                                   measured_force_N=force[ix], predicted_force_N=fp,
                                   force_residual_N=force[ix]-fp,
                                   measured_dH_mm=df.loc[ix, "displacement_mm"], predicted_dH_mm=dp,
                                   dH_residual_mm=df.loc[ix, "displacement_mm"]-dp))
        heldout = [r for r in cvrows if r["model"] == model]
        scan_lam = np.linspace(1, lam.min(), 500)
        scan_force = predict_force(scan_lam, coefficients, model)
        if model == "ogden":
            step = 1e-5
            jacobian = np.column_stack((ogden_basis(lam, coefficients[1]),
                coefficients[0]*(ogden_basis(lam, coefficients[1]+step)-ogden_basis(lam, coefficients[1]-step))/(2*step)))
        else:
            jacobian = design(lam, model)
        metrics.append(dict(model=model, fitted_parameters=len(names),
                            active_parameters=int(np.sum(np.abs(coefficients) > 1e-8)),
                            positive_force_in_fitted_range=bool(np.all(scan_force >= -1e-8)),
                            monotone_force_in_fitted_range=bool(np.all(np.diff(scan_force) >= -1e-8)),
                            unavailable_displacement_predictions=int(np.sum(~np.isfinite(disp))),
                            unavailable_held_out_displacements=sum(not np.isfinite(r["dH_residual_mm"]) for r in heldout),
                            force_rmse_N=float(np.sqrt(np.mean(residual**2))),
                            force_mae_N=float(np.mean(np.abs(residual))),
                            force_R_squared=float(1-np.sum(residual**2)/np.sum((force-force.mean())**2)),
                            dH_rmse_mm=float(np.sqrt(np.mean((df.displacement_mm-disp)**2))),
                            held_out_load_force_rmse_N=float(np.sqrt(np.mean([r["force_residual_N"]**2 for r in heldout]))),
                            held_out_load_dH_rmse_mm=float(np.sqrt(np.mean([r["dH_residual_mm"]**2 for r in heldout]))),
                            design_or_jacobian_condition_number=float(np.linalg.cond(jacobian))))
    return fitted, pd.DataFrame(parameters), pd.DataFrame(metrics), pd.DataFrame(bootrows), pd.DataFrame(cvrows)


def save_plots(df, summary, fitted, args):
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.alpha": .18, "figure.dpi": 120})
    def save(fig, name):
        fig.suptitle("Effective mesh response", fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, .95))
        image = io.BytesIO()
        fig.savefig(image, format="png", dpi=180, bbox_inches="tight")
        (args.output/f"{name}.png").write_bytes(image.getvalue())
        plt.close(fig)
    max_d = float(df.displacement_mm.max())
    d = np.linspace(0, max_d, 300)
    lam = 1-d/args.height_mm
    for model in MODELS:
        fig, ax = plt.subplots(figsize=(7.5, 5))
        ax.scatter(df.displacement_mm, df.force_N, c="#475569", alpha=.7, s=25, label="Individual observations")
        ax.plot(d, predict_force(lam, fitted[model], model), color=COLORS[model], label=LABELS[model], linewidth=2)
        ax.set(xlabel="Compression displacement dH (mm)", ylabel="Compressive force (N)",
               title=f"{LABELS[model]} force–compression fit")
        residual = df.force_N.to_numpy()-predict_force(df.stretch, fitted[model], model)
        total = np.sum((df.force_N-df.force_N.mean())**2)
        r_squared = 1-np.sum(residual**2)/total if total > 0 else np.nan
        ax.text(.04, .76, f"Training $R^2$ = {r_squared:.4f}", transform=ax.transAxes,
                bbox=dict(facecolor="white", edgecolor="#cbd5e1", alpha=.9))
        ax.legend(loc="upper left")
        save(fig, f"force_compression_{model}")
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
        axes[0].scatter(df.compression_strain, df[f"{model}_force_residual_N"], color=COLORS[model])
        axes[1].scatter(df.force_N, df[f"{model}_dH_residual_mm"], color=COLORS[model])
        axes[0].set(xlabel="Compression strain dH/H0", ylabel="Observed − predicted force (N)", title=f"{LABELS[model]} force residuals")
        axes[1].set(xlabel="Applied force (N)", ylabel="Observed − predicted dH (mm)", title="Displacement residuals")
        for ax in axes:
            ax.axhline(0, color="#64748b", linewidth=1)
        save(fig, f"residuals_{model}")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    axes[0].scatter(df["Target load (g)"], df.displacement_mm, s=20, color="#94a3b8", label="Individual repeats")
    axes[0].errorbar(summary["Target load (g)"], summary.mean_dH_mm, yerr=summary.sd_dH_mm,
                     fmt="o-", capsize=4, color="#2563eb", label="Mean ± sample SD")
    axes[0].set(xlabel="Target force readout (g)", ylabel="dH (mm)", title="Five repeats at each loading condition")
    axes[0].legend()
    axes[1].plot(summary["Target load (g)"], summary.cv_dH_percent, "o-", color="#2563eb")
    axes[1].axhline(10, color="#64748b", linestyle="--", label="10% limit")
    axes[1].set(xlabel="Target force readout (g)", ylabel="Sample CV of dH (%)", title="Repeatability", ylim=(0, max(11, summary.cv_dH_percent.max()*1.15)))
    axes[1].legend()
    save(fig, "repeatability")
    if args.area_mm2 is not None:
        for suffix, models in [("_"+model, (model,)) for model in MODELS]:
            fig, ax = plt.subplots(figsize=(7.5, 5))
            ax.scatter(df.stretch, df.nominal_compressive_stress_MPa, c="#475569", s=25, label="Observations")
            for model in models:
                ax.plot(lam, predict_force(lam, fitted[model], model)/args.area_mm2, color=COLORS[model], label=LABELS[model],
                        linestyle="-" if model != "mooney_rivlin" else "--")
            ax.set(xlabel="Axial stretch h/H0", ylabel="Nominal compressive stress (MPa)", title="Stress–stretch comparison")
            ax.legend()
            save(fig, "stress_stretch"+suffix)


def markdown_table(table):
    def display(value):
        if isinstance(value, (float, np.floating)):
            return f"{value:.5g}" if np.isfinite(value) else "Unavailable"
        return str(value).replace("|", "\\|")
    rows = [list(table.columns)] + table.to_numpy().tolist()
    lines = ["| " + " | ".join(map(display, row)) + " |" for row in rows]
    lines.insert(1, "| " + " | ".join(["---"]*len(table.columns)) + " |")
    return "\n".join(lines)


def write_report(args, df, summary, parameters, metrics, issues):
    compact_metrics = metrics.set_index("model").T.rename_axis("metric").reset_index()
    metric = metrics.set_index("model")
    winner = metric.held_out_load_force_rmse_N.idxmin()
    comparison = f"{LABELS[winner]} has the lowest held-out-load force RMSE under the chosen bounds; inspect residuals and parameter uncertainty before choosing a model."
    text = ["# Mesh model comparison", "",
            f"Input: `{args.csv.name}`. Provenance: **{args.provenance}**. "
            f"{len(df)} observations; {len(summary)} loading conditions.", "",
            "Simulated results demonstrate the workflow; they do not establish experimental "
            "repeatability, material properties, or model validity." if args.provenance == "simulated" else
            "Experimental provenance was supplied by the caller; it has not been independently verified.", "",
            f"Unloaded height: {args.height_mm:g} mm. " +
            (f"Reference footprint area: {args.area_mm2:g} mm²." if args.area_mm2 else
             "Reference area not supplied: only area-scaled coefficients (N) are identifiable."), "",
            comparison, "", "## Method", "",
            "Force = gram reading × 0.001 × 9.81; dH = H0 − h; stretch λ = h/H0. "
            "Positive values denote compression. Nominal stress, when area is known, is F/A0 (N/mm² = MPa).", "",
            "Neo-Hookean: F = (A0 μ)(λ⁻² − λ). "
            "Mooney–Rivlin: F = 2(A0 C10 + A0 C01/λ)(λ⁻² − λ).", "",
            "All models minimize unweighted squared force residuals. Neo-Hookean and Mooney–Rivlin use nonnegative least squares. "
            "These conservative coefficient bounds are a modeling choice, not a general stability theorem. "
            "The models assume isotropic incompressibility and free lateral expansion; porous mesh geometry "
            "and platen friction can violate these assumptions. Fitted parameters describe the effective structure.", "",
            "Yeoh: q = λ² + 2/λ − 3; F = 2A0(λ⁻²−λ)(C10 + 2C20 q + 3C30 q²). "
            "C10 is nonnegative; C20 and C30 may be signed. Ogden (one term, Abaqus convention): "
            "F = 2(A0 μ)/α [λ^(−α/2−1) − λ^(α−1)]. μ is nonnegative; α is searched over [−20,20], "
            "including its continuous zero limit. An 81-point exponent scan identifies local basins, each "
            "refined by bounded nonlinear scalar optimization; amplitude is solved exactly at each exponent. "
            "Bootstrap intervals and Jacobian condition numbers indicate sensitivity, but do not prove uniqueness.", "",
            "Force positivity and incremental stiffness are checked between zero and maximum observed compression. "
            "These are diagnostics, not a full material stability test. Displacement inversion follows the first "
            "branch from zero compression, searching λ in [0.005,1]; unavailable roots are marked missing and counted. "
            "Missing roots make the corresponding displacement RMSE unavailable rather than silently dropping observations.", "",
            "Load-controlled tests primarily vary in displacement. Displacement residuals are therefore also "
            "reported by inverting each fitted force model at the actual applied force. The fitting objective "
            "still treats measured stretch as exact; force fitting is not an errors-in-variables estimate.", "",
            f"Parameter intervals: {args.bootstrap} stratified bootstrap resamples, sampling five repeats "
            f"(or the observed count) within each load; seed {args.seed}. These percentile intervals are "
            "conditional on the measured load levels and error assumptions. Simulated intervals are illustrative. "
            "If repeats share a specimen/cycle, independence is unverified; use specimen/cycle resampling "
            "when those IDs are available. Nonnegative bounds truncate bootstrap intervals; a zero-width "
            "interval at zero is not evidence that the physical coefficient is known exactly.", "",
            "Validation holds out all observations at one target load and refits on the remaining loads. "
            "The lowest/highest held-out loads test extrapolation. Mooney–Rivlin has an extra fitted parameter; "
            "judge it using held-out-load errors, residuals and boundary behavior, not training error alone.", "",
            "## Fit results", "", markdown_table(compact_metrics), "",
            "## Parameters", "", markdown_table(parameters), "",
            "## Batch statistics", "", markdown_table(summary), "",
            "## Validation notes", ""]
    text += [f"- {issue}" for issue in issues]
    bound = parameters[(parameters.units == "N") & parameters.at_lower_bound]
    for _, row in bound.iterrows():
        text.append(f"- {row['model']}: {row['parameter']} reached the zero lower bound. "
                    "The data do not support that additional nonnegative term under this objective.")
    for _, row in parameters[parameters.at_search_bound].iterrows():
        text.append(f"- {row['model']}: {row['parameter']} reached the exponent search boundary; its estimate is bound-sensitive.")
    for _, row in metrics.iterrows():
        if not row.monotone_force_in_fitted_range or not row.positive_force_in_fitted_range:
            text.append(f"- {row['model']}: force positivity or monotonicity check failed in the fitted range; review model admissibility.")
        if row.unavailable_displacement_predictions or row.unavailable_held_out_displacements:
            text.append(f"- {row['model']}: some displacement inversions are unavailable; see counts in model_metrics.csv.")
    text += ["- K is secant structural stiffness F/dH, not a material modulus or tangent stiffness.",
             "- No specimen/cycle/time/loading-direction metadata: hysteresis, creep, recovery and "
             "independence of repeats cannot be assessed from this CSV.", "",
             f"Formulation reference: [Abaqus hyperelastic material documentation]({SOURCE}).", "",
             "See run_metadata.json for input hash, settings, package versions and reproducibility information.", ""]
    (args.output/"report.md").write_text("\n".join(text), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", type=Path, default=Path(__file__).with_name("data.csv"))
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--height-mm", type=float, default=43.0)
    parser.add_argument("--area-mm2", type=float, help="Unloaded footprint area in mm²; enables stress and material-coefficient reporting.")
    parser.add_argument("--provenance", choices=["simulated", "experimental"], default="simulated",
                        help="Current data.csv is simulated. Set explicitly when replacing it with experimental data.")
    parser.add_argument("--bootstrap", type=int, default=500)
    parser.add_argument("--seed", type=int, default=673)
    args = parser.parse_args(argv)
    if not np.isfinite(args.height_mm) or args.height_mm <= 0:
        parser.error("--height-mm must be finite and positive")
    if args.area_mm2 is not None and (not np.isfinite(args.area_mm2) or args.area_mm2 <= 0):
        parser.error("--area-mm2 must be finite and positive")
    if args.bootstrap < 20:
        parser.error("--bootstrap must be at least 20")
    try:
        df, issues = load_data(args.csv, args.height_mm, args.provenance)
        if args.area_mm2 is None:
            issues.append("Missing footprint area: stress/material coefficients unavailable; force comparison remains valid as a structural fit.")
        else:
            df["nominal_compressive_stress_MPa"] = df.force_N/args.area_mm2
        summary = batches(df)
        fitted, parameters, metrics, boot, cv = analyze(df, args)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(2, f"Analysis failed: {error}\n")
    args.output.mkdir(parents=True, exist_ok=True)
    for name in ("force_compression", "residuals", "repeatability", "stress_stretch",
                 "force_compression_yeoh", "force_compression_ogden", "residuals_yeoh", "residuals_ogden",
                 "stress_stretch_yeoh", "stress_stretch_ogden"):
        # Remove only obsolete PDFs produced by this analysis, not arbitrary files.
        (args.output/f"{name}.pdf").unlink(missing_ok=True)
    for name in ("force_compression", "residuals", "stress_stretch"):
        (args.output/f"{name}.png").unlink(missing_ok=True)
    # Prevent a previous area-enabled run from leaving misleading stress plots.
    if args.area_mm2 is None:
        for suffix in ("", *["_"+model for model in MODELS]):
            (args.output/f"stress_stretch{suffix}.png").unlink(missing_ok=True)
    for name, table in [("processed_observations", df), ("batch_statistics", summary),
                        ("model_parameters", parameters), ("model_metrics", metrics),
                        ("bootstrap_parameters", boot), ("held_out_load_predictions", cv)]:
        table.to_csv(args.output/f"{name}.csv", index=False, float_format="%.10g")
    metadata = dict(input_path=str(args.csv.resolve()), input_sha256=hashlib.sha256(args.csv.read_bytes()).hexdigest(),
                    height_mm=args.height_mm, area_mm2=args.area_mm2, provenance=args.provenance,
                    objective="unweighted force least squares; model-specific coefficient bounds",
                    ogden_alpha_search=[-20, 20], yeoh_signed_coefficients=["C20", "C30"],
                    bootstrap_samples=args.bootstrap, seed=args.seed, validation="leave-one-target-load-out",
                    versions=dict(python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                                  scipy=scipy.__version__, matplotlib=matplotlib.__version__), issues=issues)
    (args.output/"run_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    write_report(args, df, summary, parameters, metrics, issues)
    save_plots(df, summary, fitted, args)
    print(metrics.to_string(index=False))
    print(f"\nSaved tables, report and PNG plots to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
