# Validação da v0.9.0-beta5

Só muda a instalação e a atualização. Os testes automáticos correm em Linux e em Windows a cada alteração, e o instalador é experimentado num Windows limpo do GitHub: instalar, trazer o histórico, abrir, ler uma linha com o Tesseract incluído, atualizar e desinstalar. Depois de publicada, uma versão antiga atualiza-se pelo botão com a transferência verdadeira. **Não foi experimentada com o jogo.**

---

# Validação da v0.9.0-beta4

200/200 testes em Linux. Não foi executada no Windows nem no jogo. As medições da beta3, abaixo, continuam a aplicar-se.

- Registo da primeira sessão real: os mesmos 213 e 226 resultados da beta3.
- Aplicação completa com mensagens partidas, 2 sequências com o fundo a mexer: totais exatos.

---

# Validação da v0.9.0-beta3

194/194 testes automáticos aprovados em Linux. **A beta3 não foi executada num Windows verdadeiro nem no jogo.** A app foi também aberta com Python e Tesseract de Windows no Wine, que imita o Windows em Linux.

## Com o registo da primeira sessão real

As últimas 500 leituras exportadas pela beta2, contadas de novo com as regras da beta3. O texto é o que a beta2 leu, por isso isto mede a contagem e não a leitura.

| | beta2 | beta3 |
| --- | ---: | ---: |
| Resultados na janela da party | 131 | 213 |
| Resultados na janela pessoal | 228 | 226 |
| Correções erradas de valor | 1 | 0 |

Os 82 a mais são mensagens partidas em duas linhas. Os 2 a menos são ataques que a beta2 contou duas vezes.

## Carga

Aplicação completa durante 34 segundos, duas janelas com fundo de pedra, na mesma máquina de 4 núcleos.

| Tempo de processador | beta2 | beta3 |
| --- | ---: | ---: |
| Leitura, fundo parado | 38,8 s | 13,7 s |
| Leitura, fundo a mexer | 39,2 s | 12,3 s |
| Leitura média | 456 a 569 ms | 98 a 111 ms |

## Precisão

- Simulação de leituras, 8 aspetos difíceis com 3 sequências cada: 1.681 de 1.689 resultados certos, 6 com valor errado, 2 perdidos, nenhum repetido.
- Fundo de pedra, as mesmas 6 sequências nas duas versões: 415 de 422 certos na beta2, 416 na beta3.
- Aplicação completa, 5 sequências: 4 exatas; na outra, um ataque de 113 ficou com 115.
- No Wine, com uma letra sem suavização, 2 de 48 ataques ficaram por contar: o Tesseract lia `15?` em vez de 157. A app não adivinha algarismos.

## Overlay

O painel preto não foi reproduzido no Wine. A causa foi confirmada aí: na beta2 os estilos ficavam na janela interior de cada painel; na beta3 só na exterior, o conteúdo aparece e os cliques passam para trás. Falta confirmar no Windows.

---

# Validação da v0.9.0-beta2

Feita em Linux, com texto inventado. **Nada foi executado no Windows nem no Monsters & Memories.** 178/178 testes aprovados.

## Leitura repetida contra leitura só das linhas novas

602 resultados por coluna: dois combates simulados, cada um em quatro aspetos difíceis. "Fundo de pedra" usa a textura dos menus do jogo.

| Resultados certos | beta1, só linhas novas | beta1, tudo sempre | beta2 |
| --- | ---: | ---: | ---: |
| Fundo de pedra, letra 13 | 143 de 149 | 143 de 149 | 148 de 149 |
| Fundo liso, letra 12 | 140 de 149 | 139 de 149 | 149 de 149 |
| Letra serifada muito pequena | 126 de 152 | 124 de 152 | 149 de 152 |
| Letra pequena desfocada | 109 de 152 | 117 de 152 | 132 de 152 |
| **Total** | **518 (86%)** | **523 (87%)** | **578 (96%)** |
| Valores errados | 11 | 11 | 3 |

Tempo médio por imagem, nas quatro situações: 182 ms, 287 ms e 222 ms.

Aplicação completa, duas janelas com fundo de pedra: a beta1 leu 2.500 de dano a mais num jogador; a beta2 leu 16.843 de 16.843, com 2 valores corrigidos e 0 capturas descartadas.

Com fundo de textura as linhas não se conseguem separar, e a imagem inteira é lida sempre.

---

# Validação da v0.9.0-beta1

Tudo o que segue foi feito em Linux, com ecrã virtual. **Nada foi executado no Windows nem no Monsters & Memories.** Ficam por experimentar as partes que só existem no Windows: cliques a passar pelo overlay, atalhos globais, sons, escala do ecrã e reconhecer o jogo à frente.

## Testes

- 170/170 testes aprovados com Python 3.12: os 160 da dev2, adaptados às páginas novas, e 10 novos (`test_v090_interface.py`).
- As quatro páginas e o Combate das 18 classes foram abertos em dois tamanhos de janela, confirmando que a janela acaba sempre de se redesenhar.
- Uma sessão gravada com a 0.8.4-rc1 abriu com os mesmos totais.

## Duas janelas, de ponta a ponta

25 segundos de combate em duas janelas com texto a deslizar, MSS e Tesseract reais, interface e overlay abertos. Frases inventadas, texto limpo.

- Dano lido: 16.843 de 16.843, nos três jogadores. Cura: 442 de 442. Falhas, mezz e resist todos lidos.
- 0 capturas descartadas. A janela nunca ficou parada mais de 18 ms.

## Desempenho da interface

Sessão com 50.000 resultados e overlay aberto, na mesma máquina.

| | 0.9.0-dev2 | 0.9.0-beta1 |
| --- | ---: | ---: |
| Duas linhas novas até ao ecrã | 4,8 ms | 4,0 ms |
| Atualizar sem nada de novo | 3,2 ms | 0,2 ms |
| Processador parado, com overlay | 3,5% de um núcleo | 3,3% de um núcleo |
| Abrir a aplicação | 0,7 s | 0,8 s |

A beta1 mostra mais informação ao mesmo tempo: três painéis e as tabelas de Combate.

---

# Validação da base, v0.9.0-dev2


### Testes

- **160/160 testes aprovados** em Linux, Python 3.12, com ecrã virtual: 125 da 0.8.4-rc1 e 35 novos (`test_v090_companion.py`).
- Cinco testes anteriores foram ajustados: a mensagem interna passou a dizer de que janela veio, há uma página nova e um ficheiro de dados novo. O que verificam é o mesmo.

### Duas janelas, de ponta a ponta

A aplicação completa capturou em simultâneo duas janelas com texto a deslizar, com MSS e Tesseract 5.3.4 reais, num computador com 4 núcleos. Parte dos ataques do utilizador aparecia nas duas janelas. Cada ensaio tem 20 segundos de combate; a sequência é a mesma antes e depois.

| Ritmo | Ataques lidos | Dano lido | Atraso mediano pessoal / party | Processador em 31 s | Capturas descartadas |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 linhas/s, imagem inteira | 32 de 32 | 29.710 de 29.710 | 0,38 s / 0,38 s | 16,1 s | 0 |
| 2 linhas/s, só linhas novas | 32 de 32 | 29.710 de 29.710 | 0,16 s / 0,19 s | 7,0 s | 0 |
| 5 linhas/s, imagem inteira | 86 de 86 | 76.294 de 76.294 | 0,91 s / 0,57 s | 39,1 s | 6 |
| 5 linhas/s, só linhas novas | 86 de 86 | 76.294 de 76.294 | 0,16 s / 0,18 s | 15,0 s | 0 |

Os ataques repetidos na outra janela não contaram duas vezes. Os mezzes, resists e falhanços foram todos lidos.

Comparação direta das duas formas de ler, em 9 combinações de tamanho de letra e fundo (1.512 linhas): ler só as linhas novas nunca acertou menos. Demorou menos de metade com fundo liso e o mesmo com fundo ruidoso, onde a imagem é lida inteira.

É texto limpo, com frases **inventadas ou retiradas de exemplos públicos**. Prova a leitura das duas janelas, não a precisão no jogo.

### Problema encontrado e corrigido

Com a configuração normal do Tesseract, duas leituras ao mesmo tempo falhavam todas ao fim de 8 segundos. Com um fio de execução por leitura, demoram cerca de 0,32 s cada, o mesmo que uma leitura isolada.

### Por confirmar

- Formatos reais das mensagens da janela pessoal.
- Se os filtros "Detriment Other" também mostram as habilidades do próprio utilizador (se mostrarem, já são ignoradas) e em que filtro aparecem os pets da party.
- Se o fundo das janelas do jogo é opaco. Com um fundo transparente, o ganho de desempenho perde-se e a precisão baixa.
- Atraso e consumo de processador no computador do utilizador.
