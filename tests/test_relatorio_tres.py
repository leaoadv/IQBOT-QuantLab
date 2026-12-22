"""O relatório que compara as 3 estratégias nos 2 braços de gestão."""
from pathlib import Path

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


def _dados():
    df = sintetico.gerar(20, seed=3)
    return {"EURUSD": df, "GBPUSD": df}


def test_contador_unico_de_gale_atravessa_os_pares():
    """A spec pede o braço em que UMA perda em EURUSD dobra a entrada seguinte em
    GBPUSD: o contador do robô é um só (risk.gale_atual). Uma linha por payout, não
    uma por par."""
    linhas, _ = testar.montar_resultados(_dados(), payouts=[0.8], gales=2)
    unicos = [l for l in linhas if l["par"] == "TODOS"]
    assert len(unicos) == 1
    por_par = [l["n"] for l in linhas if l["par"] == "EURUSD"]
    assert unicos[0]["n"] > max(por_par)          # juntou os dois pares


def test_relatorio_traz_com_e_sem_sobreposicao():
    """Sem sobreposição é o que o bot faz ao vivo (um ativo por vez); com sobreposição é
    o que o Gabriel pediu. As duas precisam estar na mesma tabela para comparação."""
    linhas, _ = testar.montar_resultados(_dados(), payouts=[0.8], gales=2)
    assert {l["sobreposicao"] for l in linhas} == {"sim", "nao"}


def test_braco_com_gale_mostra_o_efeito_da_trava_de_valor():
    """config.yaml tem entrada 3.00 e max_entrada 3.00: a trava anula o gale. O relatório
    precisa mostrar os dois casos, senão o braço B descreve um robô que ele não tem."""
    linhas, _ = testar.montar_resultados(_dados(), payouts=[0.8], gales=2, max_entrada=3.0)
    travadas = [l for l in linhas if l.get("trava") == "3.00"]
    assert travadas, "faltou a linha com a trava do config"
    sem_trava = [l for l in linhas if l["braco"].startswith("ate 2") and l.get("trava") == "nenhuma"]
    assert sem_trava and travadas[0]["resultado"] != sem_trava[0]["resultado"]


def test_html_declara_o_periodo_real_e_os_buracos():
    """Chamar de '2 anos' uma série à qual faltam meses seria o número mais enganoso do
    relatório: o período que de fato foi medido tem de aparecer."""
    df = sintetico.gerar(20, seed=3)
    tabela = testar.montar_tabela([testar.avaliar(df, "ema_cross_m5", 0.8, par="EURUSD")])
    cobertura = {"EURUSD": {"de": "2025-02-03", "ate": "2025-04-30", "velas": 90000,
                            "buracos": [("2025-02-28", "2025-04-01", 745.0)]}}
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        alvo = testar.gerar_html(tabela, pd.DataFrame(), Path(d) / "r.html",
                                 cobertura=cobertura)
        t = alvo.read_text(encoding="utf-8")
    assert "2025-02-03" in t and "2025-04-30" in t
    assert "745" in t or "31 dias" in t
    assert "buraco" in t.lower()
