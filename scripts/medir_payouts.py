"""Mede o payout REAL da IQ por ativo e por expiracao, na conta PRACTICE.

Por que isto existe: ate agora o backtest usou payout de 80% como hipotese.
O payout decide o ponto de equilibrio (1/(1+payout)), e e a unica alavanca que
sobrou depois que 85 configuracoes de indicador nao moveram o acerto. Entao o
numero precisa vir da corretora, nao de um palpite.

Duas coisas que o robo nao sabia:
 1. m5 e m15 caem em LIVROS diferentes (turbo e binary) e tem payouts diferentes;
 2. um ativo aberto no turbo pode estar fechado no binary.

Uso (no SEU terminal, para a senha ser digitada por voce):
    venv\\Scripts\\python.exe scripts\\medir_payouts.py
    venv\\Scripts\\python.exe scripts\\medir_payouts.py --amostras 12 --intervalo 300
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAIZ / ".env")

import connection as con  # noqa: E402
import stats  # noqa: E402

# o acerto medido FORA DA AMOSTRA das tres estrategias (ver reports/busca_validacao.csv)
ACERTO_MEDIDO = {
    ("ema_cross", 5): 0.480,
    ("ema_cross", 15): 0.465,
    ("rsi_boll", 5): 0.517,
    ("sup_res", 5): 0.503,
}
PARES = ["EURUSD", "GBPUSD", "AUDUSD", "USDJPY", "GBPJPY", "EURJPY", "USDCHF", "USDCAD"]


def uma_amostra(c) -> dict[str, dict[str, float]]:
    return c.payouts_por_expiracao()


def nossos_pares(p: dict) -> dict:
    """So os pares de moeda que nos interessam (-op de mercado e -OTC)."""
    out = {}
    for nome, livros in p.items():
        base = nome.replace("-op", "").replace("-OTC", "")
        if base in PARES:
            out[nome] = livros
    return out


def tabela(p: dict) -> list[list[str]]:
    linhas = [["ativo", "turbo (1-5min)", "binary (15min+)", "equil. turbo", "equil. binary"]]
    for nome in sorted(p):
        t = p[nome].get("turbo")
        b = p[nome].get("binary")
        linhas.append([
            nome,
            f"{t:.0%}" if t else "fechado",
            f"{b:.0%}" if b else "fechado",
            f"{stats.breakeven(t):.1%}" if t else "-",
            f"{stats.breakeven(b):.1%}" if b else "-",
        ])
    return linhas


def imprimir(linhas: list[list[str]]) -> None:
    larg = [max(len(l[i]) for l in linhas) for i in range(len(linhas[0]))]
    for i, l in enumerate(linhas):
        print("  ".join(c.ljust(larg[j]) for j, c in enumerate(l)))
        if i == 0:
            print("  ".join("-" * w for w in larg))


def veredito(p: dict) -> None:
    print("\n--- o acerto medido bate o equilibrio com ESTE payout? ---")
    for (fam, exp), acerto in sorted(ACERTO_MEDIDO.items()):
        mercado = con.mercado_da_expiracao(exp)
        vals = [v[mercado] for v in p.values() if v.get(mercado)]
        if not vals:
            print(f"{fam} exp{exp}: mercado {mercado} fechado agora")
            continue
        pay = sum(vals) / len(vals)
        be = stats.breakeven(pay)
        exp_ent = stats.expectativa(acerto, pay)
        print(f"{fam} exp{exp} ({mercado}): acerto {acerto:.1%} | payout medio {pay:.1%} | "
              f"equilibrio {be:.1%} | por entrada {exp_ent:+.3f} -> "
              f"{'LUCRO' if exp_ent > 0 else 'PREJUIZO'}")


# payout em que a rsi_boll exp15 (53,0% de acerto) fica neutra: abaixo disso,
# negativa. E a unica regua que interessa neste script.
LIMITE = 0.8868


def linhas_estabilidade(historico: dict[str, list[float]]) -> list[str]:
    """Uma linha por par: quantas leituras, min/med/max e quantas abaixo do limite."""
    linhas = []
    for par, vals in sorted(historico.items()):
        if not vals:
            continue
        abaixo = sum(1 for v in vals if v < LIMITE)
        linhas.append(f"  {par}: {len(vals)} leituras | min {min(vals):.0%} | med "
                      f"{sum(vals)/len(vals):.1%} | max {max(vals):.0%} | "
                      f"abaixo do limite: {abaixo} ({abaixo/len(vals):.0%})")
    return linhas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--amostras", type=int, default=1, help="quantas leituras ao longo do tempo")
    ap.add_argument("--intervalo", type=int, default=300, help="segundos entre leituras")
    ap.add_argument("--saida", default=str(RAIZ / "reports" / "payouts_mercado.csv"))
    ap.add_argument("--json", default=str(RAIZ / "data" / "payouts_mercado.json"))
    a = ap.parse_args()

    c = con.CorretoraIQ()
    c.conectar("PRACTICE")           # DEMO: nenhuma ordem e enviada por este script
    print(f"conectado em PRACTICE | saldo {c.saldo():.2f} {c.moeda()}\n")

    saida = Path(a.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    novo = not saida.exists()
    ultimo: dict = {}
    historico: dict = {}
    # Ctrl-C e o jeito PREVISTO de encerrar: o laco pode rodar horas. Entao ele nao
    # pode levar o relatorio junto -- era o que acontecia, e custou o resumo de 44
    # leituras em 22/12/2026. O que ja foi colhido vale, e sai impresso.
    interrompido = False
    with saida.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if novo:
            w.writerow(["momento", "ativo", "mercado", "payout", "equilibrio"])
        try:
            for i in range(a.amostras):
                agora = datetime.now().isoformat(timespec="seconds")
                try:
                    p = uma_amostra(c)
                except Exception as e:  # noqa: BLE001
                    print(f"[{agora}] leitura falhou: {e}")
                    time.sleep(a.intervalo)
                    continue
                for ativo, livros in p.items():
                    for mercado, pay in livros.items():
                        w.writerow([agora, ativo, mercado, f"{pay:.4f}",
                                    f"{stats.breakeven(pay):.4f}"])
                fh.flush()
                ultimo = p
                # o que decide a rsi_boll exp15: o binary de EURUSD e GBPUSD.
                # abaixo de 88,68% a estrategia fica negativa, entao a linha marca isso.
                # So o -op e o objeto do teste. NAO cair no -OTC quando o -op fechar:
                # a versao antiga fazia isso e imprimia "EURUSD-OTC 85% RUIM", dando a
                # entender que o ativo medido piorou, quando na verdade ele tinha FECHADO
                # -- escondendo justamente a noticia. O OTC aparece como contexto, marcado.
                foco = []
                for par in ("EURUSD", "GBPUSD"):
                    nome = par + "-op"
                    b = p.get(nome, {}).get("binary")
                    if b:
                        historico.setdefault(nome, []).append(b)
                        foco.append(f"{nome} {b:.0%} {'ok ' if b >= LIMITE else 'RUIM'}")
                    else:
                        otc = p.get(par + "-OTC", {}).get("binary")
                        ctx = f" (OTC a {otc:.0%}, outro ativo)" if otc else ""
                        foco.append(f"{nome} FECHADO{ctx}")
                print(f"[{agora}] {len(p)} abertos | "
                      f"{sum(1 for v in p.values() if 'binary' in v)} com binary | "
                      + " | ".join(foco))
                if i + 1 < a.amostras:
                    time.sleep(a.intervalo)
        except KeyboardInterrupt:
            interrompido = True
            print("\n[parado a mao] fechando com o que ja foi colhido")

    if not ultimo:
        print("nenhuma leitura deu certo" if not interrompido
              else "nenhuma leitura colhida antes da parada")
        return 1

    meus = nossos_pares(ultimo)
    print("\n=== PARES DE MOEDA (ultima leitura) ===")
    imprimir(tabela(meus if meus else ultimo))
    veredito(meus if meus else ultimo)

    if historico:
        print("\n=== estabilidade do binary no periodo (o que decide a rsi_boll) ===")
        print(f"limite: abaixo de {LIMITE:.2%} a estrategia fica negativa")
        for linha in linhas_estabilidade(historico):
            print(linha)

    destino = Path(a.json)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(ultimo, indent=1, sort_keys=True), encoding="utf-8")
    print(f"\ncsv: {saida}\njson: {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
