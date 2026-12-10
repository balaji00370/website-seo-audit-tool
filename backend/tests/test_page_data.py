from app.crawler.page_data import extract_page_data
from app.crawler.urls import is_internal, normalize_url

HTML = """
<html lang="en"><head>
<title>  My   Page </title>
<meta name="Description" content="Desc here">
<meta name="robots" content="noindex, follow">
<link rel="canonical" href="/canon">
<meta property="og:title" content="OG">
<script src="http://cdn.example.com/x.js"></script>
</head><body>
<h1>One</h1><h1>Two</h1>
<img src="a.png" alt="ok"><img src="b.png"><img src="c.png" alt="">
<a href="/b#frag">b</a><a href="/b">b again</a><a href="https://other.com/?utm_source=x&id=1">ext</a>
<a href="mailto:x@y.z">mail</a><a href="javascript:void(0)">js</a><a href="#top">top</a>
<script>var hidden = "words words words";</script>
<p>one two three</p>
</body></html>
"""


def test_extracts_fields():
    d = extract_page_data(HTML, "https://site.com/a/page")
    assert d.title == "My Page"
    assert d.meta_description == "Desc here"
    assert d.is_noindex
    assert d.canonical == "https://site.com/canon"
    assert d.h1_texts == ["One", "Two"]
    assert (d.image_count, d.images_missing_alt) == (3, 1)
    assert d.lang == "en"
    assert not d.has_viewport
    assert d.og_title == "OG" and d.og_image is None
    assert d.insecure_resources == ["http://cdn.example.com/x.js"]
    assert d.links == ["https://site.com/b", "https://other.com/?id=1"]
    # Visible words only; the script's text is not counted.
    assert d.word_count == len("One Two b b again ext mail js top one two three".split())


def test_normalize_url():
    assert normalize_url("HTTPS://Site.COM:443?utm_medium=a&q=1#x") == "https://site.com/?q=1"
    assert normalize_url("http://site.com:8080/p") == "http://site.com:8080/p"


def test_is_internal_ignores_www():
    assert is_internal("https://www.site.com/x", "site.com")
    assert not is_internal("https://blog.site.com/x", "site.com")
