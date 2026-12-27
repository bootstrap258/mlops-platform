
import asyncio
import csv
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 0.25
TERMINATE_TIMEOUT_SECONDS = 10


async def run_progressive_segmentation(
    source_path: Path,
    output_dir: Path,
    segment_duration_ms: int,
    on_segment: Callable[[int, Path, int, int], Awaitable[None]],
    stop_event: asyncio.Event,
) -> int:
    if segment_duration_ms <= 0:
        raise ValueError("Segment duration must be positive")

    if not source_path.is_file():
        raise FileNotFoundError(source_path)

    output_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = output_dir / "segments.csv"
    output_pattern = output_dir / "segment_%06d.mp4"

    command = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel", "warning",
        "-y",
        "-i", str(source_path),
        "-map", "0:v:0",
        "-map", "0:a?",
        "-c", "copy",
        "-f", "segment",
        "-segment_time", str(segment_duration_ms / 1000),
        "-reset_timestamps", "1",
        "-segment_format", "mp4",
        "-segment_list", str(manifest_path),
        "-segment_list_type", "csv",
        str(output_pattern),
    ]

    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )

    stderr_task = asyncio.create_task(process.stderr.read())

    processed = 0
    seen_files: set[str] = set()

    async def read_manifest() -> None:
        nonlocal processed

        while True:
            if stop_event.is_set():
                raise asyncio.CancelledError("Segmentation stopped")

            if manifest_path.exists():
                content = manifest_path.read_text(encoding="utf-8")

                # FFmpeg may be midway through writing the last CSV row.
                complete_content = content
                if not content.endswith("\n"):
                    complete_content = content.rsplit("\n", 1)[0] if "\n" in content else ""

                for row in csv.reader(complete_content.splitlines()):
                    if len(row) != 3:
                        raise RuntimeError(
                            f"Invalid FFmpeg manifest row: {row}"
                        )

                    filename, start_seconds, end_seconds = row

                    if filename in seen_files:
                        continue

                    expected_filename = f"segment_{processed:06d}.mp4"
                    if filename != expected_filename:
                        raise RuntimeError(
                            f"Unexpected segment filename: {filename}"
                        )

                    try:
                        start_ms = round(float(start_seconds) * 1000)
                        end_ms = round(float(end_seconds) * 1000)
                    except ValueError as exc:
                        raise RuntimeError(
                            f"Invalid segment timestamps: {row}"
                        ) from exc

                    if start_ms < 0 or end_ms <= start_ms:
                        raise RuntimeError(
                            f"Invalid segment time range: {row}"
                        )

                    segment_path = output_dir / filename

                    if not segment_path.is_file():
                        raise RuntimeError(
                            f"Manifest references missing file: {filename}"
                        )

                    await on_segment(
                        processed,
                        segment_path,
                        start_ms,
                        end_ms,
                    )

                    seen_files.add(filename)
                    processed += 1

            if process.returncode is not None:
                break

            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    async def stop_process() -> None:
        if process.returncode is None:
            process.terminate()

            try:
                await asyncio.wait_for(
                    process.wait(),
                    timeout=TERMINATE_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                logger.warning("FFmpeg did not terminate; killing process")
                process.kill()
                await process.wait()

    watcher = asyncio.create_task(read_manifest())

    try:
        while process.returncode is None:
            if watcher.done():
                await watcher
                break

            if stop_event.is_set():
                raise asyncio.CancelledError("Segmentation stopped")

            await asyncio.sleep(POLL_INTERVAL_SECONDS)

        return_code = await process.wait()
        stderr = await stderr_task

        # Always finish processing the final manifest entries.
        await watcher

        if return_code != 0:
            diagnostic = stderr.decode(
                "utf-8",
                errors="replace",
            )[-4000:]

            raise RuntimeError(
                f"FFmpeg failed with exit code {return_code}: {diagnostic}"
            )

        return processed

    except BaseException:
        await stop_process()

        if not watcher.done():
            watcher.cancel()

        await asyncio.gather(watcher, return_exceptions=True)

        if not stderr_task.done():
            stderr_task.cancel()

        await asyncio.gather(stderr_task, return_exceptions=True)

        raise
