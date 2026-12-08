from collections import OrderedDict
from datetime import datetime, timezone
from html import escape
from io import BytesIO
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import heatmaps
from app.agent.orchestrator import ask
from app.agent.schemas import AskRequest
from app.agent.tools import ToolClarification
from app.routes import datasets, intelligence, match_lab, scouting, tactics
from app.agent.visualizations import VisualArgs, run_visualization

router = APIRouter(prefix="/api/reports")
REPORTS = OrderedDict()
LOCK = Lock()
REPORT_LIMIT = 12

class OppositionReport(intelligence.Opposition):
    kind: Literal["opposition"]

class DiscoveryReport(intelligence.Discovery):
    kind: Literal["discover"]

class PredictionReport(match_lab.Prediction):
    kind: Literal["prediction"]

class ScenarioReport(match_lab.Scenario):
    kind: Literal["simulation"]

class QuestionReport(AskRequest):
    kind: Literal["question"]

class SeasonReport(intelligence.Scope):
    kind: Literal["season"]

class ScoutReport(scouting.Similar):
    kind: Literal["similar"]

class GemsReport(scouting.Gems):
    kind: Literal["gems"]

class LineupReport(scouting.Lineup):
    kind: Literal["lineup"]

class ShotReport(tactics.ShotFilter):
    kind: Literal["shots"]

class EventScoutReport(BaseModel):
    kind: Literal["event_scout"]
    dataset_id: str
    match_id: str
    player_id: str


class HeatmapReport(heatmaps.Heatmap):
    kind: Literal["heatmap"]


class HeatmapComparisonReport(heatmaps.Compare):
    kind: Literal["heatmap_comparison"]


class ReportRequest(BaseModel):
    analysis: Annotated[OppositionReport | DiscoveryReport | PredictionReport | ScenarioReport | QuestionReport | SeasonReport
                        | ScoutReport | GemsReport | LineupReport | ShotReport | EventScoutReport | HeatmapReport | HeatmapComparisonReport,
                        Field(discriminator="kind")]

def season_report(request):
    from time import perf_counter
    from app.database.queries import records
    start = perf_counter()
    sql = """SELECT team, played, points, wins, draws, losses, goals_scored, goals_conceded, goal_difference
FROM team_season_stats WHERE season = ? ORDER BY points DESC, goal_difference DESC, goals_scored DESC, team"""
    with intelligence.football_scope(request) as (con, season, info):
        rows = records(con, sql, [season])
    return intelligence.envelope(start, "season", f"{season} season summary", info, season, rows,
        [{"sql": sql, "parameters": [season]}], "Season totals from completed fixtures.",
        summary=f"Verified standings for {len(rows)} teams.", sample_size=len(rows),
        chart={"type": "bar", "title": "Recorded league points", "x_key": "team", "y_keys": ["points"]})

def render_report(result, created):
    try:
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import KeepTogether, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
    except ModuleNotFoundError as exc:
        raise HTTPException(503, "Install the backend requirements to enable PDF reports.") from exc

    buffer = BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#143d6f")
    styles["Heading2"].textColor = colors.HexColor("#154e8c")
    styles["BodyText"].wordWrap = "LTR"
    document = SimpleDocTemplate(buffer, title=result.get("title", "PitchIQ analysis"), leftMargin=42, rightMargin=42, topMargin=49, bottomMargin=49)
    def paragraph(value, style="BodyText"):
        normalized = str(value).replace("–", "-").replace("—", "-")
        return Paragraph(escape(normalized), styles[style])
    def section(heading, values):
        if not values:
            return
        story.append(paragraph(heading, "Heading2"))
        story.extend(paragraph(value) for value in values)
    def data_table(heading, columns, rows):
        if not columns or not rows:
            return
        for offset in range(1, min(len(columns), 24), 5) if len(columns) > 1 else [1]:
            keys = [columns[0], *columns[offset:offset + 5]]
            story.append(paragraph(heading, "Heading2"))
            cells = [[paragraph(key.replace("_", " ").title()) for key in keys]]
            for row in rows[:100]:
                cells.append([paragraph("Unavailable" if row.get(key) is None else
                              f"{row[key]:.3f}".rstrip("0").rstrip(".") if isinstance(row[key], float) else str(row[key])[:300])
                              for key in keys])
            table = LongTable(cells, colWidths=[document.width / len(keys)] * len(keys), repeatRows=1)
            table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dceeff")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f6fc")]),
                ("LINEBELOW", (0, 0), (-1, 0), .5, colors.HexColor("#9ab6d4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            story.extend([table, Spacer(1, 10)])

    source = result.get("data_source", {})
    story = [paragraph("PITCHIQ / FOOTBALL INTELLIGENCE", "Heading3"),
             paragraph(result.get("title") or result.get("query_purpose") or "PitchIQ analysis", "Title"),
             paragraph(f"Generated {created[:10]} | {source.get('name', '')} | {result.get('season') or ''}"),
             paragraph(source.get("source", ""))]
    section("Executive summary", [result.get("summary") or result.get("answer", "")])
    interpreted = any("Gemini" in step for step in result.get("workflow_steps", []))
    section("Interpretation", result.get("insights") or ([] if interpreted else ["Deterministic statistics report. Gemini interpretation was unavailable or disabled."]))
    if result.get("metrics"):
        data_table("Key statistics", ["metric", "value"], [
            {"metric": key.replace("_", " "), "value": value} for key, value in result["metrics"].items()])
    if result.get("analysis_type") in {"lineup", "heatmap", "compare"} and result.get("visualizations"):
        from base64 import b64decode
        from reportlab.platypus import Image
        for visualization in result["visualizations"]:
            if visualization.get("png"):
                png = visualization["png"].split(",", 1)[1]
                image = Image(BytesIO(b64decode(png)))
                image.drawHeight = image.imageHeight * document.width / image.imageWidth
                image.drawWidth = document.width
                story.append(image)
    chart = result.get("chart")
    rows = result.get("rows", [])
    if chart and chart.get("type") == "bar" and rows and chart.get("y_keys"):
        from reportlab.graphics.shapes import Drawing, Rect, String
        key = chart["y_keys"][0]
        subset = [row for row in rows[:10] if type(row.get(key)) in (float, int) and row[key] >= 0]
        if subset and max(row[key] for row in subset) > 0:
            story.append(paragraph((chart.get("title") or "Chart") + (" (first 10)" if len(rows) > 10 else ""), "Heading2"))
            drawing = Drawing(document.width, 20 * len(subset) + 5)
            scale = (document.width - 170) / max(row[key] for row in subset)
            for i, row in enumerate(subset):
                y = 20 * (len(subset) - i - 1) + 3
                drawing.add(String(0, y + 2, str(row.get(chart["x_key"], ""))[:24], fontSize=9))
                drawing.add(Rect(115, y, max(.1, row[key] * scale), 11, fillColor=colors.HexColor("#1589FF"), strokeColor=None))
                drawing.add(String(120 + row[key] * scale, y + 2, f"{row[key]:.2f}", fontSize=8))
            story.append(drawing)
    data_table("Results", result.get("columns", []), rows)
    for title, extra in result.get("tables", {}).items():
        if extra:
            data_table(title, list(extra[0]), extra)
    section("Methodology and SQL", [result["calculation_method"]] if result.get("calculation_method") else [])
    for entry in result.get("sql_queries", []) or ([{"sql": result["sql"]}] if result.get("sql") else []):
        evidence = [paragraph(entry["sql"])]
        if entry.get("parameters"):
            evidence.append(paragraph(f"Bound parameters: {entry['parameters']}"))
        story.append(KeepTogether(evidence))
    section("Limitations", result.get("limitations", []))
    if len(rows) > 100 or len(result.get("columns", [])) > 24:
        story.append(paragraph("PDF tables show up to 100 rows and 24 columns. Export CSV for the full returned rows."))
    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#456584"))
        canvas.drawString(42, 28, "PitchIQ / Evidence report")
        canvas.drawRightString(doc.pagesize[0] - 42, 28, f"Page {doc.page}")
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()

@router.post("/generate", status_code=201)
def generate_report(request: ReportRequest):
    source = request.analysis
    builders = {"opposition": intelligence.opposition, "discover": intelligence.discover, "prediction": match_lab.match_prediction,
                "simulation": match_lab.simulate, "season": season_report, "similar": scouting.similar,
                "gems": scouting.hidden_gems, "lineup": scouting.lineup, "shots": tactics.event_evidence}
    if source.kind == "heatmap":
        result = heatmaps.execute(heatmaps.Heatmap.model_validate(source.model_dump(exclude={"kind"})))
    elif source.kind == "heatmap_comparison":
        result = heatmaps.execute(heatmaps.Compare.model_validate(source.model_dump(exclude={"kind"})), "compare")
    elif source.kind == "event_scout":
        args = VisualArgs(match_id=source.match_id, player_id=source.player_id)
        try:
            result = run_visualization(source.dataset_id, datasets.schema(source.dataset_id),
                                       "generate_scouting_report", args.model_dump())
        except ToolClarification as exc:
            raise HTTPException(422, "Select a recorded match before generating a scouting report.") from exc
        if not result["rows"]:
            raise HTTPException(422, "No recorded scouting observations for this selection.")
    elif source.kind == "question":
        result = ask(source).model_dump()
    else:
        result = builders[source.kind](source)
    if result["status"] != "query":
        raise HTTPException(422, result.get("answer") or "The analysis needs more information before generating a report.")
    result.setdefault("title", result.get("query_purpose") or "PitchIQ analysis")
    created = datetime.now(timezone.utc).isoformat()
    content = render_report(result, created)
    report_id = uuid4()
    with LOCK:
        REPORTS[report_id] = content
        while len(REPORTS) > REPORT_LIMIT:
            REPORTS.popitem(last=False)
    return {"report_id": str(report_id), "created": created, "result": result}

@router.get("/{report_id}/download")
def download_report(report_id: UUID, inline: bool = False):
    with LOCK:
        content = REPORTS.get(report_id)
    if content is None:
        raise HTTPException(404, "The report is unavailable. Generate a new preview.")
    disposition = "inline" if inline else "attachment"
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'{disposition}; filename="pitchiq-{report_id}.pdf"', "Cache-Control": "no-store"})
