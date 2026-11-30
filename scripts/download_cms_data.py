#!/usr/bin/env python3
"""
Descarga y verifica el dataset público de dimuones del CMS Open Data (CERN).
Por defecto descarga MuRun2010B.csv (CERN Open Data Record 700, 100,000 eventos,
sqrt(s) = 7 TeV, 21 columnas con cinemática completa de ambos muones y masa M).
"""
import argparse
import hashlib
import os
import sys
import urllib.request

DEFAULT_URL = "https://opendata.cern.ch/record/700/files/MuRun2010B.csv"
DEFAULT_OUT = "datos_cern.csv"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_schema(path: str) -> int:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        header = f.readline().strip().split(",")
        if len(header) < 21:
            raise ValueError(
                f"Esquema inesperado: se esperaban >=21 columnas, se hallaron {len(header)}: {header}"
            )
        n_rows = sum(1 for _ in f)
    return n_rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Descarga CMS Open Data (dimuones).")
    parser.add_argument("--url", default=DEFAULT_URL, help="URL del archivo CSV en CERN Open Data")
    parser.add_argument("--output", default=DEFAULT_OUT, help="Ruta de salida (default: datos_cern.csv)")
    parser.add_argument("--force", action="store_true", help="Re-descargar aunque ya exista")
    args = parser.parse_args()

    if os.path.exists(args.output) and not args.force:
        n_rows = verify_schema(args.output)
        digest = sha256_file(args.output)
        print(f"[OK] {args.output} ya existe ({n_rows:,} eventos, SHA-256: {digest[:16]}...).")
        return 0

    print(f"[+] Descargando {args.url} -> {args.output} ...")
    try:
        urllib.request.urlretrieve(args.url, args.output)
    except Exception as exc:
        print(f"[Error] No se pudo descargar el dataset: {exc}", file=sys.stderr)
        return 1

    n_rows = verify_schema(args.output)
    digest = sha256_file(args.output)
    size_mb = os.path.getsize(args.output) / (1024 * 1024)
    print(f"[OK] Descargado: {args.output} ({size_mb:.2f} MB, {n_rows:,} eventos)")
    print(f"[OK] SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
