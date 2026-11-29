#!/usr/bin/env python3
"""Baixa os CSVs anuais oficiais da Câmara e prepara o recorte PLEN 2025."""
from __future__ import annotations
import argparse, json, logging, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

LOG = logging.getLogger("baixar_dados_camara_bulk")
YEAR = 2025
META_URL = "https://dadosabertos.camara.leg.br/arquivos/votacoes/csv/votacoes-2025.csv"
VOTES_URL = "https://dadosabertos.camara.leg.br/arquivos/votacoesVotos/csv/votacoesVotos-2025.csv"
API = "https://dadosabertos.camara.leg.br/api/v2"


def download(url: str, path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        LOG.info("Cache local: %s", path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    with requests.get(url, stream=True, timeout=120, headers={"User-Agent": "projeto-ciencia-redes/1.0"}) as response:
        response.raise_for_status()
        with tmp.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
    tmp.replace(path)


def collect_orientations(ids: list[str], out: Path, workers: int = 8) -> tuple[pd.DataFrame, int]:
    if out.exists() and out.stat().st_size > 0:
        return pd.read_csv(out, dtype=str), 0
    def one(vote_id: str):
        try:
            response = requests.get(f"{API}/votacoes/{vote_id}/orientacoes", timeout=45, headers={"User-Agent": "projeto-ciencia-redes/1.0"})
            response.raise_for_status()
            rows = response.json().get("dados", [])
            for row in rows:
                row["idVotacao"] = vote_id
            return rows, None
        except Exception as exc:
            return [], str(exc)
    rows, errors = [], 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one, vote_id) for vote_id in ids]
        for future in as_completed(futures):
            data, error = future.result()
            rows.extend(data)
            errors += int(error is not None)
    frame = pd.DataFrame(rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out, index=False)
    return frame, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--orientation-workers", type=int, default=8)
    args = parser.parse_args()
    root = args.root.resolve()
    raw, processed = root / "dados" / "raw", root / "dados" / "processed"
    raw.mkdir(parents=True, exist_ok=True)
    processed.mkdir(parents=True, exist_ok=True)
    metadata_raw = raw / "votacoes-2025.csv"
    votes_raw = raw / "votacoesVotos-2025.csv"
    download(META_URL, metadata_raw)
    download(VOTES_URL, votes_raw)
    metadata = pd.read_csv(metadata_raw, sep=";", encoding="utf-8-sig", dtype=str, low_memory=False)
    metadata["idOrgao"] = metadata["idOrgao"].astype(str)
    plen = metadata[(metadata["idOrgao"] == "180") & (metadata["siglaOrgao"].fillna("").str.upper() == "PLEN")].copy()
    plen["data"] = pd.to_datetime(plen["data"], errors="coerce")
    plen = plen[plen["data"].dt.year == YEAR].copy()
    plen_ids = set(plen["id"].astype(str))
    all_votes = pd.read_csv(votes_raw, sep=";", encoding="utf-8-sig", dtype=str, low_memory=False)
    votes = all_votes[all_votes["idVotacao"].astype(str).isin(plen_ids)].copy()
    votes = votes.rename(columns={
        "deputado_id": "idDeputado", "deputado_nome": "nomeDeputado",
        "deputado_siglaPartido": "siglaPartido", "deputado_siglaUf": "siglaUf",
        "deputado_idLegislatura": "idLegislatura", "dataHoraVoto": "dataRegistroVoto",
        "voto": "tipoVoto",
    })
    date_map = plen.set_index("id")["data"].dt.strftime("%Y-%m-%d").to_dict()
    votes["dataVotacao"] = votes["idVotacao"].map(date_map)
    vote_cols = ["idVotacao", "dataVotacao", "dataRegistroVoto", "idDeputado", "nomeDeputado", "siglaPartido", "siglaUf", "idLegislatura", "tipoVoto"]
    votes = votes[[c for c in vote_cols if c in votes.columns]].copy()
    plen.to_csv(processed / "votacoes_plenario_2025.csv", index=False)
    plen.to_csv(processed / "votacoes_2025.csv", index=False)
    votes.to_csv(processed / "votos_individuais_2025.csv", index=False)
    votes.to_csv(processed / "votos_2025.csv", index=False)
    deputies = votes[["idDeputado", "nomeDeputado", "siglaPartido", "siglaUf", "idLegislatura"]].drop_duplicates("idDeputado")
    deputies.to_csv(processed / "deputados_2025.csv", index=False)
    orientations, orientation_errors = collect_orientations(sorted(plen_ids & set(votes["idVotacao"].astype(str))), processed / "orientacoes_bancada_2025.csv", args.orientation_workers)
    orientations.to_csv(processed / "orientacoes_2025.csv", index=False)
    manifest = {
        "ano": YEAR, "fonte": {"votacoes": META_URL, "votos": VOTES_URL, "orientacoes": API + "/votacoes/{id}/orientacoes"},
        "filtro": {"idOrgao": "180", "siglaOrgao": "PLEN"},
        "geradoEm": datetime.now(timezone.utc).isoformat(),
        "contagens": {"votacoesPlen": int(len(plen)), "votacoesComVotos": int(votes["idVotacao"].nunique()), "votosIndividuais": int(len(votes)), "deputados": int(deputies["idDeputado"].nunique()), "orientacoes": int(len(orientations)), "errosOrientacoes": int(orientation_errors)},
        "arquivos": [f"dados/processed/{x}" for x in ["votacoes_plenario_2025.csv", "votos_individuais_2025.csv", "deputados_2025.csv", "orientacoes_bancada_2025.csv"]],
    }
    (processed / "manifesto.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (raw / "manifesto_2025.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest["contagens"], ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    raise SystemExit(main())
