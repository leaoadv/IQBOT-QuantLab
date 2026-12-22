"""As tres estrategias, na configuracao ATUAL, contra o payout REAL de cada mercado.

Motivo: a busca de parametros nunca testou a celula vela 1 / exp 15 -- a grade
pareava vela com expiracao (1/1, 1/5, 5/5, 5/15, 15/15). E o payout medido na
IQ mostra que o livro de 15 min paga MAIS que o de 5 min nos nossos pares
(84% contra 90% em EURUSD e GBPUSD), o que derruba o ponto de equilibrio de
54,3% para 52,6%. Entao a configuracao que sobreviveu merece ser medida la.

AVISO HONESTO: EURUSD (as duas metades) e GBPUSD ja foram usados na busca e nas
duas validacoes. O que sai daqui e EXPLORATORIO, nao um teste limpo fora da
amostra. Serve para decidir se vale baixar periodo novo, nao para aprovar nada.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "scripts"))

import backtest  # noqa: E402
import connection as con  # noqa: E402
import dukascopy  # noqa: E402
import stats  # noqa: E402
import strategy as st  # noqa: E402
from buscar_parametros import sinais_em_m1  # noqa: E402

# a configuracao que esta no catalogo HOJE (nada de busca aqui)
ATUAIS = {
    "ema_cross": {"rapida": 9, "lenta": 21},
    "rsi_boll": {"rsi_periodo": 14, "rsi_baixo": 30, "rsi_alto": 70,
                 "boll_periodo": 20, "boll_k": 2.0},
    "sup_res": {"n_pivo": 2, "tol_atr": 0.25, "min_toques": 2, "pavio": 0.6},
}
EXPIRACOES = [1, 5, 15]
PARES = ["EURUSD", "GBPUSD"]


def payouts_medidos() -> dict[str, dict[str, float]]:
    """O que a IQ paga de fato, lido na conta demo (data/payouts_mercado.json)."""
    f = RAIZ / "data" / "payouts_mercado.json"
    if not f.exists():
        raise SystemExit("rode scripts/medir_payouts.py antes: sem payout real nao ha regua")
    return json.loads(f.read_text(encoding="utf-8"))


def payout_do_par(pagos: dict, par: str, exp: int) -> tuple[float, str]:
    mercado = con.mercado_da_expiracao(exp)
    for sufixo in ("-op", "-OTC"):
        livros = pagos.get(par + sufixo)
        if livros and livros.get(mercado):
            return float(livros[mercado]), mercado
    return 0.0, mercado


def uma(df_m1, familia: str, exp: int, payout: float, s=None) -> dict:
    """Os sinais NAO dependem da expiracao: quem recebe `s` pronto reaproveita."""
    if s is None:
        s = sinais_em_m1(df_m1, 1, familia, ATUAIS[familia])
    tr = backtest.sem_empates(backtest.simular(df_m1, s, exp))
    n = len(tr)
    if n == 0:
        return {"n": 0}
    v = int(tr["win"].sum())
    lo, hi = stats.wilson(v, n)
    be = stats.breakeven(payout) if payout else float("nan")
    return {"n": n, "acerto": v / n, "ic_baixo": lo, "ic_alto": hi, "vitorias": v,
            "payout": payout, "breakeven": be,
            "p": stats.p_valor_unilateral(v, n, be) if payout else float("nan"),
            "veredito": ("ACIMA" if lo > be else "ABAIXO" if hi < be else "INDEFINIDO")
            if payout else "sem payout"}


def main() -> int:
    pagos = payouts_medidos()
    linhas = []
    for par in PARES:
        df = dukascopy.carregar(par, None, None)
        meio = len(df) // 2
        partes = {"1a metade": df.iloc[:meio], "2a metade": df.iloc[meio:], "inteiro": df}
        print(f"\n=== {par} ({len(df)} velas m1: {df.index[0]:%Y-%m-%d} a {df.index[-1]:%Y-%m-%d}) ===")
        for familia in ATUAIS:
            for nome, parte in partes.items():
                print(f"  ... {familia} / {nome}", flush=True)
                s_pronto = sinais_em_m1(parte, 1, familia, ATUAIS[familia])
                for exp in EXPIRACOES:
                    payout, mercado = payout_do_par(pagos, par, exp)
                    r = uma(parte, familia, exp, payout, s=s_pronto)
                    if r["n"] == 0:
                        continue
                    r.update(par=par, familia=familia, exp=exp, mercado=mercado, recorte=nome)
                    linhas.append(r)
                    print(f"  {familia:10s} exp{exp:>2} ({mercado:6s}) {nome:9s} "
                          f"pay {payout:.0%} equil {r['breakeven']:.1%} | n={r['n']:>6} "
                          f"acerto {r['acerto']:.2%} IC[{r['ic_baixo']:.2%}-{r['ic_alto']:.2%}] "
                          f"-> {r['veredito']}", flush=True)
    saida = RAIZ / "reports" / "payout_vs_acerto.csv"
    saida.parent.mkdir(parents=True, exist_ok=True)
    campos = ["par", "familia", "exp", "mercado", "recorte", "payout", "breakeven",
              "n", "vitorias", "acerto", "ic_baixo", "ic_alto", "p", "veredito"]
    with saida.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=campos)
        w.writeheader()
        for l in linhas:
            w.writerow({k: l.get(k) for k in campos})
    print(f"\ncsv: {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
