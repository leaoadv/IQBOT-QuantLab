"""Limites diários do robô aplicados ao ciclo do vídeo.

A semântica é a do risk.py, não uma invenção deste teste:
  - stop diário corta NA HORA, inclusive no meio de um gale (risk.py:101)
  - a meta diária espera o ciclo acabar: `and self.gale_atual == 0` (risk.py:105)
  - os dois limites são % do saldo do INÍCIO DO DIA, que vira a cada dia (risk.py:58)
"""
import numpy as np
import pandas as pd
import pytest

from scripts.testar_supertrend_video import ciclos_dia


def _velas(movimentos, inicio="2026-10-06 09:00", freq="1min") -> pd.DataFrame:
    """+1 sobe, -1 cai, 0 doji. O índice é UTC; o dia é contado em Brasília."""
    m = np.asarray(movimentos, dtype=float)
    o = np.full(len(m), 1.1000)
    c = o + m * 0.0010
    idx = pd.date_range(inicio, periods=len(m), freq=freq, tz="UTC")
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + 1e-4,
                         "low": np.minimum(o, c) - 1e-4, "close": c,
                         "volume": np.ones(len(m))}, index=idx)


def _sinais(n, em):
    s = np.zeros(n, dtype=np.int8)
    for i, d in em.items():
        s[i] = d
    return s


def test_duas_tentativas_perdem_no_maximo_tres_vezes_a_entrada():
    """x + 2x = 3x no pior caso, não 7x como nas três tentativas."""
    df = _velas([0, -1, -1, 1])
    r = ciclos_dia(df, _sinais(4, {0: 1}), tentativas=2, base=10.0, payout=0.9,
                   stop_pct=0.0, meta_pct=0.0)
    assert r["entradas"] == 2
    assert r["resultado"] == pytest.approx(-30.0)


def test_stop_diario_corta_no_meio_do_gale():
    """risk.py:101 não tem a ressalva do gale: o stop corta na hora."""
    # banca 100, stop 10% = -10. A primeira perda (-10) já atinge o stop,
    # então a segunda tentativa do ciclo NÃO acontece.
    df = _velas([0, -1, -1, -1, -1])
    r = ciclos_dia(df, _sinais(5, {0: 1, 2: 1}), tentativas=2, base=10.0, payout=0.9,
                   banca=100.0, stop_pct=10.0, meta_pct=0.0)
    assert r["entradas"] == 1, "o gale foi abortado pelo stop"
    assert r["resultado"] == pytest.approx(-10.0)
    assert r["dias_parados_stop"] == 1


def test_meta_diaria_espera_o_ciclo_acabar():
    """risk.py:105 tem `and gale_atual == 0`: a meta não interrompe um gale."""
    # banca 100, meta 20% = +20. Começa ganhando 3 de primeira (+27 > 20),
    # mas o 4º sinal abre ciclo ANTES? Não: a meta já foi atingida e gale==0,
    # então o dia para. Os dois primeiros ciclos rendem +9 cada = +18 (< 20),
    # o terceiro leva a +27 e aí o dia para.
    df = _velas([0, 1, 0, 1, 0, 1, 0, 1, 0, 1])
    s = _sinais(10, {0: 1, 2: 1, 4: 1, 6: 1, 8: 1})
    r = ciclos_dia(df, s, tentativas=2, base=10.0, payout=0.9,
                   banca=100.0, stop_pct=0.0, meta_pct=20.0)
    assert r["entradas"] == 3, "parou assim que passou de +20 com o ciclo fechado"
    assert r["resultado"] == pytest.approx(27.0)
    assert r["dias_parados_meta"] == 1


def test_meta_nao_aborta_gale_ja_aberto():
    # banca 100, meta 20% = +20. Dois ciclos ganhos = +18. O terceiro ciclo
    # abre (18 < 20), perde a primeira (-10 -> +8) e DEVE fazer a segunda.
    df = _velas([0, 1, 0, 1, 0, -1, 1, -1])
    s = _sinais(8, {0: 1, 2: 1, 4: 1})
    r = ciclos_dia(df, s, tentativas=2, base=10.0, payout=0.9,
                   banca=100.0, stop_pct=0.0, meta_pct=20.0)
    assert r["entradas"] == 4, "a 2ª tentativa do 3º ciclo tem de acontecer"
    assert r["resultado"] == pytest.approx(9 + 9 - 10 + 20 * 0.9)


def test_novo_dia_zera_os_limites():
    # dia 1 bate o stop; dia 2 volta a operar
    d1 = _velas([0, -1, -1], inicio="2026-10-06 09:00")
    d2 = _velas([0, 1, 1], inicio="2026-10-07 09:00")
    df = pd.concat([d1, d2])
    s = _sinais(6, {0: 1, 3: 1})
    r = ciclos_dia(df, s, tentativas=2, base=10.0, payout=0.9,
                   banca=100.0, stop_pct=10.0, meta_pct=0.0)
    assert r["dias"] == 2
    assert r["entradas"] == 2, "uma entrada em cada dia"
    assert r["resultado"] == pytest.approx(-10.0 + 9.0)


def test_limite_segue_o_saldo_do_inicio_do_dia():
    """risk.py:58-61: saldo_ini_dia vira a cada dia, então o limite acompanha a banca."""
    d1 = _velas([0, 1], inicio="2026-10-06 09:00")       # ganha 9 -> banca 109
    d2 = _velas([0, -1, -1], inicio="2026-10-07 09:00")
    df = pd.concat([d1, d2])
    r = ciclos_dia(df, _sinais(5, {0: 1, 2: 1}), tentativas=2, base=10.0, payout=0.9,
                   banca=100.0, stop_pct=10.0, meta_pct=0.0)
    # no dia 2 o stop é 10% de 109 = 10,90, então a 1ª perda (-10) NÃO para o dia
    assert r["entradas"] == 3, "o stop do dia 2 é maior porque a banca cresceu"
