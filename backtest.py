"""Backtest de opções binárias sem olhar o futuro.

Regras:
- sinal decidido no FECHAMENTO da vela t;
- entrada no OPEN da vela t+1; vencimento no CLOSE da vela t+E;
- CALL ganha se saída > entrada; PUT ganha se saída < entrada; igual = empate (devolve);
- sem sobreposição: só uma operação aberta por vez (por ativo);
- operações que atravessam buracos nos dados (fim de semana) são descartadas;
- expiração > 5 min (mercado binary): a opção NÃO segura o prazo pedido — vence no
  próximo quarto de hora, então o tempo em mercado varia de 8 a 22 minutos
  (ver minutos_ate_vencer). vencimento="fixo" volta à regra antiga, que exigia
  entrada em múltiplo de 15 para o prazo ser sempre exato.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import strategy as st


def minutos_ate_vencer(minuto: int) -> int:
    """Quantos minutos uma opção de 15 min aberta NESTE minuto fica em mercado.

    Copia a regra de iqoptionapi/expiration.py: candidatos são os quartos de hora
    que faltam MAIS de 5 minutos, e vence o mais próximo de 15. Resultado: de 8 a
    22 minutos, nunca exatamente 15 (salvo entrando no próprio quarto de hora).

    Só depende do minuto dentro da hora, e por isso não muda com o fuso: todo fuso
    usado aqui tem deslocamento de hora ou meia hora, e 30 % 15 == 0."""
    r = int(minuto) % 15
    primeiro = 15 - r if 15 - r > 5 else 30 - r      # o quarto mais próximo que vale
    # entre ele e o seguinte (15 min depois), vence o mais perto de 15 minutos
    return primeiro if abs(primeiro - 15) <= primeiro else primeiro + 15


# tabela pronta para usar vetorizado (índice = minuto % 15)
_PRAZO = np.array([minutos_ate_vencer(r) for r in range(15)], dtype=np.int64)
PRAZO_MAXIMO = int(_PRAZO.max())


def simular(df: pd.DataFrame, sinais: np.ndarray, exp: int,
            permitir_sobreposicao: bool = False,
            vencimento: str = "quarto") -> pd.DataFrame:
    n = len(df)
    sinais = np.asarray(sinais)
    se_quarto = exp > 5 and vencimento == "quarto"    # mercado binary, prazo variável
    limite = PRAZO_MAXIMO if se_quarto else exp
    if n < limite + 2:
        return _vazio()
    o = df["open"].to_numpy()
    c = df["close"].to_numpy()
    t_ns = pd.DatetimeIndex(df.index).as_unit("ns").asi8  # nanossegundos
    passo = 60 * 10**9
    cand = np.flatnonzero(sinais[: n - limite - 1] != 0) if n - limite - 1 > 0 else np.array([], int)
    if len(cand) == 0:
        return _vazio()
    # prazo de cada operação: fixo no turbo, pelo quarto de hora no binary.
    # o minuto que conta é o da ENTRADA (cand+1), não o do sinal.
    if se_quarto:
        minuto_entrada = ((t_ns[cand] // passo) + 1) % 60
        prazo = _PRAZO[minuto_entrada % 15]
    else:
        prazo = np.full(len(cand), exp, dtype=np.int64)
    # contiguidade: a vela do vencimento tem que estar exatamente `prazo` minutos depois
    ok = (t_ns[cand + prazo] - t_ns[cand]) == prazo * passo
    if not se_quarto and exp >= 15:                   # regra antiga, em vencimento="fixo"
        prox_min = ((t_ns[cand] // passo) + 1) % 15
        ok &= prox_min == 0
    cand, prazo = cand[ok], prazo[ok]
    if len(cand) == 0:
        return _vazio()
    if not permitir_sobreposicao:
        fica = np.zeros(len(cand), bool)
        livre = -1
        for i, (t, p_) in enumerate(zip(cand.tolist(), prazo.tolist())):
            if t >= livre:
                fica[i] = True
                livre = t + p_
        cand, prazo = cand[fica], prazo[fica]
        if len(cand) == 0:
            return _vazio()
    d = sinais[cand].astype(int)
    ent = o[cand + 1]
    sai = c[cand + prazo]
    mov = np.sign(sai - ent)
    empate = mov == 0
    win = (mov == d) & ~empate
    tempo = df.index[cand + 1]
    return pd.DataFrame({
        "t": cand, "entrada_hora": tempo, "saida_hora": df.index[cand + prazo],
        "dir": d, "entrada": ent, "saida": sai,
        "win": win.astype(int), "empate": empate.astype(int),
        "dia": tempo.normalize(),
    })


def _vazio() -> pd.DataFrame:
    return pd.DataFrame(columns=["t", "entrada_hora", "saida_hora", "dir", "entrada", "saida",
                                 "win", "empate", "dia"])


def rodar(df: pd.DataFrame, familia: str, params: dict, usd_index=None,
          exposicao: int = 0, feats: pd.DataFrame | None = None) -> pd.DataFrame:
    if feats is None:
        feats = st.calcular_features(df, familia, usd_index, exposicao, params)
    s = st.gerar_sinais(feats, familia, params)
    return simular(df, s, int(params.get("exp", 1)))


def sem_empates(trades: pd.DataFrame) -> pd.DataFrame:
    return trades[trades["empate"] == 0]
