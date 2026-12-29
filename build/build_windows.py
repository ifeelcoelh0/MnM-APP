"""Builds the Windows installer on Linux. Only the launcher and the reader of the game's letters are compiled.

Needs micromamba, makensis, x86_64-w64-mingw32-gcc, pip and Rust for x86_64-pc-windows-gnu:
    python3 build/build_windows.py --micromamba PATH [--out dist] [--version 0.9.0-beta5]

Result: dist/MnM_Companion_Setup.exe and dist/latest.json, the two files
of a GitHub release. The app reads latest.json to know that there is an update.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
INSTALLER = 'MnM_Companion_Setup.exe'
REPOSITORY = 'https://github.com/ifeelcoelh0/MnM-APP'
MINGW = 'x86_64-w64-mingw32-'
RUST = 'x86_64-pc-windows-gnu'
NOT_SHIPPED = ('benchmark_*', 'replay_diagnostic.py', 'sample_group.txt', '*.bat', 'requirements*.txt', 'build', 'tests',
               'dist', 'data', 'letters', '.*', '__pycache__', 'docs', 'VALIDATION*', 'CHANGELOG*')
# Parts of Python that the app never uses.
STDLIB_LEFT_OUT = ('test', 'idlelib', 'ensurepip', 'lib2to3', 'turtledemo', 'site-packages', '__pycache__', 'pydoc_data', 'venv')
SYSTEM_DLL = re.compile(r'api-ms-|ext-ms-|ucrtbase|(kernel|ntdll|user|gdi|advapi|shell|ole|oleaut|ws2_|comctl|comdlg|crypt|msvcr?t?|'
                        r'secur|wldap|imm|winmm|bcrypt|version|psapi|rpcrt4|uxtheme|shlwapi|setupapi|netapi|iphlpapi|dnsapi|'
                        r'userenv|normaliz|winspool|propsys|powrprof|cabinet|msi|gdiplus|bcryptprimitives|mswsock|xmllite)\w*\.(dll|drv)$', re.I)


def run(*command, **options):
    subprocess.run([str(c) for c in command], check=True, **options)


def needed_by(binary: Path) -> set[str]:
    text = subprocess.run([MINGW + 'objdump', '-p', str(binary)], capture_output=True, text=True, check=True).stdout
    return set(re.findall(r'DLL Name: (\S+)', text))


def copy_with_dlls(binaries: list[Path], target: Path, sources: list[Path]):
    """Each program and every library it needs, except those of Windows."""
    target.mkdir(parents=True, exist_ok=True)
    waiting, seen = list(binaries), set()
    available = {p.name.lower(): p for folder in reversed(sources) for p in folder.glob('*.dll')}
    while waiting:
        binary = waiting.pop()
        if binary.name.lower() in seen:
            continue
        seen.add(binary.name.lower())
        shutil.copy2(binary, target / binary.name)
        for name in needed_by(binary):
            if name.lower() in available and not re.match('api-ms-|ucrtbase', name, re.I):
                waiting.append(available[name.lower()])
            elif not SYSTEM_DLL.match(name) and name.lower() != 'python312.dll':
                raise SystemExit(f'{binary.name} needs {name}, which was not found')


def undo_prefix(env: Path):
    """Installing on Linux writes the environment's path inside some programs,
    which breaks the Windows ones (_tkinter.pyd crashes). Take the originals."""
    for file in (env / 'conda-meta').glob('*.json'):
        package = json.loads(file.read_text('utf-8'))
        for path in package['paths_data']['paths']:
            target = env / path['_path']
            if target.suffix in ('.dll', '.pyd', '.exe') and path['sha256'] != path['sha256_in_prefix']:
                target.unlink()
                shutil.copy2(Path(package['extracted_package_dir']) / path['_path'], target)
                if hashlib.sha256(target.read_bytes()).hexdigest() != path['sha256']:
                    raise SystemExit(f'{target.name} is not the original file')


def licences(env: Path, target: Path):
    lines = ['Programs and libraries included in the installed app, with their licences.', '']
    for file in sorted((env / 'conda-meta').glob('*.json')):
        package = json.loads(file.read_text('utf-8'))
        if package['name'] in ('pip', 'setuptools', 'wheel', 'tzdata', 'ca-certificates'):
            continue
        texts = Path(package['extracted_package_dir']) / 'info' / 'licenses'
        lines.append(f"{package['name']} {package['version']}: {package.get('license', '')}")
        for text in (p for p in texts.rglob('*') if p.is_file()):
            place = target / 'licences' / package['name'] / text.relative_to(texts)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(text, place)
    lines += ['', 'Pillow, mss, pytesseract, packaging e certifi: licences in python\\site-packages\\*.dist-info.',
              'Fonts: app\\fonts, SIL Open Font Licence 1.1.',
              "letters\\letters.exe: adapted from the reader of Battleglass, with its author's permission.", 'Ability data: app\\abilities\\DATA_LICENCE.md.', '']
    (target / 'LICENCES.txt').write_text('\r\n'.join(lines), 'utf-8-sig')


def stage(env: Path, target: Path):
    bin_folders = [env, env / 'Library' / 'bin']
    # Python, laid out so that python312._pth is the only thing that says where it is.
    extensions = [p for p in (env / 'DLLs').glob('*.pyd') if not re.match(r'_test|_ctypes_test|xx|_msi', p.name)]
    copy_with_dlls([env / 'python312.dll', env / 'python3.dll', env / 'vcruntime140_1.dll', *extensions], target, bin_folders)
    (target / 'python').mkdir()
    for pyd in target.glob('*.pyd'):
        pyd.rename(target / 'python' / pyd.name)
    shutil.copytree(env / 'Lib', target / 'python' / 'Lib', ignore=shutil.ignore_patterns(*STDLIB_LEFT_OUT))
    for name in ('tcl8.6', 'tk8.6', 'tcl8'):
        shutil.copytree(env / 'Library' / 'lib' / name, target / 'tcl' / name, ignore=shutil.ignore_patterns('demos', 'tzdata'))
    (target / 'python312._pth').write_text('python\npython\\Lib\npython\\site-packages\napp\n', 'ascii')
    run(sys.executable, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '--no-deps', '--only-binary', ':all:',
        '--platform', 'win_amd64', '--python-version', '3.12', '--no-compile', '--target', target / 'python' / 'site-packages',
        '-r', HERE / 'requirements_windows.txt')

    reader = target / 'tesseract'
    copy_with_dlls([env / 'Library/bin/tesseract.exe', env / 'vcruntime140_1.dll'], reader, bin_folders)
    data = next(p for p in (env / 'share/tessdata', env / 'Library/share/tessdata') if (p / 'eng.traineddata').exists())
    (reader / 'tessdata' / 'configs').mkdir(parents=True)
    shutil.copy2(data / 'eng.traineddata', reader / 'tessdata')
    shutil.copy2(data / 'configs' / 'tsv', reader / 'tessdata' / 'configs')

    run('cargo', 'build', '--release', '--locked', '--target', RUST, '--manifest-path', ROOT / 'letters/Cargo.toml',
        '--target-dir', HERE / 'work/letters')
    copy_with_dlls([HERE / 'work/letters' / RUST / 'release/letters.exe'], target / 'letters', [])

    app = target / 'app'
    shutil.copytree(ROOT, app, ignore=shutil.ignore_patterns(*NOT_SHIPPED))
    (app / 'installed.txt').write_text('This folder is replaced by each update. Your data is in %LOCALAPPDATA%\\MnM Companion.\n', 'utf-8')
    licences(env, target)


def launcher(work: Path, target: Path, version: str, version4: str):
    (work / 'launcher.rc').write_text(f'''#pragma code_page(65001)
1 ICON "{ROOT / 'icon.ico'}"
1 24 "{HERE / 'launcher.manifest'}"
1 VERSIONINFO
FILEVERSION {version4.replace('.', ',')}
PRODUCTVERSION {version4.replace('.', ',')}
BEGIN
 BLOCK "StringFileInfo" BEGIN BLOCK "040904B0" BEGIN
  VALUE "FileDescription", "M&M Companion"
  VALUE "ProductName", "M&M Companion"
  VALUE "FileVersion", "{version}"
  VALUE "ProductVersion", "{version}"
 END END
 BLOCK "VarFileInfo" BEGIN VALUE "Translation", 0x409, 1200 END
END
''', 'utf-8')
    run(MINGW + 'windres', work / 'launcher.rc', '-O', 'coff', '-o', work / 'launcher.res')
    run(MINGW + 'gcc', '-O2', '-s', '-mwindows', '-static', HERE / 'launcher.c', work / 'launcher.res',
        '-o', target / 'MnM Companion.exe')


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('--micromamba', default='micromamba')
    options.add_argument('--out', type=Path, default=ROOT / 'dist')
    options.add_argument('--version', help='only to test updates; normally the one in ui/definitions.py')
    options.add_argument('--notes', default='')
    chosen = options.parse_args()
    from updates import STAGES, version_key
    source = (ROOT / 'ui/definitions.py').read_text('utf-8')
    version = chosen.version or re.search(r"APP_VERSION = '(.+)'", source)[1]
    numbers, kind, count = version_key(version)
    version4 = '.'.join(map(str, (*numbers, kind * 1000 + count)))

    work = HERE / 'work'
    shutil.rmtree(work, ignore_errors=True)
    target = work / 'stage'
    target.mkdir(parents=True)
    env = work / 'env'
    run(chosen.micromamba, 'create', '-y', '-q', '-p', env, '--platform', 'win-64', '-f', HERE / 'windows.lock')
    undo_prefix(env)
    stage(env, target)
    shipped = target / 'app/ui/definitions.py'
    shipped.write_text(re.sub(r"APP_VERSION = '.+'", f"APP_VERSION = '{version}'", source), 'utf-8')
    launcher(work, target, version, version4)

    chosen.out.mkdir(parents=True, exist_ok=True)
    installer = chosen.out.resolve() / INSTALLER
    size_kb = sum(p.stat().st_size for p in target.rglob('*') if p.is_file()) // 1024
    run('makensis', '-V2', f'-DSTAGE={target}', f'-DOUTPUT={installer}', f'-DVERSION={version}', f'-DVERSION4={version4}',
        f'-DSIZE_KB={size_kb}', HERE / 'installer.nsi')
    content = installer.read_bytes()
    (chosen.out / 'latest.json').write_text(json.dumps({
        'version': version, 'url': f'{REPOSITORY}/releases/download/v{version}/{INSTALLER}', 'size': len(content),
        'sha256': hashlib.sha256(content).hexdigest(), 'notes': chosen.notes}, indent=1, ensure_ascii=False), 'utf-8')
    print(f'{installer}: {len(content) / 1e6:.1f} MB, {size_kb / 1024:.0f} MB installed')


if __name__ == '__main__':
    main()
