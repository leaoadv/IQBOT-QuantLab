"""Nenhuma feature/sinal pode mudar quando acrescentamos dados FUTUROS."""
import numpy as np
import pytest

import sintetico
import strategy as st


@pytest.fixture(scope="module")
def df():
    return sintetico.gerar(6, seed=9)


@pytest.mark.parametrize("familia", [f for f in st.FAMILIAS if f != "dxy"])
def test_features_sem_futuro(df, familia):
    cheio = st.calcular_features(df, familia)
    for corte in (2000, 3500, 5000):
        parcial = st.calcular_features(df.iloc[:corte], familia)
        a = cheio.iloc[corte - 1].to_numpy(float)
        b = parcial.iloc[-1].to_numpy(float)
        assert np.allclose(a, b, equal_nan=True, rtol=1e-9, atol=1e-12), familia


def test_dxy_sem_futuro():
    dados = sintetico.conjunto(4, 5)
    closes = {k: v["close"] for k, v in dados.items()}
    alvo = dados["EURUSD"]
    outros = {k: v for k, v in closes.items() if k != "EURUSD"}
    u = st.indice_usd(outros)
    cheio = st.calcular_features(alvo, "dxy", u, -1)
    corte = 4000
    parcial = st.calcular_features(alvo.iloc[:corte], "dxy", u.iloc[:corte], -1)
    assert np.allclose(cheio.iloc[corte - 1].to_numpy(float), parcial.iloc[-1].to_numpy(float), equal_nan=True)


@pytest.mark.parametrize("familia,params", [
    ("regime", {"k": 5, "z": 1.5, "regime": "todas", "lado": 1, "exp": 1}),
    ("sequencia", {"n": 3, "lado": -1, "exp": 1}),
    ("bollinger", {"k": 2.0, "lado": -1, "exp": 5}),
    ("ema_cross", {"exp": 5, "lado": 1}),
    ("rsi_boll", {"exp": 5, "lado": 1}),
    # exp 15 e a configuracao que o robo roda de verdade (rsi_boll_m15). A lista so
    # tinha exp 5, e era justamente em 15 que o vivo divergia do backtest: o
    # decidir_agora aplicava a regra ANTIGA (so entrar em multiplo de 15), que o
    # simular so aplica em vencimento="fixo". Resultado: 14 de cada 15 entradas
    # medidas nunca aconteciam ao vivo.
    ("rsi_boll", {"exp": 15, "lado": 1}),
    ("ema_cross", {"exp": 15, "lado": 1}),
    ("sup_res", {"exp": 5, "lado": 1, "n_pivo": 2, "min_toques": 2,
                 "tol_atr": 0.25, "pavio": 0.6}),
])
def test_decisao_ao_vivo_igual_backtest(df, familia, params):
    # começa onde a família já tem o histórico que ela própria exige: antes disso a
    # decisão ao vivo é 0 de propósito (ver decidir_agora), e comparar não diria nada
    ini = max(1500, st.FAMILIAS[familia].velas_minimas)
    if ini + 200 >= len(df):                       # sup_res precisa de dias, não de horas
        df = sintetico.gerar(12, seed=9)
    f = st.calcular_features(df, familia, params=params)
    s = st.gerar_sinais(f, familia, params)
    passo = 1 if st.FAMILIAS[familia].velas_minimas <= 300 else 5   # sup_res é cara
    assert ini + 200 < len(df), "série do teste curta para esta família"
    for t in range(ini, ini + 200, passo):
        assert st.decidir_agora(df.iloc[: t + 1], familia, params) == s[t]
