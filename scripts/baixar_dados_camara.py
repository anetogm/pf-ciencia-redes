#!/usr/bin/env python3
"""Baixa votações nominais do Plenário da Câmara dos Deputados em 2025.

A coleta usa a API Dados Abertos (v2), em janelas trimestrais, e grava os
resultados em ``dados/raw`` e ``dados/processed``. As respostas HTTP ficam em
cache para que uma execução interrompida possa ser retomada sem repetir
requisições já concluídas.
"""

from __future__ import annotations

import argparse
import csv
import io
import hashlib
import json
import logging
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

API_BASE = "https://dadosabertos.camara.leg.br/api/v2"
ANO = 2025
ITENS_POR_PAGINA = 100
JANELA_MAX_MESES = 3
DEFAULT_RATE_LIMIT = 0.25
DEFAULT_RETRIES = 4
LOG = logging.getLogger("baixar_dados_camara")


class APIError(RuntimeError):
    """Erro de chamada à API que preserva o código HTTP quando disponível."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class APIClient:
    """Cliente HTTP pequeno com cache local, limitação de taxa e retries."""

    def __init__(
        self,
        cache_dir: Path,
        base_url: str = API_BASE,
        timeout: float = 45.0,
        retries: int = DEFAULT_RETRIES,
        rate_limit: float = DEFAULT_RATE_LIMIT,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.rate_limit = max(0.0, rate_limit)
        self._last_request = 0.0
        self.requests = 0
        self.cache_hits = 0
        self.retries_used = 0

    @staticmethod
    def _cache_key(url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()

    def _wait_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.rate_limit:
            time.sleep(self.rate_limit - elapsed)

    def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        """Obtém JSON, usando cache e repetindo falhas transitórias."""
        path = "/" + path.lstrip("/")
        query = {k: v for k, v in (params or {}).items() if v is not None}
        query_string = urlencode(sorted(query.items()), doseq=True)
        url = f"{self.base_url}{path}"
        if query_string:
            url += f"?{query_string}"
        cache_file = self.cache_dir / f"{self._cache_key(url)}.json"
        if cache_file.exists():
            self.cache_hits += 1
            try:
                return json.loads(cache_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                LOG.warning("Cache inválido removido: %s (%s)", cache_file, exc)
                cache_file.unlink(missing_ok=True)

        headers = {
            "Accept": "application/json",
            "User-Agent": "coleta-votacoes-plenario-2025/1.0",
        }
        last_error: Exception | None = None
        for tentativa in range(self.retries + 1):
            self._wait_rate_limit()
            self._last_request = time.monotonic()
            self.requests += 1
            try:
                request = Request(url, headers=headers, method="GET")
                with urlopen(request, timeout=self.timeout) as response:  # nosec B310
                    payload = json.loads(response.read().decode("utf-8"))
                cache_file.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                return payload
            except HTTPError as exc:
                last_error = exc
                transient = exc.code in {429, 500, 502, 503, 504}
                if not transient or tentativa >= self.retries:
                    detail = exc.read().decode("utf-8", errors="replace")[:300]
                    raise APIError(f"HTTP {exc.code} em {url}: {detail}", exc.code) from exc
                retry_after = exc.headers.get("Retry-After")
                espera = _retry_delay(tentativa, retry_after)
                self.retries_used += 1
                LOG.warning("HTTP %s em %s; nova tentativa em %.1fs", exc.code, url, espera)
                time.sleep(espera)
            except (URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
                last_error = exc
                if tentativa >= self.retries:
                    raise APIError(f"Falha ao acessar {url}: {exc}") from exc
                espera = _retry_delay(tentativa, None)
                self.retries_used += 1
                LOG.warning("Falha em %s (%s); nova tentativa em %.1fs", url, exc, espera)
                time.sleep(espera)
        raise APIError(f"Falha ao acessar {url}: {last_error}")

    def get_bytes(self, url: str, cache_file: Path) -> bytes:
        """Baixa um arquivo oficial (CSV bulk), também com cache e retries."""
        if cache_file.exists():
            self.cache_hits += 1
            return cache_file.read_bytes()
        last_error: Exception | None = None
        for tentativa in range(self.retries + 1):
            self._wait_rate_limit()
            self._last_request = time.monotonic()
            self.requests += 1
            try:
                request = Request(url, headers={"Accept": "text/csv", "User-Agent": "coleta-votacoes-plenario-2025/1.0"}, method="GET")
                with urlopen(request, timeout=self.timeout) as response:  # nosec B310
                    content = response.read()
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(content)
                return content
            except HTTPError as exc:
                last_error = exc
                transient = exc.code in {429, 500, 502, 503, 504}
                if not transient or tentativa >= self.retries:
                    raise APIError(f"HTTP {exc.code} em {url}", exc.code) from exc
                espera = _retry_delay(tentativa, exc.headers.get("Retry-After"))
            except (URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if tentativa >= self.retries:
                    raise APIError(f"Falha ao acessar {url}: {exc}") from exc
                espera = _retry_delay(tentativa, None)
            self.retries_used += 1
            LOG.warning("Falha em %s; nova tentativa em %.1fs", url, espera)
            time.sleep(espera)
        raise APIError(f"Falha ao acessar {url}: {last_error}")


def _retry_delay(attempt: int, retry_after: str | None) -> float:
    if retry_after:
        try:
            return min(60.0, max(0.5, float(retry_after)))
        except ValueError:
            pass
    return min(60.0, 2**attempt)


def _parse_date(value: Any) -> date | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        match = re.search(r"(20\d{2})[-/](\d{2})[-/](\d{2})", text)
        if match:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return None


def _row_date(row: Mapping[str, Any]) -> date | None:
    for field in ("dataHoraInicio", "dataHoraFim", "data", "dataInicio"):
        parsed = _parse_date(row.get(field))
        if parsed:
            return parsed
    return None


def _quarter_windows(year: int) -> list[tuple[date, date]]:
    """Retorna janelas de no máximo três meses, cobrindo todo o ano."""
    return [
        (date(year, 1, 1), date(year, 3, 31)),
        (date(year, 4, 1), date(year, 6, 30)),
        (date(year, 7, 1), date(year, 9, 30)),
        (date(year, 10, 1), date(year, 12, 31)),
    ]


def _pagination(payload: Any, page: int, page_size: int) -> bool:
    """Indica se a resposta fornece uma próxima página."""
    if not isinstance(payload, Mapping):
        return False
    for link in payload.get("links", []) or []:
        if isinstance(link, Mapping) and str(link.get("rel", "")).lower() == "next":
            return True
    rows = payload.get("dados")
    return isinstance(rows, list) and len(rows) >= page_size


def paginate(
    client: APIClient,
    path: str,
    params: Mapping[str, Any] | None = None,
    page_size: int = ITENS_POR_PAGINA,
) -> Iterator[dict[str, Any]]:
    page = 1
    while True:
        page_params = dict(params or {})
        page_params.update({"pagina": page, "itens": page_size})
        payload = client.get_json(path, page_params)
        rows = payload.get("dados", []) if isinstance(payload, Mapping) else []
        if not isinstance(rows, list):
            raise APIError(f"Resposta inesperada de {path}: campo dados não é lista")
        for row in rows:
            if isinstance(row, dict):
                yield row
        if not _pagination(payload, page, page_size):
            break
        page += 1


def _json_or_empty(payload: Any) -> Any:
    if isinstance(payload, Mapping) and "dados" in payload:
        return payload["dados"]
    return payload


def _extract_deputy_id(row: Mapping[str, Any]) -> int | None:
    candidates: list[Any] = [row.get("idDeputado"), row.get("deputadoId")]
    for key in ("deputado_", "deputado", "parlamentar"):
        nested = row.get(key)
        if isinstance(nested, Mapping):
            candidates.extend([nested.get("id"), nested.get("idDeputado")])
        elif isinstance(nested, (int, str)):
            candidates.append(nested)
    for candidate in candidates:
        try:
            if candidate is not None and str(candidate).strip():
                return int(candidate)
        except (TypeError, ValueError):
            continue
    return None


def _flatten_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not materialized:
        path.write_text("", encoding="utf-8")
        return 0
    keys = sorted({key for row in materialized for key in row.keys()})
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        for row in materialized:
            writer.writerow({key: _flatten_value(row.get(key)) for key in keys})
    return len(materialized)


def read_bulk_csv(client: APIClient, url: str, cache_file: Path) -> list[dict[str, Any]]:
    """Lê CSV anual oficial com cache, sem depender de pandas."""
    content = client.get_bytes(url, cache_file)
    with io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream, delimiter=";"))


def collect(args: argparse.Namespace) -> dict[str, Any]:
    root = Path(args.root).resolve()
    raw_dir = root / "dados" / "raw"
    processed_dir = root / "dados" / "processed"
    cache_dir = raw_dir / "cache"
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    client = APIClient(
        cache_dir=cache_dir,
        base_url=args.base_url,
        timeout=args.timeout,
        retries=args.retries,
        rate_limit=args.rate_limit,
    )
    windows = _quarter_windows(ANO)
    errors: list[dict[str, Any]] = []
    unavailable_orientations: list[str] = []
    # IDs da API têm o formato ``<proposição>-<sequência>``.
    votacoes: dict[str, dict[str, Any]] = {}
    votos: list[dict[str, Any]] = []
    orientacoes: list[dict[str, Any]] = []
    deputados_ids: set[int] = set()
    deputados_bulk: dict[int, dict[str, Any]] = {}

    for inicio, fim in windows:
        LOG.info("Buscando votações em %s a %s", inicio, fim)
        params = {
            "dataInicio": inicio.isoformat(),
            "dataFim": fim.isoformat(),
            # siglaOrgao não é parâmetro aceito por /votacoes. idOrgao reduz
            # a consulta, e siglaOrgao é filtrada localmente após a resposta.
            "idOrgao": 180,
            "ordem": "ASC",
            "ordenarPor": "dataHoraRegistro",
        }
        try:
            rows = paginate(client, "/votacoes", params)
            for row in rows:
                # O filtro local é intencional, pois o endpoint pode retornar
                # registros de outros órgãos mesmo com siglaOrgao na consulta.
                if str(row.get("siglaOrgao", "")).upper() != "PLEN":
                    continue
                row_date = _row_date(row)
                if row_date and row_date.year != ANO:
                    continue
                vote_id = str(row.get("id", "")).strip()
                if not vote_id:
                    continue
                votacoes[vote_id] = dict(row)
        except APIError as exc:
            errors.append({"etapa": "listar_votacoes", "janela": [inicio.isoformat(), fim.isoformat()], "erro": str(exc), "status": exc.status})

    LOG.info("Votações PLEN encontradas: %d", len(votacoes))
    bulk_mode = False
    bulk_base = "https://dadosabertos.camara.leg.br/arquivos"
    try:
        # Os arquivos anuais são publicados pelo serviço Dados Abertos e
        # reduzem a coleta de votos individuais a dois downloads cacheáveis.
        metadata_rows = read_bulk_csv(client, f"{bulk_base}/votacoes/csv/votacoes-{ANO}.csv", cache_dir / f"votacoes-{ANO}.csv")
        metadata_by_id = {str(row.get("id", "")).strip(): row for row in metadata_rows if str(row.get("idOrgao", "")) == "180" and str(row.get("siglaOrgao", "")).upper() == "PLEN"}
        for vote_id in list(votacoes):
            if vote_id in metadata_by_id:
                merged = dict(votacoes[vote_id]); merged.update(metadata_by_id[vote_id]); votacoes[vote_id] = merged
            else:
                votacoes.pop(vote_id, None)
        bulk_votes = read_bulk_csv(client, f"{bulk_base}/votacoesVotos/csv/votacoesVotos-{ANO}.csv", cache_dir / f"votacoesVotos-{ANO}.csv")
        nominal_ids = set(votacoes).intersection({str(row.get("idVotacao", "")).strip() for row in bulk_votes})
        votacoes = {vote_id: row for vote_id, row in votacoes.items() if vote_id in nominal_ids}
        for row in bulk_votes:
            vote_id = str(row.get("idVotacao", "")).strip()
            if vote_id not in votacoes or not str(row.get("voto", "")).strip():
                continue
            enriched = dict(row)
            enriched["idVotacao"] = vote_id
            enriched["idDeputado"] = row.get("deputado_id")
            enriched["tipoVoto"] = row.get("voto")
            enriched["dataVotacao"] = votacoes[vote_id].get("data")
            votos.append(enriched)
            try:
                deputy_id = int(row.get("deputado_id", ""))
                deputados_ids.add(deputy_id)
                deputados_bulk[deputy_id] = {
                    "id": deputy_id,
                    "uri": row.get("deputado_uri"),
                    "nome": row.get("deputado_nome"),
                    "siglaPartido": row.get("deputado_siglaPartido"),
                    "siglaUf": row.get("deputado_siglaUf"),
                    "idLegislatura": row.get("deputado_idLegislatura"),
                    "urlFoto": row.get("deputado_urlFoto"),
                    "uriPartido": row.get("deputado_uriPartido"),
                }
            except (TypeError, ValueError):
                pass
        orientation_rows = read_bulk_csv(client, f"{bulk_base}/votacoesOrientacoes/csv/votacoesOrientacoes-{ANO}.csv", cache_dir / f"votacoesOrientacoes-{ANO}.csv")
        orientation_ids = set()
        for row in orientation_rows:
            vote_id = str(row.get("idVotacao", row.get("plenVotacaoId", ""))).strip()
            if vote_id in votacoes:
                enriched = dict(row); enriched["idVotacao"] = vote_id; orientacoes.append(enriched); orientation_ids.add(vote_id)
        unavailable_orientations = [vote_id for vote_id in votacoes if vote_id not in orientation_ids]
        bulk_mode = True
        LOG.info("Modo bulk: %d votações nominais, %d votos, %d orientações", len(votacoes), len(votos), len(orientacoes))
    except APIError as exc:
        errors.append({"etapa": "bulk", "erro": str(exc), "status": exc.status})

    if not bulk_mode:
        # Fallback REST. Os subrecursos não aceitam pagina/itens.
        for index, vote_id in enumerate(sorted(votacoes), start=1):
            LOG.info("Detalhando votação %d/%d (id=%s)", index, len(votacoes), vote_id)
            try:
                detail = _json_or_empty(client.get_json(f"/votacoes/{vote_id}"))
                if isinstance(detail, Mapping):
                    merged = dict(votacoes[vote_id]); merged.update(detail); votacoes[vote_id] = merged
                vote_rows = _json_or_empty(client.get_json(f"/votacoes/{vote_id}/votos"))
                for row in vote_rows if isinstance(vote_rows, list) else []:
                    enriched = dict(row); enriched["idVotacao"] = vote_id; votos.append(enriched)
                    deputy_id = _extract_deputy_id(row)
                    if deputy_id is not None: deputados_ids.add(deputy_id)
                orientation_rows = _json_or_empty(client.get_json(f"/votacoes/{vote_id}/orientacoes"))
                for row in orientation_rows if isinstance(orientation_rows, list) else []:
                    enriched = dict(row); enriched["idVotacao"] = vote_id; orientacoes.append(enriched)
            except APIError as exc:
                errors.append({"etapa": "detalhe_votacao", "idVotacao": vote_id, "erro": str(exc), "status": exc.status})

    deputados: list[dict[str, Any]] = list(deputados_bulk.values()) if bulk_mode else []
    for index, deputy_id in enumerate(sorted(deputados_ids) if not bulk_mode else [], start=1):
        LOG.info("Baixando deputado %d/%d (id=%s)", index, len(deputados_ids), deputy_id)
        try:
            detail = _json_or_empty(client.get_json(f"/deputados/{deputy_id}"))
            if isinstance(detail, Mapping):
                deputy = dict(detail)
            else:
                deputy = {"id": deputy_id}
            deputy.setdefault("id", deputy_id)
            deputados.append(deputy)
        except APIError as exc:
            errors.append({"etapa": "deputado", "idDeputado": deputy_id, "erro": str(exc), "status": exc.status})
            deputados.append({"id": deputy_id, "erro_coleta": str(exc)})

    votacoes_rows = list(votacoes.values())
    write_json(raw_dir / f"votacoes_{ANO}.json", votacoes_rows)
    write_json(raw_dir / f"votos_{ANO}.json", votos)
    write_json(raw_dir / f"orientacoes_{ANO}.json", orientacoes)
    write_json(raw_dir / f"orientacoes_bancada_{ANO}.json", orientacoes)
    write_json(raw_dir / f"deputados_{ANO}.json", deputados)
    write_csv(processed_dir / f"votacoes_{ANO}.csv", votacoes_rows)
    write_csv(processed_dir / f"votacoes_plenario_{ANO}.csv", votacoes_rows)
    write_csv(processed_dir / f"votos_{ANO}.csv", votos)
    write_csv(processed_dir / f"votos_individuais_{ANO}.csv", votos)
    write_csv(processed_dir / f"orientacoes_{ANO}.csv", orientacoes)
    write_csv(processed_dir / f"orientacoes_bancada_{ANO}.csv", orientacoes)
    write_csv(processed_dir / f"deputados_{ANO}.csv", deputados)

    manifest = {
        "ano": ANO,
        "geradoEm": datetime.now(timezone.utc).isoformat(),
        "apiBase": client.base_url,
        "fonteBulk": {
            "votacoes": f"https://dadosabertos.camara.leg.br/arquivos/votacoes/csv/votacoes-{ANO}.csv",
            "votos": f"https://dadosabertos.camara.leg.br/arquivos/votacoesVotos/csv/votacoesVotos-{ANO}.csv",
            "orientacoes": f"https://dadosabertos.camara.leg.br/arquivos/votacoesOrientacoes/csv/votacoesOrientacoes-{ANO}.csv",
        },
        "filtro": {"siglaOrgao": "PLEN", "aplicadoAposResposta": True},
        "janelas": [{"dataInicio": a.isoformat(), "dataFim": b.isoformat(), "maximoMeses": JANELA_MAX_MESES} for a, b in windows],
        "arquivos": {
            "raw": [f"dados/raw/votacoes_{ANO}.json", f"dados/raw/votos_{ANO}.json", f"dados/raw/orientacoes_{ANO}.json", f"dados/raw/orientacoes_bancada_{ANO}.json", f"dados/raw/deputados_{ANO}.json"],
            "processed": [f"dados/processed/votacoes_{ANO}.csv", f"dados/processed/votacoes_plenario_{ANO}.csv", f"dados/processed/votos_{ANO}.csv", f"dados/processed/votos_individuais_{ANO}.csv", f"dados/processed/orientacoes_{ANO}.csv", f"dados/processed/orientacoes_bancada_{ANO}.csv", f"dados/processed/deputados_{ANO}.csv"],
            "cache": "dados/raw/cache",
        },
        "contagens": {
            "votacoes": len(votacoes_rows),
            "votos": len(votos),
            "orientacoes": len(orientacoes),
            "deputados": len(deputados),
            "orientacoesIndisponiveis": len(unavailable_orientations),
        },
        "cacheHits": client.cache_hits,
        "requisicoesHTTP": client.requests,
        "retries": client.retries_used,
        "erros": errors,
        "votacoesSemOrientacoes": unavailable_orientations,
    }
    write_json(raw_dir / f"manifesto_{ANO}.json", manifest)
    write_json(processed_dir / "manifesto.json", manifest)
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Raiz do projeto (padrão: diretório pai de scripts)")
    parser.add_argument("--base-url", default=API_BASE, help="URL base da API")
    parser.add_argument("--timeout", type=float, default=45.0, help="Timeout por requisição em segundos")
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES, help="Número de retries para falhas transitórias")
    parser.add_argument("--rate-limit", type=float, default=DEFAULT_RATE_LIMIT, help="Intervalo mínimo entre requisições HTTP")
    parser.add_argument("--log-level", default="INFO", choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(asctime)s %(levelname)s %(message)s")
    try:
        manifest = collect(args)
    except KeyboardInterrupt:
        LOG.error("Coleta interrompida pelo usuário")
        return 130
    except Exception as exc:  # mantém erro explícito para uso em CI
        LOG.error("Coleta não concluída: %s", exc)
        return 1
    print(json.dumps({"contagens": manifest["contagens"], "erros": len(manifest["erros"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
