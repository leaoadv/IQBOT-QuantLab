"""Mede a estratégia do vídeo (SuperTrend 2,2 + reversão da vela seguinte).

O vídeo opera em CICLOS: cada sinal abre um ciclo de até 3 tentativas na MESMA
direção, em velas consecutivas, dobrando o valor. O ciclo termina na primeira
vitória; perder as três é o "stop". O gale genérico de gestao.py não serve aqui,
porque lá as tentativas seguem os sinais da estratégia e aqui elas seguem as
velas, sinal ou não.

Mede duas coisas, e as duas importam:
  - acerto POR ENTRADA: é ele que decide se existe vantagem. Nenhum gale conserta
    um acerto abaixo do ponto de equilíbrio.
  - resultado POR CICLO: é o número que o vídeo mostra (29 vitórias, 1 stop).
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

PARES = ["EURUSD", "GBPUSD"]


def reamostrar(df: pd.DataFrame, minutos: int) -> pd.DataFrame:
    if minutos == 1:
        return df
    r = df.resample(f"{minutos}min").agg({"open": "first", "high": "max", "low": "min",
                                          "close": "last", "volume": "sum"})
    return r.dropna()


def ciclos(df: pd.DataFrame, sinais: np.ndarray, tentativas: int = 3,
           base: float = 10.0, payout: float = 0.80) -> dict:
    """Simula os ciclos do vídeo sobre velas já prontas.

    Entrada no open da vela seguinte ao sinal, saída no close dessa mesma vela.
    Perdeu, repete na vela seguinte, mesma direção, dobrando. Empate devolve a
    aposta: não avança o gale nem encerra o ciclo.
    """
    o = df["open"].to_numpy()
    c = df["close"].to_numpy()
    n = len(df)
    entradas = []          # (acertou: 1/0, nivel) — só as decididas, empate fora
    empates = 0
    ciclos_ganhos = 0
    ciclos_stop = 0
    resultado = 0.0
    curva = []
    pior_seq_stop = seq_stop = 0

    t = 0
    while t < n - 1:
        d = int(sinais[t])
        if d == 0:
            t += 1
            continue
        nivel = 0
        i = t + 1                      # primeira entrada: vela seguinte ao sinal
        fechou = False
        while i < n and nivel < tentativas:
            valor = base * (2.0 ** nivel)
            mov = c[i] - o[i]
            if mov == 0:               # empate: devolve, tenta de novo no mesmo nível
                empates += 1
                i += 1
                continue
            acertou = 1 if (mov > 0) == (d > 0) else 0
            entradas.append((acertou, nivel))
            if acertou:
                resultado += valor * payout
                ciclos_ganhos += 1
                fechou = True
                seq_stop = 0
                curva.append(resultado)
                break
            resultado -= valor
            curva.append(resultado)
            nivel += 1
            i += 1
        if not fechou and nivel >= tentativas:
            ciclos_stop += 1
            seq_stop += 1
            pior_seq_stop = max(pior_seq_stop, seq_stop)
        # o ativo fica travado até o ciclo acabar: sinais no meio dele são ignorados
        t = max(i, t + 1)

    acertos = sum(a for a, _ in entradas)
    n_ent = len(entradas)
    if n_ent == 0:
        return {}
    taxa = acertos / n_ent
    primeiras = [a for a, lv in entradas if lv == 0]
    ic_b, ic_a = stats.wilson(acertos, n_ent)
    arr = np.array(curva, dtype=float)
    pico = np.maximum.accumulate(np.concatenate([[0.0], arr]))
    drawdown = float((pico - np.concatenate([[0.0], arr])).max())
    return {
        "entradas": n_ent,
        "empates": empates,
        "acerto": taxa,
        "ic_baixo": ic_b,
        "ic_alto": ic_a,
        "equilibrio": 1.0 / (1.0 + payout),
        "acerto_primeira": (sum(primeiras) / len(primeiras)) if primeiras else float("nan"),
        "ciclos": ciclos_ganhos + ciclos_stop,
        "ciclos_ganhos": ciclos_ganhos,
        "ciclos_stop": ciclos_stop,
        "resultado": resultado,
        "drawdown": drawdown,
        "pior_seq_stop": pior_seq_stop,
    }


def ciclos_dia(df: pd.DataFrame, sinais: np.ndarray, tentativas: int = 2,
               base: float = 10.0, payout: float = 0.80, banca: float = 1000.0,
               stop_pct: float = 10.0, meta_pct: float = 20.0) -> dict:
    """O ciclo do vídeo sob os limites diários do robô.

    A semântica é copiada de risk.py, não inventada aqui:
      - o stop diário corta NA HORA, inclusive no meio de um gale (risk.py:101,
        que não tem a ressalva `gale_atual == 0`);
      - a meta diária espera o ciclo fechar (risk.py:105, que tem a ressalva);
      - os dois são % do saldo do INÍCIO DO DIA, e esse saldo vira a cada dia
        (risk.py:58-61), então os limites acompanham a banca.
    0 em stop_pct ou meta_pct desliga aquele limite.

    ATENÇÃO: isto reproduz a regra, não executa a classe GestorRisco. O gale do
    robô é outro: ele espera o PRÓXIMO SINAL e aumenta o valor, enquanto o do
    vídeo entra na vela seguinte, na mesma direção. Ver o aviso no relatório.
    """
    o, c = df["open"].to_numpy(), df["close"].to_numpy()
    dia_de = np.asarray(df.index.tz_convert(FUSO_BR).date)
    n = len(df)
    saldo = float(banca)
    dia_atual = None
    saldo_ini_dia = float(banca)
    lucro_dia = 0.0
    parado: str | None = None
    dias: set = set()
    p_stop: set = set()
    p_meta: set = set()
    entradas: list = []
    empates = 0
    curva: list = [float(banca)]
    lucro_por_dia: dict = {}

    t = 0
    while t < n - 1:
        d = int(sinais[t])
        if d == 0:
            t += 1
            continue
        dia = dia_de[t + 1]                 # o dia é o da vela de ENTRADA
        if dia != dia_atual:
            dia_atual, saldo_ini_dia, lucro_dia, parado = dia, saldo, 0.0, None
        dias.add(dia)
        if parado:
            t += 1
            continue
        lim_stop = saldo_ini_dia * stop_pct / 100.0 if stop_pct > 0 else None
        lim_meta = saldo_ini_dia * meta_pct / 100.0 if meta_pct > 0 else None
        if lim_stop is not None and lucro_dia <= -lim_stop:
            parado = "stop"
            p_stop.add(dia)
            t += 1
            continue
        if lim_meta is not None and lucro_dia >= lim_meta:   # só com o ciclo fechado
            parado = "meta"
            p_meta.add(dia)
            t += 1
            continue
        nivel, i = 0, t + 1
        while i < n and nivel < tentativas:
            if nivel > 0 and lim_stop is not None and lucro_dia <= -lim_stop:
                parado = "stop"                 # corta o gale pela metade
                p_stop.add(dia)
                break
            mov = c[i] - o[i]
            if mov == 0:
                empates += 1
                i += 1
                continue
            valor = base * (2.0 ** nivel)
            win = 1 if (mov > 0) == (d > 0) else 0
            entradas.append((win, nivel))
            delta = valor * payout if win else -valor
            lucro_dia += delta
            saldo += delta
            lucro_por_dia[dia] = lucro_por_dia.get(dia, 0.0) + delta
            curva.append(saldo)
            if win:
                break
            nivel += 1
            i += 1
        t = max(i, t + 1)

    n_ent = len(entradas)
    if n_ent == 0:
        return {"entradas": 0, "resultado": 0.0, "dias": len(dias),
                "dias_parados_stop": len(p_stop), "dias_parados_meta": len(p_meta)}
    acertos = sum(w for w, _ in entradas)
    lo, hi = stats.wilson(acertos, n_ent)
    arr = np.array(curva, dtype=float)
    pico = np.maximum.accumulate(arr)
    por_dia = np.array(list(lucro_por_dia.values()), dtype=float)
    return {
        "entradas": n_ent,
        "empates": empates,
        "acerto": acertos / n_ent,
        "ic_baixo": lo,
        "ic_alto": hi,
        "equilibrio": 1.0 / (1.0 + payout),
        "resultado": saldo - float(banca),
        "banca_final": saldo,
        "drawdown": float((pico - arr).max()),
        "dias": len(dias),
        "dias_parados_stop": len(p_stop),
        "dias_parados_meta": len(p_meta),
        "dias_positivos": float((por_dia > 0).mean()) if len(por_dia) else float("nan"),
        "pior_dia": float(por_dia.min()) if len(por_dia) else float("nan"),
        "melhor_dia": float(por_dia.max()) if len(por_dia) else float("nan"),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pares", nargs="+", default=PARES)
    ap.add_argument("--inicio", default="2024-12-01")
    ap.add_argument("--fim", default=None)
    ap.add_argument("--minutos", nargs="+", type=int, default=[1, 5],
                    help="tamanho da vela (o vídeo usa a vela do gráfico aberto)")
    ap.add_argument("--payouts", nargs="+", type=float, default=[0.80, 0.90],
                    help="0,80 é o da IQ nos pares; 0,90 é o que o vídeo anuncia")
    ap.add_argument("--base", type=float, default=10.0)
    ap.add_argument("--tentativas", type=int, default=3)
    a = ap.parse_args()

    linhas = []
    for par in a.pares:
        try:
            df0 = dukascopy.carregar(par, a.inicio, a.fim)
        except Exception as e:  # noqa: BLE001
            print(f"[{par}] sem velas em disco ({e}).")
            continue
        print(f"[{par}] {len(df0)} velas de {df0.index[0]:%Y-%m-%d} a {df0.index[-1]:%Y-%m-%d}")
        for m in a.minutos:
            df = reamostrar(df0, m)
            f = st.features_supertrend(df, periodo=2, fator=2.0)
            s = st.gerar_sinais(f, "supertrend_rev", {"exp": 1})
            for p in a.payouts:
                r = ciclos(df, s, tentativas=a.tentativas, base=a.base, payout=p)
                if not r:
                    continue
                r |= {"par": par, "minutos": m, "payout": p}
                linhas.append(r)
                print(f"  M{m} payout {p:.0%}: {r['entradas']} entradas, "
                      f"acerto {r['acerto']:.1%} [{r['ic_baixo']:.1%}–{r['ic_alto']:.1%}] "
                      f"(equilíbrio {r['equilibrio']:.1%}) | "
                      f"ciclos {r['ciclos_ganhos']}v/{r['ciclos_stop']}stop | "
                      f"resultado {r['resultado']:,.2f}")

    if not linhas:
        print("Nada medido: nenhum par tinha velas em disco.")
        return
    saida = RAIZ / "reports" / "supertrend_video.csv"
    saida.parent.mkdir(exist_ok=True)
    pd.DataFrame(linhas).to_csv(saida, index=False)
    print(f"\nCSV: {saida}")


if __name__ == "__main__":
    main()
