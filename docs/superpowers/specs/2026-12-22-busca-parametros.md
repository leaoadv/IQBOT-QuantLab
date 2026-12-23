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

## Correcao: a janela e MUITO maior (medido em 23/12/2026)

O palpite acima de "~05h-16h30 BRT" estava errado, e o log do robo ao vivo
corrigiu. Na madrugada de 22 para 23/12 os pares -op reabriram entre
**22:58 e 23:01 BRT** -- nao de manha. A contagem subiu em ondas, como o
pregao mundial: 10 pares as 23:01, 15 as 01:03, 19 as 04:01 BRT.

Juntando com o fechamento medido em 22/12 (~16h30 BRT), a janela e de cerca de
**17,5 horas por dia**, nao 11. A previsao de "metade do ritmo do backtest"
acima e, portanto, pessimista demais; nao a corrigi em numero porque uma noite
nao basta para fixar a densidade real.

## Os dois pares nao sao duas apostas (medido em 23/12/2026)

Na primeira noite ao vivo, a rsi_boll_m15 disparou UMA vez (01:00 BRT) e
disparou nos DOIS pares no mesmo minuto, na mesma direcao. As duas ordens
perderam juntas. Fui medir se isso e coincidencia: nao e.

Na janela de 92.738 minutos em que ha vela dos dois pares:

- sinal so no EURUSD: 2.125
- sinal so no GBPUSD: 2.026
- sinal nos DOIS no mesmo minuto: **1.192**
- esperado por acaso, se fossem independentes: **115**
- razao observado/esperado: **10,4x**
- dos 1.192 simultaneos, apontam para a mesma direcao: **1.191 (99,9%)**

Ou seja, **35,9%** das entradas do EURUSD acontecem junto com uma entrada igual
no GBPUSD. Faz sentido: os dois sao pares contra o dolar, e a rsi_boll le
sobrecompra/sobrevenda -- quando o dolar se mexe, os dois esticam juntos.

Consequencias, com numero:

- Um disparo simultaneo nao e 2 apostas de 3,00; e ~1 aposta de 6,00. Isso
  infla o desvio-padrao do acumulado em **1,17x**. O 2-sigma em 1.000 entradas
  sobe de 180 para **210** -- ainda abaixo do teto de 300, entao a configuracao
  de risco continua valendo (era o que esse teto tinha de cobrir).
- Para INFORMACAO, porem, um par simultaneo vale ~1 observacao, nao 2. A amostra
  efetiva e **81,8%** do nominal: para valer 1.000 operacoes independentes,
  precisamos de **~1.223** operacoes registradas.

Nao mexi na configuracao por causa disso: o robo tomar as duas pontas e
alavancagem, nao erro, e o teto de risco cobre. O ajuste e na ANALISE -- ao
julgar o acerto, um minuto com entrada nos dois pares conta como uma observacao.
