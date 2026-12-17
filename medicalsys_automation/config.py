"""Configurações globais e valores padrão da automação do Medicalsys."""

# Versão atual do aplicativo (usada pelo verificador de atualização e controle remoto)
APP_VERSION = "1.1.0"

# Porta e endereço padrão do Chrome DevTools Protocol (CDP)
CDP_PORT = 9222
CDP_URL = f"http://localhost:{CDP_PORT}"

# Timeout em milissegundos para conectar ao navegador via CDP
CDP_CONNECT_TIMEOUT_MS = 5000

# URL padrão do sistema Medicalsys e trecho usado para localizar a aba aberta
MEDICALSYS_URL = "https://www.medicalsys.com.br"
URL_SUBSTRING = "medicalsys.com.br"

# Lista oficial dos 7 status disponíveis no Medicalsys (texto exato exibido no site)
STATUS_OPTIONS = [
    "Agendado",
    "Aguardando",
    "Confirmado",
    "Não compareceu",
    "Finalizado",
    "Remarcado",
    "Cancelado",
]

# Padrões operacionais do hospital para inserção/cadastro de pacientes (editáveis nas configurações locais)
DEFAULT_SERVICE_TYPE = "SUSJP"
DEFAULT_PHONE = "11111111111"
DEFAULT_INSURANCE_EXPIRY = "30/03/2030"
DEFAULT_PROCEDURE_OPTIONS = [
    "OCI",
    "TONOMETRIA",
    "CONSULTA",
    "MAPEAMENTO DE RETINA",
    "CAMPO VISUAL",
    "BIOMICROSCOPIA",
    "TOPOGRAFIA",
    "PAQUIMETRIA",
    "CAPSOLOTOMIA",
]

# Trava de segurança para desenvolvimento e homologação:
# - Se for string (ex.: "TESTE_"), a automação SÓ altera pacientes cujo nome comece com esse prefixo.
#   Se qualquer outro paciente for encontrado na lista, a execução é abortada ANTES de alterar qualquer um.
# - Para uso real em produção, defina: DEV_PREFIX = None
DEV_PREFIX = None

# Fechar automaticamente abas extras abertas pelo sistema (ex.: ficha de presença/impressão ao confirmar)
CLOSE_EXTRA_TABS = True

# Ignorar pacientes cujo status atual já seja "Finalizado" (True = ignora sem acusar erro; False = tenta alterar)
IGNORE_FINALIZED = True

# Limite de falhas consecutivas antes de interromper a execução automaticamente por segurança
MAX_CONSECUTIVE_FAILURES = 3

# Timeout padrão em milissegundos para ações e esperas do Playwright
DEFAULT_TIMEOUT_MS = 10000
