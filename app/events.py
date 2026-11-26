"""Motion-triggered screenshots from the live camera streams.

A :class:`MotionMonitor` is handed raw frames by the always-on sub-stream workers.
It does a cheap, downscaled grayscale frame-difference check (never more than a few
times a second per camera) and, when movement is seen, asks :class:`EventStore` to
write a timestamp-burned JPEG plus an index entry. Nothing here opens an extra RTSP
connection: the regular live workers already decode every frame.

Events live next to the config file (``<config dir>/events``), which is a per-user
writable location in packaged builds. The index is a small JSON file rewritten
atomically on each change, so a crash mid-write can't corrupt it.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

log = logging.getLogger("qseedvr.events")

EVENT_ID_RE = re.compile(r"^[0-9a-f]{32}$")
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
INDEX_NAME = "index.json"
ANALYSIS_SIZE = (160, 120)     # small enough to be cheap, large enough to ignore codec noise
CHECK_INTERVAL = 0.25          # seconds between motion analyses, per camera
WARMUP_SECONDS = 2.0           # ignore the first frames of a new RTSP session (decoder settling)
MIN_CHANGED_FRACTION = 0.015   # at least ~1.5% of the analysed pixels must change


def format_timestamp(when: datetime) -> str:
    return when.strftime(TIMESTAMP_FORMAT)


def in_daily_window(now_hhmm: str, start: str, end: str) -> bool:
    """Is HH:MM inside a daily window? Windows crossing midnight are supported."""
    if start == end:
        return True
    if start < end:
        return start <= now_hhmm < end
    return now_hhmm >= start or now_hhmm < end


class MotionDetector:
    """Frame-difference detector with a per-camera capture cooldown.

    The baseline is refreshed on every check (even during cooldown) so that a
    stopped scene doesn't look like motion the moment the cooldown expires.
    """

    def __init__(self, sensitivity: int, cooldown: int, zones: Optional[list] = None) -> None:
        self.sensitivity = sensitivity
        self.cooldown = cooldown
        self.mask = np.full((ANALYSIS_SIZE[1], ANALYSIS_SIZE[0]), 255, dtype=np.uint8)
        self.previous: Any = None
        self.started = time.monotonic()
        self.last_check = 0.0
        self.last_capture = 0.0
        self.configure(sensitivity, cooldown, zones)

    def configure(self, sensitivity: int, cooldown: int, zones: Optional[list] = None) -> None:
        self.sensitivity = sensitivity
        self.cooldown = cooldown
        # Ignore-zones arrive as normalized 0..1 rectangles; convert them to the
        # analysis-resolution mask once instead of on every frame.
        self.mask[:] = 255
        w, h = ANALYSIS_SIZE
        for zone in zones or []:
            x1, y1, x2, y2 = (zone.x1, zone.y1, zone.x2, zone.y2)
            cv2.rectangle(self.mask,
                          (int(x1 * w), int(y1 * h)),
                          (max(int(x1 * w) + 1, int(x2 * w)), max(int(y1 * h) + 1, int(y2 * h))),
                          0, thickness=-1)

    def reset(self) -> None:
        """Forget the baseline after a reconnect or a stream switch."""
        self.previous = None
        self.started = time.monotonic()
        self.last_check = 0.0

    def feed(self, frame) -> bool:
        now = time.monotonic()
        if now - self.last_check < CHECK_INTERVAL:
            return False
        self.last_check = now

        # A freshly opened RTSP stream can produce a few inconsistent frames while the
        # decoder settles; keep refreshing the baseline but don't save those as events.
        warming_up = now - self.started < WARMUP_SECONDS

        small = cv2.resize(frame, ANALYSIS_SIZE, interpolation=cv2.INTER_AREA)
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if self.previous is None:
            self.previous = gray
            return False                      # first frame only establishes a baseline
        diff = cv2.absdiff(self.previous, gray)
        self.previous = gray
        if cv2.countNonZero(self.mask) < self.mask.size:   # at least one ignore-zone is set
            diff = cv2.bitwise_and(diff, diff, mask=self.mask)

        # sensitivity 1..100 -> pixel threshold 63..9 (higher sensitivity = smaller threshold)
        threshold = max(6, round(63 - self.sensitivity * 0.54))
        mask = cv2.dilate(cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)[1], None, iterations=2)
        changed = cv2.countNonZero(mask) / (ANALYSIS_SIZE[0] * ANALYSIS_SIZE[1])
        if warming_up or changed < MIN_CHANGED_FRACTION:
            return False
        if now - self.last_capture < self.cooldown:
            return False
        self.last_capture = now
        return True


class EventStore:
    """Persisted screenshot library: one JPEG per event plus a JSON index."""

    def __init__(self, directory: Path) -> None:
        self.dir = Path(directory)
        self.index_path = self.dir / INDEX_NAME
        self._lock = threading.RLock()
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.index_path.exists():
            self._write([])

    # -- index io (callers hold self._lock) ---------------------------------
    def _load(self) -> list[dict]:
        try:
            rows = json.loads(self.index_path.read_text(encoding="utf-8"))
            return rows if isinstance(rows, list) else []
        except Exception as exc:
            log.error("Failed to read %s (%s); using an empty index", self.index_path, exc)
            return []

    def _write(self, rows: list[dict]) -> None:
        tmp = self.index_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        tmp.replace(self.index_path)

    def _remove(self, filename: str) -> None:
        # Filenames are generated here, never taken from a request, but stay defensive.
        path = self.dir / filename
        if path.parent == self.dir:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                log.warning("Could not delete %s (%s)", path, exc)

    # -- public -------------------------------------------------------------
    def add(self, channel: int, channel_name: str, frame, when: datetime,
            quality: int, retention_days: int, dvr_when: Optional[datetime] = None) -> Optional[dict]:
        """Burn the timestamp into a JPEG, persist it, and return the index row.

        ``when`` is real time (shown in the library); ``dvr_when`` is the DVR's
        clock time, used when jumping into a recording.
        """
        h, w = frame.shape[:2]
        img = frame.copy()
        banner = max(28, min(64, int(h * 0.09)))
        cv2.rectangle(img, (0, 0), (w, banner), (0, 0, 0), -1)
        label = f"CH{channel} {channel_name}  {format_timestamp(when)}"
        scale = max(0.5, min(1.0, w / 900))
        cv2.putText(img, label, (8, max(20, int(banner * 0.78))),
                    cv2.FONT_HERSHEY_SIMPLEX, scale, (240, 240, 240), 2, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            return None

        event_id = uuid.uuid4().hex
        filename = f"{event_id}.jpg"
        row = {
            "id": event_id,
            "channel": channel,
            "channel_name": channel_name,
            "timestamp": format_timestamp(when),
            "dvr_timestamp": format_timestamp(dvr_when or when),
            "file": filename,
            "width": w,
            "height": h,
            "bytes": len(buf),
        }
        cutoff = format_timestamp(when - timedelta(days=retention_days))
        with self._lock:
            rows = [r for r in self._load() if r.get("timestamp", "") >= cutoff]
            kept_files = {r.get("file") for r in rows}
            for old in self.dir.glob("*.jpg"):
                if old.name not in kept_files:
                    self._remove(old.name)
            (self.dir / filename).write_bytes(buf.tobytes())
            rows.insert(0, row)
            self._write(rows)
        return row

    def list(self, channel: Optional[int] = None, date: Optional[str] = None,
             limit: int = 24, offset: int = 0) -> tuple[int, list[dict]]:
        with self._lock:
            rows = self._load()
        if channel is not None:
            rows = [r for r in rows if r.get("channel") == channel]
        if date:
            rows = [r for r in rows if r.get("timestamp", "").startswith(date)]
        rows.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
        return len(rows), rows[offset:offset + limit]

    def get(self, event_id: str) -> Optional[dict]:
        with self._lock:
            return next((r for r in self._load() if r.get("id") == event_id), None)

    def image_path(self, event_id: str) -> Optional[Path]:
        row = self.get(event_id)
        if row is None:
            return None
        path = self.dir / str(row.get("file", ""))
        if path.parent != self.dir or not path.is_file():
            return None
        return path

    def delete(self, event_id: str) -> bool:
        with self._lock:
            rows = self._load()
            remaining = [r for r in rows if r.get("id") != event_id]
            if len(remaining) == len(rows):
                return False
            self._write(remaining)
        self._remove(f"{event_id}.jpg")
        return True

    def delete_many(self, event_ids: list[str]) -> int:
        """Delete a batch of events in one index rewrite; returns how many were removed."""
        wanted = set(event_ids)
        with self._lock:
            rows = self._load()
            deleted = [r for r in rows if r.get("id") in wanted]
            if not deleted:
                return 0
            self._write([r for r in rows if r.get("id") not in wanted])
        for row in deleted:
            self._remove(str(row.get("file", "")))
        return len(deleted)

    def prune(self, retention_days: int) -> None:
        """Drop events older than the retention window (called on startup)."""
        cutoff = format_timestamp(datetime.now() - timedelta(days=retention_days))
        with self._lock:
            rows = self._load()
            keep = [r for r in rows if r.get("timestamp", "") >= cutoff]
            if len(keep) == len(rows):
                return
            removed = {r.get("file") for r in rows} - {r.get("file") for r in keep}
            self._write(keep)
        for filename in removed:
            if filename:
                self._remove(str(filename))
        log.info("Pruned %d old motion event(s)", len(removed))


class MotionMonitor:
    """Bridges the live workers to the detector/store using the current config."""

    def __init__(self, store: EventStore, get_config: Callable[[], Any]) -> None:
        self.store = store
        self.get_config = get_config
        self._detectors: dict[int, MotionDetector] = {}
        self._lock = threading.Lock()

    def reset(self, channel: int) -> None:
        with self._lock:
            self._detectors.pop(channel, None)

    def feed(self, channel: int, frame) -> None:
        cfg = self.get_config()
        ch = cfg.channel(channel)
        if not getattr(cfg, "motion_enabled", False) or not getattr(ch, "motion", True):
            self.reset(channel)
            return
        if getattr(cfg, "motion_schedule_enabled", False) and not in_daily_window(
                datetime.now().strftime("%H:%M"), cfg.motion_start_time, cfg.motion_end_time):
            self.reset(channel)
            return
        with self._lock:
            detector = self._detectors.get(channel)
            if detector is None:
                detector = MotionDetector(cfg.motion_sensitivity, cfg.motion_cooldown, ch.motion_mask)
                self._detectors[channel] = detector
            detector.configure(cfg.motion_sensitivity, cfg.motion_cooldown, ch.motion_mask)
        if not detector.feed(frame):
            return
        try:
            when = datetime.now()
            dvr_when = when + timedelta(minutes=cfg.dvr_time_offset_minutes,
                                        seconds=cfg.dvr_time_offset_seconds)
            row = self.store.add(channel, ch.name or f"Camera {channel}", frame, when,
                                 cfg.jpeg_quality, cfg.motion_retention_days, dvr_when)
            log.info("[cam%d] motion detected -> %s", channel, row["file"] if row else "capture failed")
        except Exception:
            log.exception("[cam%d] failed to save motion screenshot", channel)
