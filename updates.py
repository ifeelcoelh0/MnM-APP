"""Finds, downloads and starts a new version. No interface here.

`atualizacoes.json` says where the published `latest.json` is. That file has
the version, the installer's address, its size and its SHA-256. The installer
only runs when the download matches them exactly.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import ssl
import subprocess
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from places import HERE

log = logging.getLogger('mnm')
SOURCE_FILE = HERE / 'atualizacoes.json'
INSTALLER = 'MnM_Companion_Instalador.exe'
MAX_INSTALLER = 500_000_000
STAGES = {'dev': 0, 'alpha': 1, 'beta': 2, 'rc': 3, '': 4}


class UpdateError(Exception):
    """The message is shown to the user."""


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str
    notes: str = ''


def version_key(text: str) -> tuple:
    """0.9.0-beta4 < 0.9.0-beta10 < 0.9.0-rc1 < 0.9.0"""
    m = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)(?:-(dev|alpha|beta|rc)(\d+))?', text)
    if not m:
        raise ValueError(f'versão inválida: {text!r}')
    return tuple(map(int, m.group(1, 2, 3))), STAGES[m[4] or ''], int(m[5] or 0)


def source_url() -> str:
    """Empty while there is no place to look for new versions."""
    try:
        url = json.loads(SOURCE_FILE.read_text('utf-8')).get('manifest', '')
    except (OSError, ValueError, AttributeError):
        return ''
    return url if isinstance(url, str) and _secure(url) else ''


def _secure(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == 'https' and bool(parts.hostname)


def _open(url: str, timeout: float):
    context = ssl.create_default_context()
    try:  # Windows only keeps the authorities it has already needed
        import certifi
        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    answer = urlopen(Request(url, headers={'User-Agent': 'MnM-Companion'}), timeout=timeout, context=context)
    if not _secure(answer.url):
        answer.close()
        raise UpdateError('O endereço das atualizações não é seguro.')
    return answer


def parse_release(raw: bytes) -> Release:
    try:
        data = json.loads(raw.decode('utf-8'))
        release = Release(data['version'], data['url'], data['size'], data['sha256'].lower(), str(data.get('notes', ''))[:2000])
        version_key(release.version)
        fine = (_secure(release.url) and type(release.size) is int and 0 < release.size <= MAX_INSTALLER
                and re.fullmatch('[0-9a-f]{64}', release.sha256))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise UpdateError('A informação da versão nova não se percebe.') from exc
    if not fine:
        raise UpdateError('A informação da versão nova não é válida.')
    return release


def check(current: str, url: str, opener=_open) -> Release | None:
    """The published version, or None when this one is already the latest."""
    try:
        with opener(url, 15) as answer:
            release = parse_release(answer.read(100_000))
    except OSError as exc:  # includes no network and HTTP errors
        log.warning('Procurar atualizações: %s', exc)
        raise UpdateError('Não foi possível procurar atualizações. Confirma a ligação à internet.') from exc
    return release if version_key(release.version) > version_key(current) else None


def download(release: Release, folder: Path, progress=lambda fraction: None, opener=_open) -> Path:
    """The installer, only if complete and exactly the one published."""
    folder.mkdir(parents=True, exist_ok=True)
    target, partial = folder / INSTALLER, folder / (INSTALLER + '.part')
    digest, done = hashlib.sha256(), 0
    try:
        with opener(release.url, 30) as answer, open(partial, 'wb') as f:
            while block := answer.read(256 * 1024):
                done += len(block)
                if done > release.size:
                    break
                digest.update(block)
                f.write(block)
                progress(done / release.size)
        if done != release.size or digest.hexdigest() != release.sha256:
            raise UpdateError('A transferência não chegou completa ou foi alterada. Nada foi instalado.')
        os.replace(partial, target)
    except OSError as exc:
        log.warning('Descarregar atualização: %s', exc)
        raise UpdateError('A transferência falhou. Nada foi instalado; tenta de novo.') from exc
    finally:
        partial.unlink(missing_ok=True)
    return target


def start_installer(installer: Path):
    """The installer waits for this program to end, and opens the new one."""
    flags = 0x20 | 0x8 if os.name == 'nt' else 0  # normal priority, detached
    subprocess.Popen([str(installer), '/UPDATE'], cwd=installer.parent, creationflags=flags, close_fds=True)


def expect(folder: Path, version: str):
    (folder / 'pendente.txt').write_text(version, 'utf-8')


def result(folder: Path, current: str) -> str:
    """After an update: 'done', 'failed' or ''. Asked once, then forgotten."""
    wanted, note = '', folder / 'pendente.txt'
    try:
        wanted = note.read_text('utf-8').strip()
        note.unlink()
        (folder / INSTALLER).unlink(missing_ok=True)
    except FileNotFoundError:
        return ''
    except OSError:  # the installer may still be closing; the next update replaces it
        return 'done' if wanted == current else 'failed'
    return 'done' if wanted == current else 'failed'
