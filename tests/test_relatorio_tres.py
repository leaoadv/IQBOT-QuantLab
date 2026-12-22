"""O relatório que compara as 3 estratégias nos 2 braços de gestão."""
import pandas as pd
import pytest

import sintetico
from scripts import testar_tres_estrategias as testar


def test_avaliar_devolve_as_chaves_do_relatorio():
    df = sintetico.gerar(20, seed=3)
    r = testar.avaliar(df, "ema_cross_m5", payout=0.8, base=3.0, fator=2.2,
                       max_gales=0, sobreposicao=True)
    for k in ("estrategia", "n", "acerto", "ic_baixo", "ic_alto", "breakeven",
              "veredito", "resultado", "pior_sequencia", "drawdown"):
        assert k in r


def test_tabela_por_hora_cobre_as_24_horas():
    df = sintetico.gerar(20, seed=3)
    linhas = testar.por_faixa_horaria(df, "ema_cross_m5", payout=0.8)
    assert {l["hora"] for l in linhas} <= set(range(24))
    assert all("acerto" in l and "n" in l for l in linhas)
    assert sum(l["n"] for l in linhas) > 0


def test_gerar_html_avisa_do_ponto_de_equilibrio_e_da_fonte(tmp_path):
    df = sintetico.gerar(20, seed=3)
    tabela = testar.montar_tabela([
        testar.avaliar(df, "ema_cross_m5", payout=0.8, max_gales=0, par="EURUSD"),
        testar.avaliar(df, "ema_cross_m5", payout=0.8, max_gales=2, par="EURUSD"),
    ])
    alvo = testar.gerar_html(tabela, pd.DataFrame(), tmp_path / "r.html",
                             alinhamento="0,3 pip")
    texto = alvo.read_text(encoding="utf-8")
    assert "55,6%" in texto                      # o ponto de equilíbrio aparece
    assert "Dukascopy" in texto and "0,3 pip" in texto
    assert "INDEFINIDO" in texto                 # explica o que é veredito indefinido
    assert "sem gale" in texto and "gales" in texto
