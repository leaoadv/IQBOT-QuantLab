"""Escalonamento sem gale: 1x no normal, 1,5x para recuperar uma perda.

Diferente do gale do vídeo, aqui o valor acompanha o SINAL seguinte, não a vela
seguinte. É a mesma mecânica do gale do robô (risk.py:118-124), então este
desenho é o primeiro que o robô atual conseguiria executar de verdade.

Máquina de estados:
  A (1x)   ganhou -> A      perdeu -> B
  B (1,5x) ganhou -> C      perdeu -> A
  C (1,5x) qualquer -> A
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import stats  # noqa: E402


def escada(df: pd.DataFrame, sinais: np.ndarray, base: float = 10.0,
           payout: float = 0.80, fator: float = 1.5,
           repete_apos_ganho: bool = True) -> dict:
    """Entra no open da vela seguinte ao sinal e sai no close dela (exp = 1 vela).

    Empate devolve a aposta: não mexe no estado nem consome o 1,5x.
    """
    o, c = df["open"].to_numpy(), df["close"].to_numpy()
    n = len(df)
    estado = "A"                 # A = 1x, B = 1,5x de recuperação, C = o "de novo"
    valores: list[float] = []
    wins: list[int] = []
    empates = 0
    saldo = 0.0
    curva: list[float] = [0.0]

    for t in np.flatnonzero(sinais != 0):
        if t >= n - 1:
            break
        d = int(sinais[t])
        mov = c[t + 1] - o[t + 1]
        if mov == 0:                      # empate: devolve e o estado fica como está
            empates += 1
            continue
        valor = base if estado == "A" else base * fator
        ganhou = (mov > 0) == (d > 0)
        valores.append(round(valor, 2))
        wins.append(1 if ganhou else 0)
        saldo += valor * payout if ganhou else -valor
        curva.append(saldo)
        if estado == "A":
            estado = "A" if ganhou else "B"
        elif estado == "B":
            estado = ("C" if repete_apos_ganho else "A") if ganhou else "A"
        else:                              # C: seja qual for o resultado, volta
            estado = "A"

    n_ent = len(wins)
    if n_ent == 0:
        return {"entradas": 0, "valores": [], "resultado": 0.0, "volume": 0.0,
                "empates": empates}
    acertos = int(sum(wins))
    lo, hi = stats.wilson(acertos, n_ent)
    volume = float(sum(valores))
    arr = np.array(curva, dtype=float)
    pico = np.maximum.accumulate(arr)
    return {
        "entradas": n_ent,
        "empates": empates,
        "valores": valores,
        "acerto": acertos / n_ent,
        "ic_baixo": lo,
        "ic_alto": hi,
        "equilibrio": 1.0 / (1.0 + payout),
        "resultado": saldo,
        "volume": volume,
        "por_entrada": saldo / n_ent,
        "por_real_apostado": saldo / volume if volume else float("nan"),
        "drawdown": float((pico - arr).max()),
    }
