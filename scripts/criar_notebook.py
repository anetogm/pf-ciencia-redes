from pathlib import Path
import nbformat as nbf

root = Path('/home/antonio/Documentos/Faculdade/periodo-8/ciencia-redes/projetos/projeto-final')
nb = nbf.v4.new_notebook()
nb['metadata'] = {
    'kernelspec': {'display_name': 'Python 3 (projeto-final)', 'language': 'python', 'name': 'python3'},
    'language_info': {'name': 'python', 'version': '3.13'}
}

cells = []
def md(text): cells.append(nbf.v4.new_markdown_cell(text))
def code(text): cells.append(nbf.v4.new_code_cell(text))

md('''# Alianças e polarização nas votações da Câmara\n\n**Projeto final de Ciência das Redes**\n\nEste notebook constrói uma rede de deputados federais a partir da concordância em votações nominais do Plenário em 2025. Os dados são coletados da API oficial [Dados Abertos da Câmara](https://dadosabertos.camara.leg.br/).\n\nA análise aplica os conteúdos da disciplina que são diretamente pertinentes ao problema. A rede é ponderada e não direcionada, com pesos de concordância. São calculados modelos nulos, centralidades, comunidades, coesão intrapartidária, conexões entre partidos e uma avaliação de predição de novas alianças entre períodos. Redes neurais de grafos não são usadas porque o objetivo é interpretação estrutural e não há um alvo supervisionado adicional que justificasse sua complexidade.''')
md('''## Perguntas de pesquisa\n\n1. Deputados do mesmo partido votam mais juntos do que deputados de partidos diferentes?\n2. As comunidades de votação coincidem com os partidos ou atravessam essas fronteiras?\n3. Quais deputados conectam comunidades e partidos distintos?\n4. A estrutura observada é diferente de redes aleatórias com tamanho comparável?\n5. A estrutura do primeiro período ajuda a antecipar alianças fortes no período seguinte?''')
code('''from pathlib import Path\nimport json\nimport math\nimport random\nimport subprocess\nimport sys\n\nimport numpy as np\nimport pandas as pd\nimport networkx as nx\nimport matplotlib.pyplot as plt\nimport seaborn as sns\n\nfrom sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score, roc_auc_score, average_precision_score\n\nSEED = 42\nrandom.seed(SEED)\nnp.random.seed(SEED)\nsns.set_theme(style="whitegrid", context="notebook")\n\nROOT = Path.cwd()\nif not (ROOT / "dados").exists() and (ROOT.parent / "dados").exists():\n    ROOT = ROOT.parent\nRAW = ROOT / "dados" / "raw"\nPROCESSED = ROOT / "dados" / "processed"\nFIGURES = ROOT / "figuras"\nREPORTS = ROOT / "relatorios"\nfor folder in (RAW, PROCESSED, FIGURES, REPORTS):\n    folder.mkdir(parents=True, exist_ok=True)\n\nprint("Projeto:", ROOT)\nprint("NetworkX:", nx.__version__)''')
md('''## 1. Aquisição e leitura dos dados\n\nA coleta é mantida em um script separado para permitir atualização sem perder o cache local. O notebook usa somente os arquivos processados pelo coletor. Execute a célula seguinte quando precisar atualizar os dados.''')
code('''COLLECTOR = ROOT / "scripts" / "baixar_dados_camara.py"
VOTES_FILE = PROCESSED / "votos_individuais_2025.csv"

if not VOTES_FILE.exists():
    print("Dados ainda não encontrados. Executando o coletor...")
    subprocess.run([sys.executable, str(COLLECTOR)], cwd=ROOT, check=True)

with open(PROCESSED / "manifesto.json", encoding="utf-8") as f:
    manifest = json.load(f)

votes = pd.read_csv(VOTES_FILE, low_memory=False)
votes = votes.rename(columns={
    "deputado_nome": "nomeDeputado",
    "deputado_siglaPartido": "siglaPartido",
    "deputado_siglaUf": "siglaUf",
    "deputado_idLegislatura": "idLegislatura",
    "dataHoraVoto": "dataRegistroVoto",
})
for col in ("dataVotacao", "dataRegistroVoto"):
    if col in votes.columns:
        votes[col] = pd.to_datetime(votes[col], errors="coerce")
votacoes = pd.read_csv(PROCESSED / "votacoes_plenario_2025.csv", low_memory=False)
for col in ("data", "dataHoraRegistro"):
    if col in votacoes.columns:
        votacoes[col] = pd.to_datetime(votacoes[col], errors="coerce")
orientacoes_path = PROCESSED / "orientacoes_bancada_2025.csv"
orientacoes = pd.read_csv(orientacoes_path) if orientacoes_path.exists() else pd.DataFrame()

print("Manifesto:")
print(json.dumps(manifest, ensure_ascii=False, indent=2)[:2000])
print("\\nVotos:", votes.shape, "Votações:", votacoes.shape, "Orientações:", orientacoes.shape)
votes.head()''')
md('''## 2. Auditoria dos dados\n\nCada linha representa o voto de um deputado em uma votação. A auditoria verifica identificadores, duplicidades, datas, valores de voto e consistência do partido registrado na própria resposta da Câmara.''')
code('''required_vote_cols = {"idVotacao", "idDeputado", "nomeDeputado", "siglaPartido", "tipoVoto", "dataVotacao"}\nmissing = required_vote_cols - set(votes.columns)\nassert not missing, f"Colunas ausentes: {sorted(missing)}"\nassert votes["idVotacao"].notna().all()\nassert votes["idDeputado"].notna().all()\nassert not votes.duplicated(["idVotacao", "idDeputado"]).any(), "Há votos duplicados por votação e deputado"\nassert votes["dataVotacao"].dt.year.dropna().eq(2025).all()\n\nprint("Votações nominais:", votes["idVotacao"].nunique())\nprint("Deputados:", votes["idDeputado"].nunique())\nprint("Período:", votes["dataVotacao"].min().date(), "a", votes["dataVotacao"].max().date())\nprint("\\nTipos de voto:")\nprint(votes["tipoVoto"].value_counts(dropna=False).to_string())\n\n# Preservamos apenas votos explícitos para a concordância. Ausência, liberação e não comparecimento não são tratados como concordância.\nEXPLICIT = {"Sim", "Não", "Abstenção", "Obstrução", "Art. 17"}\nvotes_explicit = votes[votes["tipoVoto"].isin(EXPLICIT)].copy()\nprint("\\nVotos explícitos usados:", len(votes_explicit), "de", len(votes))\nassert len(votes_explicit) > 0''')
md('''## 3. Orientações de bancada como contexto

As orientações são preservadas como uma camada contextual. Elas identificam a posição de bancadas e blocos em cada votação, mas não são usadas para inventar filiações individuais, porque a fonte não fornece uma filiação histórica completa de cada deputado em cada sessão.
''')
code('''if not orientacoes.empty:
    orientation_summary = (orientacoes.groupby("orientacao").size().rename("registros").reset_index())
    orientation_summary["proporcao"] = orientation_summary["registros"] / orientation_summary["registros"].sum()
    orientation_summary.to_csv(PROCESSED / "orientacoes_resumo_2025.csv", index=False)
    print(orientation_summary.to_string(index=False))
else:
    orientation_summary = pd.DataFrame()
    print("Nenhuma orientação de bancada disponível no recorte")''')
md('''## 3. Construção da rede de concordância\n\nPara cada par de deputados, o peso é\n\n\\[ w_{ij} = \\frac{\\#\\{v: voto_{iv}=voto_{jv}\\}}{\\#\\{v: ambos votaram explicitamente em v\\}}. \\]\n\nA aresta só é criada quando há pelo menos 30 votações em comum e concordância de pelo menos 80%. O número mínimo evita pesos instáveis em pares com pouca observação.''')
code('''def agreement_matrix(frame: pd.DataFrame, min_common: int = 20):\n    pivot = frame.pivot(index="idDeputado", columns="idVotacao", values="tipoVoto")\n    deputies = pivot.index.to_numpy()\n    valid = pivot.notna().to_numpy(dtype=np.int16)\n    common = valid @ valid.T\n    agree = np.zeros_like(common, dtype=np.int32)\n    for value in sorted(frame["tipoVoto"].dropna().unique()):\n        mask = (pivot == value).to_numpy(dtype=np.int16)\n        agree += mask @ mask.T\n    with np.errstate(divide="ignore", invalid="ignore"):\n        similarity = agree / common\n    np.fill_diagonal(similarity, np.nan)\n    edges = []\n    for i in range(len(deputies)):\n        for j in range(i + 1, len(deputies)):\n            if common[i, j] >= min_common and np.isfinite(similarity[i, j]):\n                edges.append((int(deputies[i]), int(deputies[j]), int(common[i, j]), int(agree[i, j]), float(similarity[i, j])))\n    edge_frame = pd.DataFrame(edges, columns=["idDeputado1", "idDeputado2", "votosComuns", "votosConcordantes", "peso"])\n    return pivot, common, similarity, edge_frame\n\npivot, common, similarity, all_pair_edges = agreement_matrix(votes_explicit, min_common=30)\nprint("Pares elegíveis:", len(all_pair_edges))\nprint(all_pair_edges["peso"].describe())\n\nTHRESHOLD = 0.80\nedge_frame = all_pair_edges[all_pair_edges["peso"] >= THRESHOLD].copy()\nprint("Arestas com peso >=", THRESHOLD, ":", len(edge_frame))\nassert len(edge_frame) > 0\n\ndef modal_value(series):\n    values = series.dropna().astype(str)\n    return values.mode().iat[0] if not values.empty else ""\n\nattrs_frame = (votes_explicit.groupby("idDeputado", as_index=False)\n               .agg(nomeDeputado=("nomeDeputado", "first"),\n                    siglaPartido=("siglaPartido", modal_value),\n                    siglaUf=("siglaUf", modal_value)))\nattrs = attrs_frame.set_index("idDeputado").to_dict("index")\nG = nx.Graph()\nfor deputy_id, data in attrs.items():\n    G.add_node(int(deputy_id), **{k: ("" if pd.isna(v) else v) for k, v in data.items()})\nfor row in edge_frame.itertuples(index=False):\n    G.add_edge(int(row.idDeputado1), int(row.idDeputado2), weight=float(row.peso), common_votes=int(row.votosComuns), agreement_votes=int(row.votosConcordantes), distance=float(1 / row.peso))\n\nprint(nx.info(G) if hasattr(nx, "info") else f"Nós: {G.number_of_nodes()} | Arestas: {G.number_of_edges()}")\nnx.write_gexf(G, PROCESSED / "rede_concordancia_2025.gexf")\nedge_frame.to_csv(PROCESSED / "arestas_concordancia_2025.csv", index=False)''')
md('''## 4. Estrutura básica e comparação entre partidos''')
code('''n = G.number_of_nodes()\nm = G.number_of_edges()\nprint(f"Nós: {n:,}")\nprint(f"Arestas: {m:,}")\nprint(f"Densidade: {nx.density(G):.4f}")\nprint(f"Componentes conexos: {nx.number_connected_components(G)}")\n\nstrength = dict(G.degree(weight="weight"))\nparty_counts = pd.Series(nx.get_node_attributes(G, "siglaPartido")).value_counts()\nprint("\\nPartidos mais representados na rede:")\nprint(party_counts.head(15).to_string())\n\nparty_u = nx.get_node_attributes(G, "siglaPartido")\nedge_rows = []\nfor u, v, data in G.edges(data=True):\n    pu, pv = party_u.get(u, ""), party_u.get(v, "")\n    edge_rows.append({"u": u, "v": v, "peso": data["weight"], "mesmo_partido": pu == pv, "partido_u": pu, "partido_v": pv})\nedge_party = pd.DataFrame(edge_rows)\nsummary_party = edge_party.groupby("mesmo_partido")["peso"].agg(["count", "mean", "median"]).rename(index={True: "mesmo partido", False: "partidos diferentes"})\nprint(summary_party)\nprint("Assortatividade por partido:", nx.attribute_assortativity_coefficient(G, "siglaPartido"))''')
code('''plt.figure(figsize=(9, 5))\nax = sns.boxplot(data=edge_party, x="mesmo_partido", y="peso", palette=["#4C78A8", "#F58518"], hue="mesmo_partido", legend=False)\nax.set_xlabel("Par do mesmo partido")\nax.set_ylabel("Concordância média")\nax.set_title("Concordância em arestas fortes")\nplt.tight_layout()\nplt.savefig(FIGURES / "coesao_partidaria.png", dpi=180)\nplt.show()''')
md('''## 5. Centralidades\n\nA força mede a concordância acumulada. Betweenness usa a distância inversa `1 / peso`, portanto arestas de maior concordância são mais curtas. Eigenvector centrality e PageRank destacam deputados conectados a outros deputados estruturalmente importantes.''')
code('''degree = dict(G.degree())\nbetweenness = nx.betweenness_centrality(G, weight="distance", normalized=True)
try:\n    eigenvector = nx.eigenvector_centrality(G, weight="weight", max_iter=2000)\nexcept nx.PowerIterationFailedConvergence:\n    eigenvector = {node: np.nan for node in G.nodes}\npagerank = nx.pagerank(G, weight="weight")\ncloseness = nx.closeness_centrality(G, distance="distance")\n\ncentrality = pd.DataFrame({\n    "idDeputado": list(G.nodes),\n    "nomeDeputado": [G.nodes[u].get("nomeDeputado", "") for u in G.nodes],\n    "siglaPartido": [G.nodes[u].get("siglaPartido", "") for u in G.nodes],\n    "grau": [degree[u] for u in G.nodes],\n    "forca": [strength[u] for u in G.nodes],\n    "betweenness": [betweenness[u] for u in G.nodes],\n    "closeness": [closeness[u] for u in G.nodes],\n    "eigenvector": [eigenvector[u] for u in G.nodes],\n    "pagerank": [pagerank[u] for u in G.nodes],\n})\ncentrality = centrality.sort_values("betweenness", ascending=False)\ncentrality.to_csv(PROCESSED / "centralidades_deputados_2025.csv", index=False)\ncentrality.head(20)''')
code('''top = centrality.nlargest(15, "betweenness").sort_values("betweenness")\nplt.figure(figsize=(10, 7))\nplt.barh(top["nomeDeputado"], top["betweenness"], color="#E45756")\nplt.xlabel("Betweenness centrality")\nplt.title("Deputados com maior papel de ponte")\nplt.tight_layout()\nplt.savefig(FIGURES / "centralidade_betweenness.png", dpi=180)\nplt.show()''')
md('''## 6. Comunidades e modularidade\n\nUsamos Louvain para maximizar modularidade em uma rede ponderada. A comparação com o partido é feita por NMI e ARI. Também testamos comunidades de k-cliques em uma versão não ponderada da rede, quando há cliques suficientes.''')
code('''communities = nx.community.louvain_communities(G, weight="weight", resolution=1.0, seed=SEED)\ncommunity_of = {node: idx for idx, comm in enumerate(communities) for node in comm}\nmodularity = nx.community.modularity(G, communities, weight="weight")\nprint("Comunidades Louvain:", len(communities))\nprint("Tamanhos:", sorted([len(c) for c in communities], reverse=True)[:15])\nprint("Modularidade:", round(modularity, 4))\n\nparties = [party_u.get(node, "") for node in G.nodes]\nlabels = [community_of[node] for node in G.nodes]\nparty_codes = pd.factorize(np.asarray(parties, dtype=str))[0]\nprint("NMI comunidade-partido:", round(normalized_mutual_info_score(party_codes, labels), 4))\nprint("ARI comunidade-partido:", round(adjusted_rand_score(party_codes, labels), 4))\n\nfor node in G.nodes:\n    G.nodes[node]["comunidade_louvain"] = int(community_of[node])\ncommunity_table = pd.DataFrame({\n    "idDeputado": list(G.nodes),\n    "nomeDeputado": [G.nodes[u].get("nomeDeputado", "") for u in G.nodes],\n    "siglaPartido": [party_u.get(u, "") for u in G.nodes],\n    "comunidade": [community_of[u] for u in G.nodes],\n})\ncommunity_table.to_csv(PROCESSED / "comunidades_deputados_2025.csv", index=False)\n\nRUN_KCLIQUE = False\nif RUN_KCLIQUE:\n    clique_edges = edge_frame.nlargest(min(1000, len(edge_frame)), "peso")\n    G_clique = nx.Graph()\n    G_clique.add_edges_from((int(r.idDeputado1), int(r.idDeputado2)) for r in clique_edges.itertuples())\n    cliques = list(nx.community.k_clique_communities(G_clique, 4))\n    print("Comunidades 4-clique na subrede reduzida:", len(cliques), "| maiores:", sorted((len(c) for c in cliques), reverse=True)[:10])\nelse:\n    cliques = []\n    print("k-clique deixado como análise opcional para evitar custo combinatório na rede densa")\nnx.write_gexf(G, PROCESSED / "rede_concordancia_2025.gexf")''')
code('''plot_edges = edge_frame.nlargest(min(1800, len(edge_frame)), "peso")
G_plot = nx.Graph()
incident = set(plot_edges["idDeputado1"]).union(set(plot_edges["idDeputado2"]))
G_plot.add_nodes_from((u, G.nodes[u]) for u in incident)
G_plot.add_edges_from((int(r.idDeputado1), int(r.idDeputado2), {"weight": float(r.peso)}) for r in plot_edges.itertuples())
main_component = max(nx.connected_components(G_plot), key=len)
G_plot = G_plot.subgraph(main_component).copy()
plt.figure(figsize=(11, 8))
pos = nx.spring_layout(G_plot, seed=SEED, weight="weight", iterations=30)
node_colors = [community_of[u] for u in G_plot.nodes]
node_sizes = [30 + 300 * (strength[u] / max(strength.values())) for u in G_plot.nodes]
nx.draw_networkx_edges(G_plot, pos, alpha=0.20, width=0.6, edge_color="#777777")
nx.draw_networkx_nodes(G_plot, pos, node_color=node_colors, cmap="tab20", node_size=node_sizes, alpha=0.9, linewidths=0.2)
top_labels = centrality.nlargest(12, "betweenness").set_index("idDeputado")["nomeDeputado"].to_dict()
top_labels = {node: label for node, label in top_labels.items() if node in G_plot}
nx.draw_networkx_labels(G_plot, pos, labels=top_labels, font_size=7)
plt.title("Rede de concordância com comunidades Louvain")
plt.axis("off")
plt.tight_layout()
plt.savefig(FIGURES / "rede_comunidades_louvain.png", dpi=200)
plt.show()''')
md('''## 7. Modelo nulo\n\nComparamos a rede observada com um Erdős–Rényi com o mesmo número de nós e arestas e com um modelo de configuração que preserva aproximadamente a sequência de graus. O objetivo é verificar se agrupamento e conectividade são explicados apenas pelo tamanho da rede.''')
code('''def largest_component_stats(graph):\n    if graph.number_of_edges() == 0:\n        return {"componentes": graph.number_of_nodes(), "maior_componente": 1, "clustering": 0.0, "caminho_medio_maior": np.nan}\n    comps = sorted(nx.connected_components(graph), key=len, reverse=True)\n    giant = graph.subgraph(comps[0]).copy()\n    avg_path = nx.average_shortest_path_length(giant) if len(giant) > 1 else 0.0\n    return {\n        "componentes": nx.number_connected_components(graph),\n        "maior_componente": giant.number_of_nodes(),\n        "clustering": nx.average_clustering(graph),\n        "caminho_medio_maior": avg_path,\n    }\n\nobserved_u = nx.Graph(G)\nobserved_u.remove_edges_from(list(observed_u.edges))\nobserved_u.add_edges_from((u, v) for u, v in G.edges)\n\ner = nx.gnm_random_graph(n, m, seed=SEED)\ndegrees = [d for _, d in observed_u.degree()]\nconfig_multi = nx.configuration_model(degrees, seed=SEED)\nconfig = nx.Graph(config_multi)\nconfig.remove_edges_from(nx.selfloop_edges(config))\n\nnull_summary = pd.DataFrame([\n    {"modelo": "observada", **largest_component_stats(observed_u)},\n    {"modelo": "Erdos-Renyi G(n,m)", **largest_component_stats(er)},\n    {"modelo": "configuração", **largest_component_stats(config)},\n])\nnull_summary.to_csv(PROCESSED / "comparacao_modelos_nulos.csv", index=False)\nnull_summary''')
md('''## 8. Quem conecta partidos e comunidades?\n\nO índice de participação mede quanto da força de um deputado sai de sua comunidade principal. Também calculamos a fração da força que liga a partidos diferentes.''')
code('''community_strength = {}\nfor u in G.nodes:\n    by_comm = {}\n    for v, data in G[u].items():\n        by_comm[community_of[v]] = by_comm.get(community_of[v], 0.0) + data["weight"]\n    total = sum(by_comm.values())\n    own = by_comm.get(community_of[u], 0.0)\n    cross_comm = 0.0 if total == 0 else 1 - own / total\n    cross_party = sum(data["weight"] for v, data in G[u].items() if party_u.get(v, "") != party_u.get(u, ""))\n    cross_party = 0.0 if total == 0 else cross_party / total\n    community_strength[u] = (cross_comm, cross_party)\n\ncentrality["participacao_comunidades"] = centrality["idDeputado"].map(lambda u: community_strength[u][0])\ncentrality["fracao_forca_interpartidaria"] = centrality["idDeputado"].map(lambda u: community_strength[u][1])\ncentrality.sort_values(["participacao_comunidades", "betweenness"], ascending=False).head(20)''')
md('''## 9. Predição de novas alianças entre períodos\n\nPara aplicar o conteúdo de link prediction sem mudar a pergunta principal, dividimos as votações pela mediana temporal. A rede do primeiro período fornece os atributos topológicos. Avaliamos se esses atributos pontuam pares que passam a formar uma aresta forte no segundo período. O resultado é exploratório porque a definição da aresta depende do limiar de concordância.''')
code('''cut_date = votes_explicit["dataVotacao"].median()
early = votes_explicit[votes_explicit["dataVotacao"] <= cut_date]
late = votes_explicit[votes_explicit["dataVotacao"] > cut_date]
_, _, _, early_edges = agreement_matrix(early, min_common=30)
_, _, _, late_edges = agreement_matrix(late, min_common=30)
E_early = {tuple(sorted((int(r.idDeputado1), int(r.idDeputado2)))) for r in early_edges.itertuples() if r.peso >= THRESHOLD}
E_late = {tuple(sorted((int(r.idDeputado1), int(r.idDeputado2)))) for r in late_edges.itertuples() if r.peso >= THRESHOLD}
new_edges = E_late - E_early
all_nodes = sorted(set(early["idDeputado"]) | set(late["idDeputado"]))
all_pairs = {tuple(sorted((int(u), int(v)))) for i, u in enumerate(all_nodes) for v in all_nodes[i + 1:]}
negative_pool = sorted(all_pairs - E_early - E_late)
rng = np.random.default_rng(SEED)
if len(new_edges) >= 10 and negative_pool:
    n_sample = min(len(new_edges), len(negative_pool), 1000)
    negative = {negative_pool[i] for i in rng.choice(len(negative_pool), size=n_sample, replace=False)}
    positives = list(new_edges)[:n_sample]
    candidate_pairs = sorted(set(positives) | negative)
    y_link = np.array([1 if pair in new_edges else 0 for pair in candidate_pairs])
    G_early = nx.Graph()
    G_early.add_nodes_from(all_nodes)
    G_early.add_edges_from(E_early)
    neighbors = {u: set(G_early.neighbors(u)) for u in G_early.nodes}
    scores = []
    for u, v in candidate_pairs:
        union = neighbors.get(u, set()) | neighbors.get(v, set())
        inter = neighbors.get(u, set()) & neighbors.get(v, set())
        scores.append(len(inter) / len(union) if union else 0.0)
    scores = np.asarray(scores, dtype=float)
    link_prediction = pd.DataFrame([{"metodo": "jaccard", "roc_auc": roc_auc_score(y_link, scores), "average_precision": average_precision_score(y_link, scores)}])
    print("Data de corte:", cut_date.date(), "| arestas novas:", len(new_edges))
    print(link_prediction.to_string(index=False))
    link_prediction.to_csv(PROCESSED / "link_prediction_2025.csv", index=False)
else:
    link_prediction = pd.DataFrame()
    print("Poucas arestas novas para uma avaliação estável:", len(new_edges))''')
md('''## 10. Síntese dos resultados\n\nA célula final grava um resumo textual com os números obtidos na execução. As conclusões devem ser lidas junto das limitações registradas no README. Em particular, concordância é observada apenas quando os dois deputados votam explicitamente, e o limiar da rede é uma escolha analítica.''')
code('''same_party_mean = float(edge_party.loc[edge_party["mesmo_partido"], "peso"].mean()) if (edge_party["mesmo_partido"] == True).any() else np.nan\ncross_party_mean = float(edge_party.loc[edge_party["mesmo_partido"] == False, "peso"].mean()) if (edge_party["mesmo_partido"] == False).any() else np.nan\nbridge = centrality.nlargest(10, "betweenness")[["nomeDeputado", "siglaPartido", "betweenness", "participacao_comunidades", "fracao_forca_interpartidaria"]]\nsummary = f"""# Resumo da análise\n\n- Votações nominais analisadas: {votes_explicit['idVotacao'].nunique():,}\n- Deputados na base: {votes_explicit['idDeputado'].nunique():,}\n- Rede com limiar de concordância {THRESHOLD:.2f}: {G.number_of_nodes():,} nós e {G.number_of_edges():,} arestas\n- Modularidade Louvain: {modularity:.4f}\n- NMI entre comunidades e partidos: {normalized_mutual_info_score(party_codes, labels):.4f}\n- ARI entre comunidades e partidos: {adjusted_rand_score(party_codes, labels):.4f}\n- Concordância média em arestas intrapartidárias: {same_party_mean:.4f}\n- Concordância média em arestas entre partidos: {cross_party_mean:.4f}\n\n## Deputados com maior betweenness\n\n{bridge.to_string(index=False)}\n\n## Limitações\n\n- Ausência, liberação e não comparecimento são excluídos do denominador.\n- O limiar de 80% e o mínimo de 30 votações em comum são escolhas analíticas.\n- A comparação com modelos nulos usa a projeção não ponderada da rede.\n- A avaliação de link prediction depende da definição de aresta forte em cada metade temporal.\n"""\n(REPORTS / "resumo_resultados.md").write_text(summary, encoding="utf-8")\nprint(summary)''')

nb['cells'] = cells
out = root / 'notebooks' / 'analise_rede_camara_2025.ipynb'
out.parent.mkdir(parents=True, exist_ok=True)
nbf.write(nb, out)
print(out)
