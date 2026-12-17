"""Gerenciamento de conexão com o navegador via CDP (Chrome DevTools Protocol)."""

import os
from typing import List, Optional, Tuple
from playwright.sync_api import Browser, Page, Playwright
from medicalsys_automation.config import CDP_CONNECT_TIMEOUT_MS, CDP_PORT, CDP_URL, URL_SUBSTRING


def print_cdp_instructions(error_detail: str = "") -> None:
    """Exibe instruções amigáveis no terminal sobre como iniciar o navegador com CDP."""
    home_dir = os.path.expanduser("~")
    suggested_profile_dir = os.path.join(home_dir, "medicalsys_debug_profile")

    print("\n" + "=" * 78)
    print(f" [AVISO] NÃO FOI POSSÍVEL CONECTAR AO NAVEGADOR NA PORTA {CDP_PORT}")
    print("=" * 78)
    if error_detail:
        print(f"Detalhe técnico: {error_detail}\n")
    print("O navegador precisa ser iniciado com depuração remota e um perfil separado.")
    print("Navegadores baseados em Chromium não permitem depuração no perfil padrão em uso.\n")
    print("Como iniciar (feche as janelas normais do navegador ou execute em um novo terminal):")
    print("\n* Opção 1: Google Chrome")
    print(f'  chrome.exe --remote-debugging-port={CDP_PORT} --user-data-dir="{suggested_profile_dir}"')
    print("\n* Opção 2: Brave Browser")
    print(f'  & "C:\\Program Files\\BraveSoftware\\Brave-Browser\\Application\\brave.exe" --remote-debugging-port={CDP_PORT} --user-data-dir="{suggested_profile_dir}"')
    print("\n* Opção 3: Microsoft Edge")
    print(f'  & "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" --remote-debugging-port={CDP_PORT} --user-data-dir="{suggested_profile_dir}"')
    print("\nDepois que a janela abrir:")
    print("1. Acesse o Medicalsys e faça o seu login manualmente.")
    print("2. Abra a página onde os pacientes estão listados.")
    print("3. Execute este script novamente: python main.py")
    print("=" * 78 + "\n")


def _select_medicalsys_page(matched_pages: List[Page]) -> Optional[Page]:
    """Escolhe a aba mais adequada quando mais de uma aba do Medicalsys está aberta."""
    if not matched_pages:
        return None
    if len(matched_pages) == 1:
        return matched_pages[0]

    # Prioriza abas que exibem a Agenda (#calendar)
    calendar_pages: List[Page] = []
    for p in matched_pages:
        try:
            if p.locator("#calendar").count() > 0:
                calendar_pages.append(p)
        except Exception:
            pass

    if len(calendar_pages) == 1:
        return calendar_pages[0]

    candidates = calendar_pages if calendar_pages else matched_pages
    print("\nForam encontradas múltiplas abas do Medicalsys abertas:")
    for idx, p in enumerate(candidates, start=1):
        try:
            title = p.title() or "(sem título)"
        except Exception:
            title = "(sem título)"
        print(f"  [{idx}] {title} ({p.url})")

    while True:
        try:
            choice = input(f"\nEscolha o número da aba desejada (1 a {len(candidates)}, ou 0 para cancelar): ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nSeleção cancelada.")
            return None

        if choice == "0":
            return None
        if choice.isdigit():
            num = int(choice)
            if 1 <= num <= len(candidates):
                return candidates[num - 1]
        print(f"Opção inválida! Digite um número de 1 a {len(candidates)} ou 0 para cancelar.")


def connect_browser(playwright: Playwright) -> Tuple[Optional[Browser], Optional[Page]]:
    """Conecta ao navegador aberto via CDP e localiza a aba do Medicalsys.

    Returns:
        Tuple[Optional[Browser], Optional[Page]]: Instâncias de Browser e Page,
        ou (None, None) se não conseguir conectar ou encontrar a aba.
    """
    try:
        browser = playwright.chromium.connect_over_cdp(CDP_URL, timeout=CDP_CONNECT_TIMEOUT_MS)
    except Exception as exc:
        print_cdp_instructions(f"{type(exc).__name__}: {exc}")
        return None, None

    matched_pages: List[Page] = []
    all_pages: List[Page] = []

    for context in browser.contexts:
        for page in context.pages:
            all_pages.append(page)
            if URL_SUBSTRING.lower() in page.url.lower():
                matched_pages.append(page)

    if not matched_pages:
        print("\n" + "=" * 78)
        print(" [AVISO] NAVEGADOR CONECTADO, MAS ABA DO MEDICALSYS NÃO FOI LOCALIZADA")
        print("=" * 78)
        print(f"Não encontramos nenhuma aba aberta cuja URL contenha: '{URL_SUBSTRING}'")
        print(f"Total de abas abertas detectadas: {len(all_pages)}")
        print("\nAbra ou navegue até a tela do Medicalsys no navegador aberto e tente novamente.")
        print("=" * 78 + "\n")
        return browser, None

    matched_page = _select_medicalsys_page(matched_pages)
    if not matched_page:
        return browser, None

    try:
        matched_page.bring_to_front()
    except Exception:
        pass

    return browser, matched_page
