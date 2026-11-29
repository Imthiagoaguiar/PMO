"""CNPJ: normaliza (só os 14 dígitos) e confere os dígitos verificadores."""

import re
from typing import Optional


def normalizar(cnpj: Optional[str]) -> str:
    return re.sub(r"\D", "", cnpj or "")


def _digito(numeros: str, pesos: list) -> str:
    resto = sum(int(n) * p for n, p in zip(numeros, pesos)) % 11
    return "0" if resto < 2 else str(11 - resto)


def valido(cnpj: Optional[str]) -> bool:
    numeros = normalizar(cnpj)
    if len(numeros) != 14 or len(set(numeros)) == 1:
        return False
    primeiro = _digito(numeros[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    segundo = _digito(numeros[:12] + primeiro, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return numeros[12:] == primeiro + segundo


def formatar(cnpj: Optional[str]) -> str:
    n = normalizar(cnpj)
    return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}" if len(n) == 14 else n
