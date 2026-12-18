# Medicalsys-Automation

Assistente de automação para o sistema Medicalsys, utilizando **Python**, **Playwright (CDP)** e **Interface Gráfica (CustomTkinter)**, com **atualização automática silenciosa** e **controle remoto obrigatório ("botão vermelho")** gerenciados pelo TI via repositório privado no GitHub.

---

## Uso no Dia a Dia (Usuário do Hospital)

1. Abra o atalho **Assistente Medicalsys** (via `launch_gui.pyw`, sem abrir terminal).
2. Clique em **Abrir Medicalsys**, faça seu login e abra a agenda/lista de pacientes.
3. Clique em **Ler Pacientes da Tela**, escolha o status desejado (ex.: **Aguardando** ou **Finalizado**), confira o resumo e clique em **Atualizar Pacientes**.
4. Caso queira ver os horários detalhados ou copiar o relatório, ative a chave **Exibir log operacional e relatório detalhado** na parte inferior da janela.

*(O modo terminal legado continua disponível via `python main.py`.)*

---

## Guia de Implantação para o TI (Computadores do Hospital)

### 1. Instalação inicial no computador

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> Não é necessário executar `playwright install chromium`: o assistente utiliza o Chrome, Edge ou Brave já instalado no computador.

### 2. Ativação do Controle Remoto Obrigatório e Auto-Update ("por baixo dos panos")

O usuário final **não vê nem consegue alterar** o controle remoto na interface. Tudo é controlado por dois arquivos gerenciados apenas pelo TI:

1. **No repositório privado do GitHub**, mantenha o arquivo `remote_control.json` (modelo em [remote_control.example.json](remote_control.example.json)):

```json
{
  "enabled": true,
  "min_version": "1.1.0",
  "latest_version": "1.1.0",
  "update_ref": "main",
  "message": "Sistema temporariamente desativado para manutenção. Avise o setor de TI.",
  "notice": "",
  "blocked_machines": []
}
```

2. **Em cada computador do hospital**, copie [deploy_config.example.json](deploy_config.example.json) como `deploy_config.json` na pasta do programa (ou em `C:\ProgramData\MedicalsysAutomation\deploy_config.json` para que usuários comuns não alterem):

```json
{
  "remote_repo": "seu-usuario/Medicalsys-Automation",
  "remote_token": "github_pat_SEU_TOKEN_SOMENTE_LEITURA",
  "remote_branch": "main",
  "remote_control_path": "remote_control.json",
  "enforce_remote_control": true,
  "auto_update": true
}
```

> Use um **Fine-grained Personal Access Token (PAT)** com permissão apenas de **`Contents: Read-only`** restrito ao repositório privado. O arquivo `deploy_config.json` está no `.gitignore` e nunca é sobrescrito durante atualizações.

### Como operar remotamente (inclusive pelo celular no GitHub)
- **Atualizar todos os PCs automaticamente:** suba o novo código com `APP_VERSION` incrementado em `config.py` e atualize `"latest_version"` em `remote_control.json`. Ao abrir o programa (ou antes de iniciar um lote), cada computador baixa a nova versão e reinicia sozinho — sem ação do usuário.
- **Botão vermelho global (desativar todos os PCs):** mude `"enabled"` para `false`.
- **Bloquear apenas um PC específico:** adicione o `Código deste computador` (visível em *Configurações*) na lista `"blocked_machines"`.
- **Enviar um aviso no topo da tela:** preencha o campo `"notice"`.

---

## Testes

```powershell
python -m unittest discover -s tests -v
```

---

## Segurança e Privacidade (LGPD)

- Nenhum nome ou CPF de paciente é gravado em logs ou enviado ao controle remoto.
- Configurações do usuário ficam em `%LOCALAPPDATA%\MedicalsysAutomation\settings.json`.
- A atualização pode ser interrompida com segurança a qualquer momento (botão **Parar** na GUI ou **Ctrl+C** no CLI).
