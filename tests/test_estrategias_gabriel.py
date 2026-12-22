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


# --------------------------------------------------------------- estratégia 3

def _m15_com_topos(topos, barras=40, base=1.10, inicio="2026-10-06 00:00") -> pd.DataFrame:
    """Série M1 cujas barras M15 têm topos nos preços pedidos.

    Cada topo fica numa barra isolada, com barras mais baixas de cada lado (o fractal
    de n_pivo=2 precisa de 2 de cada lado). Começa na barra 20 porque a tolerância vem
    do ATR de 14 barras M15: antes disso ela é NaN e o pivô não é registrado.
    """
    n = barras * 15
    idx = pd.date_range(inicio, periods=n, freq="1min", tz="UTC")
    o = np.full(n, base)
    c = np.full(n, base)
    h = np.full(n, base + 0.0002)
    l = np.full(n, base - 0.0002)
    for barra, preco in zip([20 + 5 * k for k in range(len(topos))], topos):
        h[barra * 15 + 7] = preco          # um pico no meio da barra
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c,
                         "volume": np.ones(n)}, index=idx)


def test_niveis_sr_exige_dois_toques():
    # topo em 1.1050 tocado DUAS vezes, com 2 velas M15 de cada lado
    n = st.niveis_sr(_m15_com_topos([1.1050, 1.1050]))
    assert (n["toques_res"].fillna(0) >= 2).any()
    assert n["res"].dropna().round(4).isin([1.1050]).any()


def test_niveis_sr_um_toque_so_nao_vira_nivel():
    n = st.niveis_sr(_m15_com_topos([1.1050]))
    assert n["toques_res"].fillna(0).max() < 2


def _acrescenta_vela_pavio(df, nivel, lado="sup") -> pd.DataFrame:
    """Acrescenta uma vela M1 que encosta no nível e rejeita com pavio longo (>60%)."""
    prox = df.index[-1] + pd.Timedelta(minutes=1)
    if lado == "sup":
        o, c, h, l = nivel - 0.0010, nivel - 0.0008, nivel, nivel - 0.0011
    else:
        o, c, h, l = nivel + 0.0010, nivel + 0.0008, nivel + 0.0011, nivel
    nova = pd.DataFrame({"open": [o], "high": [h], "low": [l], "close": [c],
                         "volume": [1.0]}, index=[prox])
    return pd.concat([df, nova])


def _com_buraco(df, horas=48) -> pd.DataFrame:
    """Empurra a última parte da série para a frente, como um fim de semana."""
    corte = int(len(df) * 0.75)
    depois = df.iloc[corte:].copy()
    depois.index = depois.index + pd.Timedelta(hours=horas)
    return pd.concat([df.iloc[:corte], depois])


def test_sup_res_rejeicao_na_resistencia_gera_put():
    df = _acrescenta_vela_pavio(_m15_com_topos([1.1050, 1.1050]), nivel=1.1050, lado="sup")
    f = st.calcular_features(df, "sup_res")
    s = st.gerar_sinais(f, "sup_res", {"exp": 5, "pavio": 0.6, "min_toques": 2})
    assert s[-1] == -1


def test_pavio_em_vela_sem_amplitude_e_zero():
    # mercado parado: open == high == low == close, o divisor do pavio é zero
    n = 60
    idx = pd.date_range("2026-10-06 00:00", periods=n, freq="1min", tz="UTC")
    df = pd.DataFrame({"open": 1.10, "high": 1.10, "low": 1.10, "close": 1.10,
                       "volume": 1.0}, index=idx)
    f = st.calcular_features(df, "sup_res")
    assert np.isfinite(f["pavio_sup"]).all() and (f["pavio_sup"] == 0).all()
    assert (st.gerar_sinais(f, "sup_res", {"exp": 5}) == 0).all()


def test_niveis_sr_nao_atravessa_buraco_de_fim_de_semana():
    df = _com_buraco(_m15_com_topos([1.1050, 1.1050]), horas=48)
    n = st.niveis_sr(df)
    assert n.index.equals(df.index)
    assert n["toques_res"].fillna(0).max() >= 2      # níveis antigos seguem válidos
    assert not n["res"].isna().all()


def test_sup_res_serie_curta_nao_sinaliza():
    f = st.calcular_features(_serie([1.10 + 0.0001 * i for i in range(50)]), "sup_res")
    assert (st.gerar_sinais(f, "sup_res", {"exp": 5}) == 0).all()


def test_avaliador_avalia_a_sup_res_sem_quebrar():
    """O avaliador reaproveita um features_base entre todas as estratégias do catálogo,
    mas a sup_res precisa das features dela. Regressão: KeyError 'res'."""
    import avaliador
    import sintetico
    linhas = avaliador.testar_par(sintetico.gerar(8, seed=5), "EURUSD-op", janela_dias=30)
    assert "sup_res_m5" in {l["chave"] for l in linhas}
