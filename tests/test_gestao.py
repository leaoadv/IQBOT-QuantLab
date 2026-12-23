"""Os dois braços de gestão: sem gale e com até 2 gales, sobre os trades do backtest."""
import numpy as np
import pandas as pd
import pytest

import gestao


def _trades(wins, empates=None, minutos=None, exp=5) -> pd.DataFrame:
    """Trades no formato de backtest.simular.

    wins: 1 = ganhou, 0 = perdeu, None = empate (use empates para marcar).
    minutos: posição de cada operação no tempo. O padrão espaça por `exp`, para que cada
    resultado já tenha CHEGADO quando a próxima entra (é o caso em que o gale escala).
    """
    n = len(wins)
    if empates is None:
        empates = [0] * n
    if minutos is None:
        minutos = [i * exp for i in range(n)]
    inicio = pd.Timestamp("2026-10-06 10:00", tz="UTC")
    hora = [inicio + pd.Timedelta(minutes=m) for m in minutos]
    return pd.DataFrame({
        "t": list(range(n)),
        "entrada_hora": pd.DatetimeIndex(hora),
        "dir": [1] * n,
        "entrada": [1.1] * n,
        "saida": [1.1] * n,
        "win": [0 if w is None else int(w) for w in wins],
        "empate": [int(e) for e in empates],
        "saida_hora": pd.DatetimeIndex(hora) + pd.Timedelta(minutes=exp - 1),
        "dia": pd.DatetimeIndex(hora).normalize(),
    })


def test_sem_gale_valor_sempre_base():
    t = _trades([1, 0, 0, 1])          # win, loose, loose, win
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, max_gales=0)
    assert list(r["valor"]) == [3.0, 3.0, 3.0, 3.0]
    assert list(r["nivel_gale"]) == [0, 0, 0, 0]
    assert r["lucro"].tolist() == pytest.approx([2.4, -3.0, -3.0, 2.4])
    assert r["acumulado"].iloc[-1] == pytest.approx(-1.2)


def test_dois_gales_escada_e_volta():
    t = _trades([0, 0, 0, 1])           # loose, loose, loose, win
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2)
    assert list(r["nivel_gale"]) == [0, 1, 2, 0]      # 3ª perda estoura o teto -> volta a 0
    assert r["valor"].tolist() == pytest.approx([3.0, 6.6, 14.52, 3.0])


def test_max_entrada_anula_o_gale():
    t = _trades([0, 0])
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2, max_entrada=3.0)
    assert r["valor"].tolist() == [3.0, 3.0]          # é o config.yaml de hoje


def test_empate_mantem_o_nivel():
    t = _trades([0, None, 1], empates=[0, 1, 0])      # loose, empate, win
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2)
    assert list(r["nivel_gale"]) == [0, 1, 1]
    assert r["lucro"].iloc[1] == 0.0


def test_wilson_conhecido():
    lo, hi = gestao.wilson(60, 100)
    assert lo == pytest.approx(0.5020, abs=1e-3)
    assert hi == pytest.approx(0.6906, abs=1e-3)


def test_veredito_abaixo_do_breakeven():
    # intercalado de propósito: 500 vitórias seguidas e depois 500 derrotas seriam uma
    # mudança de regime, e aí um IC largo (veredito indefinido) é a resposta certa.
    t = _trades([1, 0] * 500)                           # 50% de acerto, amostra grande
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["breakeven"] == pytest.approx(0.5556, abs=1e-4)
    assert m["acerto"] == pytest.approx(0.5)
    assert m["veredito"] == "abaixo"                    # IC inteiro abaixo de 55,6%


def test_veredito_indefinido_com_amostra_pequena():
    t = _trades([1] * 50 + [0] * 50)                    # mesmos 50%, 100 operações
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["veredito"] == "indefinido"                # o IC cobre o ponto de equilíbrio


def test_pior_sequencia_e_drawdown():
    t = _trades([1, 0, 0, 0, 1])
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["pior_sequencia"] == 3
    assert m["drawdown"] == pytest.approx(9.0)


def test_sem_operacoes():
    m = gestao.metricas(gestao.aplicar_gestao(_trades([]), 0.8), payout=0.8)
    assert m["n"] == 0 and m["acerto"] is None and m["veredito"] == "indefinido"
    assert m["resultado"] == 0.0
    assert m["pior_sequencia"] == 0 and m["drawdown"] == 0.0


def test_todas_empatadas():
    t = _trades([None, None], empates=[1, 1])
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["n"] == 2 and m["n_validas"] == 0
    assert m["acerto"] is None and m["veredito"] == "indefinido"


def test_gale_compartilhado_difere_do_separado():
    # Duas "estratégias" com perdas intercaladas: separado, cada uma começa no nível 0;
    # compartilhado, a perda de uma eleva o valor da entrada seguinte da outra.
    # Espaçadas por 5 min (a expiração), para que cada resultado chegue antes da próxima
    # entrada — é a única forma de a escada acontecer de verdade.
    a = _trades([0, 0], minutos=[0, 10])
    b = _trades([0, 0], minutos=[5, 15])
    sep = [gestao.aplicar_gestao(t, 0.8, max_gales=2) for t in (a, b)]
    juntos = gestao.aplicar_gestao(pd.concat([a, b]), 0.8, max_gales=2)
    assert [v for d in sep for v in d["valor"]] == pytest.approx([3.0, 6.6, 3.0, 6.6])
    assert juntos["valor"].tolist() == pytest.approx([3.0, 6.6, 14.52, 3.0])


def test_gale_nao_escala_antes_de_o_resultado_chegar():
    """Ao vivo o nível do gale só sobe quando o resultado CHEGA (risk.registrar_resultado
    roda na liquidação). Três entradas abertas ao mesmo tempo saem todas no valor base:
    quando a segunda entra, a primeira ainda nem venceu."""
    t = _trades([0, 0, 0], minutos=[0, 1, 2], exp=5)
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2)
    assert list(r["nivel_gale"]) == [0, 0, 0]
    assert list(r["valor"]) == [3.0, 3.0, 3.0]


def _trades_em_dias(por_dia: list[list[int]]) -> pd.DataFrame:
    """Um bloco de resultados por dia, entradas espaçadas por 5 min dentro do dia."""
    linhas = []
    for d, wins in enumerate(por_dia):
        base = pd.Timestamp("2026-10-05 10:00", tz="UTC") + pd.Timedelta(days=d)
        for i, w in enumerate(wins):
            h = base + pd.Timedelta(minutes=5 * i)
            linhas.append({"t": len(linhas), "entrada_hora": h,
                           "saida_hora": h + pd.Timedelta(minutes=4), "dir": 1,
                           "entrada": 1.1, "saida": 1.1, "win": int(w), "empate": 0,
                           "dia": h.normalize()})
    return pd.DataFrame(linhas)


def test_ic_usa_a_uniao_de_wilson_e_bootstrap_por_dia():
    """Wilson supõe operações independentes; o bootstrap por dia mede a variação ENTRE
    dias. Nenhum dos dois é sempre o mais largo, então o veredito sai da união: um
    'acima do equilíbrio' nunca pode vir de um dos dois ter subestimado a incerteza."""
    t = _trades_em_dias([[1] * 8 + [0] * 2, [1, 0] * 5, [0] * 9 + [1],
                         [1] * 6 + [0] * 4, [1, 1, 0, 0, 1, 0, 1, 0, 1, 0]])
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["ic_baixo"] == min(m["ic_wilson_baixo"], m["ic_dia_baixo"])
    assert m["ic_alto"] == max(m["ic_wilson_alto"], m["ic_dia_alto"])
    assert m["ic_baixo"] < m["acerto"] < m["ic_alto"]
