"""Dois filtros sobre a estratégia do vídeo: hora do dia e stop-gain diário.

As duas perguntas têm armadilha, e o script mede as duas coisas:

1. HORA DO DIA. Testar 24 horas e ficar com a melhor é teste múltiplo: com 24
   sorteios, alguma hora parece boa por acaso. Então aqui vêm o p-valor de cada
   hora, a correção de Benjamini-Hochberg e, sobretudo, a validação FORA DA
   AMOSTRA: escolhe-se a melhor hora na primeira metade dos dados e mede-se essa
   hora na segunda metade, que não participou da escolha.

2. STOP-GAIN DIÁRIO. Qualquer regra que apenas reduza o número de entradas
   reduz a perda de um jogo com expectativa negativa — no limite, não operar
   perde zero. Por isso o número que decide não é o resultado total, e sim a
   expectativa POR ENTRADA, que o stop-gain não muda. O script mostra os dois,
   mais a fração de dias positivos, porque travar o ganho e deixar a perda solta
   muda a forma da distribuição.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import dukascopy  # noqa: E402
import stats  # noqa: E402
import strategy as st  # noqa: E402
from risk import FUSO_BR  # noqa: E402
from scripts.testar_supertrend_video import reamostrar  # noqa: E402


def entradas(df: pd.DataFrame, sinais: np.ndarray) -> pd.DataFrame:
    """Uma entrada por sinal (sem gale): abre no open da vela seguinte, fecha no
    close dela. Empates saem, como no resto do projeto."""
    o, c = df["open"].to_numpy(), df["close"].to_numpy()
    t = np.flatnonzero(sinais != 0)
    t = t[t < len(df) - 1]
    d = sinais[t].astype(int)
    mov = c[t + 1] - o[t + 1]
    vale = mov != 0
    t, d, mov = t[vale], d[vale], mov[vale]
    hora = df.index[t + 1].tz_convert(FUSO_BR)
    return pd.DataFrame({
        "quando": hora,
        "dia": hora.date,
        "hora": hora.hour,
        "win": ((mov > 0) == (d > 0)).astype(int),
    })


def por_hora(tr: pd.DataFrame, payout: float, n_min: int = 200) -> pd.DataFrame:
    be = stats.breakeven(payout)
    linhas = []
    for h, g in tr.groupby("hora"):
        n, v = len(g), int(g["win"].sum())
        if n < n_min:
            continue
        lo, hi = stats.wilson(v, n)
        linhas.append({"hora": h, "n": n, "acerto": v / n, "ic_baixo": lo, "ic_alto": hi,
                       "p": stats.p_valor_unilateral(v, n, be)})
    t = pd.DataFrame(linhas)
    if len(t):
        t["sobrevive_bh"] = stats.benjamini_hochberg(list(t["p"]), q=0.10)
    return t


def stop_gain(tr: pd.DataFrame, payout: float, base: float = 10.0,
              banca: float = 1000.0, alvo: float = 0.10) -> dict:
    """Para de operar no dia assim que o lucro do dia atinge `alvo` da banca inicial.
    Sem stop-loss: é o que foi pedido, e é justamente o que deixa a perda solta."""
    limite = banca * alvo
    saldo = 0.0
    usadas = 0
    por_dia = []
    for _, g in tr.groupby("dia", sort=True):
        dia = 0.0
        n_dia = 0
        for w in g["win"].to_numpy():
            if dia >= limite:
                break
            dia += base * payout if w else -base
            n_dia += 1
        saldo += dia
        usadas += n_dia
        por_dia.append(dia)
    arr = np.array(por_dia)
    return {"entradas": usadas, "resultado": saldo,
            "por_entrada": saldo / usadas if usadas else float("nan"),
            "dias": len(arr), "dias_positivos": float((arr > 0).mean()) if len(arr) else float("nan")}


def sem_filtro(tr: pd.DataFrame, payout: float, base: float = 10.0) -> dict:
    w = tr["win"].to_numpy()
    r = np.where(w == 1, base * payout, -base)
    por_dia = pd.Series(r, index=tr["dia"].to_numpy()).groupby(level=0).sum()
    return {"entradas": len(w), "resultado": float(r.sum()),
            "por_entrada": float(r.mean()), "dias": len(por_dia),
            "dias_positivos": float((por_dia > 0).mean())}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pares", nargs="+", default=["EURUSD", "GBPUSD"])
    ap.add_argument("--minutos", type=int, default=1)
    ap.add_argument("--payout", type=float, default=0.80)
    ap.add_argument("--inicio", default="2024-12-01")
    a = ap.parse_args()
    be = stats.breakeven(a.payout)

    for par in a.pares:
        try:
            df0 = dukascopy.carregar(par, a.inicio, None)
        except Exception as e:  # noqa: BLE001
            print(f"[{par}] sem velas em disco ({e}).")
            continue
        df = reamostrar(df0, a.minutos)
        f = st.features_supertrend(df, periodo=2, fator=2.0)
        s = st.gerar_sinais(f, "supertrend_rev", {"exp": 1})
        tr = entradas(df, s)
        print(f"\n{'='*72}\n{par} M{a.minutos} — {len(tr):,} entradas, payout {a.payout:.0%}, "
              f"equilíbrio {be:.1%}\n{'='*72}")

        # ---------------------------------------------------- filtro 1: hora
        t = por_hora(tr, a.payout)
        print("\n[1] Acerto por hora de Brasília")
        print(f"{'hora':>5}{'n':>8}{'acerto':>9}{'IC 95%':>18}{'p':>9}  sobrevive?")
        for _, x in t.sort_values("acerto", ascending=False).iterrows():
            marca = "SIM" if x.sobrevive_bh else "."
            print(f"{int(x.hora):>5}{int(x.n):>8,}{x.acerto:>9.1%}"
                  f"{f'{x.ic_baixo:.1%}–{x.ic_alto:.1%}':>18}{x.p:>9.3f}  {marca}")
        acima = t[t["ic_baixo"] > be]
        print(f"  horas com o IC inteiro acima do equilíbrio: {len(acima)} de {len(t)}")
        print(f"  falsos positivos esperados testando {len(t)} horas a 5%: "
              f"{stats.falsas_descobertas_esperadas(len(t)):.1f}")

        # ------------------------------------- filtro 1b: fora da amostra
        corte = tr["quando"].quantile(0.5)
        a1, a2 = tr[tr["quando"] <= corte], tr[tr["quando"] > corte]
        t1 = por_hora(a1, a.payout, n_min=100)
        if len(t1):
            melhor = int(t1.sort_values("acerto", ascending=False).iloc[0]["hora"])
            g = a2[a2["hora"] == melhor]
            if len(g):
                v, n = int(g["win"].sum()), len(g)
                lo, hi = stats.wilson(v, n)
                dentro = float(t1[t1["hora"] == melhor]["acerto"].iloc[0])
                print(f"\n[1b] Fora da amostra: a melhor hora da 1ª metade foi {melhor}h "
                      f"({dentro:.1%})")
                print(f"     na 2ª metade, essa mesma hora deu {v/n:.1%} "
                      f"[{lo:.1%}–{hi:.1%}] em {n:,} entradas")

        # ------------------------------------------- filtro 2: stop-gain
        base_, sg = sem_filtro(tr, a.payout), stop_gain(tr, a.payout)
        print("\n[2] Stop-gain diário de 10% da banca (1.000, entrada 10)")
        print(f"{'':<16}{'entradas':>10}{'resultado':>12}{'por entrada':>13}"
              f"{'dias':>7}{'dias +':>9}")
        for nome, r in (("sem filtro", base_), ("com stop-gain", sg)):
            print(f"{nome:<16}{r['entradas']:>10,}{r['resultado']:>12,.0f}"
                  f"{r['por_entrada']:>13.3f}{r['dias']:>7}{r['dias_positivos']:>9.1%}")
        print(f"  o stop-gain cortou {base_['entradas']-sg['entradas']:,} entradas "
              f"({1-sg['entradas']/base_['entradas']:.0%}) e a perda caiu "
              f"{1-sg['resultado']/base_['resultado']:.0%}")
        print(f"  expectativa teórica por entrada com acerto {tr['win'].mean():.1%}: "
              f"{stats.expectativa(tr['win'].mean(), a.payout)*10:+.3f}")


if __name__ == "__main__":
    main()
