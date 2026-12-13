# FF7: The First Soldier — Preservação Offline (PC)

> **Idioma:** [English](README.md) | Português (Brasil)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Platform: Windows 10/11](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#requisitos-de-sistema)
[![Game version: 1.0.28](https://img.shields.io/badge/Game%20version-1.0.28%20(UE%204.25)-informational.svg)](#início-rápido)

Servidor local, patcher e launcher que permitem rodar *Final Fantasy VII: The First Soldier*
(`com.square_enix.android_googleplay.ff7fsww`, versão **1.0.28**) num PC com Windows depois do
desligamento dos servidores oficiais, em janeiro de 2023. O jogo Android roda sem mudanças de lógica num
emulador Android; um servidor local em Python responde ao que os servidores oficiais faziam (conta, lobby,
loja, resultado das partidas).

> ### Aviso legal
> - Este projeto **não é afiliado nem endossado pela Square Enix / Ateam** (*not affiliated with or endorsed by Square Enix / Ateam*).
> - Este repositório **não contém arquivos, scripts nem chaves do jogo** (*contains no game files, scripts or keys*).
>   As mudanças nos scripts do próprio jogo ficam como diffs (`patches/lua/*.patch`), aplicados no seu
>   computador sobre a sua cópia.
> - É preciso ter o seu próprio backup da versão **1.0.28** (ver [Início rápido](#início-rápido)).
> - Projeto de preservação sem fins comerciais, sob a licença [GPL-3.0](LICENSE).

<p align="center">
  <img src="docs/images/screenshot-01.jpg" width="49%" alt="Esquadrão no helicóptero antes do salto">
  <img src="docs/images/screenshot-02.jpg" width="49%" alt="Partida de Battle Royale em Midgar">
</p>
<p align="center">
  <img src="docs/images/screenshot-04.jpg" width="98.5%" alt="Sephiroth nas favelas de Midgar">
</p>
<p align="center">
  <img src="docs/images/screenshot-05.jpg" width="49%" alt="Seventh Heaven nas favelas de Midgar">
  <img src="docs/images/screenshot-06.jpg" width="49%" alt="Visão em primeira pessoa no VR">
</p>

---

## Início rápido

1. Baixe ou clone este repositório.
2. Coloque o seu backup da **1.0.28** em [`game/`](game/README.md), que pode ser:
   - `ff7fs-1.0.28-dlc.zip`, com `PersistentDownloadDir/` (os 35 paks de DLC) e o `ff7fs-1.0.28.xapk` na raiz; ou
   - um backup do NoxPlayer (`.npbk`) da sua instalação 64 bits, convertido nesse arquivo na primeira execução.
3. Dê duplo clique em **`Play FF7FS.bat`**.

Na primeira execução, o launcher baixa as ferramentas portáteis para `runtime/` (Python 3.12, Temurin
JDK 21, Android SDK, emulador e imagem do Android 15, apktool, luac 5.3), monta o jogo com os patches em
`build/`, cria um emulador Android dedicado (`FF7FS_API35`, porta 5558), instala o jogo e a DLC e abre o
jogo. Isso pode demorar, conforme a sua conexão. Nas próximas vezes tudo é reaproveitado e só o que mudou
é refeito.

Não é preciso instalar Python: o launcher baixa uma cópia portátil própria.

---

## Status e limitações

O que funciona:
- Lobby e menus offline: Barracks, Loja, Coleção, Fazenda de Chocobos, Perfil, Passe de Temporada 1–5.
- Partidas de Battle Royale contra os bots nativos do jogo em Midgar Slums (S4) e Midgar Upper Plate (S4).
  Chefes e eventos rodam pelos sistemas do próprio jogo e pelas tabelas oficiais da 1.0.28.
- Telas de resultado pós-partida, recordes e progressão, salvos em `userdata/`.
- Teclado e mouse. O controle (gamepad) ainda não funciona no PC (ver [Controles](docs/CONTROLS.md#gamepad)).
- Multiplayer na rede local (LAN), experimental.

Limitações:
- Não há multiplayer pela internet.
- As quantidades ganhas após a partida (XP, Gil, Medalhas Moogle, estrelas do passe) são **estimativas**:
  as fórmulas originais rodavam no servidor oficial e não foram preservadas. Outros dados reconstruídos
  estão marcados como inferidos no código (faixas de cor facial, presets de aparência).
- Só a versão 1.0.28 é suportada. Só Windows; exige virtualização por hardware.

Adições que não fazem parte do jogo original, todas opcionais:
- **Laya**, uma IA companheira/jogadora (botão no Lobby, desligada por padrão; modelo neural opcional pelo `Setup Laya.bat`).
- Ornamentos da **Buster Sword (Mímica)** (`settings.ini`, `[Gameplay] buster_sword`).
- **Transformação em herói Legend** ao pousar com as skins de corpo FF7 (ver [docs/CONTROLS.md](docs/CONTROLS.md#legend-heroes)).
- Tradução para **português do Brasil** (`settings.ini`, `[Gameplay] language`).

---

## Configurações

Edite o `settings.ini` na pasta do repositório e reinicie o jogo. Ele cobre resolução, escala de
renderização, limite de FPS, preset gráfico, modo de janela, contador de FPS na tela, volume, Laya, idioma
do jogo, sensibilidade do mouse e a RAM e os núcleos de CPU do emulador. Cada opção está explicada no
próprio arquivo.

---

## Requisitos de sistema

| Componente | Mínimo | Recomendado |
|---|---|---|
| **Sistema** | Windows 10 64 bits (2004 ou mais novo) | Windows 11 64 bits |
| **CPU** | 4 núcleos com virtualização (VT-x / AMD-V) e Windows Hypervisor Platform | 6 núcleos ou mais |
| **RAM** | 12 GB (8 GB vão para o emulador por padrão) | 16 GB ou mais |
| **GPU** | Vulkan 1.1 | AMD ou NVIDIA (testado em Radeon integrada e RTX 3060 Ti) |
| **Disco** | ~20 GB livres (`game/`, `runtime/`, `build/`, emulador) | SSD |

---

## Estrutura do repositório

| Pasta | No Git | Função |
|---|:---:|---|
| `server/` | Sim | Servidor local: rotas do lobby, codec do protocolo Ninja, DNS, multiplayer LAN, serviço da Laya |
| `patches/` | Sim | Patches do `libUE4.so`, remoção do AppGuard do APK, `Engine.ini`, diffs de Lua |
| `mods/` | Sim | Módulos Lua escritos para o projeto e os geradores de paks e do catálogo |
| `bootstrap/` | Sim | Download do runtime, leitura das chaves, criação do emulador, build incremental |
| `launcher/` | Sim | Launcher do Windows (`iniciar.ps1`), fontes C# do launcher e do auxiliar de mouse, layouts de teclado |
| `tools/` | Sim | Ferramentas para contribuidores (`dev_lua.py`, aplicador de patches, auditoria do repositório) |
| `docs/` | Sim | [Controles](docs/CONTROLS.md), [Protocolo](docs/PROTOCOL.md), [Modding](docs/MODDING.md), [Solução de problemas](docs/TROUBLESHOOTING.md) (em inglês) |
| `game/` | Não | O seu backup do jogo |
| `runtime/` | Não | Ferramentas portáteis baixadas |
| `build/` | Não | APKs, paks, catálogo, certificados, keystore e executáveis gerados |
| `userdata/` | Não | Saves (`player.json`, `multiplayer.db`) e logs; preservados nas atualizações |

---

## Documentação

- [ARCHITECTURE.md](ARCHITECTURE.md) — como as partes se encaixam.
- [CONTRIBUTING.md](CONTRIBUTING.md) — fluxo de desenvolvimento e regras para pull requests.
- [docs/](docs/) — controles, protocolo, modding e solução de problemas.

Os documentos técnicos estão em inglês.

---

## Contribuindo

Contribuições são bem-vindas. Leia o [CONTRIBUTING.md](CONTRIBUTING.md) antes; todo pull request passa pelo
`tools/verify_clean_repo.py`, que impede a entrada de arquivos do jogo ou chaves no repositório.

### Agradecimentos especiais

Aos jogadores que ajudaram a resolver o mundo 3D preto nas placas de vídeo NVIDIA (corrigido na v1.1.0):

- **DylShock**, que encontrou a causa e a correção.
- **KaiserLn**, que testou, uma a uma, configurações e versões do emulador numa placa NVIDIA.
- **Apprehensive_Fan_700**, que rodou a validação Vulkan na NVIDIA que delimitou o problema.

---

## Créditos

- Desenvolvido por **[p3maker](https://github.com/p3maker)**.
- *Final Fantasy VII: The First Soldier* foi desenvolvido pela Ateam Entertainment e publicado pela Square Enix.
- Ferramentas de terceiros baixadas na primeira execução: Python, Eclipse Temurin, Android SDK e Emulator,
  apktool e Lua 5.3, cada uma com a sua licença. O modelo opcional da Laya
  (`convaiinnovations/laya-multilingual`) só é baixado se você rodar o `Setup Laya.bat`.

## Licença

Copyright (C) 2026 p3maker. O código-fonte deste repositório está sob a **GNU General Public License v3.0**
— ver [LICENSE](LICENSE). *Final Fantasy VII: The First Soldier* e todos os nomes, marcas e conteúdos
relacionados pertencem à Square Enix Co., Ltd. e à Ateam Entertainment Inc.
