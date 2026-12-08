"""Render recorded activity on a StatsBomb pitch using the non-interactive Agg backend."""
import base64
from io import BytesIO

from fastapi import HTTPException

BACKGROUND = "#0d171c"


def render(item, matrix, lock):
    if not lock.acquire(timeout=8):
        raise HTTPException(503, "The heatmap renderer is busy. Try again shortly.")
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.cm import ScalarMappable
        from matplotlib.colors import Normalize
        from matplotlib.figure import Figure
        from mplsoccer import Pitch, VerticalPitch
        import numpy as np

        vertical = item["orientation"] == "vertical"
        width = 5.3 if vertical else 8
        pitch_height = width * (1.5 if vertical else 2 / 3)
        height = pitch_height + 1
        figure = Figure(figsize=(width, height), facecolor=BACKGROUND)
        FigureCanvasAgg(figure)
        pitch_type = VerticalPitch if vertical else Pitch
        pitch = pitch_type(pitch_type="statsbomb", pitch_color="#142b2f", line_color="#f2f8f8",
                           linewidth=1.35, line_zorder=3, pad_left=0, pad_right=0, pad_top=0, pad_bottom=0)
        ax = figure.add_axes([0, 1 / height, 1, pitch_height / height])
        pitch.draw(ax=ax)
        if matrix is None:
            pitch.scatter([row["x"] for row in item["rows"]], [row["y"] for row in item["rows"]],
                          ax=ax, s=28, color="#7ee7ad", zorder=4)
        else:
            scale = item["scale"]
            difference = item["difference"]
            palette = "RdBu_r" if difference else item["palette"]
            norm = Normalize(vmin=-scale if difference else 0, vmax=scale) if scale else Normalize(0, 1)
            data = matrix.T if vertical else matrix
            extent = (0, 80, 0, 120) if vertical else (0, 120, 80, 0)
            if scale and item["render_mode"] == "contours":
                x = (np.arange(data.shape[1]) + 0.5) * extent[1] / data.shape[1]
                y = (np.arange(data.shape[0]) + 0.5) * (120 if vertical else 80) / data.shape[0]
                levels = np.linspace(scale * .05, scale, 12)
                if difference:
                    levels = np.r_[-levels[::-1], levels]
                data = np.ma.masked_where(np.abs(data) < scale * .05, data)
                ax.contourf(x, y, data, levels=levels, cmap=palette, norm=norm,
                            alpha=item["opacity"], zorder=2)
            elif scale:
                alpha = (np.abs(data) / scale).clip(0, 1)**.55 * item["opacity"]
                ax.imshow(data, origin="lower" if vertical else "upper", extent=extent, alpha=alpha,
                          norm=norm, cmap=palette, interpolation="nearest" if item["render_mode"] == "grid" else "bicubic",
                          zorder=2)
            legend = figure.add_axes([.19, .62 / height, .62, .105 / height])
            ticks = np.linspace(norm.vmin, norm.vmax, 5) if scale else [0]
            colorbar = figure.colorbar(ScalarMappable(norm=norm, cmap=palette), cax=legend,
                                      orientation="horizontal", ticks=ticks)
            colorbar.set_label(item["legend_units"], color="#e6eef4", fontsize=9)
            colorbar.ax.tick_params(colors="#e6eef4", labelsize=8, length=3)
            colorbar.outline.set_visible(False)
        direction = "Attack \u2191" if vertical else "Attack \u2192"
        figure.text(.5, .11 / height, direction, ha="center", color="#e6eef4", fontsize=10, weight="bold")
        result = {"pitch_height_fraction": pitch_height / height}
        for fmt in ("png", "svg"):
            with BytesIO() as stream:
                figure.savefig(stream, format=fmt, dpi=200)
                mime = "svg+xml" if fmt == "svg" else "png"
                result[fmt] = f"data:image/{mime};base64," + base64.b64encode(stream.getvalue()).decode("ascii")
        return result
    finally:
        if "figure" in locals():
            figure.clear()
        lock.release()
