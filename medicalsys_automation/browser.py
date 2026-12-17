"""Gerenciamento de conexão e inicialização do navegador via CDP (Chrome DevTools Protocol)."""

import os
import shutil
import subprocess
import time
from typing import List, Optional, Tuple
import urllib.request
from playwright.sync_api import Browser, Page, Playwright

from medicalsys_automation.config import (
    CDP_CONNECT_TIMEOUT_MS,
    CDP_PORT,
    MEDICALSYS_URL,
    URL_SUBSTRING,
)


def get_default_debug_profile_dir() -> str:
    """Retorna o diretório padrão de perfil isolado para depuração remota."""
    return os.path.join(os.path.expanduser("~"), "medicalsys_debug_profile")


def is_cdp_available(port: int = CDP_PORT, timeout: float = 1.0) -> bool:
    """Verifica rapidamente se há um navegador Chromium respondendo na porta CDP."""
    url = f"http://localhost:{port}/json/version"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def find_chromium_executable() -> Optional[str]:
    """Localiza o executável de Chrome, Edge ou Brave instalado no computador."""
    candidates: List[str] = []

    if os.name == "nt":
        program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app_data = os.environ.get("LOCALAPPDATA", "")

        candidates.extend([
            os.path.join(program_files, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(program_files_x86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local_app_data, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(program_files_x86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(program_files, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(program_files, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            os.path.join(local_app_data, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        ])

    for path in candidates:
        if path and os.path.isfile(path):
            return path

    for binary in ("chrome.exe", "msedge.exe", "brave.exe", "google-chrome", "chromium", "microsoft-edge"):
        found = shutil.which(binary)
        if found:
            return found

    return None


def launch_debug_browser(
    url: str = MEDICALSYS_URL,
    port: int = CDP_PORT,
    profile_dir: Optional[str] = None,
    wait_seconds: float = 6.0,
) -> Tuple[bool, str]:
    """Abre um navegador Chromium já configurado com depuração remota (CDP).

    Se a porta CDP já estiver ativa, apenas informa que o navegador já está pronto.
    """
    if is_cdp_available(port=port):
        return True, f"Navegador com depuração já está aberto na porta {port}."

    executable = find_chromium_executable()
    if not executable:
        return (
            False,
            "Não foi encontrado Google Chrome, Microsoft Edge ou Brave instalado neste computador.",
        )

    user_data_dir = profile_dir or get_default_debug_profile_dir()
    os.makedirs(user_data_dir, exist_ok=True)

    args = [
        executable,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={user_data_dir}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if url:
        args.append(url)

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    try:
        subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except Exception as exc:
        return False, f"Falha ao iniciar o navegador ({type(exc).__name__}: {exc})."

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if is_cdp_available(port=port, timeout=0.6):
            browser_name = os.path.basename(executable)
            return True, f"Navegador ({browser_name}) iniciado na porta {port}. Faça login no Medicalsys."
        time.sleep(0.25)

    return (
        False,
        f"O navegador foi iniciado, mas a porta CDP {port} não respondeu em {wait_seconds:.0f}s. "
        "Verifique se outra janela está usando o mesmo perfil de depuração.",
    )


def print_cdp_instructions(error_detail: str = "", port: int = CDP_PORT) -> None:
    """Exibe instruções amigáveis no terminal sobre como iniciar o navegador com CDP."""
    suggested_profile_dir = get_default_debug_profile_dir()

    print("\n" + "=" * 78)
    print(f" [AVISO] NÃO FOI POSSÍVEL CONECTAR AO NAVEGADOR NA PORTA {port}")
    print("=" * 78)
    if error_detail:
        print(f"Detalhe técnico: {error_detail}\n")
    print("O navegador precisa ser iniciado com depuração remota e um perfil separado.")
    print("Navegadores baseados em Chromium não permitem depuração no perfil padrão em uso.\n")
    print("Como iniciar (feche as janelas normais do navegador ou execute em um novo terminal):")
    print("\n* Opção 1: Google Chrome")
    print(f'  chrome.exe --remote-debugging-port={port} --user-data-dir="{suggested_profile_dir}"')
    print("\n* Opção 2: Brave Browser")
    print(f'  & "C:\\Program Files\\BraveSoftware\\Brave-Browser\\Application\\brave.exe" --remote-debugging-port={port} --user-data-dir="{suggested_profile_dir}"')
    print("\n* Opção 3: Microsoft Edge")
    print(f'  & "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" --remote-debugging-port={port} --user-data-dir="{suggested_profile_dir}"')
    print("\nDepois que a janela abrir:")
    print("1. Acesse o Medicalsys e faça o seu login manualmente.")
    print("2. Abra a página onde os pacientes estão listados.")
    print("3. Execute este script novamente: python main.py")
    print("=" * 78 + "\n")


def list_medicalsys_pages(browser: Browser, url_substring: str = URL_SUBSTRING) -> List[Page]:
    """Lista todas as abas abertas cuja URL corresponde ao Medicalsys."""
    matched_pages: List[Page] = []
    needle = url_substring.lower()
    for context in browser.contexts:
        for page in context.pages:
            try:
                if needle in page.url.lower():
                    matched_pages.append(page)
            except Exception:
                pass
    return matched_pages


def _select_medicalsys_page(matched_pages: List[Page], interactive: bool = True) -> Optional[Page]:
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
    if not interactive:
        return candidates[0]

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


def connect_browser(
    playwright: Playwright,
    cdp_port: int = CDP_PORT,
    url_substring: str = URL_SUBSTRING,
    interactive: bool = True,
) -> Tuple[Optional[Browser], Optional[Page]]:
    """Conecta ao navegador aberto via CDP e localiza a aba do Medicalsys.

    Returns:
        Tuple[Optional[Browser], Optional[Page]]: Instâncias de Browser e Page,
        ou (None, None) se não conseguir conectar ou encontrar a aba.
    """
    cdp_url = f"http://localhost:{cdp_port}"
    try:
        browser = playwright.chromium.connect_over_cdp(cdp_url, timeout=CDP_CONNECT_TIMEOUT_MS)
    except Exception as exc:
        if interactive:
            print_cdp_instructions(f"{type(exc).__name__}: {exc}", port=cdp_port)
        return None, None

    matched_pages = list_medicalsys_pages(browser, url_substring=url_substring)
    all_pages_count = sum(len(ctx.pages) for ctx in browser.contexts)

    if not matched_pages:
        if interactive:
            print("\n" + "=" * 78)
            print(" [AVISO] NAVEGADOR CONECTADO, MAS ABA DO MEDICALSYS NÃO FOI LOCALIZADA")
            print("=" * 78)
            print(f"Não encontramos nenhuma aba aberta cuja URL contenha: '{url_substring}'")
            print(f"Total de abas abertas detectadas: {all_pages_count}")
            print("\nAbra ou navegue até a tela do Medicalsys no navegador aberto e tente novamente.")
            print("=" * 78 + "\n")
        return browser, None

    matched_page = _select_medicalsys_page(matched_pages, interactive=interactive)
    if not matched_page:
        return browser, None

    try:
        matched_page.bring_to_front()
    except Exception:
        pass

    return browser, matched_page
