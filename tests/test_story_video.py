import shutil
import subprocess

import pytest
from fastapi import HTTPException

from muse2api.services.story_video import Story, assemble


def test_missing_task(tmp_path):
    with pytest.raises(HTTPException):
        assemble(Story(parts=[dict(task_id="bad", lines=["x"])]), lambda _: None, tmp_path)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_render(tmp_path):
    for i in range(2):
        audio = ["-f", "lavfi", "-i", "sine=frequency=330:d=1"] if i else []
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=180x320:d=1",
                *audio,
                str(tmp_path / f"{i}.mp4"),
            ],
            check=True,
        )
    story = Story(parts=[dict(task_id=str(i), lines=["Minh đứng dưới cơn mưa."]) for i in range(2)])

    def lookup(key):
        return dict(kind="video", status="completed", result={"filename": key + ".mp4"})

    out = tmp_path / assemble(story, lookup, tmp_path)
    result = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height:format=duration",
            "-of",
            "json",
            str(out),
        ]
    )
    import json

    info = json.loads(result)
    assert [s["codec_type"] for s in info["streams"]] == ["video", "audio"]
    assert info["streams"][0]["height"] == 1280
    assert abs(float(info["format"]["duration"]) - 2) < 0.2
