"""Native ManimGL scene. Render using the command in README.md.

Uses saved fits without changing either existing animation or analysis script.
Optional MESH_RESULTS environment variable selects another results directory.
"""
from pathlib import Path
import os

import numpy as np
from manimlib import (Scene, VGroup, VMobject, Line, Dot, Text, FadeIn,
                      UpdateFromAlphaFunc, linear, PI)

from animate_force_compression import load_results, Timing
from compare_models import MODELS, LABELS, COLORS, predict_force

ROOT = Path(__file__).resolve().parent


def curve_samples(df, fitted, meta, count=800):
    x = np.linspace(0, float(df.displacement_mm.max()), count)
    curves = {m: predict_force(1-x/meta["height_mm"], p, m) for m, p in fitted.items()}
    if any(not np.isfinite(y).all() for y in curves.values()):
        raise ValueError("Nonfinite curve in the measured compression range.")
    return x, curves


def reveal_samples(x, y, fraction):
    """Sample a curve through a frontier moving at constant horizontal speed."""
    frontier = x[-1]*float(np.clip(fraction, 0, 1))
    xs = np.append(x[x < frontier], frontier)
    if len(xs) == 1:
        xs = np.repeat(xs, 2)
    return xs, np.interp(xs, x, y)


def label(text, size=18, color="#111827"):
    return Text(text, font="Arial", font_size=size).set_fill(color, opacity=1).set_stroke(width=0)


class ForceCompressionComparison(Scene):
    """Axes → points → left-to-right fitted curves → completed plots with R²."""

    def construct(self):
        folder = Path(os.environ.get("MESH_RESULTS", str(ROOT/"results"))).resolve()
        df, fitted, scores, meta = load_results(folder)
        timing = Timing()
        x, curves = curve_samples(df, fitted, meta)
        xmax = float(x[-1])*1.04
        ymax = np.ceil(max(float(df.force_N.max()), *(float(y.max()) for y in curves.values()))*1.10/10)*10
        ymin = min(0., *(float(y.min()) for y in curves.values()))
        if ymin < 0:
            raise ValueError("This scene requires nonnegative compressive force over the plotted range.")
        heading = label("Force–compression model comparison", 29).move_to([0, 3.67, 0])
        axes_group = VGroup(heading)
        panels = []
        width, height = 5.55, 2.35
        points = df.sort_values("displacement_mm", kind="stable")[["displacement_mm", "force_N"]].to_numpy()
        for i, model in enumerate(MODELS):
            origin = np.array([-6.10 if i % 2 == 0 else 1.20, .65 if i < 2 else -3.05, 0.])

            def coords(xs, ys, base=origin.copy()):
                xs, ys = np.broadcast_arrays(xs, ys)
                return base+np.column_stack((np.ravel(xs)*width/xmax,
                                             np.ravel(ys)*height/ymax, np.zeros(xs.size)))

            def point(px, py):
                return coords([px], [py])[0]

            axes = VGroup()
            xticks = np.arange(0, xmax+.001, 5.)
            ystep = 15. if ymax <= 90 else 20.
            yticks = np.arange(0, ymax+.001, ystep)
            for tick in xticks:
                axes.add(Line(point(tick, 0), point(tick, ymax), color="#cbd5e1", stroke_width=.6))
                axes.add(label(f"{tick:g}", 15).move_to(point(tick, 0)+[0, -.16, 0]))
            for tick in yticks:
                axes.add(Line(point(0, tick), point(xmax, tick), color="#cbd5e1", stroke_width=.6))
                axes.add(label(f"{tick:g}", 15).move_to(point(0, tick)+[-.23, 0, 0]))
            axes.add(Line(point(0, 0), point(xmax, 0), color="#111827", stroke_width=1.2),
                     Line(point(0, 0), point(0, ymax), color="#111827", stroke_width=1.2))
            axes.add(label(LABELS[model], 24).move_to(origin+[width/2, height+.25, 0]),
                     label("Compression displacement dH (mm)", 18).move_to(origin+[width/2, -.44, 0]),
                     label("Compressive force (N)", 18).rotate(PI/2).move_to(origin+[-.58, height/2, 0]))
            axes_group.add(axes)
            dots = VGroup(*[Dot(point(px, py), radius=.029, fill_color="#475569", fill_opacity=.8)
                            for px, py in points])
            curve = VMobject(stroke_color=COLORS[model], stroke_width=3, fill_opacity=0)
            xx, yy = reveal_samples(x, curves[model], 0)
            curve.set_points_as_corners(coords(xx, yy))
            score = label(f"Training R² = {scores[model]:.4f}", 19).move_to(origin+[1.08, height-.23, 0])
            panels.append(dict(model=model, coords=coords, dots=dots, curve=curve, score=score))

        # Every animation in each play call runs simultaneously across panels.
        self.play(FadeIn(axes_group), run_time=timing.axes, rate_func=linear)

        def reveal_dots(group, alpha):
            for j, dot in enumerate(group):
                dot.set_opacity(.8*float(np.clip(alpha*len(group)-j, 0, 1)))

        for panel in panels:
            panel["dots"].set_opacity(0)
            self.add(panel["dots"])
        self.play(*[UpdateFromAlphaFunc(p["dots"], reveal_dots) for p in panels],
                  run_time=timing.points, rate_func=linear)

        def updater(panel):
            def update(curve, alpha):
                xx, yy = reveal_samples(x, curves[panel["model"]], alpha)
                curve.set_points_as_corners(panel["coords"](xx, yy))
            return update

        for panel in panels:
            self.add(panel["curve"])
        self.play(*[UpdateFromAlphaFunc(p["curve"], updater(p)) for p in panels],
                  run_time=timing.curve, rate_func=linear)
        self.add(*[p["score"] for p in panels])
        self.wait(timing.hold)
