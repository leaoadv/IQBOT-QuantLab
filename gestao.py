"""Gestão de risco aplicada aos trades do backtest: sem gale e com até N gales.

Reproduz o que `risk.py` faz AO VIVO, para que a comparação entre as duas gestões
saia da mesma simulação:
  - o gale NÃO força entrada na vela seguinte à perda; ele só multiplica o valor
    da PRÓXIMA entrada que aparecer (risk.valor_entrada + risk.registrar_resultado);
  - depois de uma vitória o nível volta a 0; um empate mantém o nível onde está;
  - `max_entrada` corta o valor (é a trava que hoje anula o gale no config.yaml).
"""
from __future__ import annotations

import heapq

import pandas as pd

# wilson e breakeven vivem em stats.py: duas versões com o mesmo nome e contratos
# diferentes seriam uma armadilha.
import stats
from stats import breakeven, wilson  # noqa: F401  (reexportado de propósito)


def aplicar_gestao(trades: pd.DataFrame, payout: float, base: float = 3.0,
                   fator: float = 2.2, max_gales: int = 0,
                   max_entrada: float | None = None) -> pd.DataFrame:
    """Devolve cópia dos trades, em ordem de entrada, com nivel_gale/valor/lucro/acumulado.

    O nível do gale só muda quando o resultado CHEGA (coluna `saida_hora`), como ao vivo:
    `risk.registrar_resultado` roda na liquidação, e `risk.valor_entrada` lê o nível na
    entrada. Com entradas sobrepostas, duas perdas abertas ao mesmo tempo NÃO viram
    escada — a segunda saiu antes de a primeira ser liquidada.
    """
    r = trades.sort_values("entrada_hora").copy() if len(trades) else trades.copy()
    niveis: list[int] = []
    valores: list[float] = []
    lucros: list[float] = []
    nivel = 0
    entradas = list(r["entrada_hora"]) if len(r) else []
    saidas = list(r["saida_hora"]) if (len(r) and "saida_hora" in r.columns) else entradas
    pendentes: list[tuple] = []          # (saida_hora, win, empate) ainda não liquidados
    for i, (win, empate) in enumerate(zip(r.get("win", []), r.get("empate", []))):
        while pendentes and pendentes[0][0] <= entradas[i]:
            _, w, e = heapq.heappop(pendentes)
            if e:
                pass                                  # empate devolve a entrada: nível intacto
            elif w:
                nivel = 0
            else:
                nivel = nivel + 1 if nivel < int(max_gales) else 0
        valor = base * fator ** nivel
        if max_entrada is not None:
            valor = min(valor, float(max_entrada))
        valor = round(valor, 2)
        niveis.append(nivel)
        valores.append(valor)
        if empate:
            lucros.append(0.0)
        elif win:
            lucros.append(round(valor * payout, 10))
        else:
            lucros.append(-valor)
        heapq.heappush(pendentes, (saidas[i], int(win), int(empate)))
    r["nivel_gale"] = niveis
    r["valor"] = valores
    r["lucro"] = lucros
    r["acumulado"] = r["lucro"].cumsum() if len(r) else []
    return r


def _pior_sequencia(trades: pd.DataFrame) -> int:
    """Maior sequência de perdas em ordem de entrada. Empate não conta nem interrompe
    (igual a risk._sequencia_por_entrada, que só olha 'loose' e 'win')."""
    maior = atual = 0
    for win, empate in zip(trades.get("win", []), trades.get("empate", [])):
        if empate:
            continue
        if win:
            atual = 0
        else:
            atual += 1
            maior = max(maior, atual)
    return maior


def _drawdown(acumulado: pd.Series) -> float:
    """Maior queda do acumulado desde um topo anterior."""
    if not len(acumulado):
        return 0.0
    topo = acumulado.cummax().clip(lower=0)   # o topo começa em 0 (nada investido ainda)
    return float((topo - acumulado).max())


def metricas(trades: pd.DataFrame, payout: float, base: float = 3.0) -> dict:
    """Métricas de um braço de gestão. `trades` é a saída de aplicar_gestao.

    acerto/ic_baixo/ic_alto são None quando não há operação válida (todas empatadas
    ou nenhuma operação): nesse caso o acerto não foi medido, e dizer 0% mentiria.
    """
    n = int(len(trades))
    n_empates = int(trades["empate"].sum()) if n else 0
    n_validas = n - n_empates
    validas = trades[trades["empate"] == 0] if n else trades
    acertos = int(validas["win"].sum()) if n_validas else 0
    be = breakeven(float(payout))
    if n_validas > 0:
        acerto = acertos / n_validas
        # Wilson supõe entradas independentes; com expirações sobrepostas e várias
        # operações no mesmo dia elas não são. O bootstrap por dia mede a variação entre
        # dias, mas ignora a de dentro do dia. Nenhum dos dois domina o outro, então o
        # veredito sai da UNIÃO: errar para o lado cauteloso é o erro barato aqui.
        w_baixo, w_alto = wilson(acertos, n_validas)
        d_baixo, d_alto = stats.bootstrap_por_dia(validas[["dia", "win"]])
        ic_baixo, ic_alto = min(w_baixo, d_baixo), max(w_alto, d_alto)
        if ic_alto < be:
            veredito = "abaixo"
        elif ic_baixo > be:
            veredito = "acima"
        else:
            veredito = "indefinido"
    else:
        acerto = ic_baixo = ic_alto = None
        w_baixo = w_alto = d_baixo = d_alto = None
        veredito = "indefinido"
    resultado = float(trades["lucro"].sum()) if n else 0.0
    return {
        "n": n,
        "n_empates": n_empates,
        "n_validas": n_validas,
        "acertos": acertos,
        "acerto": acerto,
        "ic_baixo": ic_baixo,
        "ic_alto": ic_alto,
        "ic_wilson_baixo": w_baixo,
        "ic_wilson_alto": w_alto,
        "ic_dia_baixo": d_baixo,
        "ic_dia_alto": d_alto,
        "breakeven": be,
        "veredito": veredito,
        "resultado": resultado,
        "resultado_unidades": resultado / float(base) if base else 0.0,
        "pior_sequencia": _pior_sequencia(trades),
        "drawdown": _drawdown(trades["acumulado"]) if n else 0.0,
    }
