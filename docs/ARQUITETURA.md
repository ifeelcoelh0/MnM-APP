# Arquitetura da v0.8.2 — invariantes e decisões

## Fluxo de dados único

```text
MSS (píxeis da região guardada)
  → FrameChangeDetector → fila de snapshots (3, overflow observável)
  → OCRReader (Tesseract, escala automática, região completa)
  → Reconciler.feed (linhas novas confirmadas ou continuidade incerta)
  → interpret_line (combate contextual + AbilityBook + PartyConfig)
  → Event imutável + proveniência → PartyStats / SQLite
  → attribute_event (mesma atribuição para ranking, pets, CSV)
  → overlay e diagnóstico
```

O módulo `combat_context.py` **não** utiliza IA remota. É um interpretador determinístico e contextual, sem download de modelos, sem ligação à internet e sem inferência de números. Um LLM em tempo real seria uma fonte adicional de latência e de eventos plausíveis mas falsos.

## Invariantes de fiabilidade

1. **Nunca adivinhar números.** Só montantes explicitamente legíveis e reconhecíveis entram nas estatísticas. Símbolos ou letras no lugar de algarismos geram rejeição.
2. **Restringir a autoria à party e pets configurados.** A biblioteca de amigos não é uma lista de fontes automaticamente autorizadas.
3. **Preservar a prova.** `Event.raw` e `source_raw`/`target_raw` guardam o OCR observado. `normalized` e `corrections` explicam a interpretação.
4. **Habilidades ≠ dano.** Um rank duvidoso pode ficar no relatório com `uncertain_ability` sem excluir um evento cujo autor, tipo e valor são suficientemente claros.
5. **Não fundir ranks válidos.** `II` e `III` são distintos. Uma variante incorreta (`Dll`) só se converte quando existe um único rank conhecido da mesma família; em caso contrário, mantém-se incerta.
6. **Uma atribuição para tudo.** `PartyStats.attribute_event()` interpreta a proveniência para o motor e exportações, evitando CSV diferente do ranking.
7. **Não contabilizar linhas de scroll não verificadas.** A via parcial `feed_delta` é *fail-closed*, devolvendo zero linhas e preservando a baseline. Futuras melhorias dependem de tracking real por linha e testes específicos para ataques repetidos idênticos.
8. **Preservar sessões antigas.** Backups SQLite precedem reset; UI, biblioteca e metadados estão separados da contagem.

## Estados de leitura e diagnóstico

- `accepted`: um ou mais eventos reconhecidos.
- `noncombat`: mensagens sem montante de combate, cast, miss, etc.
- `unconfigured_actor`: linha plausível de dano, mas autor/ator não reconhecido como membro/pet configurado; pode ser um NPC ou outro jogador.
- `syntax`: há indícios numéricos de dano, mas não se validou a gramática completa.
- `numeric_or_syntax`: valor/estrutura insuficiente para contabilizar sem fabricar dígitos.
- `unattributed`: estrutura numeric-damage válida sem destino/autor seguro.

No CSV os campos suplementares são `confidence`, `normalized` e `corrections`; `confidence` atualmente assume `confirmed`, `corrected` ou `uncertain_ability`. **Este valor é qualitativo, não uma probabilidade calibrada**.

## Catálogo de habilidades

O `AbilityBook` é um índice local de nomes legíveis por personagem. Aprende durante a sessão e guarda `data/abilities.json` em pausas, alterações de sessão e periodicamente. Nomes com ranks ilegíveis não são aprendidos como canónicos; podem, no entanto, ser aceites como eventos de dano com a habilidade por confirmar. O catálogo não muda o autor nem o valor.

## Persistência

As colunas `confidence`, `normalized` e `corrections` são acrescentadas automaticamente a SQLite existente, sem apagar eventos antigos. Dados mais antigos aparecem com valores padrão. `SessionClock` utiliza `data/current_session.meta.json` e recupera as pausas; quando uma sessão antiga não tem metadados, a aplicação marca uma pausa a partir do último evento armazenado para não incluir horas em que esteve fechada.

## Desempenho e limitações

A fila de 3 frames impede atrasos enormes de processamento de screenshots antigas, mas descarta frames intermédios sob carga. Esta é uma troca de latência versus continuidade, observável pelo contador de capturas descartadas. Não temos ainda um algoritmo verificado de tracking de linhas por posição que permita OCR parcial seguro; até existir, o caminho de produção continua a ser **OCR completo**. A otimização principal para a próxima fase será recuperar recall e reduzir o OCR com medição de referência, não afirmar FPS de jogo que não medimos.

## Validação

- Testes de parser, SQLite, identidade, UI em ecrã virtual, backup, pausas, nomes ambíguos e OCR.
- Regressão das 225 linhas numéricas observadas no diagnóstico v0.7.
- Replay **somente** das decisões guardadas no diagnóstico v0.8 da sessão de 21/10: 1.884 linhas examinadas, das quais 55 anteriormente rejeitadas passam a ser reconhecidas (com Jumel fora da party configurada). Nenhum dos 1.063 eventos previamente aceites nessa amostra deixou de ser reconhecido ou teve autor/tipo/montante alterado. Os resultados são **apenas uma comparação do parser**, sem reexecutar deduplicação, sem garantir que as 55 leituras representam 55 ataques únicos.
- Windows/Tesseract/Monsters & Memories em execução real ainda não validados nesta versão.
