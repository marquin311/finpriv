import re
from typing import Pattern

# Brazilian CPF: 000.000.000-00 or 11 raw digits
CPF_PATTERN: Pattern[str] = re.compile(
    r"(?<!\d)(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(?!\d)"
)

# Brazilian CNPJ: 00.000.000/0000-00 or 14 raw digits
CNPJ_PATTERN: Pattern[str] = re.compile(
    r"(?<!\d)(?:\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14})(?!\d)"
)

# Credit card / long bank account numbers (13-19 digits, spaced or hyphenated)
CARD_OR_LONG_NUMBER_PATTERN: Pattern[str] = re.compile(
    r"(?<!\d)(?:\d[ -]?){13,18}\d(?!\d)"
)

# Agency / checking account patterns (e.g., "0001 / 4829103-7", "Ag 3410 CC 91827-4")
AGENCY_ACCOUNT_PATTERN: Pattern[str] = re.compile(
    r"(?i)(?:ag(?:encia|ência|\.)?\s*\d{3,5}\s*[/,\- ]+\s*(?:c/?c|conta)?\s*\d{4,10}-?[\dxX]?|\b\d{4}\s*/\s*\d{4,10}-?[\dxX])"
)

# Standalone bank account with check digit (e.g., "4829103-7", "91827-4")
BANK_ACCOUNT_DIGIT_PATTERN: Pattern[str] = re.compile(
    r"(?<!\d)\d{5,10}-[\dxX](?!\d)"
)

# Email addresses
EMAIL_PATTERN: Pattern[str] = re.compile(
    r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b"
)

# Brazilian phone numbers (+55, DDD, mobile 9xxxx-xxxx or landline xxxx-xxxx)
PHONE_BR_PATTERN: Pattern[str] = re.compile(
    r"(?<!\d)(?:\+?55[\s.-]?)?(?:\(\d{2}\)|\d{2})[\s.-]?(?:9\d{4}|\d{4})[\s.-]\d{4}(?!\d)"
)

# Street addresses in Portuguese
ADDRESS_PATTERN: Pattern[str] = re.compile(
    r"(?i)\b(?:rua|av\.?|avenida|alameda|travessa|estrada|rodovia|praça|praca)\s+[A-Za-zÀ-ÿ0-9 .,'ºª-]{3,55}"
)

# Brazilian CEP
CEP_PATTERN: Pattern[str] = re.compile(
    r"(?i)(?:\bcep[:\s-]*)?\b\d{5}-\d{3}\b"
)

# Random Pix UUID keys
UUID_KEY_PATTERN: Pattern[str] = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)

# Known Brazilian financial institution tokens (normalized lowercase, no accents)
KNOWN_BANK_BRANDS: frozenset[str] = frozenset({
    "nubank",
    "nu pagamentos",
    "itau",
    "unibanco",
    "bradesco",
    "santander",
    "banco do brasil",
    "caixa economica",
    "banco inter",
    "intermedium",
    "btg",
    "btg pactual",
    "c6 bank",
    "picpay",
    "mercado pago",
    "mercadopago",
    "pagbank",
    "pagseguro",
    "xp investimentos",
    "sicredi",
    "sicoob",
    "banrisul",
    "original",
    "neon",
    "will bank",
    "sofisa",
    "safra",
    "ultravioleta",
    "personnalite",
})

# Stopwords ignored when splitting full names into individual tokens for leak checks
PORTUGUESE_NAME_STOPWORDS: frozenset[str] = frozenset({
    "das", "dos", "del", "com", "por", "para", "uma", "uns", "sem",
    "ltda", "eireli", "s/a", "pix", "ted", "doc", "pago", "pag",
    "enviado", "recebido", "compra", "debito", "credito", "fatura",
    "banco", "cartao", "conta", "pagamento", "transferencia", "parcela",
    "supermercado", "restaurante", "farmacia", "drogaria", "posto",
    "streaming", "academia", "aluguel", "condominio", "energia", "agua",
    "internet", "salario", "rendimento", "freelance", "investimento",
    "reserva", "emergencia", "viagem", "setup", "home", "office",
    "notebook", "veiculo", "emprestimo", "consignado", "financiamento",
    "mes", "ano", "dia", "rua", "avenida", "cep", "cpf", "cnpj",
    "meta", "orcamento", "plano", "divida", "saldo", "valor",
    "financeiro", "financeira", "alimentacao", "transporte", "saude",
    "lazer", "educacao", "moradia", "compras", "outros", "pessoa",
    "credor", "comercio", "redacted",
})

# Ordered list of (label, pattern) used by both scrubber and outbound gate
REGEX_CHECKS: tuple[tuple[str, Pattern[str]], ...] = (
    ("CNPJ", CNPJ_PATTERN),
    ("CPF", CPF_PATTERN),
    ("CARD_NUMBER", CARD_OR_LONG_NUMBER_PATTERN),
    ("AGENCY_ACCOUNT", AGENCY_ACCOUNT_PATTERN),
    ("BANK_ACCOUNT_DIGIT", BANK_ACCOUNT_DIGIT_PATTERN),
    ("EMAIL", EMAIL_PATTERN),
    ("PHONE_BR", PHONE_BR_PATTERN),
    ("ADDRESS", ADDRESS_PATTERN),
    ("CEP", CEP_PATTERN),
    ("UUID_PIX_KEY", UUID_KEY_PATTERN),
)
