"""Tests for video2commons.frontend.urlextract."""

import importlib
import sys
import types
from pathlib import Path
from unittest import mock

import pytest

import video2commons
from video2commons.shared.wikitext import normalize_categories

# Modules imported by urlextract, stubbed to keep the tests off the network.
STUBBED_MODULES = [
    "pywikibot",
    "yt_dlp",
    "video2commons.backend",
    "video2commons.backend.encode",
    "video2commons.backend.encode.transcode",
    "video2commons.frontend.shared",
    "video2commons.frontend.wcqs",
    "video2commons.shared.ratelimiting",
    "video2commons.shared.yt_dlp",
]

YOUTUBE_INFO = {
    "id": "abcdefghijk",
    "title": "Example video",
    "description": "This is an example video about seals and the people who look after them.",
    "uploader": "Example channel",
    "uploader_url": "https://www.youtube.com/@example",
    "upload_date": "20240102",
    "license": "Creative Commons Attribution license (reuse allowed)",
    "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
    "extractor": "youtube",
    "extractor_key": "Youtube",
}


@pytest.fixture
def urlextract(monkeypatch):
    """Import urlextract with its heavy dependencies stubbed out."""
    for name in STUBBED_MODULES:
        monkeypatch.setitem(sys.modules, name, mock.MagicMock())

    # Importing the frontend package would start the whole Flask app.
    frontend = types.ModuleType("video2commons.frontend")
    frontend.__path__ = [str(Path(video2commons.__path__[0]) / "frontend")]
    monkeypatch.setitem(sys.modules, "video2commons.frontend", frontend)
    monkeypatch.delitem(sys.modules, "video2commons.frontend.urlextract", raising=False)

    module = importlib.import_module("video2commons.frontend.urlextract")
    yield module
    sys.modules.pop("video2commons.frontend.urlextract", None)


def mock_api(urlextract, parse, spamblacklist=None):
    """Mock the MediaWiki API responses used to validate a description."""
    responses = {"parse": parse, "spamblacklist": spamblacklist}

    def simple_request(action, **kwargs):
        request = mock.MagicMock()
        request.submit.return_value = responses[action]
        return request

    urlextract.SITE.simple_request.side_effect = simple_request


def test_do_validate_filedesc_normalizes_categories(urlextract):
    mock_api(urlextract, {"parse": {"externallinks": []}})

    filedesc = urlextract.do_validate_filedesc(
        "Description\n[[ category: a ]] [[ category: b_c]]"
    )

    assert filedesc == "Description\n[[Category:a]]\n[[Category:b c]]"
    urlextract.SITE.simple_request.assert_called_once_with(
        action="parse", text=filedesc, prop="externallinks"
    )


def test_do_validate_filedesc_spam_blacklist(urlextract):
    mock_api(
        urlextract,
        {"parse": {"externallinks": ["https://spam.example"]}},
        {"spamblacklist": {"result": "blacklisted", "matches": ["spam.example"]}},
    )

    with pytest.raises(AssertionError, match="spam blacklist! Matches: spam.example"):
        urlextract.do_validate_filedesc("[[category:a]] https://spam.example")


def test_do_validate_filedesc_rejects_long_description(urlextract):
    with pytest.raises(AssertionError, match="longer than 128 KB"):
        urlextract.do_validate_filedesc("a" * (128 * 1024 + 1))


def test_do_validate_filedesc_rejects_too_many_links(urlextract):
    with pytest.raises(AssertionError, match="more than 500 links"):
        urlextract.do_validate_filedesc("[[Category:A]]\n" * 501)


def test_do_validate_filedesc_rejects_deep_nesting(urlextract):
    with pytest.raises(AssertionError, match="more than 50 levels deep"):
        urlextract.do_validate_filedesc("{{T|" * 51 + "}}" * 51)


def test_do_validate_filedesc_accepts_unnested_templates(urlextract):
    mock_api(urlextract, {"parse": {"externallinks": []}})
    filedesc = "{{T}}\n" * 51

    assert urlextract.do_validate_filedesc(filedesc) == filedesc


def test_normalize_leaves_dummy_desc_unchanged(urlextract):
    filedesc = urlextract.make_dummy_desc("My video.webm")["filedesc"]

    assert urlextract.DEFAULT_LICENSE in filedesc
    assert normalize_categories(filedesc) == filedesc


def test_normalize_leaves_youtube_desc_unchanged(urlextract):
    info = urlextract.clean_info(YOUTUBE_INFO)
    filedesc = urlextract.make_info_desc("video.webm", info)["filedesc"]

    assert normalize_categories(filedesc) == filedesc
