"""Ponto de entrada e orquestração da automação do Medicalsys."""

from typing import Optional
from playwright.sync_api import sync_playwright
from medicalsys_automation.browser import connect_browser
from medicalsys_automation.config import CDP_PORT, STATUS_OPTIONS
from medicalsys_automation.runner import run_status_update


def display_status_menu() -> Optional[str]:
    """Exibe o menu numerado com os status configurados e retorna a opção escolhida (ou None para sair)."""
    print("\n" + "=" * 50)
    print("      ESCOLHA O STATUS DE DESTINO DESEJADO")
    print("=" * 50)
    for idx, status in enumerate(STATUS_OPTIONS, start=1):
        print(f"  [{idx}] {status}")
    print("  [0] Sair")
    print("=" * 50)

    while True:
        try:
            choice = input(f"\nDigite o número da opção desejada (1 a {len(STATUS_OPTIONS)}): ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExecução encerrada.")
            return None

        if choice == "0":
            print("\nExecução encerrada.")
            return None

        if choice.isdigit():
            num = int(choice)
            if 1 <= num <= len(STATUS_OPTIONS):
                selected = STATUS_OPTIONS[num - 1]
                print(f"\nStatus selecionado: '{selected}'")
                return selected

        print(f"Opção inválida! Digite um número de 1 a {len(STATUS_OPTIONS)} ou 0 para sair.")


def main() -> None:
    """Função principal que coordena conexão, seleção de status e execução."""
    print("\n" + "#" * 60)
    print("        AUTOMAÇÃO DE STATUS - SISTEMA MEDICALSYS")
    print("#" * 60)

    try:
        with sync_playwright() as playwright:
            print(f"\nConectando ao navegador via CDP (porta {CDP_PORT})...")
            browser, page = connect_browser(playwright)

            if not browser or not page:
                # browser.py já exibiu as orientações detalhadas de inicialização
                return

            print("Conectado com sucesso à aba do Medicalsys!")

            target_status = display_status_menu()
            if not target_status:
                return

            run_status_update(page, target_status)
    except KeyboardInterrupt:
        print("\nExecução encerrada pelo usuário.")


if __name__ == "__main__":
    main()
