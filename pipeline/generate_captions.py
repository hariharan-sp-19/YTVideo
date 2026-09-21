"""Word-timed dynamic captions (ASS subtitles) for vertical short videos."""
import json

MAX_WORDS_PER_CHUNK = 5
MAX_CHARS_PER_CHUNK = 34
GAP_TO_END_CHUNK = 0.6  # seconds of silence that forces a new chunk


def _load_words(project):
    data = json.loads(project.timestamps.read_text(encoding="utf-8"))
    words = []
    for word in data.get("word_segments", []):
        if "start" not in word or "end" not in word:
            continue
        text = str(word.get("word", "")).strip()
        if not text:
            continue
        words.append({"text": text, "start": float(word["start"]), "end": float(word["end"])})
    return words


def _chunk_words(words):
    chunks = []
    current = []
    current_len = 0
    for word in words:
        starts_new = False
        if current:
            gap = word["start"] - current[-1]["end"]
            if (
                len(current) >= MAX_WORDS_PER_CHUNK
                or current_len + len(word["text"]) + 1 > MAX_CHARS_PER_CHUNK
                or gap > GAP_TO_END_CHUNK
            ):
                starts_new = True
        if starts_new:
            chunks.append(current)
            current = []
            current_len = 0
        current.append(word)
        current_len += len(word["text"]) + 1
    if current:
        chunks.append(current)
    return chunks


def _format_timestamp(seconds):
    if seconds < 0:
        seconds = 0.0
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    centiseconds = round((secs - int(secs)) * 100)
    if centiseconds == 100:
        centiseconds = 0
        secs += 1
    return f"{hours}:{minutes:02d}:{int(secs):02d}.{centiseconds:02d}"


def _escape_ass_text(text):
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def build_ass(chunks, width, height):
    font_size = max(30, round(width * 0.068))
    margin_v = round(height * 0.24)
    margin_lr = round(width * 0.06)
    outline = max(2, round(font_size * 0.055))
    shadow = max(1, round(outline * 0.5))

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Caption,Arial Black,{font_size},&H00FFFFFF,&H000000FF,"
        f"&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,{outline},{shadow},"
        f"2,{margin_lr},{margin_lr},{margin_v},1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
    )

    lines = []
    for chunk in chunks:
        start = _format_timestamp(chunk[0]["start"])
        end = _format_timestamp(chunk[-1]["end"])
        text = _escape_ass_text(" ".join(w["text"] for w in chunk).upper())
        lines.append(f"Dialogue: 0,{start},{end},Caption,,0,0,0,,{text}")

    return header + "\n".join(lines) + "\n"


def generate_captions(project, width, height):
    """Build captions/captions.ass from word-level timestamps. Returns the path, or None if no words."""
    words = _load_words(project)
    if not words:
        return None

    chunks = _chunk_words(words)
    ass_content = build_ass(chunks, width, height)

    captions_dir = project.root / "captions"
    captions_dir.mkdir(parents=True, exist_ok=True)
    captions_path = captions_dir / "captions.ass"
    captions_path.write_text(ass_content, encoding="utf-8")
    return captions_path
