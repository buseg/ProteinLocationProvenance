"""GO basic (go-basic.obo), release 2026-07-26: the same release as the go graph (locx/kg/releases.py)."""
from locx.config import RAW
from locx.io import download

URL = "https://release.geneontology.org/2026-08-05/ontology/go-basic.obo"


def fetch():
    return download(URL, RAW / "go" / "go-basic.obo")
