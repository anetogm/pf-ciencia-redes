# Análise das alianças e da polarização nas votações da Câmara

Este projeto constrói uma rede de deputados federais a partir da concordância em votações nominais do Plenário em 2025. Dois deputados são ligados quando concordam em pelo menos 80% das votações em que ambos registraram voto explícito, com pelo menos 30 votações em comum.

## Entregas

- `notebooks/analise_rede_camara_2025.ipynb` contém o fluxo reprodutível.
- `notebooks/analise_rede_camara_2025_executado.ipynb` contém a execução validada.
- `scripts/baixar_dados_camara.py` coleta os arquivos oficiais, usa cache e mantém fallback para a API REST.
- `dados/processed/` contém os dados tratados, a rede GEXF, arestas, centralidades, comunidades e comparações.
- `figuras/` contém as figuras geradas.
- `relatorios/resumo_resultados.md` registra os resultados da execução.

## Fonte e recorte

A fonte é o portal Dados Abertos da Câmara dos Deputados. O recorte é o órgão `PLEN` no ano de 2025. O manifesto em `dados/processed/manifesto.json` registra as URLs, o filtro, as quantidades e os arquivos produzidos.

A coleta validada encontrou 2.041 registros de votação do Plenário, 429 votações com votos individuais, 170.796 registros de voto, 551 deputados e 4.126 orientações de bancada. Votos ausentes, liberados, não registrados e não comparecimento não entram no denominador da concordância.

## Métodos usados e justificativa

- **Rede de concordância ponderada**. Deputados são nós e o peso da aresta é a proporção de votos iguais. Essa representação transforma o comportamento observado nas votações em uma estrutura comparável entre pares.
- **Filtro de 30 votações comuns e peso mínimo de 0,80**. O mínimo reduz pesos instáveis e o corte destaca alianças de votação mais consistentes.
- **Grau, força, betweenness, closeness, eigenvector e PageRank**. Essas medidas descrevem volume de conexões, posição intermediária e proximidade com deputados estruturalmente relevantes.
- **Louvain e modularidade**. A detecção de comunidades permite comparar agrupamentos de votação com as siglas partidárias. NMI e ARI quantificam essa correspondência.
- **Erdős–Rényi e modelo de configuração**. As referências aleatórias ajudam a avaliar clustering, componentes e caminhos sem atribuir significado à rede observada a partir de uma única estatística.
- **Orientações de bancada**. Os registros oficiais são resumidos como contexto da votação e mantidos separados da atribuição partidária individual.
- **Jaccard entre períodos**. A separação temporal fornece uma avaliação exploratória de novas alianças com uma medida simples de vizinhança.

## Como reproduzir

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/baixar_dados_camara.py --rate-limit 0.25
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  .venv/bin/jupyter nbconvert --to notebook --execute \
  notebooks/analise_rede_camara_2025.ipynb \
  --output notebooks/analise_rede_camara_2025_executado.ipynb \
  --ExecutePreprocessor.timeout=600
```

O notebook fixa a semente 42. A visualização usa uma subrede das arestas mais fortes para manter o custo baixo, enquanto as métricas são calculadas na rede completa. A avaliação de novas alianças usa uma amostra fixa de pares e reporta ROC-AUC e average precision.

## Resultados principais da execução validada

- Rede principal com 551 nós e 45.936 arestas.
- Modularidade Louvain 0,4452.
- NMI entre comunidades e partido 0,3576 e ARI 0,2055.
- Concordância média nas arestas fortes intrapartidárias 0,9150 e entre partidos 0,8725.
- ROC-AUC de Jaccard para novas arestas 0,6757 e average precision 0,6485.

Os resultados são descritivos. Partido é resumido pela moda observada para cada deputado, pois 14 deputados mudam de sigla durante o ano. O peso de concordância não mede causalidade, liderança ou influência política.

## Uso de Inteligência Artificial

Utilizei o Codex para apoiar a organização do notebook e a revisão de código. A coleta, as regras de filtragem, a execução, a validação e as conclusões foram revisadas pelos autores.
