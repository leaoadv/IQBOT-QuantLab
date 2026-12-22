# Busca de parâmetros das três estratégias — registro prévio

Escrito **antes** de rodar qualquer medição. Serve para que o resultado não possa
ser escolhido depois de visto.

## Por que um registro prévio

Procurar a melhor configuração num espaço grande e relatar a vencedora produz um
número bonito e falso. Nesta mesma sessão isso já aconteceu: a melhor hora do
GBPUSD deu 63,9% na busca e 48,7% fora da amostra. A defesa não é desconfiar do
resultado depois; é amarrar as regras antes.

## O que varia

As três estratégias hoje calculam os indicadores em velas de **1 minuto** e
mudam só a expiração (`exp`, em minutos). O tamanho da vela que o indicador
enxerga nunca foi testado — é a dimensão mais promissora, e a menos explorada.

| Dimensão | Valores |
|---|---|
| `vela` (velas que o indicador vê) | 1, 5, 15 min |
| `exp` (expiração, em minutos) | pareado com a vela: (1,1) (1,5) (5,5) (5,15) (15,15) |

Pares (vela, exp) em vez do produto cartesiano: expirar muito antes de a vela do
indicador fechar mede outra coisa. São 5 combinações, não 9.

### ema_cross — (rápida, lenta)
`(5,21) (9,21) (9,34) (12,34) (20,50)` → 5 × 5 = **25 testes**
Hoje: 9/21 em vela de 1 min.

### rsi_boll — (período do RSI, limiares) × (Bollinger)
RSI `7, 14` × limiar `(20,80) (30,70)` × Bollinger `(20, 2.0)` → 4 × 5 = **20 testes**
Hoje: RSI 14 com 30/70, Bollinger 20 com 2,0.

### sup_res — níveis do M15
`n_pivo (2,3)` × `tol_atr (0.25,0.5)` × `min_toques (2)` × `pavio (0.5,0.6)`
→ 8 × 5 = **40 testes**
Hoje: n_pivo 2, tol_atr 0,25, min_toques 2, pavio 0,6.

**Total: 85 testes.** A 5%, esperam-se ~4 falsos positivos. Grade pequena de
propósito: cada teste a mais endurece a correção e enfraquece o que for real.

## Onde cada coisa é medida

- **Busca:** EURUSD, primeira metade do período. Só aqui se escolhe.
- **Validação 1:** EURUSD, segunda metade. Tocada uma vez.
- **Validação 2:** GBPUSD inteiro. Não participa da busca.

Duas validações independentes: uma no tempo, outra no ativo.

## Regras de decisão (fixadas agora)

1. Configuração com menos de **300 operações** na busca é descartada: amostra
   pequena vence por ruído.
2. Ranqueia-se por acerto na busca; passam as **3 melhores de cada família**.
3. Uma configuração é **APROVADA** só se, nas DUAS validações, o limite inferior
   do IC de 95% ficar **acima do ponto de equilíbrio** (55,6% com payout 0,80).
4. Aplica-se Benjamini-Hochberg (q = 0,10) sobre os 85 p-valores da busca; o
   resultado entra no relatório mesmo que nada sobreviva.
5. O ponto de equilíbrio é 55,6% (payout 0,80, o que a IQ paga nesses pares).
   Resultados com 0,90 entram como referência, nunca como critério.

## O que conta como fracasso

Nenhuma configuração aprovada. Esse é o resultado mais provável e será relatado
como resultado, não como "quase lá".

## Janela de negociacao dos pares -op (medido em 22/12/2026)

Os nove pares `-op` de moedas (EURUSD, GBPUSD, EURJPY, GBPJPY, USDJPY, NZDUSD,
EURCHF, GBPCHF e XRPUSD) sairam dos DOIS livros entre 16:27 e 17:07 BRT. Depois
disso nao havia nenhum par `-op` de moeda aberto no binary. O coletor seguia
funcionando (266 linhas por leitura), entao foi fechamento, nao falha.

A hora de ABERTURA nao foi medida: a coleta comecou as 13h BRT com os pares ja
abertos. E a observacao e de UM dia, na semana do Natal, entao pode nao ser o
horario normal.

Por que isso importa: os sinais da rsi_boll se espalham quase por igual pelas 24
horas (de 143 a 261 entradas por hora UTC, em 4.692 operacoes do EURUSD), ou
seja, NAO se concentram no horario de mercado. Logo a densidade de 10,3
operacoes/dia/par medida no backtest supoe 24 horas disponiveis. Com a janela da
IQ, boa parte dessas operacoes simplesmente nao existe ao vivo:

- 14,6% das entradas caem a partir das 20h UTC (17h BRT), ja fechado hoje;
- 36,1% caem antes das 08h UTC (05h BRT), provavelmente fechado tambem.

Se a janela for mesmo ~05h-16h30 BRT, o teste ao vivo acumula amostra a cerca de
METADE do ritmo que o backtest sugere: algo como 5 operacoes/dia/par.
