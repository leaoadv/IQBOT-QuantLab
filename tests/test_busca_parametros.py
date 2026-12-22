"""O ponto crítico da busca: o sinal de uma vela de 5/15 min só existe quando ela FECHA.

Se o sinal da vela das 09:00-09:05 for colocado no minuto 09:00, o backtest entra
cinco minutos antes de saber dele: é look-ahead, e todo o resto vira ficção.
"""
import numpy as np
import pandas as pd
import pytest

from scripts.buscar_parametros import features_ema, features_rsi_boll, sinais_em_m1


def _m1(n, inicio="2026-10-06 09:00") -> pd.DataFrame:
    idx = pd.date_range(inicio, periods=n, freq="1min", tz="UTC")
    base = np.linspace(1.10, 1.11, n)
    return pd.DataFrame({"open": base, "high": base + 1e-4, "low": base - 1e-4,
                         "close": base, "volume": np.ones(n)}, index=idx)


def test_vela_de_1_min_passa_direto():
    df = _m1(120)
    s = sinais_em_m1(df, 1, "ema_cross", {"rapida": 5, "lenta": 21})
    assert len(s) == len(df)


def test_sinal_da_vela_de_5_cai_no_minuto_em_que_ela_fecha():
    """A vela 09:00-09:05 fecha no fim do minuto 09:04, então o sinal é das 09:04."""
    df = _m1(120)
    # força um sinal conhecido: monta as features na mão e mapeia
    s = sinais_em_m1(df, 5, "ema_cross", {"rapida": 5, "lenta": 21},
                     _forcar_sinal_no_bin=0)
    pos = np.flatnonzero(s != 0)
    assert len(pos) == 1
    assert df.index[pos[0]] == pd.Timestamp("2026-10-06 09:04", tz="UTC"), \
        "o sinal tem de aparecer no ÚLTIMO minuto da vela, não no primeiro"


def test_sinal_da_vela_de_15_cai_no_minuto_em_que_ela_fecha():
    df = _m1(120)
    s = sinais_em_m1(df, 15, "ema_cross", {"rapida": 5, "lenta": 21},
                     _forcar_sinal_no_bin=0)
    pos = np.flatnonzero(s != 0)
    assert df.index[pos[0]] == pd.Timestamp("2026-10-06 09:14", tz="UTC")


def test_nenhum_sinal_antes_da_vela_fechar():
    """Propriedade geral: todo sinal mapeado está no fim de um bloco da vela."""
    df = _m1(300)
    for vela in (5, 15):
        s = sinais_em_m1(df, vela, "rsi_boll",
                         {"rsi_periodo": 14, "rsi_baixo": 30, "rsi_alto": 70,
                          "boll_periodo": 20, "boll_k": 2.0})
        for p in np.flatnonzero(s != 0):
            minuto = df.index[p]
            prox = minuto + pd.Timedelta(minutes=1)
            assert prox.minute % vela == 0 or vela == 1, \
                f"sinal em {minuto} não está no fecho de uma vela de {vela} min"


def test_um_sinal_por_vela_nao_se_multiplica():
    df = _m1(300)
    s5 = sinais_em_m1(df, 5, "ema_cross", {"rapida": 5, "lenta": 21})
    # no máximo um sinal a cada 5 minutos
    pos = np.flatnonzero(s5 != 0)
    if len(pos) > 1:
        assert np.diff(pos).min() >= 5


def test_features_ema_respeita_os_periodos():
    df = _m1(100)
    f = features_ema(df, 5, 21)
    assert list(f.columns) == ["ema_dif", "ema_dif_ant"]
    assert f["ema_dif_ant"].iloc[30] == pytest.approx(f["ema_dif"].iloc[29])


def test_features_rsi_boll_respeita_os_limiares():
    """Com limiar 20/80 o voto do RSI é mais raro que com 30/70."""
    rng = np.random.default_rng(7)
    n = 2000
    idx = pd.date_range("2026-10-06", periods=n, freq="1min", tz="UTC")
    c = pd.Series(1.10 + np.cumsum(rng.normal(0, 1e-4, n)), index=idx)
    df = pd.DataFrame({"open": c, "high": c + 1e-4, "low": c - 1e-4,
                       "close": c, "volume": np.ones(n)}, index=idx)
    estrito = features_rsi_boll(df, 14, 20, 80, 20, 2.0)
    frouxo = features_rsi_boll(df, 14, 30, 70, 20, 2.0)
    assert (estrito["v_rsi"] != 0).sum() <= (frouxo["v_rsi"] != 0).sum()
