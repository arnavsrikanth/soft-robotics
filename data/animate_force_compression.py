"""Animate saved model fits without refitting or editing the PNG analysis script."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, FFMpegWriter
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd

from compare_models import MODELS, LABELS, COLORS, predict_force


@dataclass(frozen=True)
class Timing:
    axes: float = 1.5
    points: float = 2.5
    curve: float = 5.0
    hold: float = 3.0

    @property
    def duration(self):
        return self.axes+self.points+self.curve+self.hold

    def progress(self, seconds):
        """Independent phase fractions make updates deterministic and seekable."""
        clip = lambda x: float(np.clip(x, 0, 1))
        return (clip(seconds/self.axes), clip((seconds-self.axes)/self.points),
                clip((seconds-self.axes-self.points)/self.curve))


def load_results(folder):
    """Require saved outputs that still match their source and fitted equations."""
    folder = Path(folder)
    try:
        meta = json.loads((folder/"run_metadata.json").read_text(encoding="utf-8"))
        source = Path(meta["input_path"])
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != meta["input_sha256"]:
            raise ValueError("Source CSV is missing or has changed since the model fit.")
        height = float(meta["height_mm"])
        if not np.isfinite(height) or height <= 0:
            raise ValueError("Invalid unloaded height in metadata.")
        df = pd.read_csv(folder/"processed_observations.csv")
        params = pd.read_csv(folder/"model_parameters.csv")
        metrics = pd.read_csv(folder/"model_metrics.csv")
        raw = pd.read_csv(source).sort_values(["Target load (g)", "Repeat"])
        df = df.sort_values(["Target load (g)", "Repeat"]).reset_index(drop=True)
        for name in ("Target load (g)", "Repeat", "Force readout (g)", "h (mm)"):
            if len(raw) != len(df) or not np.allclose(raw[name], df[name], rtol=0, atol=1e-8):
                raise ValueError("Processed observations do not match the source CSV.")
        if len(df) < 2 or not np.isfinite(df[["force_N", "displacement_mm", "stretch"]]).all().all():
            raise ValueError("Observations are empty or contain nonfinite data.")
        for actual, expected in [(df.force_N, df["Force readout (g)"]*.00981),
                                 (df.displacement_mm, height-df["h (mm)"]),
                                 (df.stretch, df["h (mm)"]/height)]:
            if not np.allclose(actual, expected, rtol=1e-8, atol=1e-8):
                raise ValueError("Processed force or geometry does not match source measurements.")
        if (df.stretch <= 0).any() or (df.stretch > 1).any() or df.displacement_mm.max() <= 0:
            raise ValueError("Require nonzero compression with 0 < stretch <= 1.")
        fitted, r_squared = {}, {}
        for model, names in MODELS.items():
            selected = params[params.model == model]
            values = []
            for name in names:
                row = selected[selected.parameter == name]
                units = "dimensionless" if name == "alpha" else "N"
                if len(row) != 1 or row.units.iloc[0] != units:
                    raise ValueError(f"Missing, duplicate, or incorrectly scaled coefficient: {model}/{name}.")
                values.append(float(row.estimate.iloc[0]))
            fitted[model] = np.array(values)
            if not np.isfinite(values).all():
                raise ValueError(f"Nonfinite coefficients for {model}.")
            predicted = predict_force(df.stretch, fitted[model], model)
            if not np.allclose(predicted, df[f"{model}_predicted_force_N"], rtol=1e-7, atol=1e-7):
                raise ValueError(f"Saved predictions and coefficients disagree for {model}.")
            total = float(np.sum((df.force_N-df.force_N.mean())**2))
            if total <= 0:
                raise ValueError("R² is undefined for constant force observations.")
            score = 1-float(np.sum((df.force_N-predicted)**2))/total
            metric = metrics[metrics.model == model]
            if len(metric) != 1 or not np.isclose(score, metric.force_R_squared.iloc[0], rtol=1e-7, atol=1e-7):
                raise ValueError(f"Saved R² disagrees with coefficients for {model}.")
            r_squared[model] = score
        return df, fitted, r_squared, meta
    except (OSError, KeyError, ValueError, TypeError) as error:
        raise ValueError(f"Cannot animate saved results: {error} Rerun compare_models.py for this results directory.") from error


def create_animation(df, fitted, r_squared, meta, timing, fps=30, width=1920, height=1080):
    """Return figure, FuncAnimation, seekable update function, and panel artists."""
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 12,
                         "axes.spines.top": False, "axes.spines.right": False}):
        fig, axes = plt.subplots(2, 2, figsize=(width/100, height/100), dpi=100)
        fig.subplots_adjust(left=.075, right=.975, bottom=.085, top=.91, wspace=.20, hspace=.34)
        heading = fig.suptitle("Force–compression model comparison", fontsize=21, y=.975)
        x = np.linspace(0, float(df.displacement_mm.max()), 1200)
        curves = {m: predict_force(1-x/meta["height_mm"], p, m) for m, p in fitted.items()}
        if any(not np.isfinite(y).all() for y in curves.values()):
            raise ValueError("Model curves contain nonfinite values in the measured compression range.")
        y_min = min(0., float(df.force_N.min()), *(float(y.min()) for y in curves.values()))
        y_max = max(float(df.force_N.max()), *(float(y.max()) for y in curves.values()))
        if y_max <= y_min:
            raise ValueError("No force range to animate.")
        points = df.sort_values("displacement_mm", kind="stable")[["displacement_mm", "force_N"]].to_numpy()
        panels = []
        for ax, model in zip(axes.flat, MODELS):
            ax.set(xlim=(0, x[-1]*1.04), ylim=(y_min, y_max+(y_max-y_min)*.10),
                   xlabel="Compression displacement dH (mm)", ylabel="Compressive force (N)")
            ax.set_title(LABELS[model], fontsize=17, pad=12)
            ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
            ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
            ax.grid(color="#cbd5e1", linewidth=.8)
            dots = ax.scatter([], [], s=30, color="#475569", zorder=3)
            line, = ax.plot([], [], color=COLORS[model], linewidth=2.8, zorder=4)
            score = ax.text(.045, .90, f"Training $R^2$ = {r_squared[model]:.4f}",
                            transform=ax.transAxes, fontsize=14,
                            bbox=dict(facecolor="white", edgecolor="#cbd5e1", alpha=.95))
            panels.append(dict(ax=ax, model=model, dots=dots, line=line, score=score))
        # Materialize ticks once; no changing limits or layout during rendering.
        fig.canvas.draw()
        for panel in panels:
            ax = panel["ax"]
            panel["axes_artists"] = [ax.title, ax.xaxis.label, ax.yaxis.label,
                ax.xaxis.get_offset_text(), ax.yaxis.get_offset_text(), *ax.spines.values(),
                *ax.get_xticklabels(), *ax.get_yticklabels(), *ax.get_xgridlines(), *ax.get_ygridlines(),
                *ax.xaxis.get_ticklines(), *ax.yaxis.get_ticklines()]

        def update(frame):
            a, p, c = timing.progress(frame/fps)
            heading.set_alpha(a)
            # Fractional progress fades the next point in; order is left to right.
            alpha = np.clip(p*len(points)-np.arange(len(points)), 0, 1)*.8
            for panel in panels:
                for artist in panel["axes_artists"]:
                    artist.set_alpha(a)
                panel["dots"].set_offsets(points)
                panel["dots"].set_alpha(alpha)
                frontier = x[-1]*c
                selected = x < frontier
                if c > 0:
                    xs = np.append(x[selected], frontier)
                    ys = np.interp(xs, x, curves[panel["model"]])
                    panel["line"].set_data(xs, ys)
                else:
                    panel["line"].set_data([], [])
                panel["score"].set_visible(c >= 1)
            return [heading] + [artist for panel in panels for artist in
                    [*panel["axes_artists"], panel["dots"], panel["line"], panel["score"]]]

        count = math.ceil(timing.duration*fps)
        animation = FuncAnimation(fig, update, frames=count, init_func=lambda: update(0),
                                  interval=1000/fps, blit=False, repeat=False, cache_frame_data=False)
        update(0)
        return fig, animation, update, panels


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--output", type=Path, help="MP4 path; defaults to the results directory.")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    for phase, default in (("axes", 1.5), ("points", 2.5), ("curve", 5.), ("hold", 3.)):
        parser.add_argument(f"--{phase}-duration", type=float, default=default, help="Phase duration in seconds.")
    args = parser.parse_args(argv)
    durations = [getattr(args, f"{phase}_duration") for phase in ("axes", "points", "curve", "hold")]
    if args.fps <= 0 or any(not np.isfinite(t) or t <= 0 for t in durations):
        parser.error("Frame rate and phase durations must be positive and finite.")
    if any(v < 640 or v % 2 for v in (args.width, args.height)):
        parser.error("Width and height must be even integers of at least 640 pixels.")
    output = args.output or args.results/"force_compression_animation.mp4"
    if output.suffix.lower() != ".mp4":
        parser.error("--output must have an .mp4 extension.")
    if not FFMpegWriter.isAvailable():
        parser.error("FFmpeg is unavailable. Install FFmpeg with libx264 support and put it on PATH.")
    temporary = output.with_name(output.stem+".partial.mp4")
    fig = None
    try:
        df, fitted, scores, meta = load_results(args.results)
        timing = Timing(*durations)
        fig, animation, _, _ = create_animation(df, fitted, scores, meta, timing,
                                               args.fps, args.width, args.height)
        output.parent.mkdir(parents=True, exist_ok=True)
        writer = FFMpegWriter(fps=args.fps, codec="libx264", bitrate=-1,
                             extra_args=["-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
                             metadata={"title": "Force–compression model comparison",
                                       "comment": f"Data provenance: {meta.get('provenance', 'unspecified')}; source SHA256: {meta['input_sha256']}"})
        print(f"Rendering {math.ceil(timing.duration*args.fps)} frames at {args.width}×{args.height}...", flush=True)
        animation.save(temporary, writer=writer, dpi=100)
        temporary.replace(output)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Animation failed: {error}\nCheck FFmpeg/libx264 availability if encoding failed.\n")
    finally:
        if fig is not None:
            plt.close(fig)
        temporary.unlink(missing_ok=True)
    print(f"Saved {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
