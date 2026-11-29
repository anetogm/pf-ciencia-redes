# Análise das alianças e da polarização nas votações da Câmara

Projeto final de Ciência das Redes baseado na proposta do PDF entregue no Moodle. A rede tem deputados federais como nós e uma aresta entre dois deputados quando eles concordam em pelo menos 80% das votações nominais em que ambos registraram voto explícito, com pelo menos 30 votações em comum.

## Entregas

- `notebooks/analise_rede_camara_2025.ipynb` contém o fluxo reprodutível.
- `notebooks/analise_rede_camara_2025_executado.ipynb` é a execução validada.
- `scripts/baixar_dados_camara.py` coleta os CSVs anuais oficiais, usa cache e mantém fallback para a API REST.
- `dados/processed/` contém os votos, votações, orientações, rede GEXF, arestas, centralidades, comunidades e comparações.
- `figuras/` contém as figuras geradas.
- `relatorios/resumo_resultados.md` registra os resultados da execução.
- `MATERIAIS_MOODLE.md` documenta quais conteúdos da disciplina foram aplicados e quais ficaram como extensões opcionais.

## Fonte e recorte

A fonte é o portal Dados Abertos da Câmara dos Deputados. O recorte é o órgão `PLEN` no ano de 2025. O manifesto em `dados/processed/manifesto.json` registra as URLs, o filtro, as quantidades e os arquivos produzidos.

A coleta validada encontrou 2.041 registros de votação do Plenário, 429 votações com votos individuais, 170.796 registros de voto, 551 deputados e 4.126 orientações de bancada. Votos ausentes, liberados, não registrados e não comparecimento não entram no denominador da concordância.

## Como reproduzir

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/baixar_dados_camara.py --rate-limit 0.25
.venv/bin/python scripts/criar_notebook.py
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  .venv/bin/jupyter nbconvert --to notebook --execute \
  notebooks/analise_rede_camara_2025.ipynb \
  --output notebooks/analise_rede_camara_2025_executado.ipynb \
  --ExecutePreprocessor.timeout=600
```

O notebook fixa a semente 42. A visualização usa uma subrede das arestas mais fortes para manter o custo baixo, enquanto as métricas são calculadas na rede completa. A análise de k-cliques fica desativada por padrão porque a rede densa torna essa enumeração combinatória. A avaliação de link prediction usa uma amostra fixa de pares e reporta ROC-AUC e average precision.

## Resultados principais da execução validada

- Rede principal com 551 nós e 45.936 arestas.
- Modularidade Louvain 0,4452.
- NMI entre comunidades e partido 0,3576 e ARI 0,2055.
- Concordância média nas arestas fortes intrapartidárias 0,9150 e entre partidos 0,8725.
- ROC-AUC de Jaccard para novas arestas 0,6757 e average precision 0,6485.

Os resultados são descritivos. Partido é resumido pela moda observada para cada deputado, pois 14 deputados mudam de sigla durante o ano. O peso de concordância não mede causalidade, liderança ou influência política.

## Uso de inteligência artificial

Foi utilizada uma ferramenta de IA para auxiliar na organização do notebook, revisão de código e interpretação inicial dos conteúdos da disciplina. A coleta, as regras de filtragem, a implementação, a execução e a validação dos resultados foram conferidas no ambiente local. As decisões metodológicas e as conclusões devem ser revisadas pelos autores antes da entrega.
