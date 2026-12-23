from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "codex-WIP.txt"
OUTPUT = ROOT / "scenes"

CUTOFF_MARKER = "////"
RESUME_MARKER = "\\\\"

DIVIDER_RE = re.compile(r'^[\s\u00A0]*_+[\s\u00A0]*$')
SCENE_HEADER_RE = re.compile(
    r'^[\s\u00A0]*SCENE(?:[\s\u00A0]*[-–—][\s\u00A0]*(.+?))?[\s\u00A0]*$',
    re.IGNORECASE,
)
VOLUME_RE = re.compile(r'^[\s\u00A0]*VOLUME\s*[-–—]\s*(.+?)\s*$', re.IGNORECASE)
EPISODE_RE = re.compile(r'^[\s\u00A0]*EPISODE\s*[-–—]\s*(.+?)\s*$', re.IGNORECASE)


# ── Parsing ────────────────────────────────────────────────────────────────
def parse_manuscript(text, ignore_cutoff):
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    volumes = []
    current_volume = None
    current_episode = None

    in_scene = False
    scene_buffer = []
    redacting = False

    def resolve_scene_name_from_buffer():
        while scene_buffer and scene_buffer[-1].strip() == '':
            scene_buffer.pop()
        if not scene_buffer:
            return ''
        candidate = scene_buffer[-1].strip()
        if (not candidate
                or DIVIDER_RE.match(candidate)
                or SCENE_HEADER_RE.match(candidate)
                or VOLUME_RE.match(candidate)
                or EPISODE_RE.match(candidate)
                or candidate == CUTOFF_MARKER
                or candidate == RESUME_MARKER
                or candidate.startswith('__SCENE_NAME__:')):
            return ''
        if len(candidate) > 80:
            return ''
        if re.search(r'[,;]$', candidate):
            return ''
        scene_buffer.pop()
        while scene_buffer and scene_buffer[-1].strip() == '':
            scene_buffer.pop()
        return candidate

    def flush_scene(name):
        nonlocal in_scene, scene_buffer
        if not in_scene:
            return
        explicit = ''
        if scene_buffer and scene_buffer[0].startswith('__SCENE_NAME__:'):
            explicit = scene_buffer.pop(0).split(':', 1)[1].strip()
        if not explicit:
            explicit = name or ''
        if current_episode is not None:
            current_episode['scenes'].append({'name': explicit, 'lines': list(scene_buffer)})
        in_scene = False
        scene_buffer = []

    for i, raw_line in enumerate(lines):
        trimmed = raw_line.strip()

        # Cutoff only redacts if a resume marker appears later in the file.
        if trimmed == CUTOFF_MARKER:
            if not ignore_cutoff:
                if any(l.strip() == RESUME_MARKER for l in lines[i + 1:]):
                    redacting = True
            continue
        if trimmed == RESUME_MARKER:
            redacting = False
            continue
        if redacting:
            continue

        # VOLUME
        m = VOLUME_RE.match(raw_line)
        if m:
            flush_scene(resolve_scene_name_from_buffer())
            current_episode = None
            current_volume = {'name': m.group(1).strip(), 'episodes': []}
            volumes.append(current_volume)
            continue

        # EPISODE
        m = EPISODE_RE.match(raw_line)
        if m:
            flush_scene(resolve_scene_name_from_buffer())
            if current_volume is None:
                current_volume = {'name': 'Unassigned', 'episodes': []}
                volumes.append(current_volume)
            current_episode = {'name': m.group(1).strip(), 'scenes': []}
            current_volume['episodes'].append(current_episode)
            continue

        # divider
        if DIVIDER_RE.match(raw_line):
            if in_scene:
                flush_scene(resolve_scene_name_from_buffer())
            continue

        # SCENE marker (bare or with "- Name")
        m = SCENE_HEADER_RE.match(raw_line)
        if m:
            if in_scene:
                flush_scene(resolve_scene_name_from_buffer())
            if current_episode is None:
                if current_volume is None:
                    current_volume = {'name': 'Unassigned', 'episodes': []}
                    volumes.append(current_volume)
                current_episode = {
                    'name': f"Episode {len(current_volume['episodes']) + 1}",
                    'scenes': [],
                }
                current_volume['episodes'].append(current_episode)
            in_scene = True
            scene_buffer = ['__SCENE_NAME__:' + (m.group(1) or '').strip()]
            continue

        # ordinary content
        if in_scene:
            scene_buffer.append(raw_line)

    if in_scene:
        flush_scene(resolve_scene_name_from_buffer())

    # trim leading/trailing blanks in each scene
    for vol in volumes:
        for ep in vol['episodes']:
            for scene in ep['scenes']:
                while scene['lines'] and scene['lines'][0].strip() == '':
                    scene['lines'].pop(0)
                while scene['lines'] and scene['lines'][-1].strip() == '':
                    scene['lines'].pop()

    return volumes


# ── Formatting ─────────────────────────────────────────────────────────────
def format_scene_lines(scene):
    out = []
    for raw in scene['lines']:
        trimmed = raw.strip()
        if DIVIDER_RE.match(raw):
            continue
        if trimmed in (CUTOFF_MARKER, RESUME_MARKER):
            continue
        if trimmed == '.':
            continue
        out.append(trimmed)
    return out


def format_scene_file(scene):
    body = format_scene_lines(scene)
    while body and body[-1] == '':
        body.pop()
    while body and body[0] == '':
        body.pop(0)
    return '\n'.join(body) + '\n'


def sanitise(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1F]', '', name)
    name = re.sub(r'\s+', ' ', name)
    name = re.sub(r'^\.+', '', name)
    name = re.sub(r'[. ]+$', '', name)
    return name.strip() or 'Untitled'


# ── Main ───────────────────────────────────────────────────────────────────
def split_story():
    text = SOURCE.read_text(encoding='utf-8')
    volumes = parse_manuscript(text, False)

    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)

    total = 0
    for vol_num, vol in enumerate(volumes):
        vol_dir = OUTPUT / f"Volume {vol_num} - {sanitise(vol['name'])}"
        vol_dir.mkdir()
        if not vol['episodes']:
            (vol_dir / '_NO_EPISODES_FOUND.txt').write_text(
                f"No EPISODE headers were found under this volume.\n"
                f"Volume: {vol['name']}\n", encoding='utf-8')
            continue

        for ep_num, ep in enumerate(vol['episodes'], start=1):
            ep_dir = vol_dir / f"Episode {ep_num} - {sanitise(ep['name'])}"
            ep_dir.mkdir()
            if not ep['scenes']:
                (ep_dir / '_NO_SCENES_FOUND.txt').write_text(
                    f"No SCENE markers were found in this episode.\n"
                    f"Episode: {ep['name']}\n", encoding='utf-8')
                continue

            for sc_num, scene in enumerate(ep['scenes'], start=1):
                label = f"Scene {sc_num}"
                if scene['name']:
                    label += f" - {sanitise(scene['name'])}"
                fname = f"{label}.txt"
                (ep_dir / fname).write_text(format_scene_file(scene), encoding='utf-8')
                total += 1

    print(f"Generated {total} scene file(s).")


if __name__ == '__main__':
    split_story()