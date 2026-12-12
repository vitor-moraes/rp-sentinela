"""Fetch editions of the Ribeirão Preto Diário Oficial from the Cespro portal.

The portal exposes an undocumented JSON search endpoint that returns editions
for a date range, ten per page. Each edition points to a PDF hosted on Dropbox.

This module is split in three parts:

* ``Edition``       - typed view of one API record.
* ``GazetteClient`` - talks to the Cespro API and to Dropbox.
* ``GazetteStore``  - decides where files live on disk and what is already there.

Run from ``app/src``::

    python -m sentinela.ingestion.download --since 2026-11-10 --dry-run
    python -m sentinela.ingestion.download --since 2026-11-09 --until 2026-11-20 --dest data/raw
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from sentinela.config import get_settings

logger = logging.getLogger(__name__)

CESPRO_ENDPOINT = "https://cespro.com.br/_data/api.php"
RIBEIRAO_PRETO_ID = 9314
PAGE_SIZE = 10
PDF_MAGIC = b"%PDF"


@dataclass(frozen=True, slots=True)
class Edition:
    """One published edition of the gazette."""

    cespro_id: str
    number: str
    published_on: date
    page_count: int
    published_time: str | None
    pdf_url: str
    # entity (e.g. "Prefeitura") -> departments that published acts in this edition
    publishers: dict[str, list[str]] = field(default_factory=dict)

    @property
    def is_extra(self) -> bool:
        return "EXTRA" in self.number.upper()

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Edition:
        publishers: dict[str, list[str]] = {}
        for act in raw.get("dados_diario_oficial_diploma_pesquisa") or []:
            depts = publishers.setdefault(act.get("ds_entidade") or "unknown", [])
            dept = act.get("ds_orgao") or "unknown"
            if dept not in depts:
                depts.append(dept)

        return cls(
            cespro_id=str(raw["cd_diario_oficial"]),
            number=str(raw.get("nr_diario_oficial") or ""),
            published_on=date.fromisoformat(raw["dt_diario_oficial"]),
            page_count=int(raw.get("nr_paginas") or 0),
            published_time=raw.get("ds_hora_publicacao"),
            # A www.dropbox.com share link renders an HTML preview; this host serves raw bytes.
            pdf_url=(raw.get("tx_url_file") or "").replace(
                "www.dropbox.com", "dl.dropboxusercontent.com"
            ),
            publishers=publishers,
        )

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["published_on"] = self.published_on.isoformat()
        data["is_extra"] = self.is_extra
        return data


class GazetteClient:
    """Thin client over the Cespro search API."""

    def __init__(self, municipality_id: int = RIBEIRAO_PRETO_ID, pause: float = 1.0) -> None:
        self.municipality_id = municipality_id
        self.pause = pause  # seconds between requests; the portal is a small public service
        self.http = self._build_session()

    def _build_session(self) -> requests.Session:
        retry = Retry(
            total=3,
            backoff_factor=2,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET", "POST"}),
        )
        session = requests.Session()
        session.mount("https://", HTTPAdapter(max_retries=retry))
        session.headers.update(
            {
                "User-Agent": f"{get_settings().project_name}/0.1",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": (
                    "https://cespro.com.br/visualizarDiarioOficial.php"
                    f"?cdMunicipio={self.municipality_id}"
                ),
            }
        )
        return session

    def _search_page(self, since: date, until: date, page: int) -> list[dict[str, Any]]:
        params = {
            "operacao": "content-diario-oficial",
            "busca": "t",
            "cdMunicipio": self.municipality_id,
            "nPage": page,
            "dataInicial": since.strftime("%d/%m/%Y"),
            "dataFinal": until.strftime("%d/%m/%Y"),
            "edicao": "",
            "palavra": "",
            "orgao": -1,
        }
        # The portal's own frontend posts a JSON string as a text body, not form data.
        body = json.dumps({"ID": self.municipality_id, "page": str(page)})
        resp = self.http.post(CESPRO_ENDPOINT, params=params, data=body, timeout=30)
        resp.raise_for_status()
        try:
            payload = json.loads(resp.content.decode("utf-8-sig"))  # response has a BOM
        except ValueError as exc:
            raise RuntimeError(f"Cespro returned non-JSON: {resp.text[:200]!r}") from exc
        return payload.get("dados_diario_oficial_pesquisa") or []

    def editions(self, since: date, until: date, max_pages: int = 50) -> Iterator[Edition]:
        """Yield every edition published between ``since`` and ``until`` (inclusive)."""
        seen: set[str] = set()
        for page in range(1, max_pages + 1):
            rows = self._search_page(since, until, page)
            fresh = [r for r in rows if str(r.get("cd_diario_oficial")) not in seen]
            logger.debug("page %d: %d rows, %d new", page, len(rows), len(fresh))
            if not fresh:
                return

            for row in fresh:
                seen.add(str(row.get("cd_diario_oficial")))
                try:
                    edition = Edition.from_api(row)
                except (KeyError, ValueError) as exc:
                    logger.warning("skipping malformed record %r: %s", row.get("cd_diario_oficial"), exc)
                    continue
                # The API occasionally leaks editions outside the requested window.
                if since <= edition.published_on <= until:
                    yield edition

            if len(rows) < PAGE_SIZE:
                return
            time.sleep(self.pause)

    def fetch_pdf(self, edition: Edition, target: Path) -> int:
        """Stream the edition's PDF to ``target``. Returns the number of bytes written."""
        if not edition.pdf_url:
            raise ValueError(f"edition {edition.number} has no PDF link")

        partial = target.with_suffix(".part")
        written = 0
        with self.http.get(edition.pdf_url, stream=True, timeout=120) as resp:
            resp.raise_for_status()
            chunks = resp.iter_content(chunk_size=64 * 1024)
            first = next(chunks, b"")
            if not first.startswith(PDF_MAGIC):
                raise ValueError(
                    f"edition {edition.number}: expected a PDF, got "
                    f"{resp.headers.get('content-type')!r}"
                )
            with partial.open("wb") as fh:
                for chunk in (first, *chunks):
                    fh.write(chunk)
                    written += len(chunk)
        partial.replace(target)  # only complete files ever get the final name
        time.sleep(self.pause)
        return written


class GazetteStore:
    """On-disk layout: ``<root>/<YYYY>/<MM>/<cespro_id>.pdf`` plus a ``.json`` sidecar."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def pdf_path(self, edition: Edition) -> Path:
        d = edition.published_on
        return self.root / f"{d:%Y}" / f"{d:%m}" / f"{edition.cespro_id}.pdf"

    def has(self, edition: Edition) -> bool:
        return self.pdf_path(edition).is_file()

    def save(self, client: GazetteClient, edition: Edition) -> Path:
        pdf = self.pdf_path(edition)
        pdf.parent.mkdir(parents=True, exist_ok=True)
        size = client.fetch_pdf(edition, pdf)
        pdf.with_suffix(".json").write_text(
            json.dumps(edition.to_json(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        logger.info("saved %s (%.1f MB, %d pages)", pdf, size / 1e6, edition.page_count)
        return pdf


def sync(
    since: date,
    until: date,
    store: GazetteStore,
    client: GazetteClient | None = None,
    *,
    force: bool = False,
) -> tuple[list[Path], list[Edition]]:
    """Download every edition in the window that is not stored yet.

    Returns ``(saved_paths, failed_editions)``.
    """
    client = client or GazetteClient()
    saved: list[Path] = []
    failed: list[Edition] = []
    for edition in client.editions(since, until):
        if store.has(edition) and not force:
            logger.debug("already stored: %s", edition.cespro_id)
            continue
        try:
            saved.append(store.save(client, edition))
        except (requests.RequestException, ValueError, OSError) as exc:
            logger.error("edition %s (%s) failed: %s", edition.number, edition.published_on, exc)
            failed.append(edition)
    return saved, failed


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync the Ribeirão Preto Diário Oficial PDFs.")
    parser.add_argument("--since", type=date.fromisoformat, default=date.today(),
                        help="first day, YYYY-MM-DD (default: today)")
    parser.add_argument("--until", type=date.fromisoformat,
                        help="last day, YYYY-MM-DD (default: same as --since)")
    parser.add_argument("--dest", type=Path, default=Path("data/gazette"),
                        help="root folder for downloaded files")
    parser.add_argument("--dry-run", action="store_true",
                        help="list editions without downloading")
    parser.add_argument("--force", action="store_true",
                        help="re-download editions already on disk")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    args.until = args.until or args.since
    if args.until < args.since:
        parser.error("--until is before --since")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )

    if args.dry_run:
        editions = list(GazetteClient().editions(args.since, args.until))
        for e in editions:
            tag = " EXTRA" if e.is_extra else ""
            print(f"{e.published_on}  #{e.number}{tag}  {e.page_count}p  "
                  f"{', '.join(e.publishers) or '-'}")
        if not editions:
            logger.warning("no editions found (weekends/holidays have none; "
                           "the daily edition is usually out between 17:00 and 18:30)")
        return 0

    saved, failed = sync(args.since, args.until, GazetteStore(args.dest), force=args.force)
    logger.info("done: %d saved, %d failed", len(saved), len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
