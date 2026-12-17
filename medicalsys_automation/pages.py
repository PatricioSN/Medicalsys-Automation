"""Seletores e ações do sistema Medicalsys na interface web.

Centraliza todas as interações com o DOM utilizando get_by_role, get_by_label,
get_by_text e seletores semânticos com esperas explícitas do Playwright.
Suporta tanto a visualização em Agenda/Calendário (FullCalendar) quanto em Tabela.
Trata especificamente a confirmação de presença no modalConfirmar para o status Aguardando.
"""

from dataclasses import dataclass
import time
from typing import Dict, List, Optional, Set
from playwright.sync_api import BrowserContext, Locator, Page
from medicalsys_automation.config import CLOSE_EXTRA_TABS, DEFAULT_TIMEOUT_MS


def normalize_text(text: str) -> str:
    """Normaliza textos para comparação consistente (case-insensitive e sem espaços extras)."""
    return " ".join((text or "").strip().casefold().split())


@dataclass
class PatientItem:
    """Representação em memória de um paciente identificado na página."""
    anon_id: str                      # Ex: P01, P02 (usado exclusivamente em logs e relatórios)
    name: str                         # Usado para localização e checagem de DEV_PREFIX (nunca exibido em log)
    current_status: str               # Texto exato do status atual obtido na página
    stable_id: Optional[str] = None   # ID estável do registro (ID do agendamento ou paciente)
    schedule_time: str = ""           # Horário do agendamento (dado operacional sem PII para revisão)
    table_page: Optional[int] = None  # Número da página na visualização em tabela (1-based)
    manual_review: bool = False       # Flag se precisa de revisão manual
    review_reason: str = ""           # Motivo de marcar para revisão manual

    @property
    def display_tag(self) -> str:
        """Etiqueta segura (sem PII) para logs e relatórios."""
        if self.schedule_time:
            return f"{self.anon_id} | {self.schedule_time}"
        return self.anon_id


@dataclass
class ChangeResult:
    """Resultado estruturado da tentativa de alteração de status."""
    success: bool
    reason: str = ""
    fatal: bool = False


def is_calendar_view(page: Page) -> bool:
    """Verifica se a página aberta é a visualização da Agenda / Calendário."""
    return page.locator("#calendar").count() > 0


# ==============================================================================
# FLUXO 1: AGENDA / CALENDÁRIO (FULLCALENDAR DO MEDICALSYS)
# ==============================================================================

def read_calendar_patients(page: Page) -> List[PatientItem]:
    """Extrai todos os pacientes e status presentes na Agenda do Medicalsys."""
    page.locator("#calendar").wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)

    events_data = page.evaluate("""() => {
        if (!window.jQuery || !$('#calendar').fullCalendar) return [];
        const events = $('#calendar').fullCalendar('clientEvents');
        return events.map(e => {
            let horario = '';
            if (e.start) {
                try {
                    if (typeof e.start.format === 'function') {
                        horario = e.start.format('HH:mm');
                    } else {
                        const raw = String(e.start);
                        const match = raw.match(/\\b(\\d{2}:\\d{2})\\b/);
                        horario = match ? match[1] : '';
                    }
                } catch (_) {
                    horario = '';
                }
            }
            return {
                id: String(e.id || e._id || ''),
                paciente: String(e.paciente || (e.title || '').split('\\n')[0] || '').trim(),
                situacao: String(e.situacao || 'Desconhecido').trim(),
                horario: horario
            };
        });
    }""")

    patients: List[PatientItem] = []
    for ev in events_data:
        if not ev["paciente"]:
            continue
        patients.append(PatientItem(
            anon_id=f"P{len(patients) + 1:02d}",
            name=ev["paciente"],
            current_status=ev["situacao"],
            stable_id=ev["id"] or None,
            schedule_time=ev.get("horario", ""),
        ))

    return patients


def _has_open_overlays(page: Page) -> bool:
    """Verifica rapidamente se há popover, dropdown Select2 ou modal aberto."""
    try:
        return bool(page.evaluate("""() => {
            return Boolean(
                document.querySelector('.popover.in') ||
                document.querySelector('.select2-container--open') ||
                document.querySelector('.select2-dropdown') ||
                document.querySelector('.modal.in')
            );
        }"""))
    except Exception:
        return False


def _force_close_all_overlays(page: Page) -> None:
    """Fecha popovers, dropdowns Select2 e modais remanescentes sem esperas fixas desnecessárias."""
    if not _has_open_overlays(page):
        return

    try:
        page.evaluate("""() => {
            // Fecha popovers do Bootstrap
            if (window.closePopover) window.closePopover();
            if (window.fecharPopovers) window.fecharPopovers();

            // Fecha Select2 preferencialmente pela própria API antes de limpar o DOM
            if (window.jQuery) {
                try {
                    $('.select2-hidden-accessible').each(function() {
                        if ($(this).data('select2')) {
                            $(this).select2('close');
                        }
                    });
                } catch (_) {}
                $('.select2-container--open').removeClass('select2-container--open');
                $('.select2-dropdown').remove();
            }
        }""")
    except Exception:
        pass

    try:
        page.keyboard.press("Escape")
    except Exception:
        pass

    # Aguarda os overlays sumirem de forma reativa (sem sleep fixo de 400ms)
    try:
        page.wait_for_function(
            """() => !document.querySelector('.popover.in') && !document.querySelector('.select2-dropdown')""",
            timeout=1500,
        )
    except Exception:
        pass


def _wait_for_popover_ready(page: Page) -> bool:
    """Aguarda o popover estar aberto e o Select2 interno renderizado e pronto."""
    try:
        page.wait_for_selector(".popover.in", state="visible", timeout=DEFAULT_TIMEOUT_MS)
        page.wait_for_selector(".popover.in .select2-container", state="visible", timeout=DEFAULT_TIMEOUT_MS)
        page.wait_for_function(
            """() => {
                const sel = document.querySelector('.popover.in .select2-selection__rendered');
                return sel && sel.innerText.trim().length > 0;
            }""",
            timeout=DEFAULT_TIMEOUT_MS,
        )
        return True
    except Exception:
        return False


def _get_calendar_event_locator(page: Page, patient: PatientItem) -> Optional[Locator]:
    """Localiza o card exato do evento no calendário pelo ID único do agendamento.

    Quando patient.stable_id está presente, NÃO faz fallback por nome para evitar
    alterar pacientes homônimos ou outro procedimento do mesmo paciente.
    """
    if patient.stable_id:
        found = page.evaluate("""(id) => {
            document.querySelectorAll('.fc-event[data-ms-target-event]').forEach(el => {
                el.removeAttribute('data-ms-target-event');
            });
            let matched = false;
            $('.fc-event').each(function() {
                const seg = $(this).data('fcSeg') || $(this).data('fc-seg');
                if (seg && seg.event && (String(seg.event.id) === String(id) || String(seg.event._id) === String(id))) {
                    this.setAttribute('data-ms-target-event', 'true');
                    matched = true;
                    return false;
                }
            });
            return matched;
        }""", patient.stable_id)
        if found:
            loc = page.locator('.fc-event[data-ms-target-event="true"]')
            if loc.count() > 0:
                return loc.first
        return None

    # Fallback por nome apenas quando não existe stable_id (duplicados já são barrados no runner)
    event_loc = page.locator(".fc-event").filter(has_text=patient.name)
    if event_loc.count() > 0:
        return event_loc.first

    return None


def _close_extra_pages(
    context: BrowserContext,
    existing_pages: Set[Page],
    main_page: Page,
    close_extra_tabs: Optional[bool] = None,
) -> int:
    """Fecha imediatamente quaisquer abas novas abertas fora do conjunto inicial."""
    should_close = CLOSE_EXTRA_TABS if close_extra_tabs is None else close_extra_tabs
    if not should_close:
        return 0

    closed = 0
    for extra_page in list(context.pages):
        if extra_page not in existing_pages and extra_page != main_page:
            if not extra_page.is_closed():
                try:
                    extra_page.close(run_before_unload=False)
                    closed += 1
                except Exception:
                    pass

    if closed > 0:
        try:
            main_page.bring_to_front()
        except Exception:
            pass

    return closed


def _confirm_presence_and_close_tabs(
    page: Page,
    close_extra_tabs: Optional[bool] = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> ChangeResult:
    """Confirma presença no modal #btn-confirma-presenca e fecha abas extras de forma reativa."""
    should_close = CLOSE_EXTRA_TABS if close_extra_tabs is None else close_extra_tabs
    context = page.context
    existing_pages: Set[Page] = set(context.pages)
    captured_pages: List[Page] = []

    def _on_new_page(new_page: Page) -> None:
        captured_pages.append(new_page)

    if should_close:
        context.on("page", _on_new_page)

    try:
        btn_confirmar = page.locator("#btn-confirma-presenca")
        btn_confirmar.wait_for(state="visible", timeout=timeout_ms)
        btn_confirmar.click()

        # Monitora simultaneamente o surgimento da aba extra e o fechamento do modal.
        # Isso fecha a aba assim que ela abre (sem esperar 600ms fixos ou throttling em segundo plano).
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        closed_tabs = 0
        modal_hidden = False

        while time.monotonic() < deadline:
            if should_close and (captured_pages or len(context.pages) > len(existing_pages)):
                captured_pages.clear()
                closed_tabs += _close_extra_pages(context, existing_pages, page, close_extra_tabs=should_close)

            try:
                modal_visible = page.locator(".modal.in").is_visible()
            except Exception:
                modal_visible = False

            if not modal_visible:
                modal_hidden = True
                break

            page.wait_for_timeout(50)

        if not modal_hidden:
            return ChangeResult(False, "Modal de confirmação de presença não fechou dentro do tempo limite")

        # Se nenhuma aba extra abriu ainda, aguarda brevemente de forma reativa (quebra assim que fechar)
        if should_close and closed_tabs == 0:
            grace_deadline = time.monotonic() + 0.45
            while time.monotonic() < grace_deadline:
                if captured_pages or len(context.pages) > len(existing_pages):
                    captured_pages.clear()
                    closed_tabs += _close_extra_pages(context, existing_pages, page, close_extra_tabs=should_close)
                    if closed_tabs > 0:
                        break
                page.wait_for_timeout(50)

        if should_close:
            _close_extra_pages(context, existing_pages, page, close_extra_tabs=should_close)

        try:
            page.bring_to_front()
        except Exception:
            pass

        return ChangeResult(True)
    except Exception as exc:
        return ChangeResult(False, f"Erro ao confirmar presença ({type(exc).__name__})")
    finally:
        if should_close:
            try:
                context.remove_listener("page", _on_new_page)
            except Exception:
                pass


def _verify_calendar_persistence(page: Page, patient: PatientItem, target_status: str) -> bool:
    """Confirma no estado interno do FullCalendar que o status foi persistido."""
    normalized_target = normalize_text(target_status)
    normalized_name = normalize_text(patient.name)

    js_predicate = """({ id, normalizedName, normalizedTarget }) => {
        if (!window.jQuery || !$('#calendar').fullCalendar) return false;
        const norm = (v) => String(v || '').trim().toLowerCase().replace(/\\s+/g, ' ');
        const events = $('#calendar').fullCalendar('clientEvents');
        const ev = events.find(e => {
            if (id) {
                return String(e.id) === String(id) || String(e._id) === String(id);
            }
            const evName = e.paciente || (e.title || '').split('\\n')[0] || '';
            return norm(evName) === normalizedName;
        });
        return Boolean(ev && ev.situacao && norm(ev.situacao) === normalizedTarget);
    }"""

    payload = {
        "id": patient.stable_id,
        "normalizedName": normalized_name,
        "normalizedTarget": normalized_target,
    }

    try:
        page.wait_for_function(js_predicate, arg=payload, timeout=DEFAULT_TIMEOUT_MS)
        return True
    except Exception:
        try:
            return bool(page.evaluate(js_predicate, payload))
        except Exception:
            return False


def change_calendar_patient_status(
    page: Page,
    patient: PatientItem,
    target_status: str,
    close_extra_tabs: Optional[bool] = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> ChangeResult:
    """Altera o status de um agendamento na Agenda/Calendário, tratando confirmação de presença e abas extras."""
    # 0. Limpeza de overlays apenas se houver algo aberto
    _force_close_all_overlays(page)

    # 1. Localiza o card do evento no calendário pelo ID estável exclusivo
    target_event = _get_calendar_event_locator(page, patient)
    if not target_event or target_event.count() == 0:
        return ChangeResult(False, "Card do agendamento não encontrado na agenda")

    target_event.click()

    # 2. Aguarda o popover estar totalmente pronto (aberto + Select2 renderizado)
    if not _wait_for_popover_ready(page):
        _force_close_all_overlays(page)
        return ChangeResult(False, "Popover do agendamento não carregou completamente")

    popover = page.locator(".popover.in")

    # 3. Abre o dropdown Select2 de status
    select2_container = popover.locator(".select2-container").first
    select2_container.click()

    try:
        page.wait_for_selector(".select2-results__option", state="visible", timeout=DEFAULT_TIMEOUT_MS)
    except Exception:
        _force_close_all_overlays(page)
        return ChangeResult(False, "Lista de status (Select2) não abriu")

    # 4. Localiza correspondência exata (case-insensitive) em única chamada CDP
    results = page.locator(".select2-results__option")
    options_texts = results.all_inner_texts()
    normalized_target = normalize_text(target_status)

    match_index: Optional[int] = None
    for idx, text in enumerate(options_texts):
        if normalize_text(text) == normalized_target:
            match_index = idx
            break

    if match_index is None:
        _force_close_all_overlays(page)
        return ChangeResult(False, f"Status '{target_status}' indisponível no dropdown para este paciente")

    # 5. Clica na opção exata encontrada
    results.nth(match_index).click()

    # 6. Tratamento especial: modal "CONFIRMAR PRESENÇA" (obrigatório para status Aguardando)
    if normalized_target == "aguardando":
        confirm_res = _confirm_presence_and_close_tabs(
            page,
            close_extra_tabs=close_extra_tabs,
            timeout_ms=timeout_ms,
        )
        if not confirm_res.success:
            _force_close_all_overlays(page)
            return confirm_res

    # 7. Aguarda a confirmação de persistência no FullCalendar
    persisted = _verify_calendar_persistence(page, patient, target_status)

    # 8. Limpeza final antes de passar para o próximo paciente
    _force_close_all_overlays(page)

    if not persisted:
        return ChangeResult(False, "Alteração não confirmada no FullCalendar dentro do tempo limite")

    return ChangeResult(True)


# ==============================================================================
# FLUXO 2: TABELAS COM PAGINAÇÃO (SALA DE ESPERA / PACIENTES)
# ==============================================================================

def get_table_locator(page: Page) -> Locator:
    """Retorna o locator da tabela principal de registros na página."""
    return page.get_by_role("table").first


def detect_columns_mapping(page: Page) -> Dict[str, int]:
    """Mapeia os nomes das colunas aos seus respectivos índices na tabela."""
    mapping: Dict[str, int] = {}
    table = get_table_locator(page)
    headers = table.locator("thead th")

    for i, raw_text in enumerate(headers.all_inner_texts()):
        text = raw_text.strip().upper()
        if "PACIENTE" in text or "NOME" in text:
            mapping["name"] = i
        elif "STATUS" in text or "SITUA" in text:
            mapping["status"] = i
        elif "CPF" in text:
            mapping["cpf"] = i
        elif "AÇÕ" in text or "ACO" in text or "AÇÃO" in text:
            mapping["actions"] = i

    return mapping


def _get_next_page_button(page: Page) -> Optional[Locator]:
    """Retorna o botão/link 'Próximo' se existir e estiver habilitado (incluindo checagem do <li> pai)."""
    next_btn = page.get_by_role("link", name="Próximo")
    if next_btn.count() == 0:
        next_btn = page.get_by_text("Próximo", exact=True)

    if next_btn.count() == 0:
        return None

    btn = next_btn.first
    if not btn.is_visible():
        return None

    is_disabled = btn.evaluate("""(el) => {
        if (el.disabled) return true;
        if (el.getAttribute('aria-disabled') === 'true') return true;
        if ((el.className || '').toLowerCase().includes('disabled')) return true;
        const parentLi = el.closest('li');
        if (parentLi) {
            if (parentLi.getAttribute('aria-disabled') === 'true') return true;
            if ((parentLi.className || '').toLowerCase().includes('disabled')) return true;
        }
        return false;
    }""")
    if is_disabled:
        return None

    return btn


def _get_table_page_signature(table: Locator) -> str:
    """Gera uma assinatura do conteúdo atual da tabela para detectar troca real de página AJAX."""
    try:
        rows_text = table.locator("tbody tr").all_inner_texts()
        return "|".join(t.strip() for t in rows_text)
    except Exception:
        return ""


def _wait_table_page_change(page: Page, table: Locator, previous_signature: str) -> bool:
    """Aguarda a tabela realmente mudar de conteúdo após clicar na paginação (full load ou AJAX)."""
    deadline = time.monotonic() + (DEFAULT_TIMEOUT_MS / 1000.0)
    while time.monotonic() < deadline:
        current_signature = _get_table_page_signature(table)
        if current_signature and current_signature != previous_signature:
            return True
        page.wait_for_timeout(100)
    return False


def _go_to_first_table_page(page: Page, table: Locator) -> None:
    """Tenta retornar à página 1 da tabela após uma leitura completa paginada."""
    first_btn = page.get_by_role("link", name="1", exact=True)
    if first_btn.count() == 0:
        first_btn = page.get_by_role("link", name="Primeiro")

    if first_btn.count() > 0 and first_btn.first.is_visible():
        prev_sig = _get_table_page_signature(table)
        try:
            first_btn.first.click()
            _wait_table_page_change(page, table, prev_sig)
        except Exception:
            pass


def read_table_patients(page: Page) -> List[PatientItem]:
    """Lê pacientes de páginas de tabela do Medicalsys com paginação segura."""
    all_patients: List[PatientItem] = []
    table = get_table_locator(page)
    col_map = detect_columns_mapping(page)
    current_page_num = 1
    seen_signatures: Set[str] = set()

    while True:
        sig = _get_table_page_signature(table)
        if sig and sig in seen_signatures:
            break
        if sig:
            seen_signatures.add(sig)

        rows = table.locator("tbody tr")
        row_count = rows.count()

        for i in range(row_count):
            row = rows.nth(i)
            cells = row.locator("td")
            cell_count = cells.count()
            if cell_count == 0:
                continue

            name_idx = col_map.get("name", 0)
            if name_idx >= cell_count:
                continue

            name = cells.nth(name_idx).inner_text().strip()
            if not name:
                continue

            status_text = "Desconhecido"
            if "status" in col_map and col_map["status"] < cell_count:
                status_text = cells.nth(col_map["status"]).inner_text().strip()

            stable_id = row.get_attribute("data-id") or row.get_attribute("id")
            if not stable_id and "cpf" in col_map and col_map["cpf"] < cell_count:
                cpf_val = cells.nth(col_map["cpf"]).inner_text().strip()
                if cpf_val:
                    stable_id = f"CPF_{cpf_val}"

            all_patients.append(PatientItem(
                anon_id=f"P{len(all_patients) + 1:02d}",
                name=name,
                current_status=status_text,
                stable_id=stable_id,
                table_page=current_page_num,
            ))

        next_btn = _get_next_page_button(page)
        if not next_btn:
            break

        next_btn.click()
        if not _wait_table_page_change(page, table, sig):
            break
        current_page_num += 1

    if current_page_num > 1:
        _go_to_first_table_page(page, table)

    return all_patients


def _find_table_row_on_current_page(table: Locator, patient: PatientItem, col_map: Dict[str, int]) -> Optional[Locator]:
    """Localiza a linha do paciente na página atual usando stable_id antes do nome exato."""
    rows = table.locator("tbody tr")
    row_count = rows.count()
    name_idx = col_map.get("name", 0)
    cpf_idx = col_map.get("cpf")
    target_name_norm = normalize_text(patient.name)

    for i in range(row_count):
        row = rows.nth(i)
        if patient.stable_id:
            row_id = row.get_attribute("data-id") or row.get_attribute("id")
            if row_id and row_id == patient.stable_id:
                return row
            if patient.stable_id.startswith("CPF_") and cpf_idx is not None:
                cells = row.locator("td")
                if cpf_idx < cells.count():
                    cpf_val = cells.nth(cpf_idx).inner_text().strip()
                    if f"CPF_{cpf_val}" == patient.stable_id:
                        return row
        else:
            cells = row.locator("td")
            if name_idx < cells.count():
                cell_name = normalize_text(cells.nth(name_idx).inner_text())
                if cell_name == target_name_norm:
                    return row

    return None


def change_table_patient_status(page: Page, patient: PatientItem, target_status: str) -> ChangeResult:
    """Altera o status de um paciente na visualização em tabela (com suporte a paginação e confirmação)."""
    table = get_table_locator(page)
    col_map = detect_columns_mapping(page)

    row = _find_table_row_on_current_page(table, patient, col_map)

    # Se não estiver na página atual, avança pelas páginas da tabela até localizar
    if row is None:
        visited: Set[str] = set()
        while row is None:
            sig = _get_table_page_signature(table)
            if sig in visited:
                break
            visited.add(sig)
            next_btn = _get_next_page_button(page)
            if not next_btn:
                break
            next_btn.click()
            if not _wait_table_page_change(page, table, sig):
                break
            row = _find_table_row_on_current_page(table, patient, col_map)

    if row is None:
        return ChangeResult(False, "Registro não encontrado na tabela")

    edit_btn = row.locator("a[title*='Editar'], button[title*='Editar'], .fa-pencil, .fa-edit").first
    if edit_btn.count() == 0:
        return ChangeResult(False, "Botão de edição não encontrado na linha da tabela")

    edit_btn.click()
    modal = page.locator(".modal.show, .modal.in, [role='dialog']").first
    modal.wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)
    modal.get_by_label("Status", exact=False).select_option(label=target_status)
    modal.get_by_role("button", name="SALVAR").click()
    modal.wait_for(state="hidden", timeout=DEFAULT_TIMEOUT_MS)

    # Confirma persistência na coluna de status quando disponível
    if "status" in col_map:
        status_idx = col_map["status"]
        target_norm = normalize_text(target_status)
        deadline = time.monotonic() + (DEFAULT_TIMEOUT_MS / 1000.0)
        while time.monotonic() < deadline:
            updated_row = _find_table_row_on_current_page(table, patient, col_map)
            if updated_row is not None:
                cells = updated_row.locator("td")
                if status_idx < cells.count():
                    current_norm = normalize_text(cells.nth(status_idx).inner_text())
                    if current_norm == target_norm:
                        return ChangeResult(True)
            page.wait_for_timeout(150)
        return ChangeResult(False, "Status na tabela não refletiu a alteração após salvar")

    return ChangeResult(True)


# ==============================================================================
# FUNÇÕES PRINCIPAIS DE ENTRADA (CHAMADAS PELO RUNNER)
# ==============================================================================

def read_all_patients(page: Page, calendar_view: Optional[bool] = None) -> List[PatientItem]:
    """Ponto de entrada unificado para leitura de todos os pacientes da tela aberta."""
    use_calendar = is_calendar_view(page) if calendar_view is None else calendar_view
    if use_calendar:
        return read_calendar_patients(page)
    return read_table_patients(page)


def change_patient_status(
    page: Page,
    patient: PatientItem,
    target_status: str,
    calendar_view: Optional[bool] = None,
    close_extra_tabs: Optional[bool] = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> ChangeResult:
    """Ponto de entrada unificado para alteração do status de um paciente."""
    if page.is_closed():
        return ChangeResult(False, "A aba do navegador foi fechada", fatal=True)

    use_calendar = is_calendar_view(page) if calendar_view is None else calendar_view
    if use_calendar:
        return change_calendar_patient_status(
            page,
            patient,
            target_status,
            close_extra_tabs=close_extra_tabs,
            timeout_ms=timeout_ms,
        )
    return change_table_patient_status(page, patient, target_status)
