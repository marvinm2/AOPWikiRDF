"""--bern2-cache-only: an empty BERN2 URL never reaches the network."""
from unittest import mock

from aopwiki_rdf.mapping import ner_el_mapper
import run_conversion


def test_empty_url_returns_error_without_network():
    with mock.patch("requests.post") as post:
        out = ner_el_mapper._bern2_post("TP53 is a gene.", "", timeout=1)
    assert "_error" in out
    post.assert_not_called()


def test_flag_sets_empty_url():
    cfg = run_conversion.build_config(["--enable-bern2", "--bern2-cache-only"])
    assert cfg.bern2_url == ""


def test_default_keeps_hosted_url():
    cfg = run_conversion.build_config(["--enable-bern2"])
    assert cfg.bern2_url.startswith("http")
