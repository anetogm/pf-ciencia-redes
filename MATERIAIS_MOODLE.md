# Conteúdos da disciplina aplicados

A proposta do PDF define uma rede de deputados baseada na concordância em votações nominais do Plenário de 2025. O notebook aplica os conteúdos que respondem diretamente às perguntas sobre coesão partidária, comunidades e pontes entre grupos.

| Conteúdo | Aplicação | Observação |
|---|---|---|
| Teoria dos grafos | Grafo simples, não direcionado e ponderado. Nós são deputados. Arestas têm peso de concordância. | Inclui número de nós, arestas, densidade e componentes conexos. |
| Modelos de redes | Erdős–Rényi com o mesmo número de nós e arestas e modelo de configuração com a sequência de graus. | Servem como referências estruturais para clustering e caminhos. |
| Centralidades | Grau, força, betweenness, closeness, eigenvector e PageRank. | Betweenness usa distância inversa `1/peso` para manter distâncias positivas. |
| Comunidades | Louvain ponderado, modularidade, NMI e ARI contra o partido. | Mostra em que medida os grupos de votação atravessam as siglas partidárias. |
| k-cliques | Mantido como célula opcional. | A enumeração foi desativada na execução principal porque a rede densa torna o custo combinatório alto. |
| Link prediction | Separação temporal pela mediana, amostragem fixa de pares, similaridade de Jaccard e ROC-AUC/average precision. | A extensão usa novas arestas fortes entre períodos, sem transformar ausência de voto em concordância. |
| Orientações de bancada | Coleta e resumo dos registros de orientação por votação. | Não são ligadas artificialmente a cada deputado porque a fonte não traz filiação histórica completa por sessão. |
| Redes neurais de grafos | Não usadas na entrega principal. | A pergunta é estrutural e interpretável. Uma GNN seria uma extensão posterior com divisão de arestas e controle de vazamento. |

## Regras de dados

- O recorte usa os registros `PLEN` de 2025.
- São usados os tipos explícitos `Sim`, `Não`, `Abstenção`, `Obstrução` e `Art. 17`.
- Ausência, liberação e não comparecimento são excluídos do denominador.
- A rede principal exige 30 votações em comum e peso mínimo de 0,80.
- O partido do nó é a moda das siglas observadas no ano. Isso reduz o efeito de mudanças de legenda e deve ser lido como uma convenção descritiva.
- A coleta dos CSVs anuais e das orientações mantém cache e manifesto em `dados/raw` e `dados/processed`.
