#!/usr/bin/env python3
"""
Agente de monitoramento do OMPY: roda em cada computador do cliente e manda, a cada minuto, a SAÚDE da máquina
para a central de suporte. Só Python 3.8+ (nada para instalar).

O que ele manda: nome do computador, sistema, uso de CPU/memória/disco, se alcança o OMPY e com que demora,
e os erros de conexão. NUNCA manda arquivos, telas, teclas, nem nada dos projetos.

    python3 ompy_agente.py instalar --servidor https://api.ompy.com.br --codigo OMPY-XXXX-XXXX-XXXX
    python3 ompy_agente.py rodar          # fica rodando (o serviço do sistema chama isto)
    python3 ompy_agente.py uma-vez        # manda um status e mostra o resultado (para testar)
    python3 ompy_agente.py desinstalar    # apaga o token deste computador

O código de instalação é gerado pelo TI/RH da empresa no OMPY (Acessos > Computadores).
"""

import argparse
import ctypes
import json
import os
import platform
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

VERSAO = "0.1.0"
PASTA = Path(os.environ.get("OMPY_AGENTE_DIR") or (Path.home() / ".ompy-agente"))
CONFIG = PASTA / "config.json"
TEMPO_LIMITE = 15
MAX_ERROS_GUARDADOS = 20


# ---------- Configuração ----------


def ler_config() -> Dict[str, Any]:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit("Agente não instalado. Rode: ompy_agente.py instalar --servidor <url> --codigo <código>")


def gravar_config(dados: Dict[str, Any]) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(PASTA, 0o700)
    except OSError:
        pass
    temporario = CONFIG.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, indent=2), encoding="utf-8")
    try:
        os.chmod(temporario, 0o600)  # o token é a identidade do computador: só o dono lê
    except OSError:
        pass
    os.replace(temporario, CONFIG)


# ---------- Rede ----------


def chamar(servidor: str, caminho: str, corpo: Optional[dict] = None, token: Optional[str] = None) -> Dict[str, Any]:
    if not servidor.startswith("https://") and not servidor.startswith(("http://localhost", "http://127.0.0.1")):
        raise SystemExit("Use https:// (http só para testes em localhost).")
    dados = json.dumps(corpo).encode() if corpo is not None else None
    pedido = urllib.request.Request(servidor.rstrip("/") + caminho, data=dados, method="POST" if dados else "GET")
    pedido.add_header("Content-Type", "application/json")
    pedido.add_header("User-Agent", f"ompy-agente/{VERSAO}")
    if token:
        pedido.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE, context=ssl.create_default_context()) as resposta:  # nosec B310 (só http/https)
        conteudo = resposta.read()
    return json.loads(conteudo) if conteudo else {}


def latencia_ms(servidor: str) -> Optional[float]:
    inicio = time.perf_counter()
    try:
        chamar(servidor, "/saude")
    except urllib.error.HTTPError as erro:
        if erro.code >= 500:
            raise
    return round((time.perf_counter() - inicio) * 1000, 1)


# ---------- Métricas (só da máquina) ----------


def _sysctl(nome: str) -> Optional[str]:
    try:
        return subprocess.run(["/usr/sbin/sysctl", "-n", nome], capture_output=True, text=True, timeout=5).stdout.strip()  # nosec B603
    except (OSError, subprocess.SubprocessError):
        return None


def cpu_pct() -> Optional[float]:
    if hasattr(os, "getloadavg"):
        carga = os.getloadavg()[0]
        return round(min(carga / (os.cpu_count() or 1) * 100, 100), 1)
    if sys.platform == "win32":
        ocioso, kernel, usuario = (ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong())
        medir = lambda: (ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(ocioso), ctypes.byref(kernel),  # noqa: E731
                                                             ctypes.byref(usuario)), ocioso.value, kernel.value + usuario.value)
        _, o1, t1 = medir()
        time.sleep(1)
        _, o2, t2 = medir()
        return round((1 - (o2 - o1) / max(t2 - t1, 1)) * 100, 1)
    return None


def memoria_pct() -> Optional[float]:
    try:
        if sys.platform == "darwin":
            total = int(_sysctl("hw.memsize") or 0)
            saida = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True, timeout=5).stdout  # nosec B603
            pagina = int(saida.split("page size of ")[1].split()[0])
            valores = {linha.split(":")[0]: int(linha.split(":")[1].strip().rstrip(".")) for linha in saida.splitlines()[1:]
                       if ":" in linha and linha.split(":")[1].strip().rstrip(".").isdigit()}
            livre = (valores.get("Pages free", 0) + valores.get("Pages inactive", 0) + valores.get("Pages speculative", 0)) * pagina
            return round((1 - livre / total) * 100, 1) if total else None
        if sys.platform.startswith("linux"):
            info = dict(linha.split(":", 1) for linha in Path("/proc/meminfo").read_text().splitlines() if ":" in linha)
            total, livre = int(info["MemTotal"].split()[0]), int(info["MemAvailable"].split()[0])
            return round((1 - livre / total) * 100, 1)
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in ("t", "a", "tp", "ap", "tv", "av", "ae")]
            status = Status()
            status.dwLength = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return float(status.dwMemoryLoad)
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None
    return None


def disco_pct() -> Optional[float]:
    raiz = os.environ.get("SystemDrive", "C:") + "\\" if sys.platform == "win32" else "/"
    try:
        uso = shutil.disk_usage(raiz)
        return round(uso.used / uso.total * 100, 1)
    except OSError:
        return None


def ligado_ha_horas() -> Optional[float]:
    try:
        if sys.platform.startswith("linux"):
            return round(float(Path("/proc/uptime").read_text().split()[0]) / 3600, 1)
        if sys.platform == "darwin":
            inicio = int((_sysctl("kern.boottime") or "").split("sec = ")[1].split(",")[0])
            return round((time.time() - inicio) / 3600, 1)
        if sys.platform == "win32":
            return round(ctypes.windll.kernel32.GetTickCount64() / 3_600_000, 1)
    except (OSError, ValueError, IndexError):
        return None
    return None


def sistema() -> str:
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    return f"{platform.system()} {platform.release()}".strip()


# ---------- Comandos ----------


def instalar(servidor: str, codigo: str) -> None:
    resposta = chamar(servidor, "/agentes/registrar", {
        "codigo": codigo, "nome": socket.gethostname()[:100] or "computador", "sistema": sistema()[:100], "versao": VERSAO})
    gravar_config({"servidor": servidor.rstrip("/"), "token": resposta["token"], "agente_id": resposta["agente_id"],
                   "intervalo_segundos": resposta["intervalo_segundos"], "erros": []})
    print(f"Instalado: computador nº {resposta['agente_id']}. Agora deixe rodando: ompy_agente.py rodar")


def enviar_status(config: Dict[str, Any]) -> Dict[str, Any]:
    erros: List[str] = list(config.get("erros") or [])
    api_ok = True
    latencia = None
    try:
        latencia = latencia_ms(config["servidor"])
    except (urllib.error.URLError, OSError, ValueError) as erro:
        api_ok = False
        erros.append(f"Sem resposta do OMPY: {erro}"[:300])
    corpo = {"versao": VERSAO, "api_ok": api_ok, "erros": erros[-MAX_ERROS_GUARDADOS:], "metricas": {
        k: v for k, v in {"cpu_pct": cpu_pct(), "memoria_pct": memoria_pct(), "disco_pct": disco_pct(),
                          "latencia_ms": latencia, "ligado_ha_horas": ligado_ha_horas()}.items() if v is not None}}
    try:
        resposta = chamar(config["servidor"], "/agentes/status", corpo, token=config["token"])
    except urllib.error.HTTPError as erro:
        if erro.code == 401:
            sys.exit("Este computador foi desligado pelo TI/RH (ou o token é inválido). Instale de novo com um código novo.")
        config["erros"] = (erros + [f"Central respondeu {erro.code}"])[-MAX_ERROS_GUARDADOS:]
        gravar_config(config)
        raise
    except (urllib.error.URLError, OSError) as erro:
        # Sem rede: guarda o erro e manda junto quando a conexão voltar.
        config["erros"] = (erros + [f"Sem conexão com a central: {erro}"[:300]])[-MAX_ERROS_GUARDADOS:]
        gravar_config(config)
        raise
    config["erros"] = []
    config["intervalo_segundos"] = int(resposta.get("intervalo_segundos") or config.get("intervalo_segundos") or 60)
    gravar_config(config)
    return {"enviado": corpo, "resposta": resposta}


def rodar() -> None:
    while True:
        config = ler_config()
        try:
            enviar_status(config)
        except (urllib.error.URLError, OSError) as erro:
            print(f"[{time.strftime('%H:%M:%S')}] não enviou: {erro}", file=sys.stderr)
        time.sleep(max(10, int(config.get("intervalo_segundos") or 60)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Agente de monitoramento do OMPY")
    sub = parser.add_subparsers(dest="comando", required=True)
    inst = sub.add_parser("instalar")
    inst.add_argument("--servidor", required=True, help="Endereço da API do OMPY (https://...)")
    inst.add_argument("--codigo", required=True, help="Código de instalação da empresa (TI/RH)")
    sub.add_parser("rodar")
    sub.add_parser("uma-vez")
    sub.add_parser("desinstalar")
    args = parser.parse_args()
    if args.comando == "instalar":
        instalar(args.servidor, args.codigo)
    elif args.comando == "rodar":
        rodar()
    elif args.comando == "uma-vez":
        print(json.dumps(enviar_status(ler_config()), indent=2, ensure_ascii=False))
    elif args.comando == "desinstalar":
        CONFIG.unlink(missing_ok=True)
        print("Token apagado. Peça ao TI/RH para desligar este computador no OMPY também.")


if __name__ == "__main__":
    main()
