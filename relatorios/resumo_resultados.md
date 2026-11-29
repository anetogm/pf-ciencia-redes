# Resumo da análise

- Votações nominais analisadas: 428
- Deputados na base: 551
- Rede com limiar de concordância 0.80: 551 nós e 45,936 arestas
- Modularidade Louvain: 0.4452
- NMI entre comunidades e partidos: 0.3576
- ARI entre comunidades e partidos: 0.2055
- Concordância média em arestas intrapartidárias: 0.9150
- Concordância média em arestas entre partidos: 0.8725

## Deputados com maior betweenness

     nomeDeputado siglaPartido  betweenness  participacao_comunidades  fracao_forca_interpartidaria
      Arthur Lira           PP     0.141184                  0.633837                      0.829575
   Altineu Côrtes           PL     0.092240                  0.584386                      0.740343
Professora Goreth          PDT     0.078755                  0.552623                      0.946235
Guilherme Derrite           PP     0.050419                  0.233641                      0.898627
    Elmano Férrer           PP     0.045349                  0.111742                      0.835310
       Fabio Reis          PSD     0.029872                  0.551707                      0.895196
      Pinheirinho           PP     0.024731                  0.308018                      0.795268
   Lázaro Botelho           PP     0.024671                  0.237948                      0.867304
  Marcelo Queiroz           PP     0.024130                  0.591792                      0.896770
 Elcione Barbalho          MDB     0.023981                  0.540500                      0.913759

## Limitações

- Ausência, liberação e não comparecimento são excluídos do denominador.
- O limiar de 80% e o mínimo de 30 votações em comum são escolhas analíticas.
- A comparação com modelos nulos usa a projeção não ponderada da rede.
- A avaliação de link prediction depende da definição de aresta forte em cada metade temporal.
