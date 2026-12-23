"""A rsi_boll em expiracao de 15: a unica das tres que nao foi refutada.

Medido fora da amostra, com o vencimento por quarto de hora (7.664 operacoes):
acerto 53,00% [51,88-54,12] contra equilibrio de 52,63% (payout de 90% no binary
de EURUSD/GBPUSD). Expectativa +0,70% por entrada. INDEFINIDA, nao aprovada --
e o payout que a sustenta tem folga de so 1,32 ponto.

As outras duas na mesma expiracao: ema_cross 49,4% e sup_res 51,0%, ambas abaixo
com amostra grande. Por isso o foco.
"""
import numpy as np
import pandas as pd
import pytest

import catalogo
import strategy as st


def test_existe_no_catalogo():
    e = catalogo.POR_CHAVE["rsi_boll_m15"]
    assert e.familia == "rsi_boll"
    assert e.exp == 15


def test_usa_os_mesmos_indicadores_da_m5():
    """So a expiracao muda. Se os indicadores divergirem, nao e a mesma estrategia
    que foi medida.

    E a familia rsi_boll le os indicadores de valores FIXOS em strategy.py (RSI 14
    com 30/70, Bollinger 20 de 2 desvios) -- a grade de parametros dela e vazia.
    Entao params so pode conter exp: qualquer outra chave seria ignorada pelo
    robo e mentiria para quem ler o catalogo."""
    m5 = catalogo.POR_CHAVE["rsi_boll_m5"].params
    m15 = catalogo.POR_CHAVE["rsi_boll_m15"].params
    assert {k: v for k, v in m5.items() if k != "exp"} == \
           {k: v for k, v in m15.items() if k != "exp"}
    assert set(m15) == {"exp"}
    assert st.FAMILIAS["rsi_boll"].grade == {}


def test_nao_esta_marcada_como_validada():
    e = catalogo.POR_CHAVE["rsi_boll_m15"]
    assert "NÃO VALIDADA" in e.descricao


def test_a_descricao_nao_promete_lucro():
    """O numero medido entra na descricao, com o intervalo e a ressalva. Sem isso,
    daqui a um mes alguem le 'a melhor das tres' e acha que esta aprovada."""
    d = catalogo.POR_CHAVE["rsi_boll_m15"].descricao
    assert "53,0" in d and "52,6" in d          # acerto e equilibrio, lado a lado
    assert "payout" in d.lower()


def test_ema_cross_m15_nao_descreve_mais_a_regra_antiga():
    """O backtest nao exige mais entrada em multiplo de 15 (o vencimento cai no
    proximo quarto de hora). A descricao dizia o contrario."""
    d = catalogo.POR_CHAVE["ema_cross_m15"].descricao
    assert "múltipla de 15" not in d and "multipla de 15" not in d


def test_o_id_difere_do_da_m5():
    """id_estrategia entra no banco: se as duas tiverem o mesmo id, os resultados
    de 5 e de 15 minutos se misturam na mesma linha."""
    assert catalogo.POR_CHAVE["rsi_boll_m15"].id != catalogo.POR_CHAVE["rsi_boll_m5"].id


def test_gera_sinal_de_verdade():
    """Fim a fim pelo caminho do robo: features -> sinais, na familia do catalogo."""
    e = catalogo.POR_CHAVE["rsi_boll_m15"]
    n = 600
    rng = np.random.default_rng(7)
    c = 1.10 + np.cumsum(rng.normal(0, 2e-4, n))
    df = pd.DataFrame({"open": c, "high": c + 1e-4, "low": c - 1e-4, "close": c,
                       "volume": 1.0},
                      index=pd.date_range("2026-03-02 09:00", periods=n, freq="1min", tz="UTC"))
    f = st.calcular_features(df, e.familia, None, None, e.params_completos())
    s = st.gerar_sinais(f, e.familia, e.params_completos())
    assert set(np.unique(s)) <= {-1, 0, 1}
    assert (s != 0).sum() > 0


def test_esta_entre_as_do_mercado_op():
    assert any(x.chave == "rsi_boll_m15" for x in catalogo.para_mercado("op"))
