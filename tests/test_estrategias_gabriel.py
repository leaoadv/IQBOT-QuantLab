"""As três estratégias escolhidas pelo Gabriel: médias 9/21, RSI+Bollinger, suporte/resistência."""
import numpy as np
import pandas as pd
import pytest

import strategy as st


def _serie(precos, inicio="2026-10-06 00:00") -> pd.DataFrame:
    """OHLC de 1 minuto a partir de uma lista de fechamentos.

    O pavio de 0,5 pip de cada lado evita high == low (vela sem amplitude), que é
    testado à parte.
    """
    c = np.asarray(precos, dtype=float)
    o = np.concatenate([[c[0]], c[:-1]])
    idx = pd.date_range(inicio, periods=len(c), freq="1min", tz="UTC")
    return pd.DataFrame({
        "open": o,
        "high": np.maximum(o, c) + 0.00005,
        "low": np.minimum(o, c) - 0.00005,
        "close": c,
        "volume": np.ones(len(c)),
    }, index=idx)


# --------------------------------------------------------------- estratégia 1

def test_ema_cross_sinaliza_so_no_cruzamento():
    # 30 velas caindo e depois 30 subindo: um único cruzamento para cima
    precos = list(np.linspace(1.10, 1.09, 30)) + list(np.linspace(1.09, 1.12, 30))
    f = st.features_base(_serie(precos))
    s = st.gerar_sinais(f, "ema_cross", {"exp": 5})
    assert (s == 1).sum() == 1
    assert (s == -1).sum() == 0
    i = int(np.flatnonzero(s == 1)[0])
    assert f["ema_dif"].iloc[i] > 0 and f["ema_dif_ant"].iloc[i] <= 0


def test_ema_cross_serie_curta_nao_sinaliza():
    f = st.features_base(_serie(list(np.linspace(1.10, 1.12, 15))))   # < 21 velas
    s = st.gerar_sinais(f, "ema_cross", {"exp": 5})
    assert (s == 0).all()


# --------------------------------------------------------------- estratégia 2

def test_rsi_boll_entra_so_com_os_dois_de_acordo():
    f = pd.DataFrame({"v_rsi": [1.0, 1.0, -1.0, 0.0, -1.0],
                      "v_boll": [1.0, 0.0, -1.0, 1.0, 1.0]})
    s = st.gerar_sinais(f, "rsi_boll", {"exp": 5})
    assert list(s) == [1, 0, -1, 0, 0]


def test_rsi_boll_em_queda_forte_gera_call():
    # 40 velas quase paradas (banda estreita) e depois uma queda forte: fecha abaixo
    # da banda inferior com RSI < 30. Queda ACELERADA, não linear: numa tendência
    # linear o preço anda junto com o desvio e nunca sai de 2 desvios.
    calmas = [1.10 + 0.0001 * (-1) ** i for i in range(40)]
    queda = [1.10 - 0.001 * (i + 1) for i in range(10)]
    df = _serie(calmas + queda)
    f = st.features_base(df)
    s = st.gerar_sinais(f, "rsi_boll", {"exp": 5})
    assert (s == 1).sum() >= 1
    i = int(np.flatnonzero(s == 1)[-1])
    assert f["v_rsi"].iloc[i] == 1 and f["v_boll"].iloc[i] == 1


def test_rsi_boll_serie_curta_nao_sinaliza():
    s = st.gerar_sinais(st.features_base(_serie([1.10] * 15)), "rsi_boll", {"exp": 5})
    assert (s == 0).all()
