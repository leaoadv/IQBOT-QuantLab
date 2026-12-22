"""Compara as 3 estratégias do Gabriel nos 2 braços de gestão, em backtest.

Roda cada estratégia do catálogo em cada par, aplica as duas gestões (sem gale e
com até 2 gales) e mede acerto com intervalo de confiança contra o ponto de
equilíbrio do payout.

Uso (no CMD, da pasta do projeto):
    venv\\Scripts\\python.exe scripts\\testar_tres_estrategias.py --pares EURUSD GBPUSD AUDUSD --inicio 2024-12-21
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import backtest as bt           # noqa: E402
import catalogo                 # noqa: E402
import gestao                   # noqa: E402
import strategy as st           # noqa: E402

CHAVES = ["ema_cross_m5", "ema_cross_m15", "rsi_boll_m5", "sup_res_m5"]
PAYOUTS = [0.75, 0.80, 0.87]


def _trades_de(df: pd.DataFrame, chave: str, sobreposicao: bool) -> pd.DataFrame:
    """Sinais e operações simuladas de uma estratégia do catálogo sobre um par."""
    est = catalogo.obter(chave)
    feats = st.calcular_features(df, est.familia)
    sinais = st.gerar_sinais(feats, est.familia, est.params_completos())
    return bt.simular(df, sinais, est.exp, permitir_sobreposicao=sobreposicao)


def avaliar(df: pd.DataFrame, chave: str, payout: float, base: float = 3.0,
            fator: float = 2.2, max_gales: int = 0,
            sobreposicao: bool = True, par: str = "") -> dict:
    """Métricas de uma estratégia num par, sob UM braço de gestão."""
    trades = _trades_de(df, chave, sobreposicao)
    g = gestao.aplicar_gestao(trades, payout, base, fator, max_gales)
    m = gestao.metricas(g, payout, base)
    m["estrategia"] = chave
    m["par"] = par
    m["payout"] = payout
    m["braco"] = "sem gale" if int(max_gales) == 0 else f"ate {int(max_gales)} gales"
    return m


def por_faixa_horaria(df: pd.DataFrame, chave: str, payout: float, base: float = 3.0,
                      sobreposicao: bool = True, par: str = "") -> list[dict]:
    """Acerto por hora do dia (UTC). Responde ao 'mesmo horário' do pedido sem
    escolher a janela antes de ver o dado."""
    g = gestao.aplicar_gestao(_trades_de(df, chave, sobreposicao), payout, base)
    if not len(g):
        return []
    linhas = []
    for hora, grupo in g.groupby(g["entrada_hora"].dt.hour):
        grupo = grupo.copy()
        grupo["acumulado"] = grupo["lucro"].cumsum()
        m = gestao.metricas(grupo, payout, base)
        m.update({"hora": int(hora), "estrategia": chave, "par": par})
        linhas.append(m)
    return linhas


def avaliar_compartilhado(trades: dict, payout: float, base: float = 3.0,
                          fator: float = 2.2, max_gales: int = 2) -> dict:
    """Um ÚNICO contador de gale para todas as estratégias e pares — é o que o robô
    faria hoje sem alteração (risk.gale_atual é global). Serve de comparação."""
    juntos = [t for t in trades.values() if len(t)]
    if not juntos:
        m = gestao.metricas(gestao.aplicar_gestao(pd.DataFrame(), payout), payout, base)
    else:
        m = gestao.metricas(
            gestao.aplicar_gestao(pd.concat(juntos), payout, base, fator, max_gales),
            payout, base)
    m.update({"estrategia": "TODAS", "par": "TODOS", "payout": payout,
              "braco": f"ate {int(max_gales)} gales (contador unico)"})
    return m


COLUNAS = ["estrategia", "par", "braco", "payout", "n", "n_validas", "n_empates",
           "acerto", "ic_baixo", "ic_alto", "breakeven", "veredito",
           "resultado", "resultado_unidades", "pior_sequencia", "drawdown"]


def montar_tabela(resultados: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(resultados)
    for c in COLUNAS:
        if c not in df.columns:
            df[c] = None
    extras = [c for c in df.columns if c not in COLUNAS]
    return df[COLUNAS + extras]


# ------------------------------------------------------------------ relatório

def _fmt_pct(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{float(v) * 100:.1f}%"


def _texto_veredito(linha) -> str:
    if linha["veredito"] == "acima":
        return "ACIMA do ponto de equilíbrio (o IC inteiro)"
    if linha["veredito"] == "abaixo":
        return "ABAIXO do ponto de equilíbrio (o IC inteiro)"
    return "INDEFINIDO: o IC cobre o ponto de equilíbrio — não dá para concluir"


def gerar_html(tabela: pd.DataFrame, por_hora: pd.DataFrame, saida: Path,
               alinhamento: str = "não medido") -> Path:
    bonita = tabela.copy()
    for c in ("acerto", "ic_baixo", "ic_alto", "breakeven"):
        bonita[c] = bonita[c].map(_fmt_pct)
    for c in ("resultado", "resultado_unidades", "drawdown"):
        bonita[c] = bonita[c].map(lambda v: "—" if pd.isna(v) else f"{float(v):.2f}")
    bonita["leitura"] = tabela.apply(_texto_veredito, axis=1)
    html = f"""<!doctype html>
<html lang="pt-br"><head><meta charset="utf-8">
<title>Três estratégias — backtest</title>
<style>
 body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #111; }}
 table {{ border-collapse: collapse; font-size: 0.85rem; margin-bottom: 2rem; }}
 th, td {{ border: 1px solid #ccc; padding: 4px 8px; text-align: right; }}
 th {{ background: #f0f0f0; }} td:first-child, td:nth-child(2), td:nth-child(3) {{ text-align: left; }}
 .aviso {{ background: #fff6e0; border-left: 4px solid #e0a500; padding: 1rem; margin-bottom: 2rem; }}
</style></head><body>
<h1>Três estratégias — backtest</h1>
<div class="aviso">
 <p><strong>Nenhuma destas estratégias tem vantagem comprovada.</strong> O ponto de
 equilíbrio com payout de 80% é 55,6% de acerto: abaixo disso, o resultado é negativo
 por mais bonito que pareça um trecho da amostra.</p>
 <p>As velas são da <strong>Dukascopy</strong>, não da IQ Option. Quem liquida a opção
 é o preço da IQ. Desalinhamento medido entre as duas fontes: <strong>{alinhamento}</strong>.</p>
 <p>Uma linha com veredito <strong>INDEFINIDO</strong> não é um resultado fraco: é
 ausência de resultado. Não decida nada com ela.</p>
</div>
<h2>Por estratégia, par e braço de gestão</h2>
{bonita.to_html(index=False, escape=False)}
<h2>Por faixa horária (UTC)</h2>
<p>Serve para ver se existe horário melhor — não para escolher um depois de olhar o
resultado, o que seria caçar padrão em ruído.</p>
{por_hora.to_html(index=False, escape=False) if len(por_hora) else "<p>sem dados</p>"}
</body></html>"""
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(html, encoding="utf-8")
    return saida


def main() -> None:
    import argparse
    import dukascopy

    ap = argparse.ArgumentParser(description="Backtest das 3 estratégias nos 2 braços de gestão")
    ap.add_argument("--pares", nargs="+", default=["EURUSD", "GBPUSD", "AUDUSD"])
    ap.add_argument("--inicio", default="2024-12-21")
    ap.add_argument("--fim", default=None)
    ap.add_argument("--payouts", nargs="+", type=float, default=PAYOUTS)
    ap.add_argument("--base", type=float, default=3.0)
    ap.add_argument("--fator", type=float, default=2.2)
    ap.add_argument("--gales", type=int, default=2)
    ap.add_argument("--sem-sobreposicao", action="store_true",
                    help="não permite entradas simultâneas no mesmo par")
    ap.add_argument("--alinhamento", default="não medido",
                    help="resultado de alinhamento.py, para constar no relatório")
    ap.add_argument("--saida", default="reports/tres_estrategias")
    a = ap.parse_args()

    linhas: list[dict] = []
    horas: list[dict] = []
    for par in a.pares:
        try:
            df = dukascopy.carregar(par, a.inicio, a.fim)
        except Exception as e:  # noqa: BLE001
            print(f"[{par}] sem velas em disco ({e}).")
            print(f"  Baixe antes:  venv\\Scripts\\python.exe dukascopy.py --pares {par} --inicio {a.inicio}")
            continue
        print(f"[{par}] {len(df)} velas de {df.index[0]} a {df.index[-1]}")
        por_fonte: dict[str, pd.DataFrame] = {}
        for chave in CHAVES:
            por_fonte[f"{par}:{chave}"] = _trades_de(df, chave, not a.sem_sobreposicao)
            for payout in a.payouts:
                for gales in (0, a.gales):
                    linhas.append(avaliar(df, chave, payout, a.base, a.fator, gales,
                                          not a.sem_sobreposicao, par))
            horas.extend(por_faixa_horaria(df, chave, 0.80, a.base,
                                           not a.sem_sobreposicao, par))
            n = len(por_fonte[f"{par}:{chave}"])
            print(f"  {chave}: {n} operações")
        for payout in a.payouts:
            linhas.append(avaliar_compartilhado(por_fonte, payout, a.base, a.fator, a.gales))

    if not linhas:
        print("Nada a relatar: nenhum par tinha velas em disco.")
        return
    tabela = montar_tabela(linhas)
    por_hora = montar_tabela(horas) if horas else pd.DataFrame()
    base_saida = Path(a.saida)
    tabela.to_csv(base_saida.with_suffix(".csv"), index=False, encoding="utf-8")
    alvo = gerar_html(tabela, por_hora, base_saida.with_suffix(".html"), a.alinhamento)
    print(f"\nRelatório: {alvo.resolve()}")
    print(f"CSV:       {base_saida.with_suffix('.csv').resolve()}")


if __name__ == "__main__":
    main()
