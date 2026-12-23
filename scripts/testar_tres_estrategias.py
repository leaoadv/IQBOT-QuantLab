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

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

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


def _metricas_de(trades: pd.DataFrame, chave: str, par: str, payout: float, base: float,
                 fator: float, max_gales: int, sobreposicao: bool,
                 max_entrada: float | None = None) -> dict:
    """Métricas de um braço sobre trades JÁ simulados (não recalcula as features)."""
    g = gestao.aplicar_gestao(trades, payout, base, fator, max_gales, max_entrada)
    m = gestao.metricas(g, payout, base)
    m["estrategia"] = chave
    m["par"] = par
    m["payout"] = payout
    m["braco"] = "sem gale" if int(max_gales) == 0 else f"ate {int(max_gales)} gales"
    m["sobreposicao"] = "sim" if sobreposicao else "nao"
    m["trava"] = "nenhuma" if max_entrada is None else f"{float(max_entrada):.2f}"
    return m


def avaliar(df: pd.DataFrame, chave: str, payout: float, base: float = 3.0,
            fator: float = 2.2, max_gales: int = 0,
            sobreposicao: bool = True, par: str = "",
            max_entrada: float | None = None) -> dict:
    """Métricas de uma estratégia num par, sob UM braço de gestão."""
    trades = _trades_de(df, chave, sobreposicao)
    g = gestao.aplicar_gestao(trades, payout, base, fator, max_gales, max_entrada)
    m = gestao.metricas(g, payout, base)
    m["estrategia"] = chave
    m["par"] = par
    m["payout"] = payout
    m["braco"] = "sem gale" if int(max_gales) == 0 else f"ate {int(max_gales)} gales"
    m["sobreposicao"] = "sim" if sobreposicao else "nao"
    m["trava"] = "nenhuma" if max_entrada is None else f"{float(max_entrada):.2f}"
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
              "braco": f"ate {int(max_gales)} gales (contador unico)",
              "sobreposicao": "sim", "trava": "nenhuma"})
    return m


COLUNAS = ["estrategia", "par", "braco", "sobreposicao", "trava", "payout", "n",
           "n_validas", "n_empates", "acerto", "ic_baixo", "ic_alto",
           "ic_wilson_baixo", "ic_wilson_alto", "ic_dia_baixo", "ic_dia_alto",
           "breakeven", "veredito", "resultado", "resultado_unidades",
           "pior_sequencia", "drawdown"]


def montar_resultados(dados: dict, payouts: list, base: float = 3.0, fator: float = 2.2,
                      gales: int = 2, max_entrada: float | None = None) -> tuple:
    """dados: {par: velas}. Devolve (linhas, linhas_por_hora).

    O contador único de gale atravessa TODOS os pares, como `risk.gale_atual` faria:
    é isso que o robô de hoje produziria sem alteração nenhuma.
    """
    linhas: list[dict] = []
    horas: list[dict] = []
    todos: dict[str, pd.DataFrame] = {}
    for par, df in dados.items():
        for chave in CHAVES:
            for sobrep in (True, False):     # "sim" é o que o Gabriel pediu; "nao" é o bot
                tr = _trades_de(df, chave, sobrep)      # uma simulação só, reusada abaixo
                todos[f"{par}:{chave}:{sobrep}"] = tr
                for payout in payouts:
                    linhas.append(_metricas_de(tr, chave, par, payout, base, fator, 0, sobrep))
                    linhas.append(_metricas_de(tr, chave, par, payout, base, fator, gales, sobrep))
                    if max_entrada is not None:
                        linhas.append(_metricas_de(tr, chave, par, payout, base, fator,
                                                   gales, sobrep, max_entrada))
            horas.extend(por_faixa_horaria(df, chave, 0.80, base, True, par))
    compart = {k: v for k, v in todos.items() if k.endswith(":True")}
    for payout in payouts:
        linhas.append(avaliar_compartilhado(compart, payout, base, fator, gales))
    return linhas, horas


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


def _avisos_do_config() -> list[str]:
    """Confronta o relatório com o config.yaml REAL: sem isso, a coluna do gale descreve
    um robô que o Gabriel não tem."""
    avisos = []
    try:
        import yaml
        cfg = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return ["Não consegui ler o config.yaml para confrontar com o relatório."]
    risco = cfg.get("risco", {}) or {}
    est = cfg.get("estrategia", {}) or {}
    base = float(risco.get("entrada", 3.0))
    trava = risco.get("max_entrada")
    mart = (risco.get("martingale") or {}).get("ativo", False)
    fator = float((risco.get("martingale") or {}).get("fator", 2.2))
    gales = int((risco.get("martingale") or {}).get("max_gales", 2))
    preciso = base * fator ** gales
    if not mart:
        avisos.append(f"No seu config.yaml o <b>martingale está desligado</b> "
                      f"(<code>martingale.ativo: false</code>). A coluna “ate {gales} gales” "
                      f"mostra o que aconteceria se você ligasse — hoje ela não descreve o seu robô.")
    if trava is not None and float(trava) < preciso:
        avisos.append(f"Seu <code>max_entrada</code> é <b>{float(trava):.2f}</b>, e o último gale "
                      f"precisaria de <b>{preciso:.2f}</b> ({base:.2f} × {fator}^{gales}). "
                      f"Com a trava atual o gale é cortado e vira entrada fixa — é o que a linha "
                      f"“trava {float(trava):.2f}” mostra.")
    velas = int(est.get("candles_historico", 0))
    pedidas = st.velas_sup_res()
    if velas < pedidas:
        avisos.append(f"<b>A estratégia de suporte e resistência não vai operar ao vivo</b> com a "
                      f"sua configuração: ela precisa de <b>{pedidas}</b> velas de histórico "
                      f"(os níveis do M15 levam dias para se formar) e o robô carrega "
                      f"<code>candles_historico: {velas}</code>. Com menos do que isso o robô "
                      f"devolve “não operar”, de propósito: operar uma versão enfraquecida do "
                      f"que foi medido aqui seria pior do que não operar.")
    limites = []
    if risco.get("parar_apos_perdas_seguidas"):
        limites.append(f"para após {risco.get('max_perdas_seguidas')} perdas seguidas")
    if risco.get("max_operacoes_dia"):
        limites.append(f"no máximo {risco.get('max_operacoes_dia')} operações por dia")
    if risco.get("orcamento_teste"):
        limites.append(f"orçamento de perda de {risco.get('orcamento_teste')}")
    if limites:
        avisos.append("Este relatório <b>ignora os limites de risco do seu robô</b> ("
                      + "; ".join(limites) + "). As sequências de perda e o número de "
                      "operações aqui são maiores do que ele deixaria acontecer.")
    return avisos


def _cobertura_html(cobertura: dict) -> str:
    """O período REAL de cada par e os buracos. Sem isto, '2 anos' pode ser 11 meses
    picotados, e o número de operações daria a impressão de uma amostra que não existe."""
    if not cobertura:
        return ""
    linhas = []
    for par, c in cobertura.items():
        bur = c.get("buracos") or []
        if bur:
            txt = "; ".join(f"de {str(a)[:10]} a {str(b)[:10]} ({h / 24:.0f} dias)"
                            for a, b, h in bur)
            falta = f"<b>{len(bur)} buraco(s)</b>: {txt}"
        else:
            falta = "sem buracos acima de um fim de semana"
        linhas.append(f"<li><b>{par}</b>: de {c['de']} a {c['ate']} "
                      f"({c['velas']:,} velas) — {falta}</li>".replace(",", "."))
    return ('<div class="aviso"><h2>O que foi realmente medido</h2><ul>'
            + "".join(linhas) + "</ul></div>")


def gerar_html(tabela: pd.DataFrame, por_hora: pd.DataFrame, saida: Path,
               alinhamento: str = "não medido", cobertura: dict | None = None) -> Path:
    bonita = tabela.copy()
    for c in ("ic_wilson_baixo", "ic_wilson_alto", "ic_dia_baixo", "ic_dia_alto"):
        if c in bonita.columns:
            bonita = bonita.drop(columns=c)          # ficam no CSV; na tela poluiriam
    for c in ("acerto", "ic_baixo", "ic_alto", "breakeven"):
        bonita[c] = bonita[c].map(_fmt_pct)
    for c in ("resultado", "resultado_unidades", "drawdown"):
        bonita[c] = bonita[c].map(lambda v: "—" if pd.isna(v) else f"{float(v):.2f}")
    bonita["leitura"] = tabela.apply(_texto_veredito, axis=1)
    cobertura_html = _cobertura_html(cobertura or {})
    avisos = _avisos_do_config()
    avisos_html = ("<div class=\"aviso\"><h2>O seu robô hoje</h2><ul>"
                   + "".join(f"<li>{a}</li>" for a in avisos) + "</ul></div>") if avisos else ""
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
 <p>O intervalo de confiança é a <strong>união</strong> de dois cálculos: Wilson (que supõe
 operações independentes) e uma reamostragem por dia (que mede a variação entre dias).
 Fica mais largo de propósito — um “acima do equilíbrio” não pode vir de um dos dois ter
 subestimado a incerteza.</p>
 <p>A coluna <strong>sobreposição</strong> diz se entradas simultâneas no mesmo par foram
 permitidas. “sim” é o teste que você pediu; <strong>“nao” é o que o robô faz ao vivo</strong>,
 porque ele trava o ativo até a opção expirar.</p>
</div>
{cobertura_html}
{avisos_html}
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
    ap.add_argument("--max-entrada", type=float, default=3.0,
                    help="trava de valor do config (0 = não mostrar a linha travada)")
    ap.add_argument("--alinhamento", default="não medido",
                    help="resultado de alinhamento.py, para constar no relatório")
    ap.add_argument("--saida", default="reports/tres_estrategias")
    a = ap.parse_args()

    dados: dict[str, pd.DataFrame] = {}
    cobertura: dict[str, dict] = {}
    for par in a.pares:
        try:
            df = dukascopy.carregar(par, a.inicio, a.fim)
        except Exception as e:  # noqa: BLE001
            print(f"[{par}] sem velas em disco ({e}).")
            print(f"  Baixe antes:  venv\\Scripts\\python.exe dukascopy.py --pares {par} --inicio {a.inicio}")
            continue
        bur = dukascopy.buracos(df)
        print(f"[{par}] {len(df)} velas de {df.index[0]:%Y-%m-%d} a {df.index[-1]:%Y-%m-%d}"
              + (f" | {len(bur)} buraco(s)" if bur else ""))
        for ini_b, fim_b, horas_b in bur:        # nomes próprios: `a` são os argumentos
            print(f"    buraco de {ini_b:%Y-%m-%d} a {fim_b:%Y-%m-%d} ({horas_b / 24:.0f} dias)")
        dados[par] = df
        cobertura[par] = {"de": f"{df.index[0]:%Y-%m-%d}", "ate": f"{df.index[-1]:%Y-%m-%d}",
                          "velas": len(df), "buracos": bur}
    linhas, horas = ([], [])
    if dados:
        print("simulando...")
        linhas, horas = montar_resultados(dados, a.payouts, a.base, a.fator, a.gales,
                                          a.max_entrada)
    if not linhas:
        print("Nada a relatar: nenhum par tinha velas em disco.")
        return
    if a.max_entrada is not None and a.max_entrada <= 0:
        a.max_entrada = None
    tabela = montar_tabela(linhas)
    por_hora = montar_tabela(horas) if horas else pd.DataFrame()
    base_saida = Path(a.saida)
    tabela.to_csv(base_saida.with_suffix(".csv"), index=False, encoding="utf-8")
    alvo = gerar_html(tabela, por_hora, base_saida.with_suffix(".html"), a.alinhamento,
                      cobertura)
    print(f"\nRelatório: {alvo.resolve()}")
    print(f"CSV:       {base_saida.with_suffix('.csv').resolve()}")


if __name__ == "__main__":
    main()
