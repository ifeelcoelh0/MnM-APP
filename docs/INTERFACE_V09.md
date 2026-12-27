# Interface da v0.9

`App` (`app.py`) continua a ser o único controlador. As vistas só chamam métodos públicos e recebem um `View` já pronto.

| Ficheiro | Responsabilidade |
| --- | --- |
| `ui/view.py` | Transforma o estado em texto e linhas; `LAYOUTS` decide os blocos de Combate por classe |
| `ui/main_window.py` | As quatro páginas; só a visível é atualizada |
| `ui/overlay.py` | Os três painéis, trancar, arrastar e aviso de zona tapada |
| `ui/widgets.py`, `ui/theme.py` | Peças e cores. Tamanhos em píxeis a 100%, multiplicados pela escala do ecrã |
| `personal.py` | Números do utilizador, somados à medida que chegam |
| `alerts.py` | Quando avisar |
| `preferences.py` | Definições, valores aceites e valores iniciais |
| `native.py` | O que só existe no Windows; não faz nada noutros sistemas |

Regras:

- O ciclo de 100 ms (`App.poll`) só mexe nas contagens dos timers. O resto é atualizado quando há resultados novos ou uma vez por segundo.
- Um texto que muda de linha usa `wrap_to_width`, com `fill='x'`. Sem isso, a janela pode ficar a redimensionar-se sem parar.
- `attempts` e `percent` dos resists são `None` quando os lançamentos não se veem; a página mostra "?".

## Leitura das janelas (desde a beta3)

`ocr_source.Ink` separa as linhas pelo desenho das letras; `RowMemory` decide que linhas ainda precisam de leitura; `ocr_engine.Engine` fala com `ocr_worker.py`, um processo por janela com o Tesseract carregado, e recorre ao `tesseract.exe` se ele falhar. `reconciler.join_wrapped` junta as mensagens que o jogo parte em várias linhas.
