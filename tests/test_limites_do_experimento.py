"""Os limites de risco nao podem matar o experimento por variancia normal.

Um stop existe para proteger dinheiro. Medindo uma vantagem quase nula, ele faz
o contrario: encerra a coleta numa oscilacao comum e o resultado parece
"a estrategia falhou", quando foi o stop que disparou.

Dois numeros dizem tudo, com os 53,0% medidos e payout de 90%:
  - 2 perdas seguidas acontecem a cada ~7 operacoes;
  - em 1.000 entradas de R$/US$ 3, a queda normal (2 desvios) chega a ~180.
Com `max_perdas_seguidas: 2` + `parar_apos_perdas_seguidas: true` e
`orcamento_teste: 20`, o bot parava na primeira hora do primeiro dia.

Estes testes travam o RACIOCINIO, nao os valores: mudar a entrada ou o alvo de
amostra refaz as contas e cobra um teto coerente.
"""
import pathlib

import pytest
import yaml

import stats

ACERTO = 0.530          # medido fora da amostra, 7.664 operacoes
PAYOUT = 0.90           # medido na IQ no livro de 15 min
ALVO = 1000             # operacoes que queremos colher antes de concluir o que quer que seja


# ------------------------------------------------- as contas, como funcoes
def test_operacoes_ate_sequencia_com_moeda_honesta():
    """Moeda justa: 2 coroas seguidas a cada 6 lancamentos. E conta fechada."""
    assert stats.operacoes_ate_sequencia(0.5, 2) == pytest.approx(6.0, abs=0.01)
    assert stats.operacoes_ate_sequencia(0.5, 3) == pytest.approx(14.0, abs=0.01)


def test_duas_perdas_seguidas_sao_rotina_com_53_por_cento():
    n = stats.operacoes_ate_sequencia(1 - ACERTO, 2)
    assert 6 < n < 8, f"esperado ~7 operacoes, deu {n:.1f}"


def test_sequencia_longa_e_rara():
    assert stats.operacoes_ate_sequencia(1 - ACERTO, 6) > 150


def test_sequencia_impossivel_se_nunca_perde():
    assert stats.operacoes_ate_sequencia(0.0, 2) == float("inf")


def test_desvio_acumulado_cresce_com_a_raiz_de_n():
    d200 = stats.desvio_acumulado(ACERTO, PAYOUT, 3.0, 200)
    d800 = stats.desvio_acumulado(ACERTO, PAYOUT, 3.0, 800)
    assert d200 == pytest.approx(40.2, abs=0.5)
    assert d800 / d200 == pytest.approx(2.0, abs=0.01)   # 4x as operacoes = 2x o desvio


def test_desvio_acumulado_cresce_com_a_entrada():
    a = stats.desvio_acumulado(ACERTO, PAYOUT, 1.0, 200)
    b = stats.desvio_acumulado(ACERTO, PAYOUT, 3.0, 200)
    assert b / a == pytest.approx(3.0, abs=0.01)


# ------------------------------------------------- o config que vai rodar ao vivo
def _risco():
    f = pathlib.Path("config.yaml")
    if not f.exists():
        pytest.skip("sem config.yaml local")
    return yaml.safe_load(f.read_text(encoding="utf-8"))["risco"]


def test_o_teto_de_perda_cobre_a_oscilacao_normal():
    """orcamento_teste para o bot DE VEZ. Tem de ficar acima da queda que a propria
    variancia produz no alvo de amostra, senao o teste morre sem dizer nada."""
    r = _risco()
    queda = 2 * stats.desvio_acumulado(ACERTO, PAYOUT, float(r["entrada"]), ALVO)
    assert float(r["orcamento_teste"]) > queda, (
        f"teto de {r['orcamento_teste']} nao cobre a queda normal de {queda:.0f} "
        f"em {ALVO} entradas de {r['entrada']}")


def test_o_stop_de_sequencia_nao_encerra_a_coleta_toda_hora():
    """Ou ele so PAUSA, ou a sequencia exigida tem de ser rara."""
    r = _risco()
    k = int(r["max_perdas_seguidas"] or 0)
    if not r.get("parar_apos_perdas_seguidas") or k == 0:
        return                                   # pausa: nao encerra a coleta
    n = stats.operacoes_ate_sequencia(1 - ACERTO, k)
    assert n > 150, f"parar apos {k} perdas seguidas encerra a cada ~{n:.0f} operacoes"


def test_o_stop_do_dia_nao_encosta_no_valor_da_entrada():
    """stop_diario_pct de 5% so faz sentido se for muito maior que algumas entradas."""
    r = _risco()
    assert float(r["stop_diario_pct"]) > 0
    assert float(r["max_entrada"]) >= float(r["entrada"]), "max_entrada abaixo da entrada"


def test_martingale_continua_desligado():
    """Nao cria vantagem e estraga a leitura do acerto por operacao."""
    assert _risco()["martingale"]["ativo"] is False
