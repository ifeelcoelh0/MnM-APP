"""Mede OCR de uma captura de combat log. Não usa qualquer ficheiro do jogo.

Exemplo: py -3.12 benchmark_ocr.py C:\\Users\\...\\combatlog.png
"""
from __future__ import annotations
from pathlib import Path
import sys
from PIL import Image
from ocr_source import OCRReader, PROFILES
from engine import PartyConfig, parse_line


def main():
    if len(sys.argv) < 2:
        print('Uso: py -3.12 benchmark_ocr.py caminho_da_imagem.png')
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print('Imagem não encontrada:', path)
        return 2
    img = Image.open(path).convert('RGB')
    exe = r'C:\Program Files\Tesseract-OCR\tesseract.exe' if sys.platform == 'win32' else ''
    config = PartyConfig(player_name='Tu',players=[],pets={})
    print(f'Imagem: {path} ({img.width}x{img.height})')
    for profile in PROFILES:
        reader = OCRReader(exe, profile, detect_unchanged=False)
        result = reader.scan(img)
        events = [e for line in result.lines or [] for e in parse_line(line, config)]
        outgoing = sum(e.amount for e in events if e.kind == 'damage')
        incoming = sum(e.amount for e in events if e.kind == 'incoming')
        print(f'{profile}: prep={result.preparation_ms:.1f}ms, '
              f'Tesseract={result.tesseract_ms:.1f}ms, '
              f'eventos={len(events)}, dano={outgoing}, recebido={incoming}')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
