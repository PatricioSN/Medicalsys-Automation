# Medicalsys-Automation

Assistente de automação para o sistema Medicalsys, utilizando **Python**, **Playwright (CDP)** e **Interface Gráfica (CustomTkinter)**, com suporte a **atualização remota** e **controle remoto de acesso (botão vermelho)** via repositório privado no GitHub.

---

## Como funciona

O assistente abre (ou conecta-se a) um navegador Chromium via Chrome DevTools Protocol, localiza a aba do Medicalsys, lê os pacientes da tela atual, exibe uma **prévia detalhada com contagens** e executa a alteração de status com confirmação de persistência e proteção de privacidade (LGPD — sem nomes ou CPF nos logs).

---

## Pré-requisitos

- Python 3.10+ instalado
- Um navegador Chromium (Google Chrome, Microsoft Edge ou Brave)

---

## Configuração inicial

> Executado uma única vez em cada computador.

**1. Crie e ative o ambiente virtual**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**2. Instale as dependências**

```powershell
pip install -r requirements.txt
```

> **Nota:** não é necessário executar `playwright install chromium`, pois o assistente utiliza o Chrome, Edge ou Brave já instalado no computador.

---

## Uso

### Opção 1 — Interface Gráfica (Recomendado)

```powershell
python gui_app.py
```

Para criar um atalho na Área de Trabalho do Windows **sem abrir terminal preto**, aponte o atalho para `launch_gui.pyw` usando `.venv\Scripts\pythonw.exe`.

Na janela gráfica:
1. Clique em **1. Abrir Navegador (Medicalsys)** (o navegador abre automaticamente no modo de depuração).
2. Faça login no Medicalsys e abra a agenda/lista de pacientes.
3. Clique em **2. Conectar e Ler Pacientes** para visualizar a prévia.
4. Escolha o status de destino (ex.: **Aguardando** ou **Finalizado**) e clique em **3. Iniciar Alteração**.

### Opção 2 — Modo Terminal (CLI legado — mantido integralmente)

```powershell
python main.py
```

---

## Controle Remoto ("Botão Vermelho") e Atualização Automática (GitHub Privado)

1. Crie ou utilize um repositório **privado** no GitHub contendo um arquivo `remote_control.json` (use [remote_control.example.json](remote_control.example.json) como modelo):

```json
{
  "enabled": true,
  "min_version": "1.1.0",
  "latest_version": "1.1.0",
  "update_ref": "main",
  "message": "Sistema temporariamente desativado para manutenção. Entre em contato com o TI.",
  "notice": "",
  "blocked_machines": []
}
```

2. Gere um **Fine-grained Personal Access Token (PAT)** no GitHub com permissão apenas de **`Contents: Read-only`** restrito somente a esse repositório.
3. Na aba **Configurações** da interface gráfica, informe:
   - **Repositório GitHub** (`usuario/repositorio`)
   - **Token GitHub (Read-Only PAT)**
   - Marque **Exigir validação remota** nos computadores do hospital.
4. Para acionar o **botão vermelho** a qualquer momento (inclusive pelo celular no GitHub):
   - **Desativar todos os PCs:** mude `"enabled"` para `false`.
   - **Desativar apenas um PC específico:** adicione o `ID desta estação` na lista `"blocked_machines"`.
   - **Forçar atualização:** suba `"min_version"` e `"latest_version"` para a nova versão.

---

## Testes

```powershell
python -m unittest discover -s tests -v
```

---

## Segurança e Privacidade (LGPD)

- Nenhum nome ou CPF de paciente é gravado em logs ou enviado ao controle remoto.
- A execução pode ser interrompida com segurança a qualquer momento (botão **Parar com Segurança** na GUI ou **Ctrl+C** no CLI).
- Pacientes com nomes duplicados (sem ID estável) e não cadastrados são separados automaticamente para revisão manual.
- Configurações locais e tokens ficam salvos fora do repositório Git (`%LOCALAPPDATA%\MedicalsysAutomation\settings.json`).
