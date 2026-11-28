#!/usr/bin/env python3
"""Check that the rotation fork leaves non-opted-in cores' HDL unchanged.

ColecoVision and Apple IIgs (sibling repos, no videoTransform) are elaborated
twice: with this repo's framework fork, and in a scratch project whose
framework is a worktree of stock upstream UPSTREAM. Their generated
SystemVerilog must match (source-location comments excluded).
"""
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = '3845381be15929c4b51b92e60e41ec5094509e47'   # gamebub/framework v1.1.0-beta5
CORES = [('coleco', 'adam/ColecoVision_GameBub', 'ColecoVision'),
         ('iigs', 'iigs/Apple-IIgs_GameBub', 'AppleIIgs')]


def clean(source):
    return re.sub(r'\s+', ' ', re.sub(r'//[^\n]*', '', source)).strip()


def stock_project():
    """Scratch mill project using a stock-framework worktree."""
    base = ROOT / 'scratch/rotation-regression/stock'
    fw = base / 'framework'
    if not fw.exists():
        base.mkdir(parents=True, exist_ok=True)
        if subprocess.run(['git', '-C', str(ROOT / 'framework'), 'cat-file', '-e', UPSTREAM + '^{commit}']).returncode:
            subprocess.run(['git', '-C', str(ROOT / 'framework'), 'fetch', 'https://github.com/gamebub/framework.git', 'main'], check=True)
        subprocess.run(['git', '-C', str(ROOT / 'framework'), 'worktree', 'add', '--detach', str(fw), UPSTREAM], check=True)
    head = subprocess.run(['git', '-C', str(fw), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
    if head != UPSTREAM:
        raise SystemExit(f'{fw} is at {head}, expected {UPSTREAM}; remove it and rerun')
    for name in ('mill', '.mill-opts'):
        shutil.copy2(ROOT / name, base / name)
    (base / 'build.mill').write_text(
        'import mill._\nimport mill.scalalib._\n\n'
        'object root extends build.framework.FrameworkModule {\n'
        '  override def sourcesFolders = Seq("chisel/src")\n}\n')
    return base


def elaborate(project, scala, name, work):
    """Generate HandheldTop for core `name` in `project`; return {file: hash}."""
    temporary = project / 'chisel/src' / f'RotationRegression{name}.scala'
    temporary.parent.mkdir(parents=True, exist_ok=True)
    if temporary.exists():
        raise SystemExit(f'Remove stale temporary source first: {temporary}')
    shutil.rmtree(work, ignore_errors=True)
    work.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(scala, temporary)
        with work.with_suffix('.log').open('w') as output:
            subprocess.run([str(project / 'mill'), 'root.runMain', 'platform.handheld.HandheldTop', name, '4',
                            f'--target-dir={work}'], cwd=project, stdout=output, stderr=subprocess.STDOUT, check=True)
    finally:
        temporary.unlink(missing_ok=True)
    return {p.name: hashlib.sha256(clean(p.read_text()).encode()).hexdigest() for p in work.glob('*.sv')}


def main():
    stock = stock_project()
    for key, folder, name in CORES:
        scala = ROOT.parent.parent / folder / 'chisel/src' / f'{name}.scala'
        fork = elaborate(ROOT, scala, name, ROOT / 'scratch/rotation-regression' / f'fork-{key}')
        base = elaborate(stock, scala, name, ROOT / 'scratch/rotation-regression' / f'stock-{key}')
        if fork != base:
            diff = sorted(set(fork.items()) ^ set(base.items()))
            raise SystemExit(f'{name} default HDL differs from stock {UPSTREAM[:7]}: {diff}')
        print(f'{name}: identical default HDL to stock {UPSTREAM[:7]} ({len(fork)} modules; comments excluded)', flush=True)


if __name__ == '__main__':
    main()
