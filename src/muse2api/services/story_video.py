"""Join local Muse tasks. Only the service's task store supplies file paths."""

import json
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field


class Part(BaseModel):
    task_id: str
    lines: list[Annotated[str, Field(max_length=500)]] = Field(min_length=1, max_length=5)


class Story(BaseModel):
    parts: list[Part] = Field(min_length=1, max_length=60)
    captions: bool = True


def stamp(cs):
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def subtitles(lines, seconds):
    # Approximate word timing, with four words per caption above TikTok controls.
    script = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Story,Arial,56,&H0047E6FF,&H00FFFFFF,&H001C1122,&H88000000,-1,0,0,0,100,100,0,0,1,4,2,2,55,75,255,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    step = 100 * seconds / len(lines)
    for index, line in enumerate(lines):
        words = line.translate(str.maketrans("", "", "{}\\")).split()
        for start in range(0, len(words), 4):
            end = min(start + 4, len(words))
            a, b = (round(step * (index + i / len(words))) for i in (start, end))
            text = " ".join(
                rf"{{\k{max(1, round(step / len(words)))}}}{w}" for w in words[start:end]
            )
            script += f"Dialogue: 0,{stamp(a)},{stamp(b)},Story,,0,0,0,,{text}\n"
    return script


def assemble(story, lookup, media_dir):
    root = Path(media_dir).resolve()
    name = f"story-{uuid.uuid4().hex}.mp4"
    with tempfile.TemporaryDirectory(dir=root) as folder:
        temp = Path(folder)

        def run(*args):
            return subprocess.run(
                args,
                cwd=temp,
                check=True,
                capture_output=True,
                timeout=300,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout

        files = []
        for i, part in enumerate(story.parts):
            task = lookup(part.task_id) or {}
            source = (root / (task.get("result") or {}).get("filename", "")).resolve()
            if (
                task.get("kind") != "video"
                or task.get("status") != "completed"
                or source.parent != root
                or not source.is_file()
                or source.suffix.lower() not in {".mp4", ".webm", ".mov"}
            ):
                raise HTTPException(400, f"Đoạn {i + 1} chưa hoàn tất hoặc thiếu tệp.")
            info = json.loads(
                run(
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration:stream=codec_type",
                    "-of",
                    "json",
                    source,
                )
            )
            seconds = float(info["format"]["duration"])
            vf = "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30"
            if story.captions:
                (temp / "words.ass").write_text(subtitles(part.lines, seconds), encoding="utf8")
                vf += ",ass=words.ass"
            silent = (
                []
                if any(s["codec_type"] == "audio" for s in info["streams"])
                else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            )
            run(
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-i",
                source,
                *silent,
                "-map",
                "0:v:0",
                "-map",
                "1:a:0" if silent else "0:a:0",
                "-vf",
                vf,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-af",
                "apad",
                "-t",
                str(seconds),
                f"{i}.mp4",
            )
            files.append(f"file '{i}.mp4'\n")
        (temp / "list.txt").write_text("".join(files), encoding="ascii")
        run(
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "concat",
            "-i",
            "list.txt",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            "final.mp4",
        )
        (temp / "final.mp4").replace(root / name)
    return name
