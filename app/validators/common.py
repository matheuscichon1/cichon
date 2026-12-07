"""Constantes fiscais e funções utilitárias de validação matemática e cadastral."""

from decimal import Decimal, ROUND_HALF_UP
import re

UF_IBGE_CODES: dict[str, str] = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

VALID_UFS = set(UF_IBGE_CODES.values()) | {"EX"}

VALID_ICMS_CST = {"00", "10", "20", "30", "40", "41", "50", "51", "60", "70", "90"}
VALID_ICMS_CSOSN = {"101", "102", "103", "201", "202", "203", "300", "400", "500", "900"}
VALID_ORIG = {"0", "1", "2", "3", "4", "5", "6", "7", "8"}
VALID_PIS_COFINS_CST = {
    "01", "02", "03", "04", "05", "06", "07", "08", "09",
    "49", "50", "51", "52", "53", "54", "55", "56", "60",
    "61", "62", "63", "64", "65", "66", "67", "70", "71",
    "72", "73", "74", "75", "98", "99",
}
VALID_IPI_CST = {"00", "01", "02", "03", "04", "05", "49", "50", "51", "52", "53", "54", "55", "99"}

DEFAULT_TOLERANCE = Decimal("0.01")


def digits_only(value: str | None) -> str:
    """Remove caracteres não numéricos de uma string."""
    if not value:
        return ""
    return re.sub(r"\D", "", value)


def quantize_money(value: Decimal) -> Decimal:
    """Arredonda um Decimal para 2 casas decimais (padrão fiscal)."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def values_differ(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> bool:
    """Verifica se a diferença absoluta ultrapassa a tolerância permitida."""
    return abs(actual - expected) > tolerance


def format_money(value: Decimal) -> str:
    """Formata um valor Decimal com 2 casas para exibição em mensagens."""
    return f"{quantize_money(value):.2f}"


def is_valid_cpf(cpf: str | None) -> bool:
    """Valida dígitos verificadores de CPF."""
    nums = digits_only(cpf)
    if len(nums) != 11 or len(set(nums)) == 1:
        return False

    for limit in (9, 10):
        total = sum(int(nums[i]) * (limit + 1 - i) for i in range(limit))
        digit = (total * 10) % 11
        digit = 0 if digit == 10 else digit
        if digit != int(nums[limit]):
            return False
    return True


def is_valid_cnpj(cnpj: str | None) -> bool:
    """Valida dígitos verificadores de CNPJ (14 dígitos)."""
    nums = digits_only(cnpj)
    if len(nums) != 14 or len(set(nums)) == 1:
        return False

    weights_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    weights_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]

    for pos, weights in ((12, weights_1), (13, weights_2)):
        rem = sum(int(nums[i]) * weights[i] for i in range(pos)) % 11
        expected = 0 if rem < 2 else 11 - rem
        if expected != int(nums[pos]):
            return False
    return True


def calculate_nfe_key_dv(key_43: str) -> str:
    """Calcula o dígito verificador (módulo 11) dos 43 primeiros dígitos da chave NF-e."""
    weight = 2
    total = 0
    for ch in reversed(key_43):
        total += int(ch) * weight
        weight = 2 if weight == 9 else weight + 1
    rem = total % 11
    dv = 0 if rem < 2 else 11 - rem
    return str(dv)
