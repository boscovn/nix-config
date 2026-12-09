"""Split CUE + single-file album images into one FLAC per track.

Usage: cue-split [--out DIR] [--dry-run] [--report-json FILE] [--originals DIR] PATH...

Every .cue under PATH that describes an image (one audio FILE, several TRACKs)
is split with unflac, tagged from the cue. In place, the image, its cue(s) and
rip sidekicks (.log/.accurip/.m3u) are then moved to --originals (keeping their
path relative to its parent), so players don't list the album twice. With --out
the tracks and cover art go to DIR/<relative path> and the sources are left
alone (torrents keep seeding).

Cues that list one file per track are already split and skipped.
"""

import argparse
import codecs
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

AUDIO = {".flac", ".wav", ".ape", ".wv", ".tta", ".aiff", ".aif", ".tak", ".m4a"}
COVER = {".jpg", ".jpeg", ".png", ".webp"}
SIDEKICK = {".log", ".accurip", ".m3u", ".m3u8"}
NAMING = "{{printf .Input.TrackNumberFmt .Track.Number}} - {{.Track.Title | Elem}}"
FILE_RE = re.compile(r'^\s*FILE\s+(?:"(.*)"|(\S+))\s+(\S+)\s*$', re.IGNORECASE)
TRACK_RE = re.compile(r"^\s*TRACK\s+\d+\s+(\S+)", re.IGNORECASE)
INDEX_RE = re.compile(r"^(\s*INDEX\s+)(\d+)(\s+)\S+", re.IGNORECASE)


@dataclass
class CueImage:
    file_name: str
    file_type: str
    lines: list[str]
    file_line_index: int
    tracks: int


def warn(msg: str) -> None:
    print(f"cue-split: {msg}", file=sys.stderr)


def decode(raw: bytes) -> str:
    # Rippers write UTF-8 (sometimes with a BOM), UTF-16, or the Windows code page.
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def parse_image_cue(lines: list[str]) -> CueImage | None:
    """Parse a CUE sheet and return a CueImage if it describes one multi-track
    audio image, else None (already one file per track, or single-track).

    Non-audio FILE/TRACK entries (e.g. CD-Extra DATA tracks) are stripped so
    unflac only sees the audio image.
    """
    header: list[str] = []
    sections: list[tuple[re.Match[str], list[str]]] = []
    current_match: re.Match[str] | None = None
    current_lines: list[str] = []

    for line in lines:
        m = FILE_RE.match(line)
        if m:
            if current_match is not None:
                sections.append((current_match, current_lines))
            current_match = m
            current_lines = [line]
        elif current_match is None:
            header.append(line)
        else:
            current_lines.append(line)
    if current_match is not None:
        sections.append((current_match, current_lines))

    audio_sections: list[tuple[re.Match[str], list[str], int]] = []
    for match, sec_lines in sections:
        kept = [sec_lines[0]]
        audio_tracks = 0
        in_data_track = False
        for line in sec_lines[1:]:
            tm = TRACK_RE.match(line)
            if tm:
                if tm.group(1).upper() == "AUDIO":
                    in_data_track = False
                    audio_tracks += 1
                else:
                    in_data_track = True
            if not in_data_track:
                kept.append(line)
        if audio_tracks > 0:
            audio_sections.append((match, kept, audio_tracks))

    if len(audio_sections) != 1 or audio_sections[0][2] < 2:
        return None

    match, kept, tracks = audio_sections[0]
    return CueImage(
        file_name=match.group(1) or match.group(2),
        file_type=match.group(3),
        lines=header + kept,
        file_line_index=len(header),
        tracks=tracks,
    )


def resolve_audio(cue: Path, name: str) -> Path | None:
    """Resolve the audio image referenced by a CUE sheet.

    Tries exact match, case-insensitive name, same stem (e.g. FILE "CD1.wav"
    with CD1.flac on disk, even in multi-disc dirs), cue stem (including
    Album.flac.cue), and finally the directory's sole audio file (bad charset
    round-trips).
    """
    basename = re.split(r"[/\\]", name)[-1]
    named = cue.parent / basename
    if named.is_file():
        return named

    audio = sorted(p for p in cue.parent.iterdir() if p.is_file() and p.suffix.lower() in AUDIO)
    if not audio:
        return None

    low_name = basename.lower()
    exact_ci = [p for p in audio if p.name.lower() == low_name]
    if len(exact_ci) == 1:
        return exact_ci[0]

    file_stem = Path(basename).stem.lower()
    by_file_stem = [p for p in audio if p.stem.lower() == file_stem]
    if len(by_file_stem) == 1:
        return by_file_stem[0]

    cue_stems = {cue.stem.lower()}
    inner = Path(cue.stem)
    if inner.suffix.lower() in AUDIO:
        cue_stems.add(inner.stem.lower())
    by_cue_stem = [p for p in audio if p.stem.lower() in cue_stems]
    if len(by_cue_stem) == 1:
        return by_cue_stem[0]

    return audio[0] if len(audio) == 1 else None


def append_gaps(lines: list[str]) -> list[str]:
    """unflac drops the audio between a track's INDEX 00 and INDEX 01 (the
    gap). Without INDEX 00 lines each gap stays at the end of the previous
    track, as EAC's "gaps appended" rips do; the first track starts at 0 so
    a hidden pregap isn't lost either."""
    result, first = [], True
    for line in lines:
        m = INDEX_RE.match(line)
        if m and int(m.group(2)) == 0:
            continue
        if m and int(m.group(2)) == 1 and first:
            line = f"{m.group(1)}{m.group(2)}{m.group(3)}00:00:00"
            first = False
        result.append(line)
    return result


def safe_move(src: Path, dest_dir: Path) -> None:
    """Move src into dest_dir without silently overwriting an existing file."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if dest.exists():
        i = 1
        while (candidate := dest_dir / f"{src.stem}.{i}{src.suffix}").exists():
            i += 1
        dest = candidate
    shutil.move(src, dest)


def copy_covers(src_dir: Path, dst_dir: Path) -> None:
    if not src_dir.is_dir():
        return
    dst_dir.mkdir(parents=True, exist_ok=True)
    for path in src_dir.iterdir():
        if path.is_file() and path.suffix.lower() in COVER:
            target = dst_dir / path.name
            if not target.exists():
                shutil.copy2(path, target)


def originals_dest(src_dir: Path, originals: Path) -> Path:
    try:
        rel = src_dir.resolve().relative_to(originals.parent.resolve())
    except ValueError:
        rel = Path(src_dir.name)
    return originals / rel


def stage_target(root: Path, src_dir: Path, out: Path) -> Path:
    root_res = root.resolve()
    src_res = src_dir.resolve()
    if root.is_file() or root_res == src_res:
        rel = Path(src_res.name)
    else:
        rel = Path(root_res.name) / src_res.relative_to(root_res)
    return out / rel


def pick_primary_cue(image: Path, entries: list[tuple[Path, Path, CueImage]]) -> tuple[Path, Path, CueImage]:
    image_stems = {image.stem.lower(), image.name.lower()}

    def key(entry: tuple[Path, Path, CueImage]) -> tuple[bool, bool, int, str]:
        _root, cue, _parsed = entry
        low = cue.name.lower()
        return ("noncompliant" in low, cue.stem.lower() not in image_stems, len(cue.name), cue.name)

    return min(entries, key=key)


def split_image(
    root: Path,
    cue: Path,
    all_cues: list[Path],
    image: Path,
    parsed: CueImage,
    out: Path | None,
    originals: Path,
    multi_image_dir: bool,
    dry_run: bool,
) -> tuple[bool, Path, str]:
    base_target = stage_target(root, cue.parent, out) if out else cue.parent
    target = base_target / image.stem if multi_image_dir else base_target

    if dry_run:
        print(f"[dry-run] {cue.parent}: would split {image.name} ({parsed.tracks} tracks) -> {target}")
        return True, target, ""

    target.mkdir(parents=True, exist_ok=True)
    lines = list(parsed.lines)

    with (
        tempfile.TemporaryDirectory() as cue_tmp,
        tempfile.TemporaryDirectory(prefix=".cue-split-", dir=target) as out_tmp,
    ):
        # unflac resolves FILE next to the cue: give it a UTF-8 copy that
        # names a link to the image (and keeps the gaps).
        link = Path(cue_tmp) / f"image{image.suffix}"
        link.symlink_to(image.resolve())
        lines[parsed.file_line_index] = f'FILE "{link.name}" {parsed.file_type}'
        tmp_cue = Path(cue_tmp) / "image.cue"
        tmp_cue.write_text("\n".join(append_gaps(lines)) + "\n", encoding="utf-8")
        result = subprocess.run(
            ["unflac", "-q", "-o", out_tmp, "-n", NAMING, str(tmp_cue)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        produced = sorted(p for p in Path(out_tmp).iterdir() if p.is_file() and p.suffix.lower() == ".flac")
        if result.returncode != 0 or len(produced) != parsed.tracks:
            detail = (result.stderr or result.stdout).strip()
            reason = f"split failed ({len(produced)} of {parsed.tracks} tracks)"
            warn(f"{cue}: {reason}")
            if detail:
                for err_line in detail.splitlines():
                    warn(f"  unflac: {err_line}")
            if out:
                try:
                    target.rmdir()
                except OSError:
                    pass
            return False, target, reason

        for track in produced:
            track.rename(target / track.name)

    print(f"{cue.parent}: {parsed.tracks} tracks")

    if out:
        copy_covers(cue.parent, base_target)
        # Multi-disc album with cover art in the parent album directory.
        out_res = out.resolve()
        if cue.parent.resolve() != root.resolve() and out_res in base_target.parent.resolve().parents:
            copy_covers(cue.parent.parent, base_target.parent)
    else:
        dest = originals_dest(cue.parent, originals)
        to_move = {image, *all_cues}
        stems = {image.stem.lower(), *(c.stem.lower() for c in all_cues)}
        for path in cue.parent.iterdir():
            if path.is_file() and path.suffix.lower() in SIDEKICK and path.stem.lower() in stems:
                to_move.add(path)
        for path in sorted(to_move):
            if path.exists():
                safe_move(path, dest)

    return True, target, ""


def find_cues(root: Path, originals_res: Path) -> list[Path]:
    if root.is_file():
        return [root] if root.suffix.lower() == ".cue" else []
    cues: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        if current.resolve() == originals_res or originals_res in current.resolve().parents:
            dirnames.clear()
            continue
        dirnames[:] = sorted(d for d in dirnames if (current / d).resolve() != originals_res)
        for name in sorted(filenames):
            if Path(name).suffix.lower() == ".cue":
                cues.append(current / name)
    return cues


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write tracks here, keep sources")
    parser.add_argument("--dry-run", "-n", action="store_true", help="report what would be split without writing")
    parser.add_argument("--report-json", type=Path, help="write machine-readable JSON split report to FILE")
    parser.add_argument(
        "--originals",
        type=Path,
        required=True,
        help="where in-place splits move the image, cue and rip logs",
    )
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    # Shared media tree: group-writable, like its other writers.
    os.umask(0o002)

    originals_res = args.originals.resolve()
    ok = True
    split_report: list[dict[str, object]] = []
    failed_report: list[dict[str, str]] = []
    failed_dirs: set[Path] = set()
    succeeded_dirs: set[Path] = set()

    # Collect image cues and group duplicates pointing to the same image.
    groups: dict[Path, list[tuple[Path, Path, CueImage]]] = defaultdict(list)
    seen_cues: set[Path] = set()

    for root in args.paths:
        if not root.exists():
            warn(f"{root}: not found")
            failed_report.append({"source_dir": str(root.resolve()), "cue": str(root), "reason": "path not found"})
            ok = False
            continue
        cues = find_cues(root, originals_res)

        for cue in cues:
            cue_res = cue.resolve()
            if cue_res in seen_cues or originals_res in cue_res.parents:
                continue
            seen_cues.add(cue_res)

            parsed = parse_image_cue(decode(cue.read_bytes()).splitlines())
            if parsed is None:
                continue
            image = resolve_audio(cue, parsed.file_name)
            if image is None:
                reason = f"audio file {parsed.file_name!r} not found"
                warn(f"{cue}: {reason}")
                failed_dirs.add(cue.parent.resolve())
                failed_report.append({"source_dir": str(cue.parent.resolve()), "cue": str(cue), "reason": reason})
                ok = False
                continue
            groups[image.resolve()].append((root, cue, parsed))

    dir_image_counts: dict[Path, int] = defaultdict(int)
    for image_res, entries in groups.items():
        _root, cue, _parsed = pick_primary_cue(image_res, entries)
        dir_image_counts[cue.parent.resolve()] += 1

    for image_res, entries in groups.items():
        root, primary_cue, parsed = pick_primary_cue(image_res, entries)
        all_cues = [cue for _r, cue, _p in entries]
        parent_res = primary_cue.parent.resolve()
        multi = dir_image_counts[parent_res] > 1

        success, target, reason = split_image(
            root=root,
            cue=primary_cue,
            all_cues=all_cues,
            image=image_res,
            parsed=parsed,
            out=args.out,
            originals=args.originals,
            multi_image_dir=multi,
            dry_run=args.dry_run,
        )
        if success:
            succeeded_dirs.add(parent_res)
            split_report.append(
                {
                    "source_dir": str(parent_res),
                    "target_dir": str(target.resolve()) if target.exists() else str(target),
                    "tracks": parsed.tracks,
                }
            )
        else:
            failed_dirs.add(parent_res)
            failed_report.append({"source_dir": str(parent_res), "cue": str(primary_cue), "reason": reason})
            ok = False

    # Move remaining rip sidekicks (.log/.accurip/.m3u) in directories where all splits succeeded.
    if not args.out and not args.dry_run:
        for src_dir in sorted(succeeded_dirs - failed_dirs):
            dest = originals_dest(src_dir, args.originals)
            for path in sorted(src_dir.iterdir()):
                if path.is_file() and path.suffix.lower() in SIDEKICK:
                    safe_move(path, dest)

    if args.report_json:
        args.report_json.write_text(
            json.dumps({"split": split_report, "failed": failed_report}, indent=2) + "\n",
            encoding="utf-8",
        )

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
