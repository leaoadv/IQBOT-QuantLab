"""O payout NAO e um numero so por ativo: depende do mercado em que a ordem cai.

A lib manda expiracao de 1 a 5 min para o turbo e de 15 min em diante para o
binary (ws/chanels/buyv3.py: `if idx < 5: option = 3  # turbo`). Sao dois
livros de precos diferentes, entao o ponto de equilibrio de uma estrategia m15
nao e o mesmo de uma m5 no mesmo ativo.
"""
import sys
import types

import pytest

import connection as con


# --------------------------------------------------- qual mercado recebe a ordem
@pytest.mark.parametrize("exp", [1, 2, 3, 4, 5])
def test_ate_cinco_minutos_e_turbo(exp):
    assert con.mercado_da_expiracao(exp) == "turbo"


@pytest.mark.parametrize("exp", [15, 30, 45, 60])
def test_quinze_minutos_ou_mais_e_binary(exp):
    assert con.mercado_da_expiracao(exp) == "binary"


def test_expiracao_invalida_recusada():
    with pytest.raises(ValueError):
        con.mercado_da_expiracao(0)


@pytest.mark.parametrize("exp", [1, 3, 5, 15, 30])
def test_concorda_com_a_propria_lib(exp):
    """Prova contra a fonte: nao contra a minha leitura dela.

    buyv3 decide pelo indice que expiration.get_expiration_time devolve."""
    import time

    from iqoptionapi.expiration import get_expiration_time

    _, idx = get_expiration_time(int(time.time()), exp)
    esperado = "turbo" if idx < 5 else "binary"
    assert con.mercado_da_expiracao(exp) == esperado


# --------------------------------------------------- leitura dos dois livros
DADOS = {
    "turbo": {"actives": {
        "76": {"name": "front.EURUSD-op", "enabled": True, "is_suspended": False,
               "option": {"profit": {"commission": 13}}},
        "77": {"name": "front.GBPUSD-op", "enabled": True, "is_suspended": True,
               "option": {"profit": {"commission": 15}}},
    }},
    "binary": {"actives": {
        "76": {"name": "front.EURUSD-op", "enabled": True, "is_suspended": False,
               "option": {"profit": {"commission": 25}}},
        "99": {"name": "front.USDJPY-op", "enabled": False, "is_suspended": False,
               "option": {"profit": {"commission": 20}}},
    }},
}


def test_le_os_dois_mercados_do_mesmo_ativo():
    p = con.payouts_por_mercado(DADOS)
    assert p["EURUSD-op"] == {"turbo": 0.87, "binary": 0.75}


def test_fechado_nao_entra():
    p = con.payouts_por_mercado(DADOS)
    assert "turbo" not in p.get("GBPUSD-op", {})      # suspenso
    assert "binary" not in p.get("USDJPY-op", {})     # desabilitado


def test_ativo_so_no_turbo_nao_ganha_binary_inventado():
    p = con.payouts_por_mercado({"turbo": DADOS["turbo"]})
    assert p["EURUSD-op"] == {"turbo": 0.87}


def test_payload_vazio_nao_quebra():
    assert con.payouts_por_mercado({}) == {}


def test_comissao_estranha_e_ignorada_sem_derrubar_o_resto():
    dados = {"turbo": {"actives": {
        "76": {"name": "front.EURUSD-op", "enabled": True, "is_suspended": False,
               "option": {"profit": {"commission": 13}}},
        "78": {"name": "front.XXX-op", "enabled": True, "is_suspended": False,
               "option": {"profit": {}}},
    }}}
    p = con.payouts_por_mercado(dados)
    assert p["EURUSD-op"]["turbo"] == 0.87
    assert "XXX-op" not in p


# --------------------------------------------------- pela conexao (api falsa)
class _ApiFalsa:
    def __init__(self):
        self.socket_option_closed = {}


class IQFalso:
    def __init__(self, email, senha):
        self.api = _ApiFalsa()
        self.modo = None

    def connect(self):
        return True, None

    def change_balance(self, m):
        self.modo = m

    def get_balance_mode(self):
        return self.modo

    def check_connect(self):
        return True

    def get_all_init_v2(self):
        return DADOS


@pytest.fixture
def corretora(monkeypatch):
    mod = types.ModuleType("iqoptionapi.stable_api")
    mod.IQ_Option = IQFalso
    monkeypatch.setitem(sys.modules, "iqoptionapi.stable_api", mod)
    c = con.CorretoraIQ(email="x@y.z", senha="nao-usada", timeout=5)
    c.conectar("PRACTICE")
    return c


def test_conexao_devolve_os_dois_livros(corretora):
    p = corretora.payouts_por_expiracao()
    assert p["EURUSD-op"]["turbo"] == 0.87
    assert p["EURUSD-op"]["binary"] == 0.75


def test_payout_de_uma_expiracao_usa_o_livro_certo(corretora):
    assert corretora.payout_em("EURUSD-op", 5) == 0.87
    assert corretora.payout_em("EURUSD-op", 15) == 0.75


def test_payout_de_mercado_fechado_e_zero(corretora):
    assert corretora.payout_em("GBPUSD-op", 5) == 0.0
