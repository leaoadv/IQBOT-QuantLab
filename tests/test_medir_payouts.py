"""Parar o coletor a mao nao pode jogar fora o relatorio.

O coletor roda horas e o jeito previsto de encerrar e Ctrl-C. Mas o laco das
leituras ficava dentro de um `with`, e o KeyboardInterrupt saía dele levando
junto TUDO o que vem depois: a tabela, o veredito, o resumo de estabilidade e a
gravacao do JSON. Aconteceu de verdade em 22/12/2026, as 17:24 -- 44 leituras
colhidas e nenhum resumo impresso. O CSV sobreviveu so porque e gravado linha a
linha com flush.
"""
import json
import sys

import pytest

sys.path.insert(0, "scripts")
import medir_payouts as mp


# ------------------------------------------------- o resumo como funcao pura
def test_estabilidade_conta_as_leituras_abaixo_do_limite():
    linhas = mp.linhas_estabilidade({"EURUSD-op": [0.90, 0.90, 0.87, 0.90]})
    assert len(linhas) == 1
    t = linhas[0]
    assert "EURUSD-op" in t and "4 leituras" in t
    assert "min 87%" in t and "max 90%" in t
    assert "abaixo do limite: 1" in t


def test_estabilidade_sem_nenhuma_abaixo():
    t = mp.linhas_estabilidade({"GBPUSD-op": [0.90, 0.90]})[0]
    assert "abaixo do limite: 0" in t


def test_estabilidade_vazia_nao_quebra():
    assert mp.linhas_estabilidade({}) == []


def test_o_limite_e_o_payout_que_zera_a_estrategia():
    """88,68% e o payout em que a rsi_boll (53,0% de acerto) fica neutra."""
    assert mp.LIMITE == pytest.approx(0.8868, abs=1e-4)
    t = mp.linhas_estabilidade({"X": [0.8867]})[0]
    assert "abaixo do limite: 1" in t
    t = mp.linhas_estabilidade({"X": [0.8869]})[0]
    assert "abaixo do limite: 0" in t


# ------------------------------------------------- a parada a mao
class _CorretoraFalsa:
    def __init__(self, *a, **k):
        pass

    def conectar(self, tipo="PRACTICE"):
        self.tipo = tipo

    def saldo(self):
        return 1000.0

    def moeda(self):
        return "USD"


def test_ctrl_c_ainda_grava_o_json_e_imprime_o_resumo(tmp_path, monkeypatch, capsys):
    """O teste que o defeito exigia: interrompe na 3a leitura e cobra o relatorio."""
    chamadas = {"n": 0}

    def amostra_que_para(c):
        chamadas["n"] += 1
        if chamadas["n"] >= 3:
            raise KeyboardInterrupt
        return {"EURUSD-op": {"turbo": 0.84, "binary": 0.90},
                "GBPUSD-op": {"turbo": 0.84, "binary": 0.90}}

    monkeypatch.setattr(mp.con, "CorretoraIQ", _CorretoraFalsa)
    monkeypatch.setattr(mp, "uma_amostra", amostra_que_para)
    monkeypatch.setattr(mp.time, "sleep", lambda s: None)
    csv_ = tmp_path / "p.csv"
    js = tmp_path / "p.json"
    monkeypatch.setattr(sys, "argv", ["medir_payouts", "--amostras", "50",
                                      "--saida", str(csv_), "--json", str(js)])

    assert mp.main() == 0, "parada a mao nao e erro: as leituras colhidas valem"

    saida = capsys.readouterr().out
    assert "estabilidade" in saida, "o resumo de estabilidade nao saiu"
    assert "2 leituras" in saida, "o resumo nao contou as leituras colhidas"
    assert js.exists(), "o JSON nao foi gravado"
    assert json.loads(js.read_text(encoding="utf-8"))["EURUSD-op"]["binary"] == 0.90
    assert csv_.exists() and len(csv_.read_text(encoding="utf-8").strip().splitlines()) == 9


def test_sem_nenhuma_leitura_ctrl_c_avisa(tmp_path, monkeypatch, capsys):
    """Interrompido antes da 1a leitura nao ha o que relatar -- e isso tem de ficar claro."""
    def para_logo(c):
        raise KeyboardInterrupt

    monkeypatch.setattr(mp.con, "CorretoraIQ", _CorretoraFalsa)
    monkeypatch.setattr(mp, "uma_amostra", para_logo)
    monkeypatch.setattr(mp.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", ["medir_payouts", "--amostras", "5",
                                      "--saida", str(tmp_path / "p.csv"),
                                      "--json", str(tmp_path / "p.json")])
    assert mp.main() == 1
    assert "nenhuma leitura" in capsys.readouterr().out
