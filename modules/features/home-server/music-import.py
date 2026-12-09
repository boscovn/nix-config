"""Split CUE+image albums and import music into beets.

Wraps `cue-split` and `beet import` so `beet import` options work properly,
CUE splits are skipped/reported cleanly on failure instead of importing unsplit
images, paths under `data/torrents` (or `-c`/`--copy`/`-M`/`--nomove`) keep
their sources intact via staged CUE splits, and invoking without paths defaults
to the Soulseek downloads directory.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

SHORT_VALUE_OPTS = {"l", "S"}
LONG_VALUE_OPTS = {"--log", "--search-id", "--quiet-fallback", "--from-logfile", "--set"}
MOVE_COPY_SHORT = {"c", "C", "m", "M"}
MOVE_COPY_LONG = {"--copy", "--nocopy", "--move", "--nomove"}
AUDIO_EXTS = {
    ".aac",
    ".aif",
    ".aiff",
    ".alac",
    ".ape",
    ".dff",
    ".dsf",
    ".flac",
    ".m4a",
    ".mp3",
    ".mpc",
    ".ogg",
    ".opus",
    ".tak",
    ".tta",
    ".wav",
    ".wma",
    ".wv",
}


@dataclass
class ParsedBeetArgs:
    beet_opts: list[str] = field(default_factory=list)
    positionals: list[str] = field(default_factory=list)
    copy: bool | None = None
    move: bool | None = None
    library: bool = False
    pretend: bool = False
    help: bool = False
    has_logfile: bool = False


def parse_beet_args(argv: list[str]) -> ParsedBeetArgs:
    """Split `beet import` options from positional path/query arguments."""
    parsed = ParsedBeetArgs()
    i = 0
    n = len(argv)
    while i < n:
        arg = argv[i]
        if arg == "--":
            parsed.positionals.extend(argv[i + 1 :])
            break

        if arg.startswith("--") and len(arg) > 2:
            opt, has_eq, _val = arg.partition("=")
            parsed.beet_opts.append(arg)
            if opt in LONG_VALUE_OPTS and not has_eq and i + 1 < n:
                i += 1
                parsed.beet_opts.append(argv[i])

            if opt == "--copy":
                parsed.copy = True
                parsed.move = False
            elif opt == "--nocopy":
                parsed.copy = False
            elif opt == "--move":
                parsed.move = True
                parsed.copy = False
            elif opt == "--nomove":
                parsed.move = False
            elif opt == "--library":
                parsed.library = True
            elif opt == "--pretend":
                parsed.pretend = True
            elif opt == "--help":
                parsed.help = True
            elif opt == "--from-logfile":
                parsed.has_logfile = True
            i += 1
            continue

        if arg.startswith("-") and len(arg) > 1:
            parsed.beet_opts.append(arg)
            j = 1
            while j < len(arg):
                ch = arg[j]
                if ch == "c":
                    parsed.copy = True
                    parsed.move = False
                elif ch == "C":
                    parsed.copy = False
                elif ch == "m":
                    parsed.move = True
                    parsed.copy = False
                elif ch == "M":
                    parsed.move = False
                elif ch == "L":
                    parsed.library = True
                elif ch == "h":
                    parsed.help = True
                elif ch in SHORT_VALUE_OPTS:
                    if j + 1 == len(arg) and i + 1 < n:
                        i += 1
                        parsed.beet_opts.append(argv[i])
                    break
                j += 1
            i += 1
            continue

        parsed.positionals.append(arg)
        i += 1

    return parsed


def strip_opts(beet_opts: list[str], short_drop: set[str], long_drop: set[str]) -> list[str]:
    """Return `beet_opts` with the given short/long options removed."""
    out: list[str] = []
    i = 0
    while i < len(beet_opts):
        arg = beet_opts[i]
        if arg.startswith("--"):
            opt = arg.partition("=")[0]
            if opt in long_drop:
                if opt in LONG_VALUE_OPTS and "=" not in arg and i + 1 < len(beet_opts):
                    i += 1
                i += 1
                continue
            out.append(arg)
            if opt in LONG_VALUE_OPTS and "=" not in arg and i + 1 < len(beet_opts):
                i += 1
                out.append(beet_opts[i])
            i += 1
            continue

        if arg.startswith("-") and len(arg) > 1:
            kept: list[str] = []
            j = 1
            takes_next = False
            while j < len(arg):
                ch = arg[j]
                if ch in SHORT_VALUE_OPTS:
                    if ch in short_drop:
                        if j + 1 == len(arg) and i + 1 < len(beet_opts):
                            i += 1
                    else:
                        kept.append(arg[j:])
                        if j + 1 == len(arg):
                            takes_next = True
                    break
                if ch not in short_drop:
                    kept.append(ch)
                j += 1
            if kept:
                out.append("-" + "".join(kept))
            if takes_next and i + 1 < len(beet_opts):
                i += 1
                out.append(beet_opts[i])
            i += 1
            continue

        out.append(arg)
        i += 1
    return out


def is_under(path: Path, parent: Path) -> bool:
    try:
        res = path.resolve()
        parent_res = parent.resolve()
    except OSError:
        return False
    return res == parent_res or parent_res in res.parents


def prune_paths(paths: list[Path], excluded: set[Path]) -> list[Path]:
    """Remove `excluded` directories from `paths`, expanding parent directories
    as needed so sibling albums still get imported."""
    if not excluded:
        return list(paths)
    result: list[Path] = []
    for path in paths:
        if not path.exists():
            continue
        res = path.resolve()
        if res in excluded or any(ex in res.parents for ex in excluded):
            continue
        if path.is_dir() and any(res in ex.parents for ex in excluded):
            for child in prune_paths(sorted(path.iterdir()), excluded):
                if child.is_dir() or child.suffix.lower() in AUDIO_EXTS:
                    result.append(child)
        else:
            result.append(path)
    return result


def run_cue_split(
    paths: list[Path],
    out_dir: Path | None = None,
    dry_run: bool = False,
) -> tuple[int, list[dict[str, object]], list[dict[str, str]]]:
    with tempfile.NamedTemporaryFile(prefix="cue-split-report-", suffix=".json", delete=False) as tf:
        report_path = Path(tf.name)
    try:
        cmd = ["cue-split", "--report-json", str(report_path)]
        if out_dir is not None:
            cmd.extend(["--out", str(out_dir)])
        if dry_run:
            cmd.append("--dry-run")
        cmd.extend(str(p) for p in paths)
        proc = subprocess.run(cmd, check=False)
        data = json.loads(report_path.read_text(encoding="utf-8")) if report_path.stat().st_size else {}
        return proc.returncode, data.get("split", []), data.get("failed", [])
    finally:
        report_path.unlink(missing_ok=True)


def run_beet_import(beet_opts: list[str], paths: list[Path]) -> int:
    cmd = ["beet", "import", *beet_opts]
    if paths:
        cmd.append("--")
        cmd.extend(str(p) for p in paths)
    return subprocess.run(cmd, check=False).returncode


def print_help(default_dir: Path, torrents_dir: Path) -> None:
    print(
        f"""Usage: music-import [BEET IMPORT OPTIONS...] [PATH...]

Splits CUE + single-file album images with cue-split, then imports into beets.
  - With no PATHs, imports from {default_dir}.
  - Paths under {torrents_dir} (or when -c/--copy/-M/--nomove is given) keep
    sources intact: CUE images are staged into a temp dir and moved from there,
    while already-split albums are imported with --copy.
  - Directories where cue-split fails are skipped and reported at the end.

All options below are forwarded to `beet import`:
""",
        flush=True,
    )
    subprocess.run(["beet", "import", "--help"], check=False)


def main() -> None:
    # Split internal config args (before `--`) from user args (after `--`).
    if "--" in sys.argv[1:]:
        sep = sys.argv.index("--", 1)
        cfg_argv = sys.argv[1:sep]
        user_argv = sys.argv[sep + 1 :]
    else:
        cfg_argv = []
        user_argv = sys.argv[1:]

    cfg_parser = argparse.ArgumentParser(add_help=False)
    cfg_parser.add_argument("--default-dir", type=Path, required=True)
    cfg_parser.add_argument("--torrents-dir", type=Path, required=True)
    cfg_parser.add_argument("--stage-parent", type=Path, required=True)
    cfg = cfg_parser.parse_args(cfg_argv)

    os.umask(0o002)
    parsed = parse_beet_args(user_argv)

    if parsed.help:
        print_help(cfg.default_dir, cfg.torrents_dir)
        sys.exit(0)

    if parsed.library:
        sys.exit(subprocess.run(["beet", "import", *user_argv], check=False).returncode)

    if not parsed.positionals and not parsed.has_logfile:
        if not cfg.default_dir.is_dir() or not any(cfg.default_dir.iterdir()):
            print(f"music-import: nothing to import in {cfg.default_dir}")
            sys.exit(0)
        parsed.positionals = [str(cfg.default_dir)]

    paths = [Path(p) for p in parsed.positionals]

    if parsed.pretend:
        if paths:
            run_cue_split(paths, dry_run=True)
        sys.exit(run_beet_import(parsed.beet_opts, paths))

    user_keep = parsed.copy is True or parsed.move is False
    user_explicit_move = parsed.move is True

    keep_paths: list[Path] = []
    inplace_paths: list[Path] = []
    for path in paths:
        if user_keep:
            keep_paths.append(path)
        elif not user_explicit_move and path.exists() and is_under(path, cfg.torrents_dir):
            print(f"music-import: keeping torrent source intact (--copy): {path}")
            keep_paths.append(path)
        else:
            inplace_paths.append(path)

    all_failed: list[dict[str, str]] = []
    rc = 0

    # 1. Non-destructive / torrent paths: stage CUE splits in a temp dir on the
    #    same filesystem as the library, and import already-split albums with --copy.
    if keep_paths:
        if parsed.copy is False and parsed.move is False:
            print(
                "music-import: --nocopy with --nomove cannot stage CUE splits; running beet import directly",
                file=sys.stderr,
            )
            rc = max(rc, run_beet_import(parsed.beet_opts, keep_paths))
        else:
            stage_parent = (
                cfg.stage_parent if cfg.stage_parent.is_dir() and os.access(cfg.stage_parent, os.W_OK) else None
            )
            with tempfile.TemporaryDirectory(prefix=".music-import-", dir=stage_parent) as stage_str:
                stage_dir = Path(stage_str)
                _split_rc, splits, failed = run_cue_split(keep_paths, out_dir=stage_dir)
                all_failed.extend(failed)

                split_dirs = {Path(str(entry["source_dir"])).resolve() for entry in splits}
                failed_dirs = {Path(entry["source_dir"]).resolve() for entry in failed}

                if splits:
                    stage_entries = sorted(stage_dir.iterdir())
                    if stage_entries:
                        stage_opts = [
                            *strip_opts(parsed.beet_opts, MOVE_COPY_SHORT, MOVE_COPY_LONG | {"--from-logfile"}),
                            "--move",
                        ]
                        rc = max(rc, run_beet_import(stage_opts, stage_entries))

                remaining_keep = prune_paths(keep_paths, split_dirs | failed_dirs)
                if remaining_keep:
                    copy_opts = list(parsed.beet_opts)
                    if not user_keep:
                        copy_opts.append("--copy")
                    rc = max(rc, run_beet_import(copy_opts, remaining_keep))

    # 2. Normal (in-place) paths: split CUE images in place, skip failed dirs.
    if inplace_paths or (parsed.has_logfile and not keep_paths):
        failed_dirs: set[Path] = set()
        split_dirs_inplace: set[Path] = set()
        if inplace_paths:
            _split_rc, splits, failed = run_cue_split(inplace_paths)
            all_failed.extend(failed)
            split_dirs_inplace = {Path(str(entry["source_dir"])).resolve() for entry in splits}
            failed_dirs = {Path(entry["source_dir"]).resolve() for entry in failed}
        # If the user passed a .cue file directly, cue-split moved it to originals:
        # hand its parent directory (where the split tracks live) to beets.
        resolved_inplace = [
            p.parent if p.suffix.lower() == ".cue" and p.parent.resolve() in split_dirs_inplace else p
            for p in inplace_paths
        ]
        remaining_inplace = prune_paths(resolved_inplace, failed_dirs)
        if remaining_inplace or parsed.has_logfile:
            rc = max(rc, run_beet_import(parsed.beet_opts, remaining_inplace))

    if all_failed:
        print("\nmusic-import: skipped directories where cue-split failed:", file=sys.stderr)
        seen: set[tuple[str, str]] = set()
        for entry in all_failed:
            key = (entry["source_dir"], entry["reason"])
            if key not in seen:
                seen.add(key)
                print(f"  - {entry['source_dir']} ({entry['reason']})", file=sys.stderr)
        rc = max(rc, 1)

    sys.exit(rc)


if __name__ == "__main__":
    main()
