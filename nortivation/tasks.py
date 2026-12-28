"""Shared task validation and transactional edits for local and reviewed work."""

import secrets
import time
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field

from . import planner
from .timetable import Model, T


class Block(Model):
    day: date
    start: str = Field(pattern=T)
    end: str = Field(pattern=T)


class Effort(Model):
    weight: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    estimatedHours: float | None = Field(
        default=None, gt=0, le=10000, allow_inf_nan=False
    )
    priority: Literal["Low", "Normal", "High"] = "Normal"


class Task(Effort):
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(default="Personal", max_length=60)
    due: datetime | None = None
    block: Block | None = None
    week: date | None = None


def save_in(s, data: Task, id=None, *, private=False):
    if id and s["tasks"].get(id, {}).get("source") != "local":
        raise HTTPException(404, "Unknown personal task")
    key = id or secrets.token_hex(12)
    old = s["tasks"].get(key, {})
    due = data.due
    if due:
        zone = ZoneInfo(s["zone"])
        if due.tzinfo is None:
            due = due.replace(tzinfo=zone)
            if datetime.fromtimestamp(due.timestamp(), zone) != due:
                raise HTTPException(422, "Time skipped by daylight saving")
        if not 1970 < due.year < 2100:
            raise HTTPException(422, "Check the year")
    if data.block:
        block = data.block
        if not 1970 < block.day.year < 2100 or block.start >= block.end:
            raise HTTPException(
                422, "Choose an end time after the start, on the same day."
            )
        zone = ZoneInfo(s["zone"])
        for value in (block.start, block.end):
            dt = datetime.fromisoformat(f"{block.day}T{value}").replace(tzinfo=zone)
            if datetime.fromtimestamp(dt.timestamp(), zone) != dt:
                raise HTTPException(422, "Time skipped by daylight saving")
    week = None
    if data.week and not data.block and not due:
        week = (data.week - timedelta(days=data.week.weekday())).isoformat()
    s["tasks"][key] = dict(
        week=week,
        weekPicks=old.get("weekPicks", {}),
        block=data.block.model_dump(mode="json") if data.block else None,
        id=key,
        title=data.title,
        course=data.course or "Personal",
        estimatedHours=data.estimatedHours
        if "estimatedHours" in data.model_fields_set
        else old.get("estimatedHours"),
        weight=data.weight if "weight" in data.model_fields_set else old.get("weight"),
        priority=data.priority
        if "priority" in data.model_fields_set
        else old.get("priority", "Normal"),
        due=int(due.timestamp()) if due else None,
        source="local",
        url="",
        checked=old.get("checked", False),
        done=old.get("done", False),
        submitted=False,
    )
    if private or old.get("privateStudy"):
        s["tasks"][key]["privateStudy"] = True
        s["tasks"][key]["picksOnly"] = True
    return key


class WeekChoice(Model):
    task: str = Field(min_length=1, max_length=128)
    week: date
    selected: bool


def choose_in(s, data: WeekChoice, *, at=None):
    """Change only this week's membership, never submission state or reminders."""
    if not 1970 <= data.week.year <= 2099:
        raise HTTPException(422, "Choose a week between 1970 and 2099.")
    week = planner.monday(data.week).isoformat()
    task = s["tasks"].get(data.task)
    if not task:
        raise HTTPException(404, "Task no longer available.")
    if data.selected and task["done"]:
        raise HTTPException(409, "Choose an open task.")
    task.setdefault("weekPicks", {})[week] = data.selected
    plan = s.get("weekPlans", {}).get(week)
    if not data.selected and plan:
        stamp = datetime.fromtimestamp(
            at if at is not None else time.time(), ZoneInfo(s["zone"])
        ).strftime("%Y-%m-%dT%H:%M")
        plan["slots"] = [
            b
            for b in plan["slots"]
            if b["task"] != data.task or b["day"] + "T" + b["start"] <= stamp
        ]
        plan["missing"] = [b for b in plan["missing"] if b["task"] != data.task]
