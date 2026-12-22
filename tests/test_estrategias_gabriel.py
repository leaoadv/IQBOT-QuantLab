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


def test_niveis_sr_mantem_niveis_antigos_depois_do_buraco():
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


def test_sup_res_janela_do_bot_reproduz_a_serie_inteira():
    """O bot ao vivo só tem as últimas `candles_historico` velas. Se os níveis
    dependerem de quanto histórico veio junto, o backtest mede uma estratégia que o
    bot não executa. Regressão: toques acumulavam desde o início da série."""
    import sintetico
    df = sintetico.gerar(20, seed=11)
    n = st.velas_sup_res()
    assert n < len(df), "a série do teste precisa ser maior que a janela"
    par = {"exp": 5, "n_pivo": 2, "min_toques": 2, "tol_atr": 0.25, "pavio": 0.6}
    cheio = st.gerar_sinais(st.calcular_features(df, "sup_res"), "sup_res", par)
    jan = df.tail(n)
    janela = st.gerar_sinais(st.calcular_features(jan, "sup_res"), "sup_res", par)
    assert janela[-1] == cheio[-1]
    f_c = st.calcular_features(df, "sup_res").tail(200)
    f_j = st.calcular_features(jan, "sup_res").tail(200)
    for col in ("res", "sup", "toques_res", "toques_sup"):
        pd.testing.assert_series_equal(f_c[col], f_j[col], check_freq=False)


def test_sup_res_respeita_os_parametros_pedidos():
    """n_pivo e tol_atr vêm do catálogo. Se calcular_features os ignorasse, o relatório
    diria ter testado uma parametrização que nunca testou."""
    import sintetico
    df = sintetico.gerar(8, seed=7)
    frouxo = {"exp": 5, "n_pivo": 2, "min_toques": 2, "tol_atr": 0.25, "pavio": 0.6}
    rigido = {**frouxo, "n_pivo": 6, "tol_atr": 1.5}
    a = st.gerar_sinais(st.calcular_features(df, "sup_res", params=frouxo), "sup_res", frouxo)
    b = st.gerar_sinais(st.calcular_features(df, "sup_res", params=rigido), "sup_res", rigido)
    assert (a != 0).sum() != (b != 0).sum(), "os parâmetros não chegaram às features"


def test_sup_res_nao_opera_ao_vivo_com_historico_curto():
    """O bot carrega `candles_historico` velas (1500 por padrão), menos do que os níveis
    do M15 precisam. Com histórico curto a decisão é NÃO OPERAR: operar uma versão
    degradada do que foi medido no backtest é pior do que não operar."""
    import sintetico
    df = sintetico.gerar(20, seed=11)
    par = {"exp": 5, "n_pivo": 2, "min_toques": 2, "tol_atr": 0.25, "pavio": 0.6}
    cheio = st.gerar_sinais(st.calcular_features(df, "sup_res", params=par), "sup_res", par)
    t = int(np.flatnonzero(cheio != 0)[-1])          # uma vela em que a série inteira opera
    assert st.decidir_agora(df.iloc[:t + 1], "sup_res", par) != 0
    assert st.decidir_agora(df.iloc[:t + 1].tail(1500), "sup_res", par) == 0


def _com_buraco_apos(df: pd.DataFrame, barra: int, horas: int = 48) -> pd.DataFrame:
    """Abre um buraco logo DEPOIS da barra M15 indicada; o resto é empurrado no tempo."""
    corte = barra * 15 + 15
    antes, depois = df.iloc[:corte], df.iloc[corte:].copy()
    depois.index = depois.index + pd.Timedelta(hours=horas)
    return pd.concat([antes, depois])


def test_niveis_sr_nao_confirma_pivo_atravessando_buraco():
    """Um 'topo' cujos vizinhos da direita estão do outro lado de um fim de semana não é
    um topo: o preço pulou a emenda. Os topos ficam nas barras 20 e 25; com o buraco
    logo depois da 25, só a 20 vale, e um toque só não faz nível."""
    inteiro = _m15_com_topos([1.1050, 1.1050], barras=40)
    assert st.niveis_sr(inteiro)["toques_res"].max() >= 2      # contíguo: vira nível
    com_buraco = _com_buraco_apos(inteiro, barra=25)
    assert st.niveis_sr(com_buraco)["toques_res"].max() < 2    # na emenda: não vira
