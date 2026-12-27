import json
from decimal import Decimal
from fractions import Fraction
import subprocess
from pathlib import Path


def probe_video_file(video_path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate",
            "-of", "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )

    metadata = json.loads(result.stdout)

    video_stream = next(
        (
            stream
            for stream in metadata.get("streams", [])
            if stream.get("codec_type") == "video"
        ),
        None,
    )

    if not video_stream:
        raise ValueError("No video stream found")

    duration_value = metadata.get("format", {}).get("duration")
    if not duration_value or duration_value == "N/A":
        raise ValueError("Video duration is unavailable")

    duration_seconds = Decimal(duration_value)

    if not duration_seconds.is_finite() or duration_seconds <= 0:
        raise ValueError("Video duration must be positive and finite")

    fps_value = video_stream.get("avg_frame_rate")
    fps = None

    if fps_value and fps_value not in ("N/A", "0/0"):
        fraction = Fraction(fps_value)
        fps = (
            Decimal(fraction.numerator)
            / Decimal(fraction.denominator)
        ).quantize(Decimal("0.0001"))

    return {
        "duration_ms": round(duration_seconds * 1000),
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
        "fps": fps,
    }