"""Bounded matplotlib output using StatsBomb pitch geometry."""
import base64
from io import BytesIO

from fastapi import HTTPException


def render(item, matrix, lock):
    if not lock.acquire(timeout=3):
        raise HTTPException(503, "The heatmap renderer is busy. Try again shortly.")
    figure = None
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import pyplot as plt
        from mplsoccer import Pitch

        pitch = Pitch(pitch_type="statsbomb", pitch_color="#123b2c", line_color="#e1f3e7",
                      line_zorder=3, pad_left=0, pad_right=0, pad_top=0, pad_bottom=0)
        figure, ax = pitch.draw(figsize=(7.2, 5.2))
        figure.patch.set_facecolor("#123022")
        if matrix is None:
            pitch.scatter([row["x"] for row in item["rows"]], [row["y"] for row in item["rows"]],
                          ax=ax, s=28, color="#7ee7ad", zorder=4)
        else:
            scale = item["scale"] or 1
            image = ax.imshow(matrix, origin="upper", extent=(0, 120, 80, 0), alpha=.84,
                              vmin=-scale if item["difference"] else 0, vmax=scale,
                              cmap="RdBu_r" if item["difference"] else "inferno", interpolation="nearest", zorder=2)
            scale_bar = figure.colorbar(image, ax=ax, orientation="horizontal", shrink=.6, pad=.06)
            scale_bar.set_label(item["units"], color="white", fontsize=8)
            scale_bar.ax.tick_params(colors="white", labelsize=7)
        ax.set_title(item["title"][:95], color="white", fontsize=12, pad=12)
        figure.text(.5, .025, f"{item['source']} | 120 × 80 | Attacking direction →", ha="center", color="#d6ebdd", fontsize=8)
        stream = BytesIO()
        figure.savefig(stream, format="png", dpi=110, facecolor=figure.get_facecolor())
        return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")
    finally:
        if figure is not None:
            plt.close(figure)
        lock.release()
