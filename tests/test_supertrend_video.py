"""Estratégia do vídeo: SuperTrend(2, 2), espera a vela seguinte ao giro e entra contra ela.

As regras foram tiradas da transcrição enviada pelo Gabriel:
  - indicador SuperTrend com período 2 e fator 2;
  - a "setinha" é o giro do indicador;
  - NÃO se entra no giro: espera-se a vela seguinte;
  - no fecho dessa vela entra-se na direção OPOSTA à cor dela;
  - se a vela seguinte for doji (fecha igual ao abre), não se opera.
"""
import numpy as np
import pandas as pd

import strategy as st


def _ohlc(barras, inicio="2026-10-06 00:00") -> pd.DataFrame:
    """OHLC de 1 minuto a partir de uma lista de (open, high, low, close)."""
    a = np.asarray(barras, dtype=float)
    idx = pd.date_range(inicio, periods=len(a), freq="1min", tz="UTC")
    return pd.DataFrame({"open": a[:, 0], "high": a[:, 1], "low": a[:, 2],
                         "close": a[:, 3], "volume": np.ones(len(a))}, index=idx)


def _de_fechamentos(precos) -> pd.DataFrame:
    c = np.asarray(precos, dtype=float)
    o = np.concatenate([[c[0]], c[:-1]])
    return _ohlc(np.c_[o, np.maximum(o, c) + 0.0001, np.minimum(o, c) - 0.0001, c])


# ------------------------------------------------------------------ indicador

def test_supertrend_segue_a_tendencia_e_vira_na_reversao():
    # sobe forte e depois desaba: a direção tem de sair de +1 e passar para -1
    precos = list(np.linspace(1.10, 1.14, 30)) + list(np.linspace(1.14, 1.09, 30))
    f = st.features_supertrend(_de_fechamentos(precos), periodo=2, fator=2.0)
    d = f["st_dir"].to_numpy()
    assert d[25] == 1, "deveria estar em tendência de alta no fim da subida"
    assert d[-1] == -1, "deveria estar em tendência de baixa no fim da queda"
    assert (f["st_giro"].to_numpy() != 0).sum() >= 1


def test_supertrend_nao_gira_em_serie_monotona():
    f = st.features_supertrend(_de_fechamentos(np.linspace(1.10, 1.15, 60)),
                               periodo=2, fator=2.0)
    # depois do aquecimento do ATR a direção fica constante
    assert set(np.unique(f["st_dir"].to_numpy()[10:])) == {1}
    assert (f["st_giro"].to_numpy()[10:] != 0).sum() == 0


# --------------------------------------------------------------------- regra

def _com_giro(cor_da_seguinte: str):
    """Série que gira o SuperTrend e cuja vela SEGUINTE tem a cor pedida."""
    precos = list(np.linspace(1.10, 1.14, 30)) + list(np.linspace(1.14, 1.09, 20))
    df = _de_fechamentos(precos)
    f = st.features_supertrend(df, periodo=2, fator=2.0)
    giros = np.flatnonzero(f["st_giro"].to_numpy() != 0)
    g = int(giros[0])
    # reescreve a vela g+1 com a cor desejada, sem mexer no que veio antes
    o = df["open"].iloc[g + 1]
    if cor_da_seguinte == "verde":
        c = o + 0.0010
    elif cor_da_seguinte == "vermelha":
        c = o - 0.0010
    else:
        c = o
    df.iloc[g + 1, df.columns.get_loc("close")] = c
    df.iloc[g + 1, df.columns.get_loc("high")] = max(o, c) + 0.0001
    df.iloc[g + 1, df.columns.get_loc("low")] = min(o, c) - 0.0001
    return df, g


def test_nao_entra_na_propria_vela_do_giro():
    df, g = _com_giro("verde")
    s = st.gerar_sinais(st.calcular_features(df, "supertrend_rev"), "supertrend_rev", {"exp": 1})
    assert s[g] == 0, "a vela do giro não é entrada; ela só arma o gatilho"


def test_vela_seguinte_verde_entra_vendendo():
    df, g = _com_giro("verde")
    s = st.gerar_sinais(st.calcular_features(df, "supertrend_rev"), "supertrend_rev", {"exp": 1})
    assert s[g + 1] == -1, "vela de alta -> aposta que a próxima cai"


def test_vela_seguinte_vermelha_entra_comprando():
    df, g = _com_giro("vermelha")
    s = st.gerar_sinais(st.calcular_features(df, "supertrend_rev"), "supertrend_rev", {"exp": 1})
    assert s[g + 1] == 1, "vela de baixa -> aposta que a próxima sobe"


def test_doji_na_vela_seguinte_nao_opera():
    df, g = _com_giro("doji")
    s = st.gerar_sinais(st.calcular_features(df, "supertrend_rev"), "supertrend_rev", {"exp": 1})
    assert s[g + 1] == 0, "indecisão: a transcrição manda pular"


def test_duas_velas_depois_do_giro_nao_sinaliza():
    df, g = _com_giro("verde")
    s = st.gerar_sinais(st.calcular_features(df, "supertrend_rev"), "supertrend_rev", {"exp": 1})
    assert s[g + 2] == 0, "a janela é só a vela imediatamente seguinte ao giro"


def test_avaliador_avalia_a_supertrend_sem_quebrar():
    """O avaliador reaproveita um features_base entre todas as estratégias do catálogo,
    mas esta precisa das do SuperTrend. Regressão: KeyError 'st_giro'."""
    import avaliador
    import sintetico
    linhas = avaliador.testar_par(sintetico.gerar(8, seed=5), "EURUSD-op", janela_dias=30)
    assert "supertrend_rev_m1" in {l["chave"] for l in linhas}


def test_familia_registrada_com_expiracao_de_uma_vela():
    assert "supertrend_rev" in st.FAMILIAS
    import catalogo
    e = [x for x in catalogo.CATALOGO if x.familia == "supertrend_rev"]
    assert e, "a estratégia precisa estar no catálogo para ser avaliada"
    assert all(x.params_completos()["exp"] == 1 for x in e)
    assert all("NÃO VALIDADA" in x.descricao for x in e), "ainda não foi validada"
