"""Orquestração, prévia, confirmação, loop seguro de alteração e relatório final.

O núcleo lógico (analyze_patients / execute_status_update) é independente de interface,
permitindo uso tanto via CLI (main.py) quanto via Interface Gráfica (gui.py).
"""

from collections import Counter
from dataclasses import dataclass, field
import signal
import sys
from typing import Callable, Dict, List, Optional, Tuple
from playwright.sync_api import Page

from medicalsys_automation.config import (
    CLOSE_EXTRA_TABS,
    DEFAULT_TIMEOUT_MS,
    DEV_PREFIX,
    IGNORE_FINALIZED,
    MAX_CONSECUTIVE_FAILURES,
)
from medicalsys_automation.pages import (
    ChangeResult,
    PatientItem,
    change_patient_status,
    is_calendar_view,
    normalize_text,
    read_all_patients,
)

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int, str], None]
StopChecker = Callable[[], bool]


@dataclass
class PreviewSummary:
    """Resumo estruturado da prévia antes da execução (sem PII)."""

    total: int
    target_status: str
    status_counts: Dict[str, int] = field(default_factory=dict)
    already_target: int = 0
    ignored_finalized: int = 0
    manual_pre_marked: int = 0
    candidates: int = 0
    dev_safety_ok: bool = True
    dev_safety_non_matching: int = 0
    dev_prefix: Optional[str] = None


@dataclass
class ExecutionReport:
    """Relatório estruturado da execução (sem PII)."""

    total: int
    target_status: str
    altered: List[str] = field(default_factory=list)
    already_correct: List[str] = field(default_factory=list)
    ignored_finalized: List[str] = field(default_factory=list)
    failed: List[Tuple[str, str]] = field(default_factory=list)
    manual_review: List[Tuple[str, str]] = field(default_factory=list)
    interrupted: bool = False
    emergency_stop_reason: str = ""


def _append_review_reason(patient: PatientItem, reason: str) -> None:
    """Marca paciente para revisão manual preservando motivos anteriores."""
    patient.manual_review = True
    if not patient.review_reason:
        patient.review_reason = reason
    elif reason not in patient.review_reason:
        patient.review_reason = f"{patient.review_reason}; {reason}"


def check_dev_safety(patients: List[PatientItem], dev_prefix: Optional[str] = None, emit_cli: bool = True) -> bool:
    """Verifica se todos os pacientes atendem ao DEV_PREFIX configurado.

    Se DEV_PREFIX estiver ativo e qualquer paciente não iniciar com ele,
    a execução é abortada imediatamente antes de qualquer modificação.
    """
    active_prefix = DEV_PREFIX if dev_prefix is None else dev_prefix
    if not active_prefix:
        return True

    prefix = normalize_text(active_prefix)
    non_matching = [p for p in patients if not normalize_text(p.name).startswith(prefix)]

    if non_matching:
        if emit_cli:
            print("\n" + "=" * 78)
            print(" [ABORTADO] MODO DE DESENVOLVIMENTO ATIVO (DEV_PREFIX)")
            print("=" * 78)
            print(f"O sistema está configurado com DEV_PREFIX = '{active_prefix}'.")
            print(f"Foram identificados {len(non_matching)} paciente(s) na lista sem esse prefixo.")
            print("Para segurança absoluta dos dados reais, a operação foi cancelada.")
            print("Nenhuma alteração foi realizada e nenhum dado foi capturado.")
            print("\nPara utilizar em ambiente de produção com pacientes reais:")
            print("Altere em medicalsys_automation/config.py: DEV_PREFIX = None")
            print("=" * 78 + "\n")
        return False

    return True


def mark_duplicate_names(patients: List[PatientItem]) -> None:
    """Identifica pacientes com nomes repetidos quando não houver ID estável."""
    counts = Counter(normalize_text(p.name) for p in patients)

    for p in patients:
        norm_name = normalize_text(p.name)
        if not p.stable_id and counts[norm_name] > 1:
            _append_review_reason(p, "Nome duplicado na lista sem identificador estável único")


def mark_unregistered_patients(patients: List[PatientItem], target_status: str) -> None:
    """Identifica pacientes provisórios (não cadastrados) para status que exigem cadastro."""
    if normalize_text(target_status) in {"aguardando", "finalizado"}:
        for p in patients:
            norm_name = normalize_text(p.name)
            if "não cadastrado" in norm_name or "nao cadastrado" in norm_name:
                _append_review_reason(
                    p,
                    f"Paciente provisório (não cadastrado) - requer cadastro prévio para status '{target_status}'",
                )


def _is_finalized_ignored(
    patient: PatientItem,
    target_status: str,
    ignore_finalized: Optional[bool] = None,
) -> bool:
    """Retorna True se o paciente deve ser ignorado por já estar Finalizado."""
    should_ignore = IGNORE_FINALIZED if ignore_finalized is None else ignore_finalized
    if not should_ignore:
        return False
    current = normalize_text(patient.current_status)
    return current == "finalizado" and current != normalize_text(target_status)


def analyze_patients(
    patients: List[PatientItem],
    target_status: str,
    dev_prefix: Optional[str] = ...,  # type: ignore[assignment]
    ignore_finalized: Optional[bool] = None,
) -> PreviewSummary:
    """Aplica regras preventivas nos pacientes e retorna um resumo estruturado para CLI ou GUI."""
    active_prefix = DEV_PREFIX if dev_prefix is ... else dev_prefix
    should_ignore = IGNORE_FINALIZED if ignore_finalized is None else ignore_finalized

    # Limpa marcações anteriores para permitir re-análise ao trocar status na GUI
    for p in patients:
        p.manual_review = False
        p.review_reason = ""

    dev_safety_ok = True
    non_matching_count = 0
    if active_prefix:
        prefix = normalize_text(active_prefix)
        non_matching_count = sum(1 for p in patients if not normalize_text(p.name).startswith(prefix))
        dev_safety_ok = non_matching_count == 0

    mark_duplicate_names(patients)
    mark_unregistered_patients(patients, target_status)

    total = len(patients)
    status_counts = dict(Counter(p.current_status for p in patients))
    target_norm = normalize_text(target_status)

    already_target = sum(1 for p in patients if normalize_text(p.current_status) == target_norm)
    ignored_finalized = sum(1 for p in patients if _is_finalized_ignored(p, target_status, should_ignore))
    manual_pre_marked = sum(
        1 for p in patients
        if p.manual_review
        and normalize_text(p.current_status) != target_norm
        and not _is_finalized_ignored(p, target_status, should_ignore)
    )
    candidates = max(0, total - already_target - ignored_finalized - manual_pre_marked)

    return PreviewSummary(
        total=total,
        target_status=target_status,
        status_counts=status_counts,
        already_target=already_target,
        ignored_finalized=ignored_finalized,
        manual_pre_marked=manual_pre_marked,
        candidates=candidates,
        dev_safety_ok=dev_safety_ok,
        dev_safety_non_matching=non_matching_count,
        dev_prefix=active_prefix,
    )


def format_report_text(report: ExecutionReport) -> str:
    """Formata um relatório legível (sem PII) reutilizável no CLI e na GUI."""
    header_title = "RELATÓRIO PARCIAL (INTERROMPIDO)" if report.interrupted else "RELATÓRIO FINAL DA OPERAÇÃO"
    lines = [
        "=" * 78,
        f"                        {header_title}",
        "=" * 78,
        f"Status de Destino                : {report.target_status}",
        f"Total de registros processados   : {report.total}",
        f"Alterados com sucesso            : {len(report.altered)}",
        f"Já estavam corretos (ignorados)  : {len(report.already_correct)}",
    ]
    if report.ignored_finalized:
        lines.append(f"Já finalizados (ignorados)       : {len(report.ignored_finalized)}")
    lines.append(f"Pulados para revisão prévia      : {len(report.manual_review)}")
    lines.append(f"Falhas na alteração              : {len(report.failed)}")
    if report.emergency_stop_reason:
        lines.append(f"Parada de emergência             : {report.emergency_stop_reason}")
    lines.append("-" * 78)

    if report.altered:
        lines.append(f"Identificadores Alterados        : {', '.join(report.altered)}")
    if report.already_correct:
        lines.append(f"Identificadores Já Corretos      : {', '.join(report.already_correct)}")
    if report.ignored_finalized:
        lines.append(f"Identificadores Finalizados      : {', '.join(report.ignored_finalized)}")
    if report.manual_review:
        lines.append("Pulados para Revisão Manual (pré-checagem):")
        for tag, reason in report.manual_review:
            lines.append(f"  - [{tag}]: {reason}")
    if report.failed:
        lines.append("Falhas na Alteração (revisar manualmente):")
        for tag, reason in report.failed:
            lines.append(f"  - [{tag}]: {reason}")

    lines.append("=" * 78)
    return "\n".join(lines)


def execute_status_update(
    page: Page,
    patients: List[PatientItem],
    target_status: str,
    calendar_view: bool,
    ignore_finalized: Optional[bool] = None,
    close_extra_tabs: Optional[bool] = None,
    max_consecutive_failures: int = MAX_CONSECUTIVE_FAILURES,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    should_stop: Optional[StopChecker] = None,
    on_log: Optional[LogCallback] = None,
    on_progress: Optional[ProgressCallback] = None,
) -> ExecutionReport:
    """Executa o loop seguro de atualização sem acoplamento a print/input/signal."""
    emit = on_log or (lambda _msg: None)
    should_ignore = IGNORE_FINALIZED if ignore_finalized is None else ignore_finalized
    should_close_tabs = CLOSE_EXTRA_TABS if close_extra_tabs is None else close_extra_tabs

    altered: List[str] = []
    already_correct: List[str] = []
    ignored_finalized: List[str] = []
    failed: List[Tuple[str, str]] = []
    manual_review: List[Tuple[str, str]] = []

    consecutive_failures = 0
    total_processed = 0
    total_items = len(patients)
    target_norm = normalize_text(target_status)
    interrupted = False
    emergency_stop_reason = ""

    emit("Iniciando processamento seguro dos pacientes...")

    for p in patients:
        if should_stop and should_stop():
            interrupted = True
            emit("[INFO] Parando o loop com segurança conforme solicitado.")
            break

        total_processed += 1
        tag = p.display_tag
        if on_progress:
            on_progress(total_processed, total_items, tag)

        if normalize_text(p.current_status) == target_norm:
            emit(f"[{tag}] Status já é '{target_status}'. Pulando...")
            already_correct.append(tag)
            continue

        if _is_finalized_ignored(p, target_status, should_ignore):
            emit(f"[{tag}] Status já é 'Finalizado' (IGNORE_FINALIZED=True). Pulando...")
            ignored_finalized.append(tag)
            continue

        if p.manual_review:
            emit(f"[{tag}] Marcado para REVISÃO MANUAL ({p.review_reason}). Pulando...")
            manual_review.append((tag, p.review_reason))
            continue

        emit(f"[{tag}] Alterando status de '{p.current_status}' para '{target_status}'...")
        try:
            result = change_patient_status(
                page,
                p,
                target_status,
                calendar_view=calendar_view,
                close_extra_tabs=should_close_tabs,
                timeout_ms=timeout_ms,
            )
        except Exception as err:
            is_closed = False
            try:
                is_closed = page.is_closed()
            except Exception:
                is_closed = True
            result = ChangeResult(
                success=False,
                reason=f"Erro inesperado ({type(err).__name__})",
                fatal=is_closed,
            )

        if result.success:
            emit(f"[{tag}] Sucesso: alterado e persistência confirmada.")
            altered.append(tag)
            consecutive_failures = 0
        else:
            reason = result.reason or "Falha ao alterar ou persistir status na interface"
            emit(f"[{tag}] AVISO: {reason}.")
            failed.append((tag, reason))
            consecutive_failures += 1

            if result.fatal:
                emergency_stop_reason = "Conexão com a aba do navegador perdida"
                emit("[PARADA DE EMERGÊNCIA] CONEXÃO COM A ABA DO NAVEGADOR PERDIDA.")
                break

            if consecutive_failures >= max_consecutive_failures:
                emergency_stop_reason = f"{consecutive_failures} falhas consecutivas detectadas"
                emit(f"[PARADA DE EMERGÊNCIA] {consecutive_failures} FALHAS CONSECUTIVAS DETECTADAS.")
                break

    return ExecutionReport(
        total=total_processed,
        target_status=target_status,
        altered=altered,
        already_correct=already_correct,
        ignored_finalized=ignored_finalized,
        failed=failed,
        manual_review=manual_review,
        interrupted=interrupted,
        emergency_stop_reason=emergency_stop_reason,
    )


# ==============================================================================
# INTERFACE CLI (RETROCOMPATÍVEL COM main.py)
# ==============================================================================

def show_preview_and_confirm(patients: List[PatientItem], target_status: str) -> bool:
    """Exibe prévia detalhada com contagens no terminal e solicita confirmação estrita ('sim')."""
    total = len(patients)
    status_counts = Counter(p.current_status for p in patients)
    target_norm = normalize_text(target_status)

    print("\n" + "=" * 78)
    print("                              PRÉVIA DA OPERAÇÃO")
    print("=" * 78)
    print(f"Total de pacientes identificados na lista : {total}")
    print(f"Status de destino selecionado             : {target_status}")
    print("\nContagem por Status Atual:")
    for status, count in status_counts.items():
        print(f"  - {status}: {count} paciente(s)")

    already_target = sum(1 for p in patients if normalize_text(p.current_status) == target_norm)
    ignored_finalized = sum(1 for p in patients if _is_finalized_ignored(p, target_status))
    manual_pre_marked = sum(
        1 for p in patients
        if p.manual_review
        and normalize_text(p.current_status) != target_norm
        and not _is_finalized_ignored(p, target_status)
    )
    candidates = total - already_target - ignored_finalized - manual_pre_marked

    print(f"\nPacientes que já estão no status de destino (serão ignorados)   : {already_target}")
    if ignored_finalized > 0:
        print(f"Pacientes já 'Finalizado' (ignorados via IGNORE_FINALIZED)      : {ignored_finalized}")
    if manual_pre_marked > 0:
        print(f"Pacientes com pendência (não cadastrados / duplicados)          : {manual_pre_marked}")
    print(f"Pacientes aptos para alteração imediata                         : {max(0, candidates)}")
    print("=" * 78)

    try:
        resposta = input("\nDigite 'sim' para confirmar e iniciar a alteração (qualquer outra resposta cancela): ")
    except (KeyboardInterrupt, EOFError):
        print("\n[CANCELADO] Operação cancelada pelo usuário. Nenhuma alteração foi efetuada.\n")
        return False

    if resposta.strip().lower() != "sim":
        print("\n[CANCELADO] Operação cancelada pelo usuário. Nenhuma alteração foi efetuada.\n")
        return False

    return True


def print_final_report(
    total: int,
    target_status: str,
    altered: List[str],
    already_correct: List[str],
    ignored_finalized: List[str],
    failed: List[Tuple[str, str]],
    manual_review: List[Tuple[str, str]],
    interrupted: bool = False,
) -> None:
    """Exibe o relatório final ou parcial no terminal utilizando estritamente identificadores sem PII."""
    report = ExecutionReport(
        total=total,
        target_status=target_status,
        altered=altered,
        already_correct=already_correct,
        ignored_finalized=ignored_finalized,
        failed=failed,
        manual_review=manual_review,
        interrupted=interrupted,
    )
    print("\n" + format_report_text(report) + "\n")


def run_status_update(page: Page, target_status: str) -> None:
    """Loop principal de alteração de status para o modo CLI com tratamento de Ctrl+C."""
    print("\nLendo registros de pacientes na interface do Medicalsys...")
    try:
        calendar_view = is_calendar_view(page)
        patients = read_all_patients(page, calendar_view=calendar_view)
    except Exception as e:
        print(f"\n[ERRO] Falha ao ler registros: {type(e).__name__}: {e}")
        return

    if not patients:
        print("\nNenhum paciente foi encontrado na visualização atual.")
        return

    if not check_dev_safety(patients):
        return

    mark_duplicate_names(patients)
    mark_unregistered_patients(patients, target_status)

    if not show_preview_and_confirm(patients, target_status):
        return

    stop_requested = False

    def handle_sigint(signum, frame):
        nonlocal stop_requested
        if not stop_requested:
            stop_requested = True
            print("\n\n[Ctrl+C detectado] Interrupção solicitada!")
            print("Aguardando a conclusão do paciente em andamento antes de parar...\n")
        else:
            print("\n[Ctrl+C forçado] Encerrando imediatamente.")
            sys.exit(1)

    original_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, handle_sigint)

    report = ExecutionReport(total=0, target_status=target_status)
    print()
    try:
        report = execute_status_update(
            page=page,
            patients=patients,
            target_status=target_status,
            calendar_view=calendar_view,
            ignore_finalized=IGNORE_FINALIZED,
            close_extra_tabs=CLOSE_EXTRA_TABS,
            max_consecutive_failures=MAX_CONSECUTIVE_FAILURES,
            timeout_ms=DEFAULT_TIMEOUT_MS,
            should_stop=lambda: stop_requested,
            on_log=print,
        )
    finally:
        signal.signal(signal.SIGINT, original_sigint)
        print_final_report(
            total=report.total,
            target_status=report.target_status,
            altered=report.altered,
            already_correct=report.already_correct,
            ignored_finalized=report.ignored_finalized,
            failed=report.failed,
            manual_review=report.manual_review,
            interrupted=report.interrupted or stop_requested,
        )
