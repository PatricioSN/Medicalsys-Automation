# Medicalsys-Automation

Assistente de automação para o sistema Medicalsys, utilizando **Python**, **Playwright (CDP)** e **Interface Gráfica (CustomTkinter)**.

---

## Uso no Dia a Dia

1. Abra o atalho **Assistente Medicalsys** (`launch_gui.pyw`).
2. Clique em **Abrir Medicalsys**, faça seu login e abra a agenda/lista de pacientes.
3. Clique em **Ler Pacientes da Tela**, escolha o status desejado (ex.: **Aguardando** ou **Finalizado**), confira o resumo e clique em **Atualizar Pacientes**.
4. Caso queira ver os horários detalhados ou copiar o relatório, ative a chave **Exibir log operacional e relatório detalhado** na parte inferior da janela.

*(O modo terminal legado continua disponível via `python main.py`.)*

---

## Instalação

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> Não é necessário executar `playwright install chromium`: o assistente utiliza o Chrome, Edge ou Brave já instalado no computador.

---

## Testes

```powershell
python -m unittest discover -s tests -v
```

---

## Segurança e Privacidade (LGPD)

- Nenhum nome ou CPF de paciente é gravado em logs ou relatórios.
- Configurações do usuário ficam em `%LOCALAPPDATA%\MedicalsysAutomation\settings.json`.
- A operação pode ser interrompida com segurança a qualquer momento (botão **Parar** na GUI ou **Ctrl+C** no CLI).
