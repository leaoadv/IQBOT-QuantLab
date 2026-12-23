"""Estratégias (famílias de hipóteses).

REGRA DE OURO: a MESMA função gera o sinal no backtest e ao vivo.
  feats = calcular_features(df, familia, extra)   # causal: linha t só usa dados até t
  sinal = gerar_sinais(feats, familia, params)     # +1 CALL, -1 PUT, 0 nada
Ao vivo usamos apenas a ÚLTIMA linha (último candle FECHADO); a entrada é feita
na abertura do candle seguinte. No backtest a entrada é o open de t+1 e a saída o
close de t+E (E = expiração em minutos).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

import indicators as ind

# ----------------------------------------------------------------------------
# Features (todas causais)
# ----------------------------------------------------------------------------

def _logret(close: pd.Series, k: int) -> pd.Series:
    return np.log(close / close.shift(k))


def _sigma1(close: pd.Series, janela: int = 1440) -> pd.Series:
    """Desvio padrão (EWM, ~1 dia) do retorno de 1 minuto."""
    r1 = np.log(close / close.shift(1))
    return np.sqrt((r1 ** 2).ewm(span=janela, adjust=False, min_periods=200).mean())


def features_base(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    s1 = _sigma1(c)
    f["sigma1"] = s1
    for k in (1, 5, 15, 60):
        f[f"z{k}"] = _logret(c, k) / (s1 * np.sqrt(k))
    a14 = ind.atr(df, 14)
    a_longo = ind.true_range(df).ewm(span=1440, adjust=False, min_periods=200).mean()
    f["vol_ratio"] = a14 / a_longo
    _, _, _, f["boll_z"] = ind.bollinger(c, 20, 2.0)
    # médias exponenciais 9/21 e o cruzamento (estratégia "tendência com médias")
    _ema_dif = ind.ema(c, 9) - ind.ema(c, 21)
    f["ema_dif"] = _ema_dif
    f["ema_dif_ant"] = _ema_dif.shift(1)
    cor = np.sign(df["close"] - df["open"])
    # tamanho da sequência atual de velas da mesma cor (com sinal)
    grupo = (cor != cor.shift(1)).cumsum()
    f["seq"] = cor * cor.groupby(grupo).cumcount().add(1)
    for i in range(5):  # cores das últimas 5 velas fechadas (c0 = a última)
        f[f"c{i}"] = cor.shift(i)
    # --- votos de reversão para a CONFLUÊNCIA (cada um: +1 CALL, -1 PUT, 0 sem opinião) ---
    o, h, l = df["open"], df["high"], df["low"]
    corpo = (c - o).abs()
    faixa = (h - l).replace(0, np.nan)
    rsi14 = ind.rsi(c, 14)
    sd20 = c.rolling(20, min_periods=20).std()
    m20 = c.rolling(20, min_periods=20).mean()
    r5 = c - c.shift(5)
    z5 = r5 / r5.rolling(300, min_periods=300).std()
    votos = {
        "v_vela": -cor,                                                        # inverter a última vela
        "v_seq3": np.where(f["seq"].abs() >= 3, -cor, 0),                      # 3+ velas da mesma cor
        "v_rsi": np.where(rsi14 < 30, 1, np.where(rsi14 > 70, -1, 0)),         # RSI 14 nos extremos
        "v_boll": np.where(c > m20 + 2 * sd20, -1, np.where(c < m20 - 2 * sd20, 1, 0)),   # fora da Bollinger
        "v_grande": np.where(corpo > 2 * corpo.rolling(20, min_periods=20).mean(), -cor, 0),  # vela grande
        "v_pavio": np.where((h - np.maximum(o, c)) / faixa > 0.6, -1,
                            np.where((np.minimum(o, c) - l) / faixa > 0.6, 1, 0)),           # pavio longo
        "v_z5": np.where(z5 > 1.5, -1, np.where(z5 < -1.5, 1, 0)),             # movimento forte de 5 min
    }
    for nome, v in votos.items():
        f[nome] = pd.Series(v, index=df.index).fillna(0).astype(float)
    vs = f[list(votos)]
    f["conf_n"] = (vs != 0).sum(axis=1)
    f["conf_soma"] = vs.sum(axis=1)
    # hora/minuto da PRÓXIMA vela (a da entrada) — conhecida antecipadamente
    prox = df.index + pd.Timedelta(minutes=1)
    f["hora_entrada"] = prox.hour
    f["min_entrada"] = prox.minute
    f["min_vela"] = df.index.minute
    return f


def features_sup_res(df: pd.DataFrame, n_pivo: int = 2, tol_atr: float = 0.25) -> pd.DataFrame:
    """features_base mais os níveis do M15 e os pavios da vela (estratégia 3).

    Fica fora de features_base de propósito: os níveis custam um laço sobre as barras
    M15, e as outras famílias não precisam deles.
    """
    f = features_base(df)
    faixa = df["high"] - df["low"]
    util = faixa.where(faixa > 0)                 # vela sem amplitude -> pavio 0, não NaN
    f["pavio_sup"] = ((df["high"] - np.maximum(df["open"], df["close"])) / util).fillna(0.0)
    f["pavio_inf"] = ((np.minimum(df["open"], df["close"]) - df["low"]) / util).fillna(0.0)
    f["vela_high"] = df["high"]
    f["vela_low"] = df["low"]
    niveis = niveis_sr(df, n_pivo=n_pivo, tol_atr=tol_atr)
    for col in ("res", "sup", "toques_res", "toques_sup", "tol"):
        f[col] = niveis[col]
    return f


def features_supertrend(df: pd.DataFrame, periodo: int = 2,
                        fator: float = 2.0) -> pd.DataFrame:
    """SuperTrend clássico, causal: a linha t só olha velas até t.

    As bandas "grudam": enquanto a tendência não vira, a banda só se aperta na
    direção do movimento, nunca afrouxa. É isso que faz o giro significar rompimento
    de verdade, e não oscilação do ATR.

    Devolve `st_dir` (+1 alta, -1 baixa), `st_giro` (a "setinha": a direção nova na
    vela em que ela mudou, 0 nas demais) e `cor` (+1 vela de alta, -1 de baixa,
    0 doji — fecha exatamente no abre).
    """
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    meio = (h + l) / 2.0
    a = ind.atr(df, periodo).to_numpy()
    n = len(df)
    sup = np.full(n, np.nan)   # banda de cima (vale na tendência de baixa)
    inf = np.full(n, np.nan)   # banda de baixo (vale na tendência de alta)
    dire = np.ones(n, dtype=np.int8)
    for t in range(n):
        if not np.isfinite(a[t]):
            continue
        cima, baixo = meio[t] + fator * a[t], meio[t] - fator * a[t]
        if t == 0 or not np.isfinite(sup[t - 1]):
            sup[t], inf[t], dire[t] = cima, baixo, 1
            continue
        sup[t] = cima if (cima < sup[t - 1] or c[t - 1] > sup[t - 1]) else sup[t - 1]
        inf[t] = baixo if (baixo > inf[t - 1] or c[t - 1] < inf[t - 1]) else inf[t - 1]
        if dire[t - 1] == 1:
            dire[t] = -1 if c[t] < inf[t] else 1
        else:
            dire[t] = 1 if c[t] > sup[t] else -1
    f = pd.DataFrame(index=df.index)
    f["st_dir"] = dire
    virou = np.zeros(n, dtype=np.int8)
    virou[1:] = np.where(dire[1:] != dire[:-1], dire[1:], 0)
    # enquanto o ATR aquece não há indicador, logo não há giro
    virou[~np.isfinite(a)] = 0
    f["st_giro"] = virou
    f["cor"] = np.sign(df["close"].to_numpy() - df["open"].to_numpy()).astype(np.int8)
    return f


def _sig_supertrend_rev(f, p):
    """Regra do vídeo: o giro do SuperTrend arma o gatilho, mas a entrada é na vela
    SEGUINTE, contra a cor dela. Doji (fecha == abre) não opera: é indecisão."""
    armado = f["st_giro"].shift(1).fillna(0).to_numpy() != 0
    cor = f["cor"].to_numpy()
    return np.where(armado, -cor, 0)


def features_dxy(df: pd.DataFrame, usd_index: pd.Series, exposicao: int) -> pd.DataFrame:
    """usd_index: log do índice do dólar (alinhado ao df). exposicao: +1 se o par
    sobe quando o dólar sobe (USDJPY), -1 se cai (EURUSD)."""
    f = features_base(df)
    u = usd_index.reindex(df.index).ffill()
    du1 = u.diff()
    su = np.sqrt((du1 ** 2).ewm(span=1440, adjust=False, min_periods=200).mean())
    for k in (1, 3, 5):
        f[f"uz{k}"] = (u - u.shift(k)) / (su * np.sqrt(k))
    f["exposicao"] = exposicao
    return f


# ----------------------------------------------------------------------------
# Regras de sinal por família
# ----------------------------------------------------------------------------

def _sig_hora(f, p):
    return np.where(f["hora_entrada"].to_numpy() == p["hora"], p["lado"], 0)


def _sig_regime(f, p):
    z = f[f"z{p['k']}"].to_numpy()
    vr = f["vol_ratio"].to_numpy()
    reg = p["regime"]
    if reg == "baixa":
        ok = vr < 0.75
    elif reg == "alta":
        ok = vr > 1.4
    elif reg == "media":
        ok = (vr >= 0.75) & (vr <= 1.4)
    else:
        ok = np.isfinite(vr)
    gat = ok & (np.abs(z) > p["z"])
    return np.where(gat, p["lado"] * np.sign(z), 0)


def _sig_choque(f, p):
    z = f["z1"].to_numpy()
    gat = np.abs(z) > p["z"]
    if p.get("programado", False):
        gat &= np.isin(f["min_vela"].to_numpy(), (0, 30))
    return np.where(gat, p["lado"] * np.sign(z), 0)


def _sig_dxy(f, p):
    uz = f[f"uz{p['k']}"].to_numpy()
    pz = f[f"z{p['k']}" if p["k"] in (1, 5) else "z5"].to_numpy()
    s = f["exposicao"].to_numpy()
    # dólar andou forte e o par ainda não acompanhou
    gat = (np.abs(uz) > p["z"]) & (np.abs(pz) < 0.5)
    return np.where(gat, p["lado"] * s * np.sign(uz), 0)


def _sig_bollinger(f, p):
    bz = f["boll_z"].to_numpy()
    gat = np.abs(bz) > p["k"]
    return np.where(gat, p["lado"] * np.sign(bz), 0)


DIAS_MEMORIA_SR = 5          # por quanto tempo um toque ainda conta para o nível


def velas_sup_res(dias_memoria: int = DIAS_MEMORIA_SR, n_pivo: int = 2) -> int:
    """Quantas velas de 1 min a família sup_res precisa RECEBER para que os níveis sejam
    os mesmos do backtest: a janela de memória mais o aquecimento do ATR(14) do M15.

    O bot ao vivo carrega `estrategia.candles_historico` velas. Se esse número for menor
    que isto, ele opera com níveis mais fracos do que os medidos no backtest."""
    return dias_memoria * 1440 + (14 + n_pivo + 1) * 15


def _juntar_pivo(clusters: list[list], preco: float, largura: float, barra: int) -> None:
    """Soma o pivô ao cluster mais próximo dentro da largura, ou abre um cluster novo.

    Cada cluster é [preços dos toques, barras dos toques]: guardados um a um, e não como
    um contador, para que um toque velho possa sair da CONTA. Se só o cluster inteiro
    envelhecesse, o número de toques dependeria de quanto histórico veio junto, e o bot
    — que carrega uma janela curta — veria níveis diferentes dos do backtest."""
    melhor, dist = None, largura
    for c in clusters:
        d = abs(float(np.median(c[0])) - preco)
        if d <= dist:
            melhor, dist = c, d
    if melhor is None:
        clusters.append([[preco], [barra]])
    else:
        melhor[0].append(preco)
        melhor[1].append(barra)


def niveis_sr(df: pd.DataFrame, n_pivo: int = 2, tol_atr: float = 0.25,
              dias_memoria: int = DIAS_MEMORIA_SR) -> pd.DataFrame:
    """Níveis de suporte e resistência do M15, de forma CAUSAL.

    Um topo é uma barra M15 cujo high supera ESTRITAMENTE as n_pivo barras de cada
    lado (fundo: espelho com o low). O pivô só é CONFIRMADO n_pivo barras depois — é
    isso que mantém a função causal. Pivôs a menos de 2 tolerâncias viram o mesmo
    nível; o nível só conta a partir de 2 toques, e sai de cena após 5 dias parado.

    Alinhado ao índice do df: res/sup (preço do nível acima/abaixo do fechamento),
    toques_res/toques_sup e tol (a tolerância em preço).
    """
    vazio = pd.DataFrame({"res": np.nan, "sup": np.nan, "toques_res": 0.0,
                          "toques_sup": 0.0, "tol": np.nan}, index=df.index)
    m15 = df.resample("15min").agg({"open": "first", "high": "max",
                                    "low": "min", "close": "last"}).dropna()
    # Só barras COMPLETAS: uma barra ainda em formação mudaria de valor com velas
    # futuras, e com ela um pivô já confirmado — seria olhar o futuro.
    if len(df):
        m15 = m15[m15.index + pd.Timedelta(minutes=14) <= df.index[-1]]
    nb = len(m15)
    if nb < 2 * n_pivo + 1:
        return vazio
    h = m15["high"].to_numpy()
    l = m15["low"].to_numpy()
    fech = m15["close"].to_numpy()
    tol = (tol_atr * ind.atr(m15, 14)).to_numpy()
    # fractal estrito, vetorizado: máximo das n_pivo barras antes e depois
    hs, ls = pd.Series(h), pd.Series(l)
    rev_h, rev_l = pd.Series(h[::-1]), pd.Series(l[::-1])
    max_antes = hs.shift(1).rolling(n_pivo).max().to_numpy()
    max_depois = rev_h.shift(1).rolling(n_pivo).max().to_numpy()[::-1]
    min_antes = ls.shift(1).rolling(n_pivo).min().to_numpy()
    min_depois = rev_l.shift(1).rolling(n_pivo).min().to_numpy()[::-1]
    topo = (h > max_antes) & (h > max_depois)
    fundo = (l < min_antes) & (l < min_depois)
    # Um fractal só vale com vizinhos CONTÍGUOS no tempo: comparar a última barra antes
    # de um fim de semana com a primeira depois inventa um topo que o preço não fez —
    # ele apenas pulou a emenda. Exige as 2*n_pivo diferenças ao redor do centro iguais
    # a 15 min (a janela termina em j+n_pivo, daí o shift).
    tempos_np = m15.index.to_numpy()
    passo15 = np.timedelta64(15, "m")
    contiguo = np.diff(tempos_np, prepend=tempos_np[:1]) == passo15
    cont = (pd.Series(contiguo).rolling(2 * n_pivo).min().shift(-n_pivo)
            .fillna(0).astype(bool).to_numpy())
    topo &= cont
    fundo &= cont
    res_a = np.full(nb, np.nan)
    sup_a = np.full(nb, np.nan)
    tr_a = np.zeros(nb)
    ts_a = np.zeros(nb)
    cl_r: list[list] = []
    cl_s: list[list] = []
    tempos = m15.index
    for t in range(nb):
        j = t - n_pivo                      # o pivô do centro j fica confirmado agora
        if j >= 0 and np.isfinite(tol[t]):
            if topo[j]:
                _juntar_pivo(cl_r, h[j], 2 * tol[t], t)
            if fundo[j]:
                _juntar_pivo(cl_s, l[j], 2 * tol[t], t)
        corte = tempos[t] - pd.Timedelta(days=dias_memoria)
        for cl in (cl_r, cl_s):
            for c in cl:
                while c[1] and tempos[c[1][0]] < corte:   # toques em ordem: sai o mais velho
                    c[0].pop(0)
                    c[1].pop(0)
            cl[:] = [c for c in cl if c[1]]               # cluster sem toque vivo some
        # o nível é a MEDIANA dos toques vivos: um toque fora da linha não arrasta o nível
        acima = [(float(np.median(c[0])), len(c[1])) for c in cl_r]
        acima = [x for x in acima if x[1] >= 2 and x[0] > fech[t]]
        abaixo = [(float(np.median(c[0])), len(c[1])) for c in cl_s]
        abaixo = [x for x in abaixo if x[1] >= 2 and x[0] < fech[t]]
        if acima:
            res_a[t], tr_a[t] = min(acima, key=lambda x: x[0] - fech[t])
        if abaixo:
            sup_a[t], ts_a[t] = min(abaixo, key=lambda x: fech[t] - x[0])
    saida = pd.DataFrame({"res": res_a, "sup": sup_a, "toques_res": tr_a,
                          "toques_sup": ts_a, "tol": tol}, index=tempos)
    # A barra rotulada T só é conhecida a partir de T+15min: o deslocamento impede
    # que a vela em formação use um nível que ainda não existia.
    saida.index = saida.index + pd.Timedelta(minutes=15)
    return saida.reindex(df.index, method="ffill").fillna(
        {"toques_res": 0.0, "toques_sup": 0.0})


def _sig_sup_res(f, p):
    """Entra a favor da rejeição: a vela encosta num nível do M15 com 2 ou mais toques
    e fecha com pavio longo contra ele. Resistência rejeitada -> PUT; suporte -> CALL."""
    min_toques = int(p.get("min_toques", 2))
    limite = float(p.get("pavio", 0.6))
    res, sup = f["res"].to_numpy(), f["sup"].to_numpy()
    tol = np.nan_to_num(f["tol"].to_numpy(), nan=0.0)
    hi, lo = f["vela_high"].to_numpy(), f["vela_low"].to_numpy()
    toca_res = np.isfinite(res) & (lo <= res + tol) & (hi >= res - tol)
    toca_sup = np.isfinite(sup) & (hi >= sup - tol) & (lo <= sup + tol)
    put = toca_res & (f["toques_res"].to_numpy() >= min_toques) & (f["pavio_sup"].to_numpy() > limite)
    call = toca_sup & (f["toques_sup"].to_numpy() >= min_toques) & (f["pavio_inf"].to_numpy() > limite)
    return np.where(put, -1, np.where(call, 1, 0))


def _sig_rsi_boll(f, p):
    """Reversão: só entra quando a Bollinger e o RSI apontam para o MESMO lado —
    fechou abaixo da banda inferior com RSI < 30 (CALL), ou acima da superior com
    RSI > 70 (PUT). Reusa os votos v_boll e v_rsi de features_base."""
    b = f["v_boll"].to_numpy()
    r = f["v_rsi"].to_numpy()
    return np.where((b != 0) & (r == b), b, 0)


def _sig_ema_cross(f, p):
    """Cruzamento das médias 9/21: CALL quando a rápida cruza para cima, PUT para baixo."""
    d = f["ema_dif"].to_numpy()
    a = f["ema_dif_ant"].to_numpy()
    # NaN em qualquer comparação dá False, então o aquecimento das médias não sinaliza
    return np.where((d > 0) & (a <= 0), 1, np.where((d < 0) & (a >= 0), -1, 0))


def _sig_seq(f, p):
    s = f["seq"].to_numpy()
    gat = np.abs(s) >= p["n"]
    return np.where(gat, p["lado"] * np.sign(s), 0)


# Táticas de "quadrante" (populares em OTC). Posição na vela = minuto % 5 (0..4).
# Todas com expiração de 1 minuto. 't' = última vela fechada; a entrada é na vela seguinte.
TATICAS = {
    #  nome          : (posição da vela de ENTRADA, função das cores c0..c4 -> direção)
    "mhi1_minoria":  (0, lambda c: -np.sign(c[0] + c[1] + c[2])),  # 3 últimas do quadrante -> minoria
    "mhi1_maioria":  (0, lambda c: np.sign(c[0] + c[1] + c[2])),
    "mhi2_minoria":  (1, lambda c: -np.sign(c[1] + c[2] + c[3])),  # mesma análise, entra na 2ª vela
    "mhi3_minoria":  (2, lambda c: -np.sign(c[2] + c[3] + c[4])),  # entra na 3ª vela
    "milhao_maioria": (0, lambda c: np.sign(c[0] + c[1] + c[2] + c[3] + c[4])),  # 5 velas do quadrante
    "milhao_minoria": (0, lambda c: -np.sign(c[0] + c[1] + c[2] + c[3] + c[4])),
    "padrao23":      (1, lambda c: np.sign(c[0])),   # vela 2 = cor da vela 1
    "tres_mosqueteiros": (3, lambda c: np.sign(c[0])),  # vela 4 = cor da vela 3
    "torres_gemeas": (3, lambda c: np.sign(c[2])),   # vela 4 = cor da vela 1
}


def _sig_quadrante(f, p):
    pos, regra = TATICAS[p["tatica"]]
    c = [f[f"c{i}"].to_numpy() for i in range(5)]
    d = regra(c)
    return np.where(f["min_entrada"].to_numpy() % 5 == pos, d, 0)


def _sig_confluencia(f, p):
    """Entra só quando pelo menos n dos 7 sinais de reversão concordam e nenhum discorda."""
    n_ativos = f["conf_n"].to_numpy()
    soma = f["conf_soma"].to_numpy()
    gat = (n_ativos >= p["n"]) & (np.abs(soma) == n_ativos)
    return np.where(gat, np.sign(soma), 0)


def decidir_humor(pct_call: float | None, limite: float) -> int:
    """'Contra a multidão': se >= limite dos traders estão em CALL -> PUT (-1);
    se >= limite estão em PUT (CALL <= 1-limite) -> CALL (+1)."""
    if pct_call is None or not np.isfinite(pct_call):
        return 0
    if pct_call >= limite:
        return -1
    if pct_call <= 1 - limite:
        return 1
    return 0


def _sig_humor(f, p):  # sem histórico de humor: não dá para gerar sinais em backtest
    return np.zeros(len(f), dtype=int)


@dataclass
class Familia:
    nome: str
    descricao: str
    regra: Callable
    grade: dict = field(default_factory=dict)  # parâmetros (sem 'lado' e 'exp')
    precisa_dxy: bool = False
    precisa_sr: bool = False                   # usa os níveis do M15 (features_sup_res)
    precisa_st: bool = False                   # usa o SuperTrend (features_supertrend)
    velas_minimas: int = 300                   # velas de 1 min que a decisão AO VIVO exige

    def combinacoes(self):
        chaves = list(self.grade)
        for vals in itertools.product(*[self.grade[k] for k in chaves]):
            yield dict(zip(chaves, vals))


FAMILIAS: dict[str, Familia] = {
    "hora": Familia("hora", "Direção fixa por hora do dia (sessões), escolhida no treino",
                    _sig_hora, {"hora": list(range(24))}),
    "regime": Familia("regime", "Momentum/reversão após movimento forte, por regime de volatilidade",
                      _sig_regime, {"k": [5, 15, 60], "z": [1.5, 2.5, 3.5],
                                    "regime": ["baixa", "media", "alta", "todas"]}),
    "choque": Familia("choque", "Deriva/reversão após candle de choque (proxy de notícia; :00/:30)",
                      _sig_choque, {"z": [4.0, 6.0], "programado": [True, False]}),
    "dxy": Familia("dxy", "Índice do dólar sintético lidera o par (par atrasado alcança)",
                   _sig_dxy, {"k": [1, 3, 5], "z": [1.5, 2.5]}, precisa_dxy=True),
    "bollinger": Familia("bollinger", "Reversão em Bollinger (controle: já falhou na IQ)",
                         _sig_bollinger, {"k": [2.0, 2.5, 3.0]}),
    "sequencia": Familia("sequencia", "N velas da mesma cor seguidas",
                         _sig_seq, {"n": [3, 4, 5, 6]}),
    "ema_cross": Familia("ema_cross", "Cruzamento das médias exponenciais 9/21 (tendência)",
                         _sig_ema_cross, {}),
    "rsi_boll": Familia("rsi_boll", "Reversão: fecha fora da Bollinger com RSI 14 em extremo (30/70)",
                        _sig_rsi_boll, {}),
    "sup_res": Familia("sup_res", "Suporte/resistência do M15: rejeição com pavio longo no nível",
                       _sig_sup_res, {}, precisa_sr=True, velas_minimas=velas_sup_res()),
    "supertrend_rev": Familia("supertrend_rev",
                              "Vídeo: giro do SuperTrend(2,2), espera a vela seguinte e entra contra a cor dela",
                              _sig_supertrend_rev,
                              {"periodo": [2], "fator": [2.0]}, precisa_st=True,
                              velas_minimas=60),
    "humor": Familia("humor", "Contra a multidão: opera contra a maioria dos traders (humor da IQ) — só ao vivo",
                     _sig_humor, {"limite": [0.6, 0.7, 0.8]}),
    "confluencia": Familia("confluencia", "Confluência: n ou mais sinais de reversão concordando (RSI, Bollinger, "
                           "vela, sequência, vela grande, pavio, movimento de 5 min)",
                           _sig_confluencia, {"n": [3, 4, 5]}),
    "quadrante": Familia("quadrante", "Táticas de quadrante de 5 min (MHI, Milhão, Padrão 23...) - exp 1 min",
                         _sig_quadrante, {"tatica": list(TATICAS)}),
}


def calcular_features(df: pd.DataFrame, familia: str, usd_index: pd.Series | None = None,
                      exposicao: int = 0, params: dict | None = None) -> pd.DataFrame:
    """`params` são os da estratégia: as famílias cujas FEATURES dependem de parâmetro
    (hoje só sup_res, com n_pivo e tol_atr) precisam deles aqui, senão o catálogo
    anunciaria uma parametrização que nunca foi calculada."""
    if FAMILIAS[familia].precisa_dxy:
        if usd_index is None:
            raise ValueError("família dxy precisa do índice do dólar")
        return features_dxy(df, usd_index, exposicao)
    if FAMILIAS[familia].precisa_sr:
        p = params or {}
        return features_sup_res(df, n_pivo=int(p.get("n_pivo", 2)),
                                tol_atr=float(p.get("tol_atr", 0.25)))
    if FAMILIAS[familia].precisa_st:
        p = params or {}
        return features_supertrend(df, periodo=int(p.get("periodo", 2)),
                                   fator=float(p.get("fator", 2.0)))
    return features_base(df)


def gerar_sinais(feats: pd.DataFrame, familia: str, params: dict) -> np.ndarray:
    s = FAMILIAS[familia].regra(feats, params)
    s = np.nan_to_num(np.asarray(s, dtype=float), nan=0.0).astype(np.int8)
    return s


def decidir_agora(df_fechados: pd.DataFrame, familia: str, params: dict,
                  usd_index: pd.Series | None = None, exposicao: int = 0) -> int:
    """Usada AO VIVO: decisão para a vela que vai abrir agora (+1/-1/0).

    Com menos velas do que a família exige, a resposta é 0: operar com um histórico
    curto demais produziria sinais diferentes dos medidos no backtest (os níveis do M15
    precisam de dias), e operar uma versão degradada do que foi validado é pior do que
    não operar. Suba `estrategia.candles_historico` para habilitar essas famílias.

    NÃO filtra por minuto do relógio. Até 23/12/2026 havia aqui um `if exp >= 15` que
    só deixava entrar quando o minuto seguinte fosse múltiplo de 15 — a regra ANTIGA,
    de quando se supunha vencimento fixo em 15 minutos. O `backtest.simular` passou a
    modelar o vencimento real (cai no próximo quarto de hora que falte mais de 5 min)
    e deixou essa regra só no modo `vencimento="fixo"`; aqui ela ficou valendo sempre.
    O efeito medido: das 7.402 entradas que sustentam o acerto de 53,0% da rsi_boll_m15,
    o robô ao vivo só tomava as 336 que caíam no quarto de hora — ~1 operação por dia
    por par, uns 30 meses para concluir qualquer coisa, contra ~40 dias. E o backtest
    do subconjunto não mostrou vantagem alguma nele (55,1% com IC de 49,7 a 60,3).
    Quem quiser comparar com resultados antigos usa `vencimento="fixo"` no backtest,
    não uma trava aqui: as duas pontas têm de gerar o MESMO sinal.
    """
    if len(df_fechados) < FAMILIAS[familia].velas_minimas:
        return 0
    f = calcular_features(df_fechados, familia, usd_index, exposicao, params)
    s = gerar_sinais(f.iloc[-1:], familia, params)
    return int(s[-1])


# Exposição de cada par ao dólar (para o índice sintético)
EXPOSICAO_USD = {"EURUSD": -1, "GBPUSD": -1, "AUDUSD": -1, "NZDUSD": -1,
                 "USDJPY": 1, "USDCAD": 1, "USDCHF": 1}


def indice_usd(closes: dict[str, pd.Series], excluir: str | None = None) -> pd.Series:
    """Log do índice do dólar: média de exposicao*log(preço) dos pares disponíveis."""
    partes = []
    for par, s in closes.items():
        base = par.replace("-op", "").replace("-OTC", "").upper()
        if base == (excluir or "").upper() or base not in EXPOSICAO_USD:
            continue
        partes.append(EXPOSICAO_USD[base] * np.log(s))
    if not partes:
        raise ValueError("nenhum par para montar o índice do dólar")
    return pd.concat(partes, axis=1).ffill().mean(axis=1)
