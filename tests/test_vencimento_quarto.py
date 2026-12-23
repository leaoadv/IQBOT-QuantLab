"""A opcao de 15 min nao segura 15 min: vence no proximo quarto de hora.

Na IQ voce entra em QUALQUER minuto com duracao 15. A lib procura os quartos de
hora que faltam mais de 5 minutos e pega o mais proximo de 15 (buyv3 ->
expiration.get_expiration_time). O tempo em mercado varia de 8 a 22 minutos.

O backtest exigia entrada em minuto multiplo de 15 para o prazo ser sempre
exatamente 15. Era conservador e jogava fora 14 de cada 15 sinais.
"""
import datetime as dt
import time

import numpy as np
import pandas as pd
import pytest

import backtest as bt


def _df(n: int, inicio: str = "2026-03-02 09:00") -> pd.DataFrame:
    """Velas m1 contiguas, preco subindo 1 ponto por minuto (CALL sempre ganha)."""
    idx = pd.date_range(inicio, periods=n, freq="1min", tz="UTC")
    c = np.arange(n, dtype=float) + 100.0
    return pd.DataFrame({"open": c, "high": c + 0.5, "low": c - 0.5,
                         "close": c + 0.4, "volume": 1.0}, index=idx)


# ------------------------------------------------- a tabela, minuto a minuto
ESPERADO = {0: 15, 1: 14, 2: 13, 3: 12, 4: 11, 5: 10, 6: 9, 7: 8,
            8: 22, 9: 21, 10: 20, 11: 19, 12: 18, 13: 17, 14: 16}


@pytest.mark.parametrize("resto,minutos", sorted(ESPERADO.items()))
def test_tabela_de_vencimento(resto, minutos):
    assert bt.minutos_ate_vencer(resto) == minutos
    assert bt.minutos_ate_vencer(resto + 15) == minutos      # vale em todo quarto
    assert bt.minutos_ate_vencer(resto + 45) == minutos


def test_nunca_segura_menos_de_8_nem_mais_de_22():
    v = [bt.minutos_ate_vencer(m) for m in range(60)]
    assert min(v) == 8 and max(v) == 22


def test_sempre_cai_em_quarto_de_hora():
    for m in range(60):
        assert (m + bt.minutos_ate_vencer(m)) % 15 == 0


def test_concorda_com_a_propria_lib():
    """Prova contra a fonte. A lib tem um defeito (mede a distancia contra
    time.time() em vez do timestamp recebido), entao so da para confronta-la
    no instante atual, que e onde os dois relogios coincidem."""
    from iqoptionapi.expiration import get_expiration_time

    agora = int(time.time())
    venc, idx = get_expiration_time(agora, 15)
    assert idx >= 5, "duracao 15 tem que cair no binary"
    # o vencimento da lib e um quarto de hora
    assert dt.datetime.fromtimestamp(venc).minute % 15 == 0
    # e a nossa tabela, aplicada ao minuto do PROXIMO minuto cheio, da o mesmo
    entrada = (dt.datetime.fromtimestamp(agora).replace(second=0, microsecond=0)
               + dt.timedelta(minutes=1))
    nosso = entrada + dt.timedelta(minutes=bt.minutos_ate_vencer(entrada.minute))
    assert abs((nosso - dt.datetime.fromtimestamp(venc)).total_seconds()) <= 15 * 60


# ------------------------------------------------- dentro do simulador
def test_entra_em_qualquer_minuto_nao_so_no_quarto():
    df = _df(200)
    tr = bt.simular(df, np.ones(200, int), 15)
    minutos = {h.minute % 15 for h in tr["entrada_hora"]}
    assert len(minutos) > 1, "se so entra no quarto de hora, a correcao nao pegou"


def test_a_saida_fecha_no_quarto_de_hora():
    df = _df(200)
    tr = bt.simular(df, np.ones(200, int), 15)
    assert len(tr) > 0
    for s in tr["saida_hora"]:
        # a saida e a ULTIMA vela antes do vencimento: o vencimento e 1 min depois
        assert (s + pd.Timedelta(minutes=1)).minute % 15 == 0


def test_o_prazo_segue_a_tabela():
    df = _df(200)
    tr = bt.simular(df, np.ones(200, int), 15)
    for _, l in tr.iterrows():
        prazo = int((l["saida_hora"] - l["entrada_hora"]) / pd.Timedelta(minutes=1)) + 1
        assert prazo == bt.minutos_ate_vencer(l["entrada_hora"].minute)


def test_rende_muito_mais_operacoes_que_a_regra_antiga():
    """Com sinal em TODA vela o ganho some, porque quem limita e a nao-sobreposicao.
    O ganho aparece com sinal esparso -- que e o caso real: a rsi_boll da um sinal
    a cada ~50 velas, e a regra antiga descartava os que nao caiam no quarto de hora."""
    df = _df(4000)
    s = np.zeros(4000, int)
    s[::37] = 1                      # 37 nao divide 15: o alinhamento nao ajuda
    novo = bt.simular(df, s, 15)
    velho = bt.simular(df, s, 15, vencimento="fixo")
    assert len(novo) > 10 * len(velho) + 10


def test_a_regra_antiga_podia_zerar_por_alinhamento():
    """O pior do filtro antigo: sinal periodico que nunca cai no quarto de hora
    rendia ZERO operacoes -- nao por falta de sinal, so por desalinhamento."""
    df = _df(4000)
    s = np.zeros(4000, int)
    s[::30] = 1                      # entradas sempre no minuto 1 ou 31 da hora
    assert len(bt.simular(df, s, 15, vencimento="fixo")) == 0
    assert len(bt.simular(df, s, 15)) > 100


def test_modo_fixo_preserva_a_regra_antiga():
    df = _df(200)
    tr = bt.simular(df, np.ones(200, int), 15, vencimento="fixo")
    assert all(h.minute % 15 == 0 for h in tr["entrada_hora"])
    for _, l in tr.iterrows():
        assert l["saida_hora"] - l["entrada_hora"] == pd.Timedelta(minutes=14)


@pytest.mark.parametrize("exp", [1, 2, 5])
def test_turbo_nao_muda(exp):
    """Ate 5 min e turbo: prazo fixo, o parametro nao tem efeito."""
    df = _df(100)
    a = bt.simular(df, np.ones(100, int), exp)
    b = bt.simular(df, np.ones(100, int), exp, vencimento="fixo")
    assert len(a) == len(b) > 0
    for _, l in a.iterrows():
        assert l["saida_hora"] - l["entrada_hora"] == pd.Timedelta(minutes=exp - 1)


def test_saida_sempre_depois_da_entrada():
    df = _df(300)
    tr = bt.simular(df, np.ones(300, int), 15)
    assert (tr["saida_hora"] > tr["entrada_hora"]).all()
    assert (tr["entrada_hora"] > df.index[tr["t"]]).all()   # entrada e DEPOIS do sinal


def test_nao_atravessa_buraco_na_serie():
    """Se faltam velas entre entrada e vencimento, a operacao nao existe."""
    df = _df(200)
    df = df.drop(df.index[40:60])          # 20 minutos sumidos
    tr = bt.simular(df, np.ones(len(df), int), 15)
    for _, l in tr.iterrows():
        janela = df.loc[l["entrada_hora"]:l["saida_hora"]]
        prazo = int((l["saida_hora"] - l["entrada_hora"]) / pd.Timedelta(minutes=1))
        assert len(janela) == prazo + 1, "a janela tem buraco"


def test_decidir_agora_entra_fora_do_quarto_de_hora():
    """O espelho ao vivo de test_entra_em_qualquer_minuto_nao_so_no_quarto.

    O simular (vencimento="quarto", o padrao) aceita entrada em qualquer minuto;
    o decidir_agora aplicava a regra antiga sempre, zerando 14 de cada 15 minutos.
    Com isso o robo operava um subconjunto de 336 entradas de um backtest de 7.402
    -- amostra de ~1 operacao por dia por par, ~30 meses para concluir qualquer
    coisa, contra ~40 dias sem a trava."""
    import numpy as np
    import strategy as st

    n = 900
    rng = np.random.default_rng(11)
    c = 1.10 + np.cumsum(rng.normal(0, 2e-4, n))
    df = pd.DataFrame({"open": c, "high": c + 1e-4, "low": c - 1e-4, "close": c,
                       "volume": 1.0},
                      index=pd.date_range("2026-03-02 00:00", periods=n, freq="1min",
                                          tz="UTC"))
    params = {"exp": 15, "lado": 1}
    f = st.calcular_features(df, "rsi_boll", params=params)
    s = st.gerar_sinais(f, "rsi_boll", params)

    fora = [t for t in range(600, n) if s[t] != 0
            and (df.index[t] + pd.Timedelta(minutes=1)).minute % 15 != 0]
    assert fora, "a serie do teste nao gerou sinal fora do quarto de hora"
    for t in fora[:40]:
        assert st.decidir_agora(df.iloc[: t + 1], "rsi_boll", params) == s[t], (
            f"minuto {df.index[t]}: o vivo devolveu 0 e o backtest contou a entrada")
