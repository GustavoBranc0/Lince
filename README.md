<div align="center"> <img src="lince_logo.jpeg" alt="Lince Logo" width="110" /> <h1>Lince</h1> <p><strong>Captura de tela precisa, perfis com regiões fixas e atalhos globais para Windows.</strong></p>

<p> <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" /> <img src="https://img.shields.io/badge/UI-CustomTkinter-1F6AA5?style=for-the-badge" alt="CustomTkinter" /> <img src="https://img.shields.io/badge/Platform-Windows-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows" /> </p> </div>

---

## Sobre o projeto

O **Lince** é um utilitário desktop feito em Python para quem precisa tirar prints repetitivos das mesmas áreas da tela com máxima velocidade. Em vez de selecionar a região manualmente toda vez, você cria **perfis**, define a **área fixa** e vincula um **atalho global** — funcionando mesmo com o app minimizado na bandeja do sistema.

---

## Funcionalidades

* **Perfis de captura ilimitados:** crie, renomeie inline, ative/pause e exclua (com confirmação de segurança) quantos perfis precisar.
* **Reorganização por Drag & Drop (`⠿`):** clique e arraste os cards para ordenar seus perfis como preferir; a nova ordem é salva automaticamente.
* **Atalhos globais reais (`WH_KEYBOARD_LL`):** intercepta qualquer combinação (incluindo `Win+Shift+S`, `Ctrl+Shift+A`, `PrintScreen`, `NumPad`, teclas de mídia ou tecla única) em segundo plano.
* **Modo Lote (`CF_HDROP`):** tire várias capturas seguidas e cole todas como **arquivos separados de uma só vez** com um único `Ctrl+V` (no WhatsApp, Discord, Explorer ou e-mail). A fila é resetada automaticamente após o `Ctrl+V`, funcionando mesmo com a opção *"Salvar em pasta"* desativada.
* **Destino flexível:** salve em PNG em uma pasta específica, copie direto para a área de transferência (`Ctrl+C`) ou faça os dois ao mesmo tempo.
* **Feedback visual instantâneo:** flash suave na área capturada e notificação flutuante (*toast*) com prévia.
* **Bandeja do sistema (System Tray):** minimize ou feche para a bandeja mantendo todos os atalhos ativos.
* **Interface dark minimalista:** design limpo, paleta neutra em azul petróleo e configuração persistida em JSON.

---

## Tecnologias e bibliotecas

* **[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter)** — interface gráfica moderna.
* **[mss](https://github.com/BoboTiG/python-mss)** — captura de tela rápida com suporte a múltiplos monitores.
* **[Pillow (PIL)](https://python-pillow.org/)** — manipulação de imagens, miniaturas e ícones.
* **[pystray](https://github.com/moses-palmer/pystray)** — ícone e menu na bandeja do sistema.
* **Win32 API (`ctypes`)** — hook global de teclado, DPI awareness e clipboard nativo (`CF_DIB` e `CF_HDROP`).

---

## Instalação e uso

### 1. Clone o repositório

```powershell
git clone https://github.com/SEU_USUARIO/Lince.git
cd Lince
```

### 2. Instale as dependências

```powershell
pip install customtkinter mss pillow pystray
```

### 3. Execute o Lince

```powershell
python main.py
```

---

## Como usar o Modo Lote

1. Ative a chave **Modo Lote** logo abaixo do cabeçalho.
2. Pressione os atalhos (ou clique em **Capturar**) para tirar quantos prints quiser — o badge verde mostra a quantidade na fila.
3. Vá até o **WhatsApp, Discord, Explorer ou e-mail** e pressione **`Ctrl+V`**.
4. Todas as imagens são coladas separadamente de uma vez e a fila é **resetada automaticamente** para o próximo ciclo.

> **Dica:** você não precisa deixar *"Salvar imagens em pasta"* ativado para usar o Modo Lote — o Lince gerencia arquivos temporários automaticamente em `%TEMP%\lince_batch`.

---

## Estrutura do projeto

```text
Lince/
├── main.py                # Interface principal, cards com drag-and-drop e modais
├── capture_engine.py      # Captura de região, clipboard (CF_DIB / CF_HDROP) e fila em lote
├── hotkey_manager.py      # Hook global de teclado (WH_KEYBOARD_LL) e validação de atalhos
├── config_manager.py      # Leitura e gravação persistente do config.json
├── overlay_selector.py    # Sobreposição fullscreen para seleção da área
├── toast_notification.py  # Flash na região capturada e toast de confirmação
├── tray_manager.py        # Gerenciamento do ícone e menu na bandeja do sistema
└── lince_logo.jpeg        # Logo oficial do aplicativo
```

---

## Contribuição

Sugestões e *Pull Requests* são muito bem-vindos! Se encontrar algum bug ou tiver uma ideia de melhoria, abra uma *Issue*.