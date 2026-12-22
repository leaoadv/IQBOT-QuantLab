"""Busca de parâmetros das três estratégias, conforme o registro prévio em
docs/superpowers/specs/2026-12-22-busca-parametros.md.

Princípio: a REGRA DE DECISÃO não é reescrita aqui. O que varia são as features
que alimentam as mesmas funções `_sig_*` de strategy.py, e o tamanho da vela em
que o indicador é calculado. Assim o que a busca mede é o que o robô executaria.

O ponto delicado é a causalidade: o sinal de uma vela de 5 min só existe quando
ela FECHA, ou seja, no último minuto do bloco. É isso que `sinais_em_m1` garante,
e o que tests/test_busca_parametros.py verifica.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import indicators as ind  # noqa: E402
import strategy as st  # noqa: E402


def reamostrar(df: pd.DataFrame, minutos: int) -> pd.DataFrame:
    if minutos == 1:
        return df
    r = df.resample(f"{minutos}min").agg({"open": "first", "high": "max", "low": "min",
                                          "close": "last", "volume": "sum"})
    return r.dropna()


def features_ema(df: pd.DataFrame, rapida: int, lenta: int) -> pd.DataFrame:
    """As colunas que _sig_ema_cross lê, com os períodos que se quiser."""
    c = df["close"]
    dif = ind.ema(c, rapida) - ind.ema(c, lenta)
    f = pd.DataFrame(index=df.index)
    f["ema_dif"] = dif
    f["ema_dif_ant"] = dif.shift(1)
    return f


def features_rsi_boll(df: pd.DataFrame, rsi_periodo: int, rsi_baixo: float,
                      rsi_alto: float, boll_periodo: int, boll_k: float) -> pd.DataFrame:
    """As colunas que _sig_rsi_boll lê (v_rsi e v_boll), parametrizadas."""
    c = df["close"]
    r = ind.rsi(c, rsi_periodo)
    m = c.rolling(boll_periodo).mean()
    sd = c.rolling(boll_periodo).std(ddof=0)
    f = pd.DataFrame(index=df.index)
    f["v_rsi"] = np.where(r < rsi_baixo, 1, np.where(r > rsi_alto, -1, 0))
    f["v_boll"] = np.where(c > m + boll_k * sd, -1, np.where(c < m - boll_k * sd, 1, 0))
    return f


def _features_de(df: pd.DataFrame, familia: str, p: dict) -> pd.DataFrame:
    if familia == "ema_cross":
        return features_ema(df, int(p["rapida"]), int(p["lenta"]))
    if familia == "rsi_boll":
        return features_rsi_boll(df, int(p["rsi_periodo"]), float(p["rsi_baixo"]),
                                 float(p["rsi_alto"]), int(p["boll_periodo"]),
                                 float(p["boll_k"]))
    if familia == "sup_res":
        return st.features_sup_res(df, n_pivo=int(p["n_pivo"]), tol_atr=float(p["tol_atr"]))
    raise ValueError(familia)


def sinais_em_m1(df_m1: pd.DataFrame, vela: int, familia: str, params: dict,
                 feats: pd.DataFrame | None = None,
                 _forcar_sinal_no_bin: int | None = None) -> np.ndarray:
    """Calcula o sinal na vela de `vela` minutos e o devolve no índice de 1 min.

    O sinal do bloco que COMEÇA em T é conhecido só quando o bloco acaba, isto é,
    no fim do minuto T + vela - 1. É nesse minuto que ele entra, e o simulador
    abre a operação no minuto seguinte.
    """
    if vela == 1:
        base = df_m1
    else:
        base = reamostrar(df_m1, vela)
    if _forcar_sinal_no_bin is not None:              # só para os testes
        s_vela = np.zeros(len(base), dtype=np.int8)
        s_vela[_forcar_sinal_no_bin] = 1
    else:
        f = feats if feats is not None else _features_de(base, familia, params)
        s_vela = st.gerar_sinais(f, familia, params)
    if vela == 1:
        return s_vela
    # o bloco rotulado T fecha no minuto T + vela - 1
    fecha_em = base.index + pd.Timedelta(minutes=vela - 1)
    s = pd.Series(0, index=df_m1.index, dtype=np.int8)
    validos = fecha_em.isin(df_m1.index)
    s.loc[fecha_em[validos]] = s_vela[validos]
    return s.to_numpy()


# ---------------------------------------------------------------- a grade
# Exatamente a do registro prévio. Mudar isto depois de ver resultados anula a busca.
VELA_EXP = [(1, 1), (1, 5), (5, 5), (5, 15), (15, 15)]

GRADE = {
    "ema_cross": [{"rapida": r, "lenta": l}
                  for r, l in [(5, 21), (9, 21), (9, 34), (12, 34), (20, 50)]],
    "rsi_boll": [{"rsi_periodo": rp, "rsi_baixo": b, "rsi_alto": a,
                  "boll_periodo": 20, "boll_k": 2.0}
                 for rp in (7, 14) for b, a in [(20, 80), (30, 70)]],
    "sup_res": [{"n_pivo": np_, "tol_atr": t, "min_toques": 2, "pavio": pv}
                for np_ in (2, 3) for t in (0.25, 0.5) for pv in (0.5, 0.6)],
}

ATUAL = {  # o que está no catálogo hoje, para comparar
    "ema_cross": {"rapida": 9, "lenta": 21},
    "rsi_boll": {"rsi_periodo": 14, "rsi_baixo": 30, "rsi_alto": 70,
                 "boll_periodo": 20, "boll_k": 2.0},
    "sup_res": {"n_pivo": 2, "tol_atr": 0.25, "min_toques": 2, "pavio": 0.6},
}

N_MINIMO = 300          # regra 1 do registro prévio
PAYOUT = 0.80           # regra 5


def _chave_features(familia: str, p: dict, vela: int) -> tuple:
    if familia == "ema_cross":
        return (vela, p["rapida"], p["lenta"])
    if familia == "rsi_boll":
        return (vela, p["rsi_periodo"], p["rsi_baixo"], p["rsi_alto"],
                p["boll_periodo"], p["boll_k"])
    return (vela, p["n_pivo"], p["tol_atr"])     # sup_res: min_toques e pavio são do sinal


def avaliar(df_m1: pd.DataFrame, familia: str, p: dict, vela: int, exp: int,
            cache: dict | None = None) -> dict:
    """Uma configuração: features na vela pedida, o MESMO _sig_* de strategy.py,
    e o simulador do projeto para contabilizar as operações."""
    import backtest
    import stats
    base = df_m1 if vela == 1 else reamostrar(df_m1, vela)
    ch = _chave_features(familia, p, vela)
    if cache is not None and ch in cache:
        f = cache[ch]
    else:
        f = _features_de(base, familia, p)
        if cache is not None:
            cache[ch] = f
    s = sinais_em_m1(df_m1, vela, familia, p, feats=f)
    tr = backtest.sem_empates(backtest.simular(df_m1, s, exp))
    n = len(tr)
    if n == 0:
        return {"n": 0}
    v = int(tr["win"].sum())
    lo, hi = stats.wilson(v, n)
    be = stats.breakeven(PAYOUT)
    return {"n": n, "acerto": v / n, "ic_baixo": lo, "ic_alto": hi,
            "p": stats.p_valor_unilateral(v, n, be), "vitorias": v}
