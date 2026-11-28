#!/usr/bin/env python3
"""Stage the core, or package a ROM-free release or private hardware test."""
import argparse
import datetime
import subprocess
import sys
import hashlib
import json
import zipfile
import zlib
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="write a private SD-card test ZIP")
    parser.add_argument("--roms", type=Path, help="local folder containing the catalog ROMs and ssio.prom")
    parser.add_argument("--release-zip", type=Path, help="write a public ROM-free release ZIP")
    args = parser.parse_args()
    if bool(args.zip) != bool(args.roms):
        parser.error("Use --zip and --roms together for the private test bundle")
    if args.release_zip and (args.zip or args.roms):
        parser.error("--release-zip cannot be combined with private bundle options")
    metadata = json.loads((ROOT / "metadata/core.json").read_text())
    # Packaged core.json gets today's metadata.release_date (the repo copy has none).
    metadata["metadata"]["release_date"] = datetime.date.today().isoformat()
    stamped = ROOT / "build/core.json"
    stamped.parent.mkdir(parents=True, exist_ok=True)
    stamped.write_text(json.dumps(metadata, indent=4, ensure_ascii=False) + "\n")
    def metadata_file(name):
        return stamped if name == "core.json" else ROOT / "metadata" / name
    core_id = metadata["metadata"]["id"]
    bit_name = metadata["bitstreams"][0]["filename"]
    build = ROOT / "build/MCR3-gamebub_rev4"
    bit = build / bit_name
    if not bit.is_file():
        raise SystemExit("Build the rev 4 core first")
    # Do not silently stage an earlier bitstream after editing the hardware.
    sources = [*ROOT.glob("rtl/**/*"), *ROOT.glob("chisel/src/**/*"), ROOT / "build.mill",
               *ROOT.glob("framework/src/**/*.scala"), *ROOT.glob("framework/verilog/**/*"),
               ROOT / "framework/package.mill", ROOT / "framework/scripts/build_core.py"]
    if any(p.is_file() and p.stat().st_mtime > bit.stat().st_mtime for p in sources):
        raise SystemExit("Bitstream is older than its sources; rebuild first")
    report = build / "MCR3-gamebub_rev4.runs/impl_1/top_handheld_timing_summary_routed.rpt"
    if not report.is_file() or "All user specified timing constraints are met." not in report.read_text():
        raise SystemExit("A passing routed timing report is required")
    if args.release_zip:
        # Explicit allowlist: never recurse through the private SD staging folder.
        sources = [(metadata_file(name), f"cores/{core_id}/{name}") for name in
                   ("core.json", "files.json", "settings.json")]
        sources += [(bit, f"cores/{core_id}/{bit_name}"),
                    (ROOT / "docs/RELEASE_README.md", "README.md"),
                    (ROOT / "web/MCR-ROM-Builder.html", "MCR-ROM-Builder.html"),
                    (ROOT / "NOTICE.md", "NOTICE.md"),
                    (ROOT / "framework/LICENSE", "licenses/framework-LICENSE.txt"),
                    (ROOT / "gamedb/games.tsv", "supported-games.tsv")]
        sources += [(path, f"licenses/{path.name}") for path in sorted((ROOT / "licenses").glob("*.txt"))]
        args.release_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(args.release_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for src, name in sources:
                archive.write(src, name)
            archive.writestr("SHA256SUMS.txt", "".join(
                f"{hashlib.sha256(src.read_bytes()).hexdigest()}  {name}\n" for src, name in sources))
        with zipfile.ZipFile(args.release_zip) as archive:
            expected = {name for _, name in sources} | {"SHA256SUMS.txt"}
            if set(archive.namelist()) != expected or archive.testzip() is not None:
                raise SystemExit("Release ZIP integrity or allowlist check failed")
            for src, name in sources:
                if archive.read(name) != src.read_bytes():
                    raise SystemExit(f"Release ZIP verification failed: {name}")
        # Game Bub Core Directory rules (scripts/check_release.py, from its sync.py).
        subprocess.run([sys.executable, str(ROOT / "scripts/check_release.py"), str(args.release_zip)], check=True)
        print(f"Verified ROM-free release ZIP: {args.release_zip.resolve()}")
        return
    stage = ROOT / "build/sdcard/cores" / core_id
    stage.mkdir(parents=True, exist_ok=True)
    for name in ("core.json", "files.json", "settings.json"):
        shutil.copyfile(metadata_file(name), stage / name)
    shutil.copyfile(bit, stage / bit_name)
    print(f"Local hardware-test folder: {stage}")
    print("Copy your ssio.prom into that folder, then select a supported MCR ROM at launch.")
    if not args.zip:
        print("Staging folder contains only the core and metadata.")
        return
    sources = [(stage / name, f"cores/{core_id}/{name}") for name in
               ("core.json", "files.json", "settings.json", bit_name)]
    games = json.loads((ROOT / "gamedb/games.json").read_text())
    for game in games:
        path = args.roms / (game["key"] + ".rom")
        data = path.read_bytes()
        if len(data) != game["size"] or zlib.crc32(data) != int(game["crc32"], 16):
            raise SystemExit(f"Unexpected {game['key']} ROM size/CRC")
        sources.append((path, f"roms/MCR/{game['name']}.rom"))
    prom = args.roms / "ssio.prom"
    if hashlib.sha256(prom.read_bytes()).hexdigest() != "4962a47f67ce0cebc655026efed495eb17fc29e7072650ecab2cecc4f16c06dc":
        raise SystemExit("Unexpected SSIO timing PROM")
    sources.append((prom, f"cores/{core_id}/ssio.prom"))
    instructions = """Combined MCR Game Bub rev 4 - private hardware test

Extract this ZIP at the root of your Game Bub SD card. Merge cores/ and
roms/ with the existing folders. Launch Bally Midway MCR (alanswx.MCR).
This installs beside the proven Bally Midway MCR3 core (alanswx.MCR3).

Choose any of the 19 game ROMs in roms/MCR.
ROM recognition selects MCR1, MCR2, MCR3 or MCR3 Mono and the controls automatically.
The required sound PROM is already in the core folder.

All: Select coin. Use Start for player 1 except the join controls noted below.
Landscape games use D-pad movement.
Tapper: A fill, R player 2 start (alternating).
Timber: A axe right, B axe left. Single-player controls only.
Domino Man: A swat, R player 2 start (alternating).
Satan's Hollow: Left/right move, A fire, B shield, R player 2 start.
Portrait games defaults to Upright: normal grip, tall picture with side borders.
Hold sideways (CW): turn the Bub clockwise; Down/Up become screen left/right.
Hold sideways (CCW): turn counterclockwise, joypad at bottom; Up/Down move left/right.
The firmware menu keeps its normal orientation. Allow a few seconds for
Satan's Hollow's startup memory/color tests and delayed restart.
Picture defaults to Auto: native width for MCR1's nearly square picture,
4:3 for the other boards. Manual overrides remain available.
If an older picture override was saved, choose Picture -> Auto once.
Startup double-reset correction is included.
Version 0.7.0 configures 19 games across MCR1, MCR2, MCR3 and MCR3 Mono.
Tron: D-pad move, A fire, L/R spinner. Start+R starts player 2.
Two Tigers (Tron Conversion): Left/Right turn, A shoot, B bomb, X dogfight.
L/R also turn; Start+R starts player 2. Player 2's controls are inactive.
Wacko: D-pad trackball, A right/B down/X up/Y left to shoot.
Kozmik Krooz'r: D-pad ship, A fire, B shield, L/R turret; Start+R starts P2.
Discs of Tron: D-pad move, A toss, B deflect, X/Y aim up/down, L/R rotate.
Start+R starts player 2 in Discs of Tron.
Discs of Tron (upright) has no speech. Choose Discs of Tron (Environmental)
for the Squawk & Talk speech board. Allow startup to finish, then start a
game to hear the greeting. Start also inserts a coin in Environmental mode,
as in the source wrapper. Requires Game Bub firmware v1.1.0-beta5 or later.
Journey: D-pad move, A fire, R start player 2. Normal sound is included;
the separate Separate Ways music sample is not implemented yet.
Kick: Left/Right or L/R trackball, A kick, B faster movement; Start+R starts P2.
Solar Fox: D-pad move, A fire, B speed/select (used to start, as on the arcade).
Rampage: D-pad move, A punch/join, B jump. Select coin, then A joins.
Sarge: D-pad single-stick tank steering, A/B weapons.
Power Drive: L/R left/right wheels, B wheelie, A toggles 2WD/4WD. Select coin.
Max RPM: Up throttle, Left/Right steer, A shift up, B shift down.
Demolition Derby: Left/Right or L/R steer, A forward, B reverse; Start+R starts P2.
Star Guards: D-pad move, A fire right/B down/X up/Y left.
MCR3 Mono games provide player 1 controls only. Other players remain idle.
Portrait settings apply to Kick, Solar Fox, Satan's Hollow, Tron and Journey.
It retains MCR2's corrected 18-source-pixel horizontal capture delay
and restores the MCR2 one-second delayed restart.

Tapper, Timber, and Domino Man worked in the previous hardware-confirmed build.
Upright and both sideways grips are device-confirmed. New game maps need testing.
It uses a local, optional framework rotation change; it is a private test.
High scores are not saved. Scrolling MCR hardware is not included. New games need hardware gameplay checks. Other ROM revisions are not recognized.

This private test bundle includes your local ROM data. Do not publish it.
"""
    args.zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for src, name in sources:
            archive.write(src, name)
        archive.writestr("MCR-INSTALL.txt", instructions)
        archive.writestr("MCR-SHA256SUMS.txt", "".join(
            f"{hashlib.sha256(src.read_bytes()).hexdigest()}  {name}\n" for src, name in sources))
    with zipfile.ZipFile(args.zip) as archive:
        if archive.testzip() is not None:
            raise SystemExit("ZIP integrity check failed")
        for src, name in sources:
            if archive.read(name) != src.read_bytes():
                raise SystemExit(f"ZIP verification failed: {name}")
    print(f"Verified private SD-card ZIP: {args.zip.resolve()}")


if __name__ == "__main__":
    main()
