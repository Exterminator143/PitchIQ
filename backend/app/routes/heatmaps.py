"""Tactical heatmap API using the same service as AI Analyst."""
from fastapi import APIRouter

from app import heatmaps

router = APIRouter(prefix="/api/tactics/heatmaps")


@router.get("/options")
def options(dataset_id: str, match_id: str | None = None):
    return heatmaps.options(dataset_id, match_id)


@router.post("/generate")
def generate(request: heatmaps.Heatmap):
    return heatmaps.execute(request)


@router.post("/compare")
def compare(request: heatmaps.Compare):
    return heatmaps.execute(request, "compare")


@router.post("/zones")
def zones(request: heatmaps.Heatmap):
    return heatmaps.execute(request, "zones")
