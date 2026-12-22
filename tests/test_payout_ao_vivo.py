"""O payout que o robo compara e grava tem de ser o do livro em que a ordem cai.

ativos_abertos() le so o turbo. Uma estrategia de 15 min opera no binary, onde o
preco e outro: em EURUSD medimos 84% no turbo e 90% no binary. Usar o numero
errado aqui faz duas coisas ruins, as duas silenciosas:
  1. barra um ativo que estava bom (exigir 90% rejeita o EURUSD pelos 84% do turbo);
  2. grava no banco um equilibrio falso, e a analise do teste ao vivo mede a si
     mesma com a regua errada.
"""
import copy
import sys
import types

import pytest

import configuracao
import connection as con
import main as m
from database import BancoDados
from fake_broker import CorretoraFalsa, RelogioFalso

QUINTA_12H = 1760000000


# ------------------------------------------------- cache do payout nao pode envelhecer
class _ApiContadora:
    def __init__(self):
        self.socket_option_closed = {}


class IQContadora:
    """Conta quantas vezes a lib foi consultada e muda o payout na 2a leitura."""
    def __init__(self, email, senha):
        self.api = _ApiContadora()
        self.modo = None
        self.chamadas = 0

    def connect(self):
        return True, None

    def change_balance(self, mo):
        self.modo = mo

    def get_balance_mode(self):
        return self.modo

    def check_connect(self):
        return True

    def get_all_init_v2(self):
        self.chamadas += 1
        com = 10 if self.chamadas == 1 else 13      # 90% e depois 87%
        return {"binary": {"actives": {"76": {
            "name": "front.EURUSD-op", "enabled": True, "is_suspended": False,
            "option": {"profit": {"commission": com}}}}}}


@pytest.fixture
def corretora(monkeypatch):
    mod = types.ModuleType("iqoptionapi.stable_api")
    mod.IQ_Option = IQContadora
    monkeypatch.setitem(sys.modules, "iqoptionapi.stable_api", mod)
    c = con.CorretoraIQ(email="x@y.z", senha="nao-usada", timeout=5)
    c.conectar("PRACTICE")
    return c


def test_nao_consulta_a_lib_a_cada_ativo(corretora):
    """Senao seria uma ida a rede por sinal."""
    for _ in range(5):
        corretora.payout_em("EURUSD-op", 15)
    assert corretora.api.chamadas == 1


def test_releitura_quando_o_cache_envelhece(corretora):
    """O payout muda ao longo do dia (medimos USDCHF indo de 70% a 80% numa tarde).
    Cache eterno deixaria o robo entrar a 87% achando que sao 90%."""
    assert corretora.payout_em("EURUSD-op", 15) == 0.90
    assert corretora.payout_em("EURUSD-op", 15, max_idade=0) == 0.87
    assert corretora.api.chamadas == 2


# ------------------------------------------------- a corretora falsa ganha os dois livros
def test_corretora_falsa_separa_os_livros():
    rel = RelogioFalso(QUINTA_12H)
    c = CorretoraFalsa(rel, ativos={"EURUSD-op": 1.1},
                       payouts_mercado={"EURUSD-op": {"turbo": 0.84, "binary": 0.90}})
    assert c.payout_em("EURUSD-op", 5) == 0.84
    assert c.payout_em("EURUSD-op", 15) == 0.90


def test_corretora_falsa_sem_os_livros_mantem_o_payout_unico():
    rel = RelogioFalso(QUINTA_12H)
    c = CorretoraFalsa(rel, ativos={"EURUSD-op": 1.1}, payout=0.87)
    assert c.payout_em("EURUSD-op", 5) == 0.87
    assert c.payout_em("EURUSD-op", 15) == 0.87


# ------------------------------------------------- o portao do robo
def _cfg(minimo: float):
    cfg = copy.deepcopy(configuracao.PADRAO)
    cfg["ativos"]["lista"] = ["EURUSD-op"]
    cfg["ativos"]["payout_minimo"] = minimo
    cfg["monitor"]["ativo"] = False
    cfg["risco"].update(max_operacoes_hora=1000, max_operacoes_dia=10**5,
                        stop_diario_pct=100, orcamento_teste=10**9,
                        max_perdas_seguidas=10**6)
    return configuracao.validar(cfg)


def _bot(tmp_path, cfg):
    rel = RelogioFalso(QUINTA_12H)
    corr = CorretoraFalsa(rel, ativos={"EURUSD-op": 1.1},
                          payouts_mercado={"EURUSD-op": {"turbo": 0.84, "binary": 0.90}})
    corr.relogio = rel
    est = m.carregar_estrategia(cfg, tmp_path)
    return m.Bot(cfg, corr, rel, BancoDados(tmp_path / "t.db"), "SIM", est, pasta_stop=tmp_path)


def test_o_bot_pega_o_payout_do_livro_da_expiracao(tmp_path):
    b = _bot(tmp_path, _cfg(0.75))
    assert b._payout("EURUSD-op", 5) == 0.84
    assert b._payout("EURUSD-op", 15) == 0.90


def test_exigir_90_nao_barra_o_eurusd_de_15_minutos(tmp_path):
    """O caso que motivou tudo: 90% existe no binary, onde a ordem de 15 min cai."""
    b = _bot(tmp_path, _cfg(0.90))
    assert b._payout("EURUSD-op", 15) >= 0.90


def test_exigir_90_barra_o_mesmo_ativo_em_5_minutos(tmp_path):
    """No turbo ele paga 84%: exigir 90% TEM de barrar."""
    b = _bot(tmp_path, _cfg(0.90))
    assert b._payout("EURUSD-op", 5) < 0.90


def test_mercado_fechado_naquele_livro_da_zero(tmp_path):
    """Se o binary esta fechado, ordem de 15 min nao entra -- e zero reprova no filtro."""
    cfg = _cfg(0.75)
    rel = RelogioFalso(QUINTA_12H)
    corr = CorretoraFalsa(rel, ativos={"EURUSD-op": 1.1},
                          payouts_mercado={"EURUSD-op": {"turbo": 0.84}})
    corr.relogio = rel
    est = m.carregar_estrategia(cfg, tmp_path)
    b = m.Bot(cfg, corr, rel, BancoDados(tmp_path / "t.db"), "SIM", est, pasta_stop=tmp_path)
    assert b._payout("EURUSD-op", 15) == 0.0
    assert b._payout("EURUSD-op", 5) == 0.84


def test_corretora_sem_o_metodo_nao_derruba_o_bot(tmp_path, monkeypatch):
    """Corretora antiga (so com payout()) tem de continuar funcionando.

    monkeypatch e nao `del`: apagar do tipo vazaria para os outros testes."""
    cfg = _cfg(0.75)
    rel = RelogioFalso(QUINTA_12H)
    corr = CorretoraFalsa(rel, ativos={"EURUSD-op": 1.1}, payout=0.87)
    monkeypatch.delattr(type(corr), "payout_em", raising=False)
    est = m.carregar_estrategia(cfg, tmp_path)
    b = m.Bot(cfg, corr, rel, BancoDados(tmp_path / "t.db"), "SIM", est, pasta_stop=tmp_path)
    assert b._payout("EURUSD-op", 15, padrao=0.87) == 0.87


# ------------------------------------------------- a LIGACAO: o numero chega ao portao?
class _Plano:
    """O minimo que _passo_velas le de um plano."""
    def __init__(self, estrategia, pares):
        self.estrategia = estrategia
        self.pares = pares
        self.por_par = {}
        self.status = "em teste"
        self.mercado = "op"
        self.pode = True
        self.motivo = ""


def _bot_e_plano(tmp_path, minimo, chave):
    import catalogo
    cfg = _cfg(minimo)
    b = _bot(tmp_path, cfg)
    e = catalogo.POR_CHAVE[chave]
    # pl.pares traz o payout do TURBO (84%), que e o que ativos_abertos() devolve
    return b, _Plano(e, {"EURUSD-op": 0.84})


def _payout_visto(b, pl, monkeypatch):
    """Roda _passo_velas e devolve o payout que chegou em _pode_entrar."""
    visto = {}

    def espiao(ativo, lado, payout, exp, eid, agora):
        visto["payout"] = payout
        visto["exp"] = exp
        return False                       # barra, para nao tentar comprar

    monkeypatch.setattr(b, "_pode_entrar", espiao)
    monkeypatch.setattr(b.cache, "fresco", lambda *a, **k: True)
    import strategy as st
    monkeypatch.setattr(st, "decidir_agora", lambda *a, **k: 1)    # forca um sinal CALL
    b._passo_velas(b.rel.agora_dt(), b.rel.agora(), pl)
    return visto


def test_a_ligacao_entrega_o_payout_do_binary_na_estrategia_de_15(tmp_path, monkeypatch):
    b, pl = _bot_e_plano(tmp_path, 0.90, "rsi_boll_m15")
    visto = _payout_visto(b, pl, monkeypatch)
    assert visto["exp"] == 15
    assert visto["payout"] == 0.90, "chegou o payout do turbo: a ligacao nao pegou"


def test_a_ligacao_entrega_o_payout_do_turbo_na_estrategia_de_5(tmp_path, monkeypatch):
    b, pl = _bot_e_plano(tmp_path, 0.90, "rsi_boll_m5")
    visto = _payout_visto(b, pl, monkeypatch)
    assert visto["exp"] == 5
    assert visto["payout"] == 0.84
