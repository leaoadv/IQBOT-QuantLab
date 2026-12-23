"""Desligar a reabertura exige DOIS interruptores, nao um.

main.py:408 e reabertura.py:147 tinham a mesma condicao escrita duas vezes:

    ligada = bool(cfg["ativo"]) or estado["plano"]["otc"] == "reabertura_otc"

Ou seja, por `reabertura.ativo: false` e achar que desligou e cair na armadilha:
o plano de OTC apontado para reabertura_otc religa tudo. E duas copias da mesma
regra divergem com o tempo. Por isso virou uma funcao so.
"""
import pytest

import reabertura as rb


def test_ligada_pelo_proprio_interruptor():
    assert rb.esta_ligada({"ativo": True}, "humor_70") is True


def test_ligada_pelo_plano_de_otc_mesmo_com_o_interruptor_desligado():
    """A armadilha: desligar so o `ativo` nao desliga nada."""
    assert rb.esta_ligada({"ativo": False}, "reabertura_otc") is True


def test_desligada_so_com_os_dois():
    assert rb.esta_ligada({"ativo": False}, "humor_70") is False


def test_sem_plano_de_otc_vale_o_interruptor():
    assert rb.esta_ligada({"ativo": False}, None) is False
    assert rb.esta_ligada({"ativo": True}, None) is True


def test_cfg_vazio_nao_quebra():
    assert rb.esta_ligada({}, None) is False


def test_main_e_reabertura_usam_a_MESMA_regra():
    """Se um dos dois voltar a escrever a condicao na mao, este teste cai."""
    import pathlib
    main = pathlib.Path("main.py").read_text(encoding="utf-8")
    reab = pathlib.Path("reabertura.py").read_text(encoding="utf-8")
    assert "esta_ligada(" in main and "esta_ligada(" in reab
    # a comparacao pode existir UMA vez: dentro da propria esta_ligada
    assert main.count('== "reabertura_otc"') == 0, "main.py voltou a comparar na mao"
    assert reab.count('== "reabertura_otc"') == 1, \
        "a comparacao saiu de esta_ligada ou foi duplicada"


# ------------------------------------------------- o config que o usuario vai rodar
def test_o_config_atual_desliga_mesmo():
    """Le o config.yaml de verdade: e ele que decide o que acontece ao vivo.
    (config.yaml esta no .gitignore, entao so roda se existir.)"""
    import pathlib

    import yaml

    f = pathlib.Path("config.yaml")
    if not f.exists():
        pytest.skip("sem config.yaml local")
    cfg = yaml.safe_load(f.read_text(encoding="utf-8"))
    plano_otc = (cfg.get("automacao") or {}).get("plano_inicial", {}).get("otc")
    assert rb.esta_ligada(cfg.get("reabertura") or {}, plano_otc) is False, \
        "a reabertura ainda esta ligada: ela reserva as vagas e rouba entradas do teste"
