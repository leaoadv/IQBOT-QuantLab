# Três estratégias próprias + comparação de gestão — Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar as três estratégias do Gabriel como famílias do robô e medir, em backtest sobre dois anos de velas, o acerto de cada uma sob duas gestões (sem gale e com até 2 gales).

**Architecture:** Cada estratégia vira uma família em `strategy.py` (features causais + regra de sinal) registrada em `catalogo.py`, aproveitando o backtest e a operação ao vivo existentes. A comparação das gestões é pós-processamento sobre os trades do backtest, num módulo novo `gestao.py`. Um script orquestra download, backtest e relatório.

**Tech Stack:** Python 3.15, pandas, numpy, pytest. Velas da Dukascopy via `dukascopy.py` (já existe no projeto).

**Spec:** `docs/superpowers/specs/2026-12-21-tres-estrategias-design.md`

## Global Constraints

- **Causalidade:** nenhuma feature pode mudar ao acrescentar dados futuros. `tests/test_lookahead.py` roda contra toda família de `strategy.FAMILIAS` automaticamente.
- **Regra de ouro:** a mesma função gera sinal no backtest e ao vivo. Nada de lógica duplicada.
- Sinais são `+1` (CALL), `-1` (PUT) ou `0`. Decisão no fechamento da vela `t`, entrada no open de `t+1`.
- Pares: `EURUSD`, `GBPUSD`, `AUDUSD` (Dukascopy) ↔ `EURUSD-op`, `GBPUSD-op`, `AUDUSD-op` (IQ).
- Período: 2024-12-21 a 2026-12-21. Base `3.00`, fator de gale `2.2`, `max_gales` 2, payout de referência `0.80`, sensibilidade também em `0.75` e `0.87`.
- Gale contado **por estratégia e por par**, separadamente (spec 5.6a); o relatório traz também a versão com contador único.
- Parâmetros congelados antes de rodar. Nenhum ajuste de regra olhando o resultado.
- `sys.dont_write_bytecode` e `sys.path` já são tratados por `tests/conftest.py`.

## Review Focus

Classes de entrada que a spec implica e que nenhum teste óbvio cobriria:

1. **Série mais curta que o aquecimento dos indicadores** (menos de 21 velas para a EMA, 20 para Bollinger, ~300 min para suporte/resistência) — deve devolver sinal `0`, nunca exceção nem `NaN` virando sinal. Teste na Task 2 (passo 6), Task 3 (passo 6) e Task 4 (passo 8).
2. **Buracos nos dados** (fim de semana, feriado) — a reamostragem M15 e os pivôs não podem criar nível atravessando a emenda. Teste na Task 4 (passo 7).
3. **Vela sem amplitude** (`high == low`, mercado parado) — o cálculo do pavio divide pelo tamanho da vela. Deve resultar em `0`, não `NaN` nem `inf`. Teste na Task 4 (passo 6).
4. **Nenhuma operação** — `gestao` recebendo trades vazios deve devolver métricas zeradas e veredito `indefinido`, sem divisão por zero. Teste na Task 1 (passo 8).
5. **Todas as operações empatadas** — acerto fica indefinido (zero operações válidas); não pode dividir por zero nem reportar 0% de acerto como se fosse medido. Teste na Task 1 (passo 8).

---

### Task 1: Módulo `gestao.py` — os dois braços de gale

**Files:**
- Create: `gestao.py`
- Test: `tests/test_gestao.py`

**Interfaces:**
- Consumes: trades no formato de `backtest.simular` — colunas `t`, `entrada_hora`, `dir`, `entrada`, `saida`, `win`, `empate`, `dia`.
- Produces:
  - `aplicar_gestao(trades: pd.DataFrame, payout: float, base: float = 3.0, fator: float = 2.2, max_gales: int = 0, max_entrada: float | None = None) -> pd.DataFrame` — devolve cópia dos trades com as colunas `nivel_gale` (int), `valor` (float), `lucro` (float), `acumulado` (float), em ordem de `entrada_hora`.
  - `wilson(acertos: int, n: int, z: float = 1.96) -> tuple[float, float]`
  - `metricas(trades: pd.DataFrame, payout: float, base: float = 3.0) -> dict` — chaves: `n`, `n_empates`, `n_validas`, `acertos`, `acerto`, `ic_baixo`, `ic_alto`, `breakeven`, `veredito`, `resultado`, `resultado_unidades`, `pior_sequencia`, `drawdown`. `acerto`, `ic_baixo`, `ic_alto` são `None` quando `n_validas == 0`. `veredito` ∈ `{"acima", "abaixo", "indefinido"}`.

- [ ] **Step 1: Write the failing test for `aplicar_gestao` sem gale**

```python
def test_sem_gale_valor_sempre_base():
    t = _trades([1, 0, 0, 1])          # win, loose, loose, win
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, max_gales=0)
    assert list(r["valor"]) == [3.0, 3.0, 3.0, 3.0]
    assert list(r["nivel_gale"]) == [0, 0, 0, 0]
    assert r["lucro"].tolist() == [2.4, -3.0, -3.0, 2.4]
    assert r["acumulado"].iloc[-1] == pytest.approx(-1.2)
```

Helper `_trades(wins, empates=None)` constrói o DataFrame mínimo com `entrada_hora` em minutos consecutivos.

- [ ] **Step 2: Run test to verify it fails**

Run: `venv\Scripts\python.exe -m pytest tests/test_gestao.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gestao'`

- [ ] **Step 3: Implement `aplicar_gestao` em `gestao.py`**

Percorre os trades em ordem de `entrada_hora`. Mantém `nivel`: começa em 0; após `win` volta a 0; após `loose` sobe 1 até o teto `max_gales` e depois volta a 0; após empate fica onde está (espelha `risk.registrar_resultado`). `valor = base * fator ** nivel`, cortado por `max_entrada` quando informado (espelha `risk.valor_entrada`). Lucro: `+valor * payout` se `win`, `0` se `empate`, `-valor` caso contrário.

- [ ] **Step 4: Run test to verify it passes**

Run: `venv\Scripts\python.exe -m pytest tests/test_gestao.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing tests for o braço com 2 gales e a trava de valor**

```python
def test_dois_gales_escada_e_volta():
    t = _trades([0, 0, 0, 1])           # loose, loose, loose, win
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2)
    assert list(r["nivel_gale"]) == [0, 1, 2, 0]      # 3ª perda estoura o teto -> volta a 0
    assert r["valor"].tolist() == pytest.approx([3.0, 6.6, 14.52, 3.0])

def test_max_entrada_anula_o_gale():
    t = _trades([0, 0])
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2, max_entrada=3.0)
    assert r["valor"].tolist() == [3.0, 3.0]          # é o config.yaml de hoje

def test_empate_mantem_o_nivel():
    t = _trades([0, None, 1], empates=[0, 1, 0])      # loose, empate, win
    r = gestao.aplicar_gestao(t, payout=0.8, base=3.0, fator=2.2, max_gales=2)
    assert list(r["nivel_gale"]) == [0, 1, 1]
    assert r["lucro"].iloc[1] == 0.0
```

- [ ] **Step 6: Run, implement if needed, verify all three pass**

Run: `venv\Scripts\python.exe -m pytest tests/test_gestao.py -v`
Expected: PASS

- [ ] **Step 7: Write the failing tests for `wilson` e `metricas`**

```python
def test_wilson_conhecido():
    lo, hi = gestao.wilson(60, 100)
    assert lo == pytest.approx(0.5020, abs=1e-3)
    assert hi == pytest.approx(0.6906, abs=1e-3)

def test_veredito_abaixo_do_breakeven():
    t = _trades([1] * 50 + [0] * 50)                   # 50% de acerto
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["breakeven"] == pytest.approx(0.5556, abs=1e-4)
    assert m["veredito"] == "abaixo"                    # IC inteiro abaixo de 55,6%

def test_pior_sequencia_e_drawdown():
    t = _trades([1, 0, 0, 0, 1])
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["pior_sequencia"] == 3
    assert m["drawdown"] == pytest.approx(9.0)
```

`breakeven = 1 / (1 + payout)`. `pior_sequencia` é a maior sequência de perdas em ordem de entrada. `drawdown` é a maior queda do `acumulado` desde um topo. `veredito` compara o IC inteiro contra o breakeven.

- [ ] **Step 8: Write the failing tests para os casos de borda (Review Focus 4 e 5)**

```python
def test_sem_operacoes():
    m = gestao.metricas(gestao.aplicar_gestao(_trades([]), 0.8), payout=0.8)
    assert m["n"] == 0 and m["acerto"] is None and m["veredito"] == "indefinido"
    assert m["resultado"] == 0.0

def test_todas_empatadas():
    t = _trades([None, None], empates=[1, 1])
    m = gestao.metricas(gestao.aplicar_gestao(t, 0.8), payout=0.8)
    assert m["n"] == 2 and m["n_validas"] == 0
    assert m["acerto"] is None and m["veredito"] == "indefinido"
```

- [ ] **Step 9: Run the whole test file and verify it passes**

Run: `venv\Scripts\python.exe -m pytest tests/test_gestao.py -v`
Expected: PASS, todos

- [ ] **Step 10: Commit**

```bash
git add gestao.py tests/test_gestao.py
git commit -m "gestao: simula sem gale e com ate 2 gales sobre os trades do backtest"
```

---

### Task 2: Família `ema_cross` — cruzamento das médias 9/21

**Files:**
- Modify: `strategy.py`, `catalogo.py`
- Test: `tests/test_estrategias_gabriel.py` (criar), `tests/test_lookahead.py`

**Interfaces:**
- Produces: features `ema_dif`, `ema_dif_ant` em `features_base`; família `"ema_cross"` em `FAMILIAS` com grade `{}`; chaves de catálogo `ema_cross_m5` (exp 5) e `ema_cross_m15` (exp 15), mercado `("op",)`.

- [ ] **Step 1: Write the failing test do cruzamento**

Em `tests/test_estrategias_gabriel.py`, com helper `_serie(precos)` construindo OHLC de 1 min a partir de uma lista de closes:

```python
def test_ema_cross_sinaliza_so_no_cruzamento():
    # 30 velas caindo e depois 30 subindo: um único cruzamento para cima
    precos = list(np.linspace(1.10, 1.09, 30)) + list(np.linspace(1.09, 1.12, 30))
    f = st.features_base(_serie(precos))
    s = st.gerar_sinais(f, "ema_cross", {"exp": 5})
    assert (s == 1).sum() == 1
    assert (s == -1).sum() == 0
    i = int(np.flatnonzero(s == 1)[0])
    assert f["ema_dif"].iloc[i] > 0 and f["ema_dif_ant"].iloc[i] <= 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `venv\Scripts\python.exe -m pytest tests/test_estrategias_gabriel.py -v`
Expected: FAIL — `KeyError: 'ema_cross'`

- [ ] **Step 3: Implement as features e `_sig_ema_cross(f, p)` em `strategy.py`**

Em `features_base`: `ema_dif = ind.ema(c, 9) - ind.ema(c, 21)` e `ema_dif_ant = ema_dif.shift(1)`. A regra devolve `+1` onde `ema_dif > 0` e `ema_dif_ant <= 0`, `-1` onde `ema_dif < 0` e `ema_dif_ant >= 0`, senão `0`. Registrar em `FAMILIAS` como `Familia("ema_cross", "Cruzamento das médias exponenciais 9/21", _sig_ema_cross, {})`.

- [ ] **Step 4: Run test to verify it passes**

Run: `venv\Scripts\python.exe -m pytest tests/test_estrategias_gabriel.py -v`
Expected: PASS

- [ ] **Step 5: Register no catálogo e no teste de "ao vivo = backtest"**

Acrescentar a `CATALOGO` em `catalogo.py`:

```python
Estrategia("ema_cross_m5", "Médias 9/21 (exp 5 min)", "ema_cross", {"exp": 5},
           mercados=("op",),
           descricao="Cruzamento da EMA 9 com a EMA 21; expiração 5 min. NÃO VALIDADA."),
Estrategia("ema_cross_m15", "Médias 9/21 (exp 15 min)", "ema_cross", {"exp": 15},
           mercados=("op",),
           descricao="Mesmo cruzamento, expiração 15 min (só entra em vela múltipla de 15)."),
```

E acrescentar `("ema_cross", {"exp": 5, "lado": 1})` ao `parametrize` de `test_decisao_ao_vivo_igual_backtest` em `tests/test_lookahead.py`.

- [ ] **Step 6: Write the failing test de série curta (Review Focus 1)**

```python
def test_ema_cross_serie_curta_nao_sinaliza():
    f = st.features_base(_serie(list(np.linspace(1.10, 1.12, 15))))   # < 21 velas
    s = st.gerar_sinais(f, "ema_cross", {"exp": 5})
    assert (s == 0).all()
```

- [ ] **Step 7: Run the full suite and verify it passes**

Run: `venv\Scripts\python.exe -m pytest tests/test_estrategias_gabriel.py tests/test_lookahead.py -v`
Expected: PASS, incluindo o look-ahead automático da nova família

- [ ] **Step 8: Commit**

```bash
git add strategy.py catalogo.py tests/test_estrategias_gabriel.py tests/test_lookahead.py
git commit -m "estrategia 1: cruzamento das medias exponenciais 9/21"
```

---

### Task 3: Família `rsi_boll` — reversão com RSI e Bollinger

**Files:**
- Modify: `strategy.py`, `catalogo.py`
- Test: `tests/test_estrategias_gabriel.py`, `tests/test_lookahead.py`

**Interfaces:**
- Consumes: features `v_rsi` e `v_boll`, que **já existem** em `features_base`.
- Produces: família `"rsi_boll"` em `FAMILIAS`; chave de catálogo `rsi_boll_m5` (exp 5), mercado `("op",)`.

- [ ] **Step 1: Write the failing tests da concordância**

```python
def test_rsi_boll_entra_so_com_os_dois_de_acordo():
    f = pd.DataFrame({"v_rsi": [1.0, 1.0, -1.0, 0.0, -1.0],
                      "v_boll": [1.0, 0.0, -1.0, 1.0, 1.0]})
    s = st.gerar_sinais(f, "rsi_boll", {"exp": 5})
    assert list(s) == [1, 0, -1, 0, 0]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `venv\Scripts\python.exe -m pytest tests/test_estrategias_gabriel.py::test_rsi_boll_entra_so_com_os_dois_de_acordo -v`
Expected: FAIL — `KeyError: 'rsi_boll'`

- [ ] **Step 3: Implement `_sig_rsi_boll(f, p)` em `strategy.py`**

Devolve `v_boll` onde `v_boll != 0` e `v_rsi == v_boll`, senão `0`. Registrar em `FAMILIAS` como `Familia("rsi_boll", "Reversão: fecha fora da Bollinger com RSI em extremo", _sig_rsi_boll, {})`.

- [ ] **Step 4: Run test to verify it passes**

Expected: PASS

- [ ] **Step 5: Write the failing test end-to-end sobre velas de verdade**

```python
def test_rsi_boll_em_queda_forte_gera_call():
    # queda longa e acelerada: fecha abaixo da banda inferior com RSI < 30
    precos = list(np.linspace(1.10, 1.1005, 40)) + list(np.linspace(1.1005, 1.085, 25))
    df = _serie(precos)
    f = st.features_base(df)
    s = st.gerar_sinais(f, "rsi_boll", {"exp": 5})
    assert (s == 1).sum() >= 1
    i = int(np.flatnonzero(s == 1)[-1])
    assert f["v_rsi"].iloc[i] == 1 and f["v_boll"].iloc[i] == 1
```

- [ ] **Step 6: Write the failing test de série curta (Review Focus 1)**

```python
def test_rsi_boll_serie_curta_nao_sinaliza():
    s = st.gerar_sinais(st.features_base(_serie([1.10] * 15)), "rsi_boll", {"exp": 5})
    assert (s == 0).all()
```

- [ ] **Step 7: Register no catálogo e no teste de "ao vivo = backtest"**

```python
Estrategia("rsi_boll_m5", "RSI + Bollinger (exp 5 min)", "rsi_boll", {"exp": 5},
           mercados=("op",),
           descricao="Fecha fora da banda de 2 desvios com RSI 14 em extremo (30/70); "
                     "entra contra, expiração 5 min. NÃO VALIDADA."),
```

E `("rsi_boll", {"exp": 5, "lado": 1})` no `parametrize` de `test_decisao_ao_vivo_igual_backtest`.

- [ ] **Step 8: Run the full suite and verify it passes**

Run: `venv\Scripts\python.exe -m pytest tests/test_estrategias_gabriel.py tests/test_lookahead.py -v`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add strategy.py catalogo.py tests/test_estrategias_gabriel.py tests/test_lookahead.py
git commit -m "estrategia 2: reversao com RSI e Bollinger"
```

---

### Task 4: Família `sup_res` — suporte e resistência no M15

A mais pesada. Features próprias, fora de `features_base`, para não cobrar o custo das outras famílias.

**Files:**
- Modify: `strategy.py`, `catalogo.py`
- Test: `tests/test_estrategias_gabriel.py`, `tests/test_lookahead.py`

**Interfaces:**
- Produces:
  - `niveis_sr(df: pd.DataFrame, n_pivo: int = 2, tol_atr: float = 0.25) -> pd.DataFrame` — índice igual ao de `df`, colunas `res`, `sup` (preço do nível mais próximo acima/abaixo, `NaN` se não houver), `toques_res`, `toques_sup` (int), `tol` (tolerância em preço).
  - `features_sup_res(df) -> pd.DataFrame` — `features_base(df)` mais as colunas de `niveis_sr` e `pavio_sup`, `pavio_inf`.
  - Campo `precisa_sr: bool = False` em `Familia`; `calcular_features` despacha para `features_sup_res` quando o campo é `True`.
  - Família `"sup_res"`; chave de catálogo `sup_res_m5`, mercado `("op",)`.

- [ ] **Step 1: Write the failing test dos pivôs e do agrupamento**

```python
def test_niveis_sr_exige_dois_toques():
    # topo em 1.1050 tocado DUAS vezes, com 2 velas M15 de cada lado
    df = _m15_com_topos([1.1050, 1.1050])
    n = st.niveis_sr(df)
    assert (n["toques_res"].dropna() >= 2).any()
    assert n["res"].dropna().round(4).isin([1.1050]).any()

def test_niveis_sr_um_toque_so_nao_vira_nivel():
    df = _m15_com_topos([1.1050])
    assert st.niveis_sr(df)["toques_res"].fillna(0).max() < 2
```

Helper `_m15_com_topos(precos)` monta uma série M1 longa o bastante (≥ 300 velas) cujos topos M15 caem nos preços pedidos.

- [ ] **Step 2: Run test to verify it fails**

Run: `venv\Scripts\python.exe -m pytest tests/test_estrategias_gabriel.py -k niveis_sr -v`
Expected: FAIL — `AttributeError: module 'strategy' has no attribute 'niveis_sr'`

- [ ] **Step 3: Implement `niveis_sr` em `strategy.py`**

Algoritmo (a parte que a assinatura não determina):

1. `m15 = df.resample("15min").agg({"open":"first","high":"max","low":"min","close":"last"})`; **descartar a última barra se o minuto final do `df` não a completa** — é o que mantém a função causal.
2. Topo em `i` se `high[i]` é o máximo de `high[i-n_pivo : i+n_pivo+1]`; fundo, o espelho com `low`. Marcar o pivô no índice `i + n_pivo` (o instante em que ele fica **confirmado**), nunca em `i`.
3. `tol = tol_atr * ind.atr(m15, 14)`.
4. Agrupar pivôs confirmados cujos preços distem menos de `2 * tol`: nível = mediana do grupo, `toques` = tamanho do grupo. Descartar pivô com mais de 5 dias.
5. Para cada barra M15, `res` = menor nível com `toques >= 2` acima do fechamento; `sup` = maior abaixo.
6. Reindexar ao índice M1 com `reindex(df.index, method="ffill")`, **deslocando uma barra M15** para que a barra em formação nunca use o próprio nível.

- [ ] **Step 4: Run test to verify it passes**

Expected: PASS

- [ ] **Step 5: Write the failing test do gatilho completo**

```python
def test_sup_res_rejeicao_na_resistencia_gera_put():
    df = _m15_com_topos([1.1050, 1.1050])
    df = _acrescenta_vela_pavio(df, nivel=1.1050, lado="sup")   # pavio superior > 60%
    f = st.calcular_features(df, "sup_res")
    s = st.gerar_sinais(f, "sup_res", {"exp": 5, "pavio": 0.6, "min_toques": 2})
    assert s[-1] == -1
```

- [ ] **Step 6: Write the failing test de vela sem amplitude (Review Focus 3)**

```python
def test_pavio_em_vela_sem_amplitude_e_zero():
    df = _serie([1.10] * 60)                       # high == low em todas
    f = st.calcular_features(df, "sup_res")
    assert np.isfinite(f["pavio_sup"]).all() and (f["pavio_sup"] == 0).all()
    assert (st.gerar_sinais(f, "sup_res", {"exp": 5}) == 0).all()
```

- [ ] **Step 7: Write the failing test de buraco nos dados (Review Focus 2)**

```python
def test_niveis_sr_nao_atravessa_buraco_de_fim_de_semana():
    df = _com_buraco(_m15_com_topos([1.1050, 1.1050]), horas=48)
    n = st.niveis_sr(df)
    assert n.index.equals(df.index)
    assert n["toques_res"].fillna(0).max() >= 2      # níveis antigos seguem válidos
    assert not n["res"].isna().all()
```

- [ ] **Step 8: Write the failing test de série curta (Review Focus 1)**

```python
def test_sup_res_serie_curta_nao_sinaliza():
    f = st.calcular_features(_serie([1.10 + 0.0001 * i for i in range(50)]), "sup_res")
    assert (st.gerar_sinais(f, "sup_res", {"exp": 5}) == 0).all()
```

- [ ] **Step 9: Implement `_sig_sup_res`, `features_sup_res`, `precisa_sr` e o registro**

`pavio_sup = (high - max(open, close)) / (high - low)`, com `high == low` virando `0`; `pavio_inf` espelhado. Sinal `-1` quando a vela tocou `res` (`low <= res + tol` e `high >= res - tol`), `toques_res >= min_toques` e `pavio_sup > p["pavio"]`; `+1` no espelho do suporte; senão `0`. Família com `precisa_sr=True`.

- [ ] **Step 10: Register no catálogo e no teste de "ao vivo = backtest"**

```python
Estrategia("sup_res_m5", "Suporte e resistência M15 (exp 5 min)", "sup_res",
           {"exp": 5, "n_pivo": 2, "min_toques": 2, "tol_atr": 0.25, "pavio": 0.6},
           mercados=("op",),
           descricao="Nível do M15 com 2 ou mais toques; entra a favor da rejeição quando a vela "
                     "encosta com pavio longo (>60%); expiração 5 min. NÃO VALIDADA."),
```

E `("sup_res", {"exp": 5, "lado": 1, "n_pivo": 2, "min_toques": 2, "tol_atr": 0.25, "pavio": 0.6})` no `parametrize` de `test_decisao_ao_vivo_igual_backtest`.

- [ ] **Step 11: Run the full suite and verify it passes**

Run: `venv\Scripts\python.exe -m pytest tests/ -v`
Expected: PASS, os 122 antigos mais os novos. **O look-ahead da família `sup_res` é o teste que mais importa aqui.**

- [ ] **Step 12: Commit**

```bash
git add strategy.py catalogo.py tests/test_estrategias_gabriel.py tests/test_lookahead.py
git commit -m "estrategia 3: suporte e resistencia do M15 com rejeicao por pavio"
```

---

### Task 5: Script do relatório

**Files:**
- Create: `scripts/testar_tres_estrategias.py`
- Test: `tests/test_relatorio_tres.py`

**Interfaces:**
- Consumes: `gestao.aplicar_gestao`, `gestao.metricas`, `backtest.rodar`, `catalogo.obter`, `dukascopy.carregar`.
- Produces:
  - `avaliar(df, chave, payout, base, fator, max_gales, sobreposicao) -> dict` — métricas de uma estratégia num par, para um braço.
  - `montar_tabela(resultados: list[dict]) -> pd.DataFrame`
  - `por_faixa_horaria(df, chave: str, payout: float) -> list[dict]`
  - CLI: `--pares`, `--inicio`, `--fim`, `--payouts`, `--sem-download`, `--saida`.

- [ ] **Step 1: Write the failing test da tabela com dados sintéticos**

```python
def test_avaliar_devolve_as_chaves_do_relatorio():
    df = sintetico.gerar(20, seed=3)
    r = testar.avaliar(df, "ema_cross_m5", payout=0.8, base=3.0, fator=2.2,
                       max_gales=0, sobreposicao=True)
    for k in ("estrategia", "n", "acerto", "ic_baixo", "ic_alto", "breakeven",
              "veredito", "resultado", "pior_sequencia", "drawdown"):
        assert k in r
```

- [ ] **Step 2: Run test to verify it fails**

Run: `venv\Scripts\python.exe -m pytest tests/test_relatorio_tres.py -v`
Expected: FAIL — módulo inexistente

- [ ] **Step 3: Implement `avaliar` e `montar_tabela` em `scripts/testar_tres_estrategias.py`**

`avaliar` roda `backtest.rodar` (com `permitir_sobreposicao` conforme o argumento), aplica `gestao.aplicar_gestao` e devolve `gestao.metricas` acrescido de `estrategia`, `par` e `braco`.

- [ ] **Step 4: Run test to verify it passes**

Expected: PASS

- [ ] **Step 5: Write the failing test do gale compartilhado contra o separado**

```python
def test_gale_compartilhado_difere_do_separado():
    # Duas "estratégias" com perdas intercaladas: separado, cada uma começa no nível 0;
    # compartilhado, a perda de uma eleva o valor da entrada seguinte da outra.
    a = _trades_em([0, 2], wins=[0, 0])        # perde nos minutos 0 e 2
    b = _trades_em([1, 3], wins=[0, 0])        # perde nos minutos 1 e 3
    sep = [gestao.aplicar_gestao(t, 0.8, max_gales=2) for t in (a, b)]
    juntos = gestao.aplicar_gestao(pd.concat([a, b]).sort_values("entrada_hora"),
                                   0.8, max_gales=2)
    assert [v for d in sep for v in d["valor"]] == pytest.approx([3.0, 6.6, 3.0, 6.6])
    assert juntos["valor"].tolist() == pytest.approx([3.0, 6.6, 14.52, 3.0])
```

- [ ] **Step 6: Write the failing test da quebra por faixa horária (spec 5.6b)**

```python
def test_tabela_por_hora_cobre_as_24_horas():
    df = sintetico.gerar(20, seed=3)
    linhas = testar.por_faixa_horaria(df, "ema_cross_m5", payout=0.8)
    assert {l["hora"] for l in linhas} <= set(range(24))
    assert all("acerto" in l and "n" in l for l in linhas)
```

`por_faixa_horaria(df, chave, payout) -> list[dict]` agrupa os trades pela hora de `entrada_hora` (UTC) e devolve as métricas de cada hora. É a resposta ao "mesmo horário" do pedido, sem escolher a janela antes de ver o dado.

- [ ] **Step 7: Implement o modo de contador único, a quebra por hora e a saída HTML**

Tabela por estratégia × par × braço, com os dois modos de contador e as três colunas de payout (0.75, 0.80, 0.87), mais uma tabela por faixa horária. Saída em `reports/tres_estrategias.html` e `.csv`. Cada linha traz o veredito em texto.

O script é importado nos testes como `from scripts import testar_tres_estrategias as testar`; criar `scripts/__init__.py` vazio se ainda não existir.

- [ ] **Step 8: Run the full suite**

Run: `venv\Scripts\python.exe -m pytest tests/ -q`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add scripts/testar_tres_estrategias.py scripts/__init__.py tests/test_relatorio_tres.py
git commit -m "relatorio: compara as 3 estrategias nos 2 bracos de gestao"
```

---

### Task 6: Dados reais, alinhamento e leitura dos resultados

Sem código novo: é a execução do que as tarefas anteriores construíram.

**Files:** nenhum (gera `data/dukascopy/`, `reports/`)

- [ ] **Step 1: Baixar 2 anos dos 3 pares**

Run: `venv\Scripts\python.exe dukascopy.py --pares EURUSD GBPUSD AUDUSD --inicio 2024-12-21`
Expected: `data/dukascopy/<PAR>/<AAAA-MM>.csv.gz` para cada mês. Pode demorar; se cair, rodar de novo pula o que já veio.

- [ ] **Step 2: Medir o desalinhamento entre Dukascopy e IQ**

Run: `venv\Scripts\python.exe alinhamento.py`
Expected: um número de diferença entre as fontes. **Registrar o valor no relatório final** — é ele que diz o quanto confiar no resultado. Se a diferença for grande, a spec manda passar ao Caminho 3.

- [ ] **Step 3: Rodar o relatório**

Run: `venv\Scripts\python.exe scripts\testar_tres_estrategias.py --pares EURUSD GBPUSD AUDUSD --inicio 2024-12-21`
Expected: `reports/tres_estrategias.html` gerado.

- [ ] **Step 4: Ler os resultados com o Gabriel**

Sem commit: a conversa é o entregável. Para cada estratégia, dizer se o intervalo de confiança ficou todo acima, todo abaixo ou em cima do ponto de equilíbrio, e o que isso permite concluir. Nenhum ajuste de regra a partir daqui.
