# Três estratégias próprias + comparação de gestão (sem gale × 2 gales)

Data: 21/12/2026
Autor do pedido: Gabriel
Estado: aguardando aprovação

## 1. Intenção e porquê

Gabriel quer descobrir se alguma das **três estratégias que ele escolheu** tem
vantagem real em opções binárias, e **qual gestão de risco aproveita melhor**
cada uma: sem gale, ou com até 2 gales.

O robô IQBOT-QuantLab hoje só sabe operar as estratégias do autor original
(reversão de 5 min, "humor dos traders", reabertura do OTC). As três estratégias
de Gabriel não existem no código.

O porquê por trás: antes de arriscar dinheiro, ele quer **evidência estatística**.
Nenhuma das estratégias tem vantagem comprovada, e tudo que já foi medido neste
projeto ficou em torno de 50% de acerto — abaixo do ponto de equilíbrio de 55,6%
que um payout de 80% exige. O teste existe para descobrir isso de forma barata.

Decisão tomada na conversa: **backtest primeiro**, com velas da **Dukascopy**
(Caminho 1), antes de qualquer operação ao vivo.

## 2. Metas, não-metas e anti-metas

**Metas**

- As três estratégias implementadas dentro do robô, funcionando no backtest
  **e** ao vivo com o mesmo código (como todas as outras do projeto).
- Rodar as três **simultaneamente**, inclusive com entradas sobrepostas.
- Três pares de moedas comuns: **EURUSD, GBPUSD, AUDUSD**.
- Cada sinal medido sob **duas gestões em paralelo**: sem gale e com até 2 gales.
- Um relatório que compare estratégia × par × gestão, com acerto, intervalo de
  confiança, resultado financeiro e distância do ponto de equilíbrio.
- Medir o desalinhamento entre o preço da Dukascopy e o da IQ Option.

**Não-metas (ficam para depois)**

- Operar ao vivo na conta demo. É a fase seguinte, com decisão própria.
- Conta REAL. Fora de questão nesta etapa.
- Otimizar parâmetros procurando o melhor conjunto. Isso é caça a padrão em
  ruído; os parâmetros são os que Gabriel definiu.
- Mexer nas estratégias do autor original.

**Anti-metas (fracasso mesmo que "funcione")**

- Um resultado bonito que venha de **olhar o futuro** (look-ahead). Pior que não
  ter resultado, porque convence.
- Ajustar regras até o número ficar bom.
- Apresentar acerto sem intervalo de confiança e sem o ponto de equilíbrio ao
  lado — número isolado engana.
- Tratar um resultado de Dukascopy como se fosse o resultado na IQ.

## 3. Restrições

- **Causalidade obrigatória.** `tests/test_lookahead.py` roda contra *toda*
  família registrada em `strategy.FAMILIAS`. As três novas serão testadas
  automaticamente: nenhuma feature pode mudar quando se acrescenta dado futuro.
- **A mesma função decide no backtest e ao vivo** (regra de ouro do projeto,
  `strategy.py`). Nada de lógica duplicada.
- Os dados da Dukascopy são preço **BID**, horário UTC; quem liquida a opção é o
  preço da IQ. O projeto traz `alinhamento.py` para medir a diferença.
- Expiração ≥ 15 min só entra em vela que abre em múltiplo de 15 (`backtest.py`).
- Python 3.15 no computador do Gabriel; pandas recente (há avisos de
  depreciação `DatetimeIndex.dayofweek` em `sintetico.py`, pré-existentes).

## 4. Abordagens consideradas

**Onde as estratégias vivem** (decisão minha, declarada a Gabriel):

- **Famílias novas em `strategy.py` + registro em `catalogo.py` — escolhida.**
  Ganha backtest, operação ao vivo, painel e testes de look-ahead de graça.
- Script separado fora da arquitetura — descartada: jogaria fora o backtest e
  obrigaria a reescrever a lógica para operar ao vivo, criando duas versões da
  mesma regra (exatamente o que a regra de ouro do projeto proíbe).

**Fonte das velas** (escolha de Gabriel, em mensagem própria):

- **Caminho 1 — Dukascopy — escolhido.** `dukascopy.py` baixa anos de velas M1
  sem login. Dá dezenas de milhares de operações simuladas por estratégia.
  Troca: o preço não é o da IQ; mitigado medindo o alinhamento.
- Caminho 2 — velas da própria IQ. Mais fiel ao preço que liquida, mas a IQ
  entrega poucos dias de histórico e exige conectar e digitar a senha a cada
  coleta; a amostra não chegaria nem aos 200 por estratégia sem esperar dias.
- Caminho 3 — as duas fontes combinadas. Mais trabalho; só compensa se o
  alinhamento der ruim. Fica como plano B, acionado pelo resultado da medição.

**Como comparar as duas gestões:**

- **Pós-processamento sobre os trades do backtest — escolhida.** Descobri que o
  gale deste robô não força entrada na vela seguinte à perda: ele apenas
  multiplica o valor da **próxima entrada que aparecer** (`risk.py`,
  `valor_entrada` + `registrar_resultado`). Isso é reproduzível com exatidão
  aplicando a regra de valor sobre a sequência de operações, e no backtest sai
  de graça: os dois braços vêm da mesma simulação, perfeitamente pareados.
- Duplicar cada entrada de verdade (pedido original de Gabriel, premissa 3.2.1)
  — desnecessária no backtest. Fica reservada para a fase ao vivo, onde a
  pergunta volta a valer.

## 5. O desenho

### 5.1 Estratégia 1 — Tendência com médias (família `ema_cross`)

Features novas em `features_base`, com períodos fixos 9 e 21:

```
ema_dif     = EMA(close, 9) - EMA(close, 21)
ema_dif_ant = ema_dif deslocado 1 vela
```

Regra do sinal:

- **CALL (+1)** quando `ema_dif > 0` e `ema_dif_ant <= 0` (cruzamento para cima)
- **PUT (-1)** quando `ema_dif < 0` e `ema_dif_ant >= 0` (cruzamento para baixo)
- caso contrário, 0

Parâmetros: `{exp: 5, lado: 1}`. Entradas no catálogo: expiração **5** e **15**
minutos ("períodos mais longos", pedido de Gabriel).

> Ponto a confirmar com Gabriel: entendi "testar também em períodos mais longos
> (15 minutos ou mais)" como **expiração** mais longa, não como médias mais
> longas. Se ele quis médias (ex.: 21/50), é só acrescentar outra entrada no
> catálogo.

### 5.2 Estratégia 2 — Reversão com RSI e Bollinger (família `rsi_boll`)

Reusa duas features que **já existem** em `features_base`:

- `v_boll`: +1 se `close < média20 - 2·desvio20`; -1 se `close > média20 + 2·desvio20`
- `v_rsi`: +1 se `RSI(14) < 30`; -1 se `RSI(14) > 70`

Regra do sinal: entra só quando os dois concordam.

- **CALL (+1)** se `v_boll == +1` e `v_rsi == +1` (fechou abaixo da banda
  inferior **e** RSI abaixo de 30)
- **PUT (-1)** se `v_boll == -1` e `v_rsi == -1`
- caso contrário, 0

É exatamente a regra que Gabriel descreveu. Parâmetros: `{exp: 5, lado: 1}`.

### 5.3 Estratégia 3 — Suporte e resistência no M15 (família `sup_res`)

A mais subjetiva das três. "Níveis onde o preço já reagiu duas vezes" e "vela com
pavio longo no nível" precisam virar regras exatas. Proposta:

**Achar os níveis (no M15, de forma causal):**

1. Reamostrar as velas M1 em M15, usando **somente velas M15 já fechadas** (a
   última, se incompleta, é descartada — exigência do teste de look-ahead).
2. Um topo é uma vela M15 cujo `high` é o maior entre as **2 anteriores e as 2
   posteriores**; um fundo, o espelho com `low`. O pivô só é **confirmado 2
   velas M15 depois** (30 min de atraso) — é isso que o mantém causal.
3. Agrupar pivôs cujos preços fiquem a menos de **0,5 × ATR(14) do M15** uns dos
   outros. Cada grupo é um nível, com um preço (mediana) e uma contagem de
   toques.
4. Um nível **só vale quando tem 2 ou mais toques** — a "reação duas vezes" que
   Gabriel pediu. Níveis param de valer após **5 dias** sem novo toque.

**Gatilho (na vela M1 fechada):**

- A vela **tocou** o nível: `low ≤ nível ≤ high`, com tolerância de 0,25 × ATR.
- E **rejeitou** com pavio longo, medido sobre o tamanho total da vela:
  - pavio **superior** > 60% → rejeição de resistência → **PUT (-1)**
  - pavio **inferior** > 60% → rejeição de suporte → **CALL (+1)**

Parâmetros: `{n_pivo: 2, min_toques: 2, tol_atr: 0.25, pavio: 0.6, exp: 5}`.

### 5.4 Entradas simultâneas

`backtest.simular` já aceita `permitir_sobreposicao=True`. Usado para honrar a
premissa 1 (entradas simultâneas liberadas). O relatório traz também a versão
sem sobreposição, para Gabriel ver o quanto isso muda.

### 5.5 Os dois braços de gestão (módulo novo `gestao.py`)

Função `simular_gestao(trades, payout, base, fator, max_gales, max_entrada)`,
aplicada sobre os trades em ordem de entrada:

- **Braço A — sem gale:** toda entrada vale `base`.
- **Braço B — até 2 gales:** valor = `base × fator^nível`. Depois de uma perda, o
  nível sobe 1 (teto 2); numa vitória, volta a 0; num empate, fica onde está
  (é o que `risk.registrar_resultado` faz hoje).

Por operação: `+valor × payout` se ganhou, `-valor` se perdeu, `0` se empatou.

**Alerta que o relatório precisa dar:** hoje o `config.yaml` tem
`entrada: 3.00` e `max_entrada: 3.00`, e `risk.valor_entrada` faz
`min(valor, max_entrada)`. Com essa trava, o gale **não acontece** — o braço B
seria idêntico ao A. O relatório mostra os dois casos (com e sem a trava) e diz
qual `max_entrada` o braço B exigiria: com fator 2,2 e 2 gales, `3,00 × 2,2² ≈ 14,52`.

### 5.6 Decisões que tomei pelo construtor

Quatro pontos o pedido não resolve. Decidi assim, com o motivo; Gabriel corrige
o que discordar.

**a) O gale é contado por estratégia e por par, separadamente.**
No robô de hoje existe **um único** contador de gale para tudo
(`risk.gale_atual`), então uma perda da estratégia 1 em EURUSD faria a próxima
entrada da estratégia 2 em GBPUSD sair dobrada. Isso embaralharia justamente o
que Gabriel quer medir. Como o objetivo é saber **qual estratégia aproveita
melhor cada gestão**, cada combinação estratégia × par recebe seu próprio
contador. O relatório também traz a versão com contador único compartilhado,
porque é o que o robô faria ao vivo sem alteração — e a diferença entre as duas
é, por si só, um resultado a mostrar.

**b) Sem filtro de horário, mas com a quebra por faixa horária no relatório.**
Gabriel pediu "mesmo ativo e horário". Como ele não definiu uma janela para
estas três, operar o mercado inteiro (segunda a sexta, 24h) dá a amostra maior;
e o relatório mostra o acerto por faixa de horário, o que responde a pergunta
sem precisar escolher a janela antes de ver o dado. Recortar a janela depois,
olhando o resultado, seria caçar padrão em ruído e não será feito.

**c) Período e valores.** Dois anos de velas (21/12/2024 a 21/12/2026), valor
base de **3,00** (o do `config.yaml` atual) e fator de gale **2,2** (idem). Como
o resultado financeiro é proporcional ao valor base, o relatório também traz o
resultado em "unidades de entrada", que não depende dessa escolha.

**d) Nomes dos pares.** A Dukascopy usa `EURUSD`; a IQ Option usa `EURUSD-op`.
A conversão fica no script do relatório, e o catálogo registra as estratégias
para o mercado `op`, como as do autor.

### 5.7 Métricas do relatório

Por estratégia × par × braço:

- número de operações e de empates
- acerto, sem contar empates, com **intervalo de confiança de 95% (Wilson)**
- **ponto de equilíbrio** `1/(1+payout)` ao lado (55,6% para payout de 80%)
- resultado financeiro acumulado
- pior sequência de perdas e maior queda acumulada (drawdown)
- sensibilidade a payout de **75%, 80% e 87%** (faixa citada no `config.yaml`)

O veredito de cada linha é explícito: o intervalo de confiança fica **inteiro
acima** do ponto de equilíbrio, **inteiro abaixo**, ou **em cima** (indefinido).

### 5.8 Entregáveis

| Arquivo | O que é |
|---|---|
| `strategy.py` | 3 famílias novas + features de apoio |
| `catalogo.py` | registro das novas estratégias |
| `gestao.py` | simulação dos dois braços de gale |
| `scripts/testar_tres_estrategias.py` | baixa os dados, roda tudo, gera o relatório |
| `tests/test_estrategias_gabriel.py` | testes das 3 regras com dados construídos |
| `tests/test_gestao.py` | testes dos dois braços com sequências conhecidas |
| `tests/test_lookahead.py` | acrescentar as 3 à lista de "ao vivo = backtest" |
| `reports/tres_estrategias.html` | o relatório gerado |

### 5.9 Ordem de execução

1. `gestao.py` + testes (independente, começa por aqui).
2. Família `ema_cross` + testes.
3. Família `rsi_boll` + testes.
4. Família `sup_res` + testes (a mais pesada).
5. Baixar 2 anos de Dukascopy dos 3 pares.
6. Rodar `alinhamento.py` e reportar o desalinhamento.
7. Script do relatório e leitura dos resultados juntos.

## 6. O que fica com quem constrói

- Como vetorizar os níveis de suporte e resistência com desempenho aceitável
  sobre ~700 mil velas por par.
- Formato exato da tabela e do HTML do relatório.
- Onde guardar os dados da Dukascopy (o padrão do projeto é
  `data/dukascopy/<PAR>/<AAAA-MM>.csv.gz`).
- Se vale cachear as features entre as três estratégias (o mesmo
  `features_base` serve às três).

## 7. Riscos

| Risco | O que fazer |
|---|---|
| Preço Dukascopy ≠ preço IQ | medir com `alinhamento.py` antes de concluir qualquer coisa; se a diferença for grande, passar ao Caminho 3 |
| Look-ahead na estratégia 3 | pivô só confirmado 2 velas M15 depois; velas M15 incompletas descartadas; o teste do projeto cobre |
| Estratégia 3 gerar poucas entradas | reportar o número de operações; se for baixo, o resultado não conclui nada e isso precisa ficar dito |
| Tentação de ajustar regra pelo resultado | parâmetros congelados antes de rodar; qualquer mudança vira uma linha nova, não substitui a anterior |
| Expiração de 15 min ter poucas entradas | restrição de múltiplos de 15 do `backtest.py`; relatar a contagem |
