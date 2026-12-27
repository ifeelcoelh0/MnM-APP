# Histórico — M&M Companion (antes M&M Party Meter)

## v0.9.0-beta5 — Instalador e botão Atualizar

- Instalador para Windows: ícone no ambiente de trabalho e no menu Iniciar, sem janela preta. O Python e o Tesseract vêm incluídos. Não pede permissões de administrador.
- **Atualizar**: a app diz quando há uma versão nova e instala-a. O ficheiro só é instalado se for exatamente o publicado. Se algo falhar, fica a versão que estava.
- Os dados passam para `%LOCALAPPDATA%\MnM Companion\data`, fora da pasta da app. Na primeira abertura, a app procura versões antigas e oferece-se para copiar o histórico; a pasta antiga não é alterada.
- A leitura não mudou em relação à beta4.

## v0.9.0-beta4 — Mensagens partidas e habilidades

- Habilidades vistas no jogo que passam a ter classe: Electric Arc e Arcane Detonation (Spellblade), Reckoning e Righteous Strike (Cleric) e Ghostly Miasma (Shaman, 30 s).
- A sugestão de classe também conta nomes com Lesser, Minor ou Greater.
- Sanctified Weapon conta para quem dá o golpe, não para o Cleric que deu a bênção, e sozinha não sugere a classe Cleric. Já era assim; agora há um teste que o garante.
- Uma mensagem partida conta mesmo que só se leia a primeira parte (`... for 22 points of Magic`), e não volta a contar quando aparece o resto. Sem o autor à vista, não conta.
- As mensagens partidas de quem está fora do grupo também são juntas, para se poderem recuperar se a pessoa for adicionada.

## v0.9.0-beta3 — Primeiro teste no jogo

Corrige o que mostrou a primeira sessão no Windows.

**Overlay**
- O painel preto: a opção de deixar passar os cliques era aplicada à janela interior, onde o conteúdo é desenhado, em vez da exterior.

**Processador**
- As linhas passam a ser reconhecidas pelo desenho das letras e não pela imagem inteira. Um fundo com textura, transparente ou a mexer já não obriga a ler tudo outra vez.
- As releituras mantêm-se: cada linha é lida até duas leituras concordarem e, se tiver um número e não se perceber, até seis vezes. Só deixou de se reler o que já está confirmado.
- O Tesseract fica carregado num processo por janela, em vez de arrancar em cada leitura. Se isso falhar, a app volta ao `tesseract.exe`.
- A app e o Tesseract correm com prioridade abaixo do normal: com o processador cheio, o jogo vai à frente.
- Se as linhas não se conseguirem separar, a leitura descansa tanto tempo quanto o que demorou.

**Contagem**
- Mensagens que o jogo parte em duas ou três linhas passam a contar.
- Linhas que desaparecem do fundo por uma má leitura já não contam outra vez quando voltam.
- Um valor só é corrigido por uma leitura do mesmo ataque ao mesmo alvo.
- `Darnage` passa a ser lido como `Damage`. `YOU` e `1 point` deixam de aparecer como correções.
- Corrigido o erro que ocorria quando a zona de leitura não tinha texto.

**Mensagens do jogo**
- Formatos reais: aparar e desviar (contam como falha), ataque absorvido, feitiço falhado, fim de um efeito (`wears off of`), inimigo morto por um membro da party.
- Arcane Frailty tem contador, que começa e acaba com as mensagens do jogo. A duração ainda não é conhecida, por isso mostra o tempo decorrido.
- O CSV inclui falhas, resists, lançamentos, mortes e linhas por reconhecer.

## v0.9.0-beta2 — Leituras repetidas que corrigem

A beta1 deixava de ler uma linha depois de duas leituras iguais, e isso perdia algumas linhas difíceis.

- Uma linha é lida pelo menos duas vezes, em tamanhos diferentes, para não repetir o mesmo erro. Se não se perceber, é lida até seis vezes.
- Novo: se a maioria das leituras mostrar outro valor, o resultado já contado é corrigido, em vez de ficar apenas assinalado. A linha continua a contar uma só vez.
- Quando o texto pára, o ecrã é lido mais duas vezes. Antes, as últimas linhas de um combate só eram lidas uma vez.
- `for71 points` passa a ser lido como `for 71 points`. Os algarismos nunca são alterados.

## v0.9.0-beta1 — Companion

Junta a base da 0.9.0-dev2 a uma interface nova. **Não testada no Windows nem no jogo.**

**Páginas**
- Quatro páginas: Combate, Grupo, Sessões e Definições. A página Pessoal da dev2 passou para Combate.
- Combate adapta-se à classe: controlo (Enchanter, Bard), cura (Cleric, Druid, Shaman), magia (Wizard, Elementalist, Necromancer) e corpo a corpo (as restantes). DPS, cura, dano recebido e tempo de combate aparecem sempre.
- Tabelas novas: acertos e falhas por ataque, dano recebido por inimigo, cura por alvo e por habilidade, resists.
- O dano dos pets aparece em Sessões, por baixo do dono.

**Overlay**
- Três painéis independentes: Timers, Os meus números e Party DPS. Tamanho, opacidade e posição ficam guardados.
- Trancado, os cliques passam para o jogo. Destrancado, arrasta-se e avisa se um painel tapa uma zona de leitura.
- Opção para esconder o overlay quando o jogo não está à frente. Começa desligada.

**Definições novas**
- Avisos de mezz a acabar ou quebrado, de habilidade resistida e de buff a acabar, com som.
- DPS sobre 15, 30 ou 60 segundos; fim de combate após 5, 10 ou 20 segundos.
- Atalhos globais: trancar ou mover o overlay (Ctrl+Alt+O), pausar (Ctrl+Alt+P), nova sessão (Ctrl+Alt+N).
- Testar leitura: mostra a imagem e o texto lido, sem contar nada.

**Escala do ecrã e desempenho**
- A aplicação usa os píxeis reais do ecrã, para a zona escolhida e a zona lida coincidirem com escala de 125% ou 150%. **Escolhe as zonas de novo se usavas uma dessas escalas.**
- Os números pessoais são somados à medida que chegam; só a página visível é atualizada e só se redesenha o que mudou.

## v0.9.0-dev2 — Base de habilidades e modo pessoal (desenvolvimento)

Parte da 0.8.4-rc1, que não foi alterada. **Não testada no Windows nem no jogo.**

**Base de habilidades** (`catalogo/`, `catalog.py`)
- 18 classes, com categoria e, quando a fonte a indica, duração e nível. Dados da comunidade, com a licença em `catalogo/LICENCA_DADOS.md` (CC BY-NC-SA, sem uso comercial).
- **Pessoal → Importar habilidades...** aceita CSV ou JSON; ver `catalogo/exemplo_importacao.csv`. O que é importado fica em `data/` e prevalece sobre a base.
- Cada personagem tem uma classe. Um nome mal lido é corrigido para a habilidade da classe, só quando há uma única candidata. O valor nunca muda.
- Um nome fora da base só é aprendido depois de 3 leituras em 2 sessões.
- Corrigido: `Shield Bash MI` já não é aprendido como habilidade, e `Rending Cut IIT` já não passa a `II`.

**Duas janelas** (`windows.py`)
- Regiões separadas para a janela pessoal e a da party, lidas em paralelo. Com uma só região, tudo funciona como antes.
- O dano do utilizador e dos seus pets, e toda a cura, contam só da janela pessoal; o dano feito e recebido pelos outros conta só da janela da party.
- O Tesseract passa a usar um só fio de execução por leitura. Sem isso, duas leituras em simultâneo bloqueavam-se até ao limite de 8 segundos.
- Aviso quando o overlay tapa uma janela de leitura.

**Desempenho da leitura** (`ocr_source.py`)
- Só as linhas novas vão ao Tesseract. As que continuam no ecrã, iguais ao píxel, reutilizam o texto, depois de duas leituras iguais. Se as linhas não se conseguirem separar (fundo do jogo a mexer por trás do texto, barra de scroll dentro da região), a imagem é lida inteira, como antes.

**Cura**
- Corrigido: em `Your Heal heals Grolm`, o alvo passava a ser `heals Grolm`.

**Modo pessoal** (`moments.py`, `timers.py`)
- Falhanços, resists, imunidades, interrupções, mortes, início e fim de efeitos ficam guardados na sessão e não entram nos totais.
- Timers de mezzes, debuffs e buffs, automáticos ou iniciados à mão, com o motivo quando o fim é estimado. Sem timers para debuffs no próprio utilizador. Perdem-se ao fechar a aplicação.
- As linhas da janela pessoal que ninguém reconhece ficam guardadas e seguem no diagnóstico JSON.
- **Provisório:** os formatos das mensagens ainda não foram confirmados com texto real do jogo, e a página Pessoal é só de trabalho.

**Migração:** ao abrir dados da 0.8.4 é guardada a cópia `current_session.antes-0.9.sqlite3`. A 0.8.4 não abre uma base já migrada; usa uma pasta nova.

## v0.8.4-rc1 — Integridade dos dados

**Resistência a erros**
- O ciclo da aplicação agenda sempre a execução seguinte. Uma linha ou leitura com erro é registada e as restantes continuam.
- Se o SQLite recusar a gravação, os eventos ficam em memória e a gravação é repetida. Nova sessão não avança com eventos por gravar; fechar pede confirmação.
- Uma falha isolada do OCR ou da captura já não termina a sessão. O Tesseract tem limite de 8 segundos por leitura.
- Registo técnico em `data/logs/app.log`.

**Números**
- Uma única validação (`parse_amount`): `3,5`, `1,2,3`, `,`, `035` e valores acima de 10 milhões são rejeitados com o motivo `invalid_number`.
- Valores muito afastados do habitual da mesma habilidade contam, mas ficam marcados `suspect_amount`.

**Contagem dupla**
- Cada linha visível guarda se já foi contada. Uma releitura com outro número não volta a contar e o evento fica marcado `uncertain_amount`.
- Uma linha ilegível que se torna legível é contada uma única vez.
- Corrigida a perda de um ataque quando havia vários iguais seguidos no topo da janela.

**Histórico do grupo**
- Cada evento guarda o jogador e o pet a quem foi creditado. Retirar alguém, trocar o dono de um pet ou mudar de nome já não altera os resultados anteriores.
- Quem saiu continua no ranking, assinalado, e nas sessões arquivadas.
- **Grupo → Corrigir sessão atual...** aplica o grupo de hoje aos resultados já guardados, com resumo, confirmação e cópia prévia.
- Mudar o nome da personagem atualiza também o dono dos pets.
- A atribuição deixou de repetir a correção de nomes parecidos.

**Ficheiros e arranque**
- Escrita num só passo, com `.bak` da última versão boa. Um ficheiro danificado é posto de lado (`*.danificado-*`), a cópia é reposta e há um aviso.
- Uma base de dados danificada é posta de lado e os eventos legíveis são recuperados.
- Uma só aplicação aberta por pasta de dados.
- A região OCR volta quando a resolução original volta; o overlay regressa ao ecrã se o monitor for desligado.

**Migração:** ao abrir dados da v0.8.3 é guardada a cópia `current_session.antes-0.8.4.sqlite3`. Se o dono de um pet já tinha sido retirado na v0.8.3, o pet aparece em separado, porque essa versão não guardava o dono.

**Registo da sessão**
- Contadores de OCR, tempos e motivos de rejeição ficam na base da sessão: sobrevivem a pausas e reinícios, e seguem para o arquivo.
- As últimas 20.000 linhas com valores não contadas ficam guardadas com o motivo e entram no diagnóstico JSON.
- Ao adicionar alguém ao grupo a meio, a aplicação encontra as ações anteriores e pergunta se as deve incluir.

**Sessões**
- Ao iniciar com uma sessão anterior por terminar, escolhe-se entre continuá-la e arquivá-la.
- Uma interrupção entre arquivar e limpar já não cria um arquivo repetido.
- Pausar lê primeiro as imagens já capturadas.

**Outras correções**
- Pets com espaços no nome são contados.
- Um ecrã sem texto novo já não mostra "DADOS DESATUALIZADOS".

**Por validar:** Windows, escalas de 125% e 150%, vários monitores e o jogo. Mensagens partidas em duas linhas continuam por contar, mas ficam registadas quando o valor é legível.

## v0.8.3 — Interface & Organization

- Janela principal reorganizada em **Início, Grupo, Sessões e Definições**, com navegação lateral e deslocamento em ecrãs pequenos.
- `ui/main_window.py` passou a concentrar as vistas, `ui/overlay.py` mantém o overlay separado e `ui/definitions.py` partilha modos, cores e formatação.
- Biblioteca pesquisável, party e pets com dono geridos em áreas distintas; **Esquecer jogador** isolado numa janela de gestão.
- Novo visualizador de sessões arquivadas (`session_history.py`) usando SQLite em modo **read-only** e configuração guardada com cada arquivo; sem alterar o estado da sessão atual.
- Ações críticas mantidas no mesmo controlador `App` que já era utilizado pelo overlay; não há segundo ciclo de captura, sessão ou exportação.
- **Sem alterações** ao parser, OCR, reconciliação, estatísticas e fórmulas da v0.8.2.
- 70 testes automatizados no ambiente de validação com ecrã virtual, incluindo oito testes novos de arquivo e interface.


## v0.8.2 — Context & Reliability

**Revisão de arquitetura:**

- Criados `combat_context.py` (normalização contextual/identidades/catálogo) e `roster.py` (lista de jogadores permanente); o parser passa a emitir um `ParseDecision` com razão de aceitação ou rejeição.
- Unificada a atribuição de `source_raw`/`target_raw` em `PartyStats.attribute_event`, agora também aplicada às vítimas de incoming corrigidas por OCR; CSV e ranking partilham a mesma resolução.
- Preservados `raw`, `normalized`, `corrections` e `confidence` em SQLite e CSV, incluindo migração automática de tabelas anteriores.
- Interpretação de nomes e palavras-chave imperfeitos na posição do evento, mantendo valores numéricos intactos. Um rank de spell incerto não descarta automaticamente o dano com montante legível.
- Catálogo por personagem aprende habilidades legíveis e corrige versões estragadas quando existe candidato único, sem fundir ranks válidos diferentes.
- Nova seleção de party a partir de jogadores conhecidos; a lista é independente do grupo ativo.
- Persistência do relógio de medição e das pausas ao fechar/reabrir.
- `feed_delta` já **não devolve** eventos sem prova de novidade; OCR incremental parcial permanece **desativado no modo ao vivo**.
- Fila de OCR de 12 para 3 screenshots, com métricas de atraso e contabilização explícita de snapshots descartados.
- `replay_diagnostic.py` para auditoria offline sem alterar sessões.
- Testes de regressão e de integração ampliados.

**Atenção:** a leitura completa por Tesseract não foi acelerada de forma demonstrada nesta versão. A revisão visa integridade, rastreabilidade e atraso de fila.

## v0.8.1 — Stabilization

Desativada a contabilização parcial do scroll; exportação CSV partilha atribuição do ranking.

## v0.8 — Reliability & Usability

Simplificação de interface/overlay, arquivo automático, reset num clique, persistência da região OCR e correções observadas da gramática de combate.

## v0.7 e anteriores

Ver documentação de validação histórica em `docs/legacy/`.
