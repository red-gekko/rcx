from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "bloodhound-WIP.txt"
OUTPUT = ROOT / "volumes"

CUTOFF_MARKER = "////"
RESUME_MARKER = "\\\\"

DIVIDER_RE = re.compile(r'^[\s\u00A0]*_+[\s\u00A0]*$')
SCENE_HEADER_RE = re.compile(r'^[\s\u00A0]*SCENE[\s\u00A0]*$', re.IGNORECASE)
VOLUME_RE = re.compile(r'^[\s\u00A0]*VOLUME\s*[-–—]\s*(.+?)\s*$', re.IGNORECASE)
EPISODE_RE = re.compile(r'^[\s\u00A0]*EPISODE\s*[-–—]\s*(.+?)\s*$', re.IGNORECASE)


# ── Parsing (unchanged from split-story.py) ────────────────────────────────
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
                or candidate == RESUME_MARKER):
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
        if current_episode is not None:
            current_episode['scenes'].append({'name': name or '', 'lines': list(scene_buffer)})
        in_scene = False
        scene_buffer = []

    for raw_line in lines:
        trimmed = raw_line.strip()

        if trimmed == CUTOFF_MARKER:
            if not ignore_cutoff:
                redacting = True
            continue
        if trimmed == RESUME_MARKER:
            redacting = False
            continue
        if redacting:
            continue

        m = VOLUME_RE.match(raw_line)
        if m:
            flush_scene(resolve_scene_name_from_buffer())
            current_episode = None
            current_volume = {'name': m.group(1).strip(), 'episodes': []}
            volumes.append(current_volume)
            continue

        m = EPISODE_RE.match(raw_line)
        if m:
            flush_scene(resolve_scene_name_from_buffer())
            if current_volume is None:
                current_volume = {'name': 'Unassigned', 'episodes': []}
                volumes.append(current_volume)
            current_episode = {'name': m.group(1).strip(), 'scenes': []}
            current_volume['episodes'].append(current_episode)
            continue

        if DIVIDER_RE.match(raw_line):
            if in_scene:
                flush_scene(resolve_scene_name_from_buffer())
            continue

        if SCENE_HEADER_RE.match(raw_line):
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
            scene_buffer = []
            continue

        if in_scene:
            scene_buffer.append(raw_line)

    if in_scene:
        flush_scene(resolve_scene_name_from_buffer())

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
        out.append(trimmed)
    return out


def format_volume(vol):
    out = []
    out.append('VOLUME - ' + vol['name'])
    out.append('=' * 60)
    out.append('')

    for ep_idx, ep in enumerate(vol['episodes']):
        if ep_idx > 0:
            out.append('')
        out.append('EPISODE - ' + ep['name'])
        out.append('=' * 60)
        out.append('')

        body = []
        for idx, scene in enumerate(ep['scenes']):
            if idx > 0:
                body.append('')
            formatted = format_scene_lines(scene)
            while formatted and formatted[-1] == '':
                formatted.pop()
            body.extend(formatted)

        while body and body[0] == '':
            body.pop(0)
        while body and body[-1] == '':
            body.pop()

        out.extend(body)
        out.append('')

    while out and out[-1] == '':
        out.pop()
    return '\n'.join(out) + '\n'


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
        fname = f"Volume {vol_num} - {sanitise(vol['name'])}.txt"
        (OUTPUT / fname).write_text(format_volume(vol), encoding='utf-8')
        total += 1

    print(f"Generated {total} volume file(s).")


if __name__ == '__main__':
    split_story()