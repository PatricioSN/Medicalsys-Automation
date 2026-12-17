"""Orquestração, prévia, confirmação, loop seguro de alteração e relatório final."""

import signal
import sys
from collections import Counter
from typing import List, Tuple
from playwright.sync_api import Page
from medicalsys_automation.config import DEV_PREFIX, IGNORE_FINALIZED, MAX_CONSECUTIVE_FAILURES
from medicalsys_automation.pages import (
    ChangeResult,
    PatientItem,
    change_patient_status,
    is_calendar_view,
    normalize_text,
    read_all_patients,
)


def _append_review_reason(patient: PatientItem, reason: str) -> None:
    """Marca paciente para revisão manual preservando motivos anteriores."""
    patient.manual_review = True
    if not patient.review_reason:
        patient.review_reason = reason
    elif reason not in patient.review_reason:
        patient.review_reason = f"{patient.review_reason}; {reason}"


def check_dev_safety(patients: List[PatientItem]) -> bool:
    """Verifica se todos os pacientes atendem ao DEV_PREFIX configurado.

    Se DEV_PREFIX estiver ativo e qualquer paciente não iniciar com ele,
    a execução é abortada imediatamente antes de qualquer modificação.
    """
    if not DEV_PREFIX:
        return True

    prefix = normalize_text(DEV_PREFIX)
    non_matching = [p for p in patients if not normalize_text(p.name).startswith(prefix)]

    if non_matching:
        print("\n" + "=" * 78)
        print(" [ABORTADO] MODO DE DESENVOLVIMENTO ATIVO (DEV_PREFIX)")
        print("=" * 78)
        print(f"O sistema está configurado com DEV_PREFIX = '{DEV_PREFIX}'.")
        print(f"Foram identificados {len(non_matching)} paciente(s) na lista sem esse prefixo.")
        print("Para segurança absoluta dos dados reais, a operação foi cancelada.")
        print("Nenhuma alteração foi realizada e nenhum dado foi capturado.")
        print("\nPara utilizar em ambiente de produção com pacientes reais:")
        print("Altere em medicalsys_automation/config.py: DEV_PREFIX = None")
        print("=" * 78 + "\n")
        return False

    return True


def mark_duplicate_names(patients: List[PatientItem]) -> None:
    """Identifica pacientes com nomes repetidos quando não houver ID estável.

    Nomes repetidos sem ID estável são marcados preventivamente para revisão manual.
    """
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


def _is_finalized_ignored(patient: PatientItem, target_status: str) -> bool:
    """Retorna True se o paciente deve ser ignorado por já estar Finalizado."""
    if not IGNORE_FINALIZED:
        return False
    current = normalize_text(patient.current_status)
    return current == "finalizado" and current != normalize_text(target_status)


def show_preview_and_confirm(patients: List[PatientItem], target_status: str) -> bool:
    """Exibe prévia detalhada com contagens e solicita confirmação estrita ('sim')."""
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
    """Exibe o relatório final ou parcial utilizando estritamente identificadores sem PII."""
    header_title = "RELATÓRIO PARCIAL (INTERROMPIDO)" if interrupted else "RELATÓRIO FINAL DA OPERAÇÃO"

    print("\n" + "=" * 78)
    print(f"                        {header_title}")
    print("=" * 78)
    print(f"Status de Destino                : {target_status}")
    print(f"Total de registros processados   : {total}")
    print(f"Alterados com sucesso            : {len(altered)}")
    print(f"Já estavam corretos (ignorados)  : {len(already_correct)}")
    if ignored_finalized:
        print(f"Já finalizados (ignorados)       : {len(ignored_finalized)}")
    print(f"Pulados para revisão prévia      : {len(manual_review)}")
    print(f"Falhas na alteração              : {len(failed)}")
    print("-" * 78)

    if altered:
        print(f"Identificadores Alterados        : {', '.join(altered)}")
    if already_correct:
        print(f"Identificadores Já Corretos      : {', '.join(already_correct)}")
    if ignored_finalized:
        print(f"Identificadores Finalizados      : {', '.join(ignored_finalized)}")
    if manual_review:
        print("Pulados para Revisão Manual (pré-checagem):")
        for tag, reason in manual_review:
            print(f"  - [{tag}]: {reason}")
    if failed:
        print("Falhas na Alteração (revisar manualmente):")
        for tag, reason in failed:
            print(f"  - [{tag}]: {reason}")

    print("=" * 78 + "\n")


def run_status_update(page: Page, target_status: str) -> None:
    """Loop principal de alteração de status com tratamento de interrupção e verificação."""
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

    # Verificação de segurança de DEV_PREFIX
    if not check_dev_safety(patients):
        return

    # Marcação preventiva de duplicidades e pacientes provisórios
    mark_duplicate_names(patients)
    mark_unregistered_patients(patients, target_status)

    # Prévia e confirmação
    if not show_preview_and_confirm(patients, target_status):
        return

    # Controle de interrupção graciosa (Ctrl+C)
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

    altered: List[str] = []
    already_correct: List[str] = []
    ignored_finalized: List[str] = []
    failed: List[Tuple[str, str]] = []
    manual_review: List[Tuple[str, str]] = []

    consecutive_failures = 0
    total_processed = 0
    target_norm = normalize_text(target_status)

    print("\nIniciando processamento seguro dos pacientes...\n")

    try:
        for p in patients:
            if stop_requested:
                print("[INFO] Parando o loop com segurança conforme solicitado via Ctrl+C.")
                break

            total_processed += 1
            tag = p.display_tag

            # Se já estiver com o status desejado
            if normalize_text(p.current_status) == target_norm:
                print(f"[{tag}] Status já é '{target_status}'. Pulando...")
                already_correct.append(tag)
                continue

            # Ignora pacientes já finalizados quando IGNORE_FINALIZED estiver habilitado
            if _is_finalized_ignored(p, target_status):
                print(f"[{tag}] Status já é 'Finalizado' (IGNORE_FINALIZED=True). Pulando...")
                ignored_finalized.append(tag)
                continue

            # Caso o paciente tenha sido previamente marcado para revisão manual
            if p.manual_review:
                print(f"[{tag}] Marcado para REVISÃO MANUAL ({p.review_reason}). Pulando...")
                manual_review.append((tag, p.review_reason))
                continue

            # Executa a alteração do status
            print(f"[{tag}] Alterando status de '{p.current_status}' para '{target_status}'...")
            try:
                result = change_patient_status(page, p, target_status, calendar_view=calendar_view)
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
                print(f"[{tag}] Sucesso: alterado e persistência confirmada.")
                altered.append(tag)
                consecutive_failures = 0
            else:
                reason = result.reason or "Falha ao alterar ou persistir status na interface"
                print(f"[{tag}] AVISO: {reason}.")
                failed.append((tag, reason))
                consecutive_failures += 1

                if result.fatal:
                    print("\n" + "!" * 78)
                    print(" [PARADA DE EMERGÊNCIA] CONEXÃO COM A ABA DO NAVEGADOR PERDIDA")
                    print(" A execução foi interrompida imediatamente.")
                    print("!" * 78 + "\n")
                    break

                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    print("\n" + "!" * 78)
                    print(f" [PARADA DE EMERGÊNCIA] {consecutive_failures} FALHAS CONSECUTIVAS DETECTADAS")
                    print(" A execução foi interrompida para evitar alterações indevidas.")
                    print("!" * 78 + "\n")
                    break

    finally:
        signal.signal(signal.SIGINT, original_sigint)
        print_final_report(
            total=total_processed,
            target_status=target_status,
            altered=altered,
            already_correct=already_correct,
            ignored_finalized=ignored_finalized,
            failed=failed,
            manual_review=manual_review,
            interrupted=stop_requested,
        )
