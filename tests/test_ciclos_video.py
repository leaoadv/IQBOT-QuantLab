"""O ciclo de até 3 tentativas do vídeo: dobra na perda, para na primeira vitória."""
import numpy as np
import pandas as pd
import pytest

from scripts.testar_supertrend_video import ciclos


def _velas(movimentos, inicio="2026-10-06 00:00") -> pd.DataFrame:
    """Uma vela por movimento: +1 sobe, -1 cai, 0 doji (fecha onde abriu)."""
    m = np.asarray(movimentos, dtype=float)
    o = np.full(len(m), 1.1000)
    c = o + m * 0.0010
    idx = pd.date_range(inicio, periods=len(m), freq="1min", tz="UTC")
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + 0.0001,
                         "low": np.minimum(o, c) - 0.0001, "close": c,
                         "volume": np.ones(len(m))}, index=idx)


def _sinais(n, em):
    s = np.zeros(n, dtype=np.int8)
    for i, d in em.items():
        s[i] = d
    return s


def test_vitoria_na_primeira_paga_o_payout():
    df = _velas([0, 1, -1, -1, -1])          # a vela 1 sobe
    r = ciclos(df, _sinais(5, {0: 1}), base=10.0, payout=0.9)
    assert r["ciclos_ganhos"] == 1 and r["ciclos_stop"] == 0
    assert r["entradas"] == 1
    assert r["resultado"] == pytest.approx(9.0)


def test_perde_duas_ganha_na_terceira_fica_positivo():
    # entra comprado; velas 1 e 2 caem (loss, loss), vela 3 sobe (vitória em 40)
    df = _velas([0, -1, -1, 1, -1])
    r = ciclos(df, _sinais(5, {0: 1}), base=10.0, payout=0.9)
    assert r["ciclos_ganhos"] == 1 and r["ciclos_stop"] == 0
    assert r["entradas"] == 3
    assert r["resultado"] == pytest.approx(-10 - 20 + 40 * 0.9)   # +6,00


def test_perder_as_tres_e_o_stop():
    df = _velas([0, -1, -1, -1, 1])
    r = ciclos(df, _sinais(5, {0: 1}), base=10.0, payout=0.9)
    assert r["ciclos_ganhos"] == 0 and r["ciclos_stop"] == 1
    assert r["resultado"] == pytest.approx(-70.0)
    assert r["acerto"] == 0.0


def test_um_stop_custa_o_que_varias_vitorias_rendem():
    """O vídeo diz que um stop equivale a cerca de 8 vitórias. É aritmética, não opinião."""
    perde = ciclos(_velas([0, -1, -1, -1]), _sinais(4, {0: 1}), base=10.0, payout=0.9)
    ganha = ciclos(_velas([0, 1]), _sinais(2, {0: 1}), base=10.0, payout=0.9)
    assert -perde["resultado"] / ganha["resultado"] == pytest.approx(70 / 9, rel=1e-6)
    assert 7 < -perde["resultado"] / ganha["resultado"] < 8.5


def test_empate_devolve_e_nao_sobe_o_gale():
    df = _velas([0, 0, 1, -1])               # vela 1 é doji, vela 2 sobe
    r = ciclos(df, _sinais(4, {0: 1}), base=10.0, payout=0.9)
    assert r["empates"] == 1
    assert r["entradas"] == 1
    assert r["resultado"] == pytest.approx(9.0), "a vitória veio no nível 1, não no 2"


def test_sinal_dentro_de_um_ciclo_em_andamento_e_ignorado():
    # o robô trava o ativo até o ciclo acabar
    df = _velas([0, -1, -1, -1, 1, -1])
    r = ciclos(df, _sinais(6, {0: 1, 1: 1, 2: 1}), base=10.0, payout=0.9)
    assert r["ciclos"] == 1, "os sinais 1 e 2 caem dentro do ciclo aberto no 0"


def test_venda_ganha_quando_a_vela_cai():
    df = _velas([0, -1, 1, 1])
    r = ciclos(df, _sinais(4, {0: -1}), base=10.0, payout=0.9)
    assert r["ciclos_ganhos"] == 1
    assert r["resultado"] == pytest.approx(9.0)


def test_equilibrio_vem_do_payout():
    df = _velas([0, 1, -1])
    assert ciclos(df, _sinais(3, {0: 1}), payout=0.8)["equilibrio"] == pytest.approx(1 / 1.8)
    assert ciclos(df, _sinais(3, {0: 1}), payout=0.9)["equilibrio"] == pytest.approx(1 / 1.9)
