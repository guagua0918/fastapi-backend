"""Heel-raise videos for the exercise page.

The API only stores the file and the job json. Tracking runs in the host
worker (``heel_raise_exp``), which shares ``EXERCISE_DATA_DIR``.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.security import get_current_member

router = APIRouter(prefix="/exercise", tags=["exercise"], dependencies=[Depends(get_current_member)])

_ID = re.compile(r"^[0-9a-f]{32}$")
_MEDIA = re.compile(r"^(frame0|rep\d{2}_(?:baseline|peak))\.jpg$")
_MAX_BYTES = 200 * 1024 * 1024


def exercise_root() -> Path:
    raw = os.getenv("EXERCISE_DATA_DIR", "").strip()
    root = Path(raw) if raw else Path(__file__).resolve().parents[3] / "data" / "exercise"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _job_dir(video_id: str) -> Path:
    if not _ID.match(video_id):
        raise HTTPException(status_code=404, detail="找不到這支影片")
    folder = (exercise_root() / video_id).resolve()
    if folder.parent != exercise_root().resolve() or not folder.is_dir():
        raise HTTPException(status_code=404, detail="找不到這支影片")
    return folder


def _read_job(folder: Path) -> dict:
    path = folder / "job.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="找不到這支影片")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_job(folder: Path, job: dict) -> None:
    path = folder / "job.json"
    temp = folder / "job.json.tmp"
    temp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def _own(job: dict, member: dict) -> None:
    if int(job.get("mid", -1)) != int(member["id"]):
        raise HTTPException(status_code=404, detail="找不到這支影片")


def _public(job: dict) -> dict:
    return {
        "id": job["id"],
        "status": job["status"],
        "error": job.get("error"),
        "filename": job.get("filename"),
        "width": job.get("width"),
        "height": job.get("height"),
        "fps": job.get("fps"),
        "tasks": job.get("tasks") or [],
        "keyframes": job.get("keyframes") or [],
        "summary": job.get("summary"),
        "rows": job.get("rows"),
    }


class RoiBody(BaseModel):
    left: list[float] = Field(min_length=4, max_length=4)
    right: list[float] = Field(min_length=4, max_length=4)


class KeyframeIn(BaseModel):
    rep_id: int
    kind: str
    frame: int
    skipped: bool = False
    points: list[list[float]] | None = None


class AnnotationBody(BaseModel):
    keyframes: list[KeyframeIn]


def _box_ok(box: list[float], width: int, height: int) -> bool:
    x, y, w, h = box
    if w < 4 or h < 4:
        return False
    if x < 0 or y < 0 or x + w > width + 1 or y + h > height + 1:
        return False
    return True


@router.post("/videos")
async def upload_video(file: UploadFile = File(...), member: dict = Depends(get_current_member)):
    name = (file.filename or "video.mp4").rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    if not name.lower().endswith((".mp4", ".mov", ".webm")):
        raise HTTPException(status_code=400, detail="請上傳 mp4、mov 或 webm")
    video_id = uuid.uuid4().hex
    folder = exercise_root() / video_id
    folder.mkdir(parents=True, exist_ok=False)
    dest = folder / "video.mp4"
    size = 0
    try:
        with dest.open("wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > _MAX_BYTES:
                    raise HTTPException(status_code=400, detail="影片超過 200 MB")
                handle.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        folder.rmdir()
        raise
    if size < 1024:
        dest.unlink(missing_ok=True)
        folder.rmdir()
        raise HTTPException(status_code=400, detail="影片是空的")
    job = {
        "id": video_id,
        "mid": int(member["id"]),
        "status": "uploaded",
        "error": None,
        "filename": name,
        "width": None,
        "height": None,
        "fps": None,
        "rois": None,
        "segments": [],
        "tasks": [],
        "keyframes": [],
        "summary": None,
        "rows": None,
    }
    _write_job(folder, job)
    return _public(job)


@router.get("/videos/{video_id}")
def get_video(video_id: str, member: dict = Depends(get_current_member)):
    folder = _job_dir(video_id)
    job = _read_job(folder)
    _own(job, member)
    return _public(job)


@router.get("/videos/{video_id}/media/{name}")
def get_media(video_id: str, name: str, member: dict = Depends(get_current_member)):
    if not _MEDIA.match(name):
        raise HTTPException(status_code=404, detail="找不到圖片")
    folder = _job_dir(video_id)
    job = _read_job(folder)
    _own(job, member)
    path = folder / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="圖片還沒好")
    return FileResponse(path, media_type="image/jpeg")


@router.post("/videos/{video_id}/rois")
def set_rois(video_id: str, body: RoiBody, member: dict = Depends(get_current_member)):
    folder = _job_dir(video_id)
    job = _read_job(folder)
    _own(job, member)
    if job["status"] != "ready_roi":
        raise HTTPException(status_code=409, detail="現在還不能框腳跟")
    width = int(job["width"])
    height = int(job["height"])
    if not _box_ok(body.left, width, height) or not _box_ok(body.right, width, height):
        raise HTTPException(status_code=400, detail="方框太小或超出畫面")
    if body.left[0] >= body.right[0]:
        raise HTTPException(status_code=400, detail="左腳的框要在右腳的框左邊")
    job["rois"] = {"L": [float(v) for v in body.left], "R": [float(v) for v in body.right]}
    job["error"] = None
    job["status"] = "tracking"
    _write_job(folder, job)
    return _public(job)


@router.post("/videos/{video_id}/reset")
def reset_rois(video_id: str, member: dict = Depends(get_current_member)):
    folder = _job_dir(video_id)
    job = _read_job(folder)
    _own(job, member)
    if job["status"] not in ("ready_roi", "ready_annotate", "failed", "done"):
        raise HTTPException(status_code=409, detail="正在處理，稍後再重框")
    if not job.get("width"):
        raise HTTPException(status_code=409, detail="第一幀還沒準備好")
    job["rois"] = None
    job["segments"] = []
    job["tasks"] = []
    job["keyframes"] = []
    job["summary"] = None
    job["rows"] = None
    job["error"] = None
    job["status"] = "ready_roi"
    _write_job(folder, job)
    return _public(job)


@router.post("/videos/{video_id}/annotations")
def save_annotations(video_id: str, body: AnnotationBody, member: dict = Depends(get_current_member)):
    folder = _job_dir(video_id)
    job = _read_job(folder)
    _own(job, member)
    if job["status"] != "ready_annotate":
        raise HTTPException(status_code=409, detail="現在還不能送出標註")
    expected = {(int(task["rep_id"]), task["kind"], int(task["frame"])) for task in job.get("tasks") or []}
    got = {(int(frame.rep_id), frame.kind, int(frame.frame)) for frame in body.keyframes}
    if got != expected:
        raise HTTPException(status_code=400, detail="每一幀靜止和最高點都要標完或跳過")
    stored = []
    for frame in body.keyframes:
        if frame.kind not in ("baseline", "peak"):
            raise HTTPException(status_code=400, detail="幀的種類不對")
        points = None
        if not frame.skipped:
            if not frame.points or len(frame.points) != 8:
                raise HTTPException(status_code=400, detail="每一幀要有 8 個點")
            points = [[float(p[0]), float(p[1])] for p in frame.points]
            problem = _placement_problem(points)
            if problem:
                raise HTTPException(status_code=400, detail=problem)
        stored.append(
            {
                "rep_id": int(frame.rep_id),
                "kind": frame.kind,
                "frame": int(frame.frame),
                "skipped": bool(frame.skipped),
                "points": points,
                "time_s": int(frame.frame) / float(job["fps"] or 30),
            }
        )
    job["keyframes"] = stored
    job["error"] = None
    job["status"] = "summarizing"
    _write_job(folder, job)
    return _public(job)


def _placement_problem(points: list[list[float]]) -> str | None:
    """Same order rules as the desktop tool: y increases downward, left foot is left."""
    names = ("P1", "P2", "P3", "P4")
    for foot_name, base in (("左腳", 0), ("右腳", 4)):
        for earlier in range(4):
            for later in range(earlier + 1, 4):
                if points[base + earlier][1] >= points[base + later][1]:
                    return f"{foot_name} {names[earlier]} 必須在 {names[later]} 上方，請重點"
    for index, name in enumerate(names):
        if points[index][0] >= points[4 + index][0]:
            return f"{name} 左腳必須在右腳左邊，請重點"
    return None
