# M&M Companion

Aplicação **experimental** para Windows 10/11. Lê por OCR o texto das janelas de combate de Monsters & Memories e mostra os teus números, os teus timers e a comparação de DPS da party. Lê apenas os píxeis das zonas que escolhes; não acede a ficheiros nem à memória do jogo.

Projeto de fãs, sem ligação aos autores do jogo. Os formatos de algumas mensagens ainda são suposições. Ver `VALIDACAO_V09.md`.

## Instalar

1. Descarrega **MnM_Companion_Instalador.exe** da [última versão](https://github.com/ifeelcoelh0/MnM-APP/releases/latest).
2. Abre-o. Se o Windows mostrar "O Windows protegeu o seu PC", carrega em **Mais informações → Executar mesmo assim**: a app não tem assinatura paga.
3. Na primeira abertura, escolhe se queres trazer o histórico de uma versão antiga. Fecha-a antes.

Não precisas de instalar Python nem Tesseract.

## Atualizar

Quando houver uma versão nova, aparece um botão **Atualizar** no menu. Também podes procurar em **Definições → Atualizações**. A app fecha, atualiza e volta a abrir.

O histórico e as definições ficam em `%LOCALAPPDATA%\MnM Companion\data` e não são apagados ao atualizar nem ao desinstalar.

## Primeira utilização

1. **Grupo**: escreve o nome da tua personagem, escolhe a classe, junta a party e indica o dono de cada pet.
2. **Definições → Janelas do jogo**: escolhe a zona da janela pessoal e a da party. Recorta só o texto, sem a barra de scroll. Se tinhas uma só zona, escolhe agora as duas.
3. **Testar leitura**: confirma que o texto lido corresponde à imagem.
4. **Iniciar leitura**. O texto que já estava no ecrã não conta.
5. **Combate → Mostrar overlay**. Ctrl+Alt+O destranca o overlay para o arrastares e volta a trancar. Não o ponhas por cima de uma zona de leitura.

O jogo deve estar em janela ou em janela sem margens. Em ecrã inteiro exclusivo, o overlay pode não aparecer.

## Páginas

| Página | O que tem |
| --- | --- |
| **Combate** | DPS, cura, dano recebido, timers, resists, dano por ataque e ranking da party. A ordem depende da classe |
| **Grupo** | Personagem, party, classes, pets e correção da sessão atual |
| **Sessões** | Sessão atual e arquivadas, exportar CSV |
| **Definições** | Zonas, overlay, avisos, contagem, atalhos, habilidades e diagnóstico |

## O que conta de cada janela

- **Pessoal**: o teu dano e o dos teus pets, o dano que recebes, toda a cura, falhas, resists e timers.
- **Party**: o dano feito e recebido pelos outros jogadores.
- A janela de informação (XP, loot, moedas) ainda não é lida.

## Timers

Começam quando o jogo mostra a mensagem do efeito, ou à mão em **Combate → Iniciar à mão**. "Estimado" quer dizer que a duração vem da base e o jogo não confirma o fim. Os timers perdem-se ao fechar a aplicação.

## Base de habilidades

18 classes, com dados da comunidade. Pode ter erros ou estar desatualizada, e muitas habilidades não têm duração. **Definições → Habilidades → Importar** aceita CSV ou JSON; o exemplo está em `catalogo/exemplo_importacao.csv`. A licença (CC BY-NC-SA 4.0, sem uso comercial) está em `catalogo/LICENCA_DADOS.md` e tem de acompanhar os dados.

## Se algo correr mal

Em **Definições → Diagnóstico**, exporta o diagnóstico: inclui as linhas que a aplicação não reconheceu. O registo de erros fica em `%LOCALAPPDATA%\MnM Companion\data\logs\app.log`.

## Para programar

- Python 3.12: `pip install -r requirements.txt` e `python app.py`. Assim os dados ficam em `data/`, ao lado do código.
- Testes: `python -m unittest discover -s tests`.
- Instalador: `python3 build/build_windows.py`, em Linux. No GitHub, a ação **Windows** constrói-o e experimenta-o; para publicar uma versão, muda `APP_VERSION`, e em **Actions → Windows** carrega em **Run workflow**.
