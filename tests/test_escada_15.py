"""Escalonamento sem gale: 1x normal, 1,5x para recuperar.

Máquina de estados pedida:
  A (1x):   ganhou -> A    perdeu -> B
  B (1,5x): ganhou -> C    perdeu -> A
  C (1,5x): qualquer resultado -> A

C existe por causa de "Acertou, então, próximo sinal = 1,5x de novo e volta para
os 1x". Com repete_apos_ganho=False, B ganhando volta direto para A (a outra
leitura possível da mesma frase).

O valor acompanha o SINAL, não a vela: é assim que o gale do robô funciona
(risk.py:118-124), ao contrário do ciclo do vídeo.
"""
import numpy as np
import pandas as pd
import pytest

from scripts.escada import escada


def _velas(movimentos, inicio="2026-10-06 09:00") -> pd.DataFrame:
    m = np.asarray(movimentos, dtype=float)
    o = np.full(len(m), 1.1000)
    c = o + m * 0.0010
    idx = pd.date_range(inicio, periods=len(m), freq="1min", tz="UTC")
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + 1e-4,
                         "low": np.minimum(o, c) - 1e-4, "close": c,
                         "volume": np.ones(len(m))}, index=idx)


def _todo_sinal(n, d=1):
    """Sinal em toda vela par: entra na ímpar seguinte."""
    s = np.zeros(n, dtype=np.int8)
    s[::2] = d
    return s


def test_so_vitorias_nunca_sai_do_1x():
    df = _velas([0, 1] * 4)
    r = escada(df, _todo_sinal(8), base=10.0, payout=0.9)
    assert r["entradas"] == 4
    assert r["valores"] == [10.0, 10.0, 10.0, 10.0]
    assert r["resultado"] == pytest.approx(4 * 9.0)


def test_perda_leva_o_proximo_para_1_5x():
    df = _velas([0, -1, 0, 1])          # perde, ganha
    r = escada(df, _todo_sinal(4), base=10.0, payout=0.9)
    assert r["valores"] == [10.0, 15.0]
    assert r["resultado"] == pytest.approx(-10 + 15 * 0.9)


def test_perder_no_1_5x_volta_para_1x():
    df = _velas([0, -1, 0, -1, 0, 1])   # perde, perde no 1,5x, volta ao 1x
    r = escada(df, _todo_sinal(6), base=10.0, payout=0.9)
    assert r["valores"] == [10.0, 15.0, 10.0]


def test_ganhar_no_1_5x_repete_o_1_5x_e_so_entao_volta():
    df = _velas([0, -1, 0, 1, 0, 1, 0, 1])   # perde, ganha, ganha, ganha
    r = escada(df, _todo_sinal(8), base=10.0, payout=0.9)
    assert r["valores"] == [10.0, 15.0, 15.0, 10.0], "o 2º 1,5x é o 'de novo'"


def test_o_segundo_1_5x_volta_para_1x_mesmo_perdendo():
    df = _velas([0, -1, 0, 1, 0, -1, 0, 1])  # perde, ganha, perde no 2º 1,5x
    r = escada(df, _todo_sinal(8), base=10.0, payout=0.9)
    assert r["valores"] == [10.0, 15.0, 15.0, 10.0]


def test_leitura_alternativa_nao_repete_o_1_5x():
    df = _velas([0, -1, 0, 1, 0, 1])
    r = escada(df, _todo_sinal(6), base=10.0, payout=0.9, repete_apos_ganho=False)
    assert r["valores"] == [10.0, 15.0, 10.0]


def test_empate_devolve_e_nao_mexe_no_estado():
    df = _velas([0, -1, 0, 0, 0, 1])    # perde, empata, ganha
    r = escada(df, _todo_sinal(6), base=10.0, payout=0.9)
    assert r["empates"] == 1
    assert r["valores"] == [10.0, 15.0], "o empate não consumiu o 1,5x"


def test_volume_apostado_e_a_conta_que_decide():
    """A perda total é uma fração fixa do volume apostado: nenhuma escada muda isso."""
    df = _velas([0, -1, 0, -1, 0, -1, 0, -1])
    r = escada(df, _todo_sinal(8), base=10.0, payout=0.9)
    assert r["volume"] == pytest.approx(sum(r["valores"]))
    assert r["resultado"] == pytest.approx(-r["volume"]), "perdeu todas"
