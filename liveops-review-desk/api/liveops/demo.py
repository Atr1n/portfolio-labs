import math
import random
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from .models import Draft


@dataclass(frozen=True)
class DemoCase:
    key: str
    filename: str
    draft: Draft
    palette: tuple[str, str, str]
    missing_end_date: bool = False
    fail_first: bool = False
    approved: bool = False


CASES = (
    DemoCase(
        "aurora", "aurora-run.png",
        Draft(title="Aurora Run", game="Starborne", event_type="challenge",
              starts_on="2026-11-22", ends_on="2026-12-02", reward="Aurora Trail"),
        ("#071b32", "#204877", "#63e6c8"),
        approved=True,
    ),
    DemoCase(
        "frostline", "frostline-cup.png",
        Draft(title="Frostline Cup", game="Tundra Legends", event_type="tournament",
              starts_on="2026-12-03", ends_on="2026-12-06", reward="2,500 Frost Shards"),
        ("#091e3c", "#32538c", "#a3d7ff"),
        fail_first=True,
    ),
    DemoCase(
        "neon", "neon-vault-drop.png",
        Draft(title="Neon Vault Drop", game="Night Circuit", event_type="offer",
              starts_on="2026-11-29", ends_on="2026-12-01", reward="Chrome Vault Key"),
        ("#261237", "#6b2d70", "#ffa6e7"),
        missing_end_date=True,
    ),
    DemoCase(
        "skybreak", "skybreak-clash.png",
        Draft(title="Skybreak Clash", game="Aether Arena", event_type="tournament",
              starts_on="2026-11-28", ends_on="2026-12-04", reward="1,200 Aether Crystals"),
        ("#160d31", "#4f337d", "#dcc3ff"),
    ),
)
CASE_BY_KEY = {case.key: case for case in CASES}


class ExtractionFailed(Exception):
    pass


def extract_demo(case_key: str | None, attempt: int) -> dict | None:
    if case_key is None:
        return None

    case = CASE_BY_KEY[case_key]
    if case.fail_first and attempt == 1:
        raise ExtractionFailed("The simulated model timed out. Retry extraction or enter the fields manually.")
    result = case.draft.model_dump(mode="json")
    if case.missing_end_date:
        result["ends_on"] = None
    return result


def screenshot(case: DemoCase) -> bytes:
    """Render a fictional game event screen with dates that match the fixture."""
    width, height = 720, 780
    dark, middle, accent = case.palette
    image = Image.new("RGB", (width, height), dark)
    draw = ImageDraw.Draw(image)
    color = tuple(int(middle[i:i + 2], 16) for i in (1, 3, 5))
    base = tuple(int(dark[i:i + 2], 16) for i in (1, 3, 5))
    for y in range(height):
        strength = 0.84 * math.sin(math.pi * y / height) ** 1.5
        draw.line((0, y, width, y), fill=tuple(round(a + (b - a) * strength) for a, b in zip(base, color)))

    rng = random.Random(case.key)
    for _ in range(145):
        x, y = rng.randrange(width), rng.randrange(62, 505)
        size = rng.choices([1, 2, 3], weights=[6, 2, 1])[0]
        draw.ellipse((x, y, x + size, y + size), fill=accent if size == 3 else middle)

    draw.ellipse((228, 114, 492, 378), outline=middle, width=3)
    draw.ellipse((246, 132, 474, 360), outline=accent, width=1)
    for offset, tone in [(0, middle), (65, dark)]:
        points = [(-22, 474 + offset)]
        points += [(x, rng.randrange(290, 455) + offset) for x in range(0, width + 96, 96)]
        points += [(width, 565), (0, 565)]
        draw.polygon(points, fill=tone)

    a, b, c, d = (360, 117), (460, 240), (360, 355), (260, 240)
    draw.polygon((a, b, c, d), fill=accent)
    draw.polygon((a, (360, 216), c, d), fill=middle)
    draw.polygon(((360, 216), b, c), fill="#a682df" if case.key == "skybreak" else accent)
    draw.line((a, b, c, d, a), fill="#fcf5ff", width=3)
    draw.line((d, (360, 216), b), fill="#fcf5ff", width=2)

    def center(y: int, value: str, size: int, fill: str):
        draw.text((width / 2, y), value, anchor="mt", font=ImageFont.load_default(size=size), fill=fill)

    draw.rectangle((0, 0, width, 60), fill=dark)
    center(21, case.draft.game.upper(), 22, "#f4ebff")
    center(443, "LIMITED-TIME EVENT", 19, accent)
    center(476, case.draft.title.upper(), 48, "#fff8ff")
    start = case.draft.starts_on.strftime("%b %d").upper()
    end = case.draft.ends_on.strftime("%b %d").upper()
    center(548, f"{start}  TO  {end}  /  {case.draft.starts_on.year}", 23, "#e5d7f7")

    draw.rounded_rectangle((95, 604, 625, 682), radius=15, fill=dark, outline=accent, width=2)
    center(619, "EVENT REWARD", 14, accent)
    center(644, case.draft.reward, 23, "#fff8ff")
    draw.rounded_rectangle((225, 708, 495, 757), radius=9, fill=accent)
    center(725, "VIEW EVENT", 18, dark)

    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
