"""Gestão de risco aplicada aos trades do backtest: sem gale e com até N gales.

Reproduz o que `risk.py` faz AO VIVO, para que a comparação entre as duas gestões
saia da mesma simulação:
  - o gale NÃO força entrada na vela seguinte à perda; ele só multiplica o valor
    da PRÓXIMA entrada que aparecer (risk.valor_entrada + risk.registrar_resultado);
  - depois de uma vitória o nível volta a 0; um empate mantém o nível onde está;
  - `max_entrada` corta o valor (é a trava que hoje anula o gale no config.yaml).
"""
from __future__ import annotations

import pandas as pd


def aplicar_gestao(trades: pd.DataFrame, payout: float, base: float = 3.0,
                   fator: float = 2.2, max_gales: int = 0,
                   max_entrada: float | None = None) -> pd.DataFrame:
    """Devolve cópia dos trades, em ordem de entrada, com nivel_gale/valor/lucro/acumulado."""
    r = trades.sort_values("entrada_hora").copy() if len(trades) else trades.copy()
    niveis: list[int] = []
    valores: list[float] = []
    lucros: list[float] = []
    nivel = 0
    for win, empate in zip(r.get("win", []), r.get("empate", [])):
        valor = base * fator ** nivel
        if max_entrada is not None:
            valor = min(valor, float(max_entrada))
        valor = round(valor, 2)
        niveis.append(nivel)
        valores.append(valor)
        if empate:
            lucros.append(0.0)                      # empate devolve a entrada: nível intacto
        elif win:
            lucros.append(round(valor * payout, 10))
            nivel = 0
        else:
            lucros.append(-valor)
            nivel = nivel + 1 if nivel < int(max_gales) else 0
    r["nivel_gale"] = niveis
    r["valor"] = valores
    r["lucro"] = lucros
    r["acumulado"] = r["lucro"].cumsum() if len(r) else []
    return r


def wilson(acertos: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de confiança de Wilson para uma proporção (mais honesto que o normal
    em amostras pequenas e perto de 0 ou 1)."""
    if n <= 0:
        raise ValueError("n deve ser maior que zero")
    p = acertos / n
    z2 = z * z
    denom = 1 + z2 / n
    centro = p + z2 / (2 * n)
    raiz = (p * (1 - p) / n + z2 / (4 * n * n)) ** 0.5
    return ((centro - z * raiz) / denom, (centro + z * raiz) / denom)


def _pior_sequencia(trades: pd.DataFrame) -> int:
    """Maior sequência de perdas em ordem de entrada. Empate não conta nem interrompe
    (igual a risk._sequencia_por_entrada, que só olha 'loose' e 'win')."""
    maior = atual = 0
    for win, empate in zip(trades.get("win", []), trades.get("empate", [])):
        if empate:
            continue
        if win:
            atual = 0
        else:
            atual += 1
            maior = max(maior, atual)
    return maior


def _drawdown(acumulado: pd.Series) -> float:
    """Maior queda do acumulado desde um topo anterior."""
    if not len(acumulado):
        return 0.0
    topo = acumulado.cummax().clip(lower=0)   # o topo começa em 0 (nada investido ainda)
    return float((topo - acumulado).max())


def metricas(trades: pd.DataFrame, payout: float, base: float = 3.0) -> dict:
    """Métricas de um braço de gestão. `trades` é a saída de aplicar_gestao.

    acerto/ic_baixo/ic_alto são None quando não há operação válida (todas empatadas
    ou nenhuma operação): nesse caso o acerto não foi medido, e dizer 0% mentiria.
    """
    n = int(len(trades))
    n_empates = int(trades["empate"].sum()) if n else 0
    n_validas = n - n_empates
    validas = trades[trades["empate"] == 0] if n else trades
    acertos = int(validas["win"].sum()) if n_validas else 0
    breakeven = 1.0 / (1.0 + float(payout))
    if n_validas > 0:
        acerto = acertos / n_validas
        ic_baixo, ic_alto = wilson(acertos, n_validas)
        if ic_alto < breakeven:
            veredito = "abaixo"
        elif ic_baixo > breakeven:
            veredito = "acima"
        else:
            veredito = "indefinido"
    else:
        acerto = ic_baixo = ic_alto = None
        veredito = "indefinido"
    resultado = float(trades["lucro"].sum()) if n else 0.0
    return {
        "n": n,
        "n_empates": n_empates,
        "n_validas": n_validas,
        "acertos": acertos,
        "acerto": acerto,
        "ic_baixo": ic_baixo,
        "ic_alto": ic_alto,
        "breakeven": breakeven,
        "veredito": veredito,
        "resultado": resultado,
        "resultado_unidades": resultado / float(base) if base else 0.0,
        "pior_sequencia": _pior_sequencia(trades),
        "drawdown": _drawdown(trades["acumulado"]) if n else 0.0,
    }
