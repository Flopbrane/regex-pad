"""Offline link classification and domain boundary regressions."""

from dataclasses import FrozenInstanceError

import pytest

from links.classifier import LinkKind, SiteDomainPolicy, classify_link


@pytest.mark.parametrize(("href", "kind"), [
    ("", LinkKind.EMPTY),
    ("#", LinkKind.PAGE),
    ("#見出し", LinkKind.PAGE),
    ("/article/#heading", LinkKind.RELATIVE),
    ("../article.html", LinkKind.RELATIVE),
    ("./article", LinkKind.RELATIVE),
    ("article.html", LinkKind.RELATIVE),
    ("?q=日本語#result", LinkKind.RELATIVE),
    ("example.com/article", LinkKind.RELATIVE),
    ("/a%20b?q=x&y=z", LinkKind.RELATIVE),
    ("article#time:12", LinkKind.RELATIVE),
    ("article?q=urn:item", LinkKind.RELATIVE),
    ("mailto:user@example.com", LinkKind.SPECIAL),
    ("tel:+81-123-456", LinkKind.SPECIAL),
    ("ftp://example.com/file", LinkKind.SPECIAL),
    ("file:///C:/article.html", LinkKind.SPECIAL),
    ("JaVaScRiPt:alert(1)", LinkKind.SPECIAL),
    ("data:text/html,test", LinkKind.SPECIAL),
    ("custom+app:item", LinkKind.SPECIAL),
    ("https://other.test/path", LinkKind.EXTERNAL),
    ("//other.test/path", LinkKind.EXTERNAL),
    ("HTTPS://EXAMPLE.COM:443/a?b=c#d", LinkKind.INTERNAL),
    ("http://example.com:8080/", LinkKind.INTERNAL),
    ("//example.com/article", LinkKind.INTERNAL),
    ("https://example.com./", LinkKind.INTERNAL),
    ("https://example.com.evil.test", LinkKind.EXTERNAL),
    ("https://notexample.com", LinkKind.EXTERNAL),
    ("https://www.example.com", LinkKind.EXTERNAL),
])
def test_classification(href: str, kind: LinkKind) -> None:
    result = classify_link(href, SiteDomainPolicy(("Example.COM",)))
    assert result.kind == kind
    assert result.href == href


@pytest.mark.parametrize("href", [
    " ", " https://example.com", "https://example.com ",
    "https://exam\nple.com", "https://example.com\t/", "\x00https://example.com",
    "https://exam\u200bple.com", "https://example.com/\ud800",
    "https://example.com/a b", "https://example.com/<tag>",
    "https://example.com/%zz", "/bad%", "#bad%2",
    "https:", "https:/example.com", "https:///example.com", "//", "///evil.test",
    "https://user@example.com", "https://example.com@evil.test",
    "https://example.com:", "https://example.com:bad", "https://example.com:65536",
    "https://example.com:0", "https://example.com:-1",
    "https://[::1", "https://[::1]evil.test", "https://[::1]:80junk", "https://[v1.foo]/",
    "https://[fe80::1%25eth0]", "https://exa_mple.com", "https://-example.com",
    "https://example..com", "https://example.com..", "https://%65xample.com",
    "https://127.1", "https://2130706433", "https://0177.0.0.1",
    "https://0x7f000001", "https://0x7f.0.0.1",
    "https://example.com\\@evil.test", "C:/article.html", "C:\\article.html",
    "://example.com", "1https://example.com", "https://example.com\uff1a80",
    "https://faß.de/", "https://ｅxample.com/", "https://xn--/",
])
def test_invalid_urls_are_not_repaired_or_treated_as_external(href: str) -> None:
    result = classify_link(href)
    assert result.kind == LinkKind.INVALID
    assert result.href == href
    assert result.reason


def test_explicit_subdomain_policy_respects_label_boundaries() -> None:
    policy = SiteDomainPolicy(("example.com",), include_subdomains=True)
    assert classify_link("https://www.example.com", policy).kind == LinkKind.INTERNAL
    assert classify_link("https://a.b.example.com", policy).kind == LinkKind.INTERNAL
    assert classify_link("https://notexample.com", policy).kind == LinkKind.EXTERNAL
    assert classify_link("https://example.com.evil.test", policy).kind == LinkKind.EXTERNAL


def test_idna_and_domain_normalization() -> None:
    policy = SiteDomainPolicy(("例え.テスト", "EXAMPLE.COM.", "example.com"))
    assert policy.domains == ("xn--r8jz45g.xn--zckzah", "example.com")
    for href in ("https://例え.テスト/記事", "//xn--r8jz45g.xn--zckzah/path"):
        result = classify_link(href, policy)
        assert result.kind == LinkKind.INTERNAL
        assert result.host == "xn--r8jz45g.xn--zckzah"


@pytest.mark.parametrize(("domain", "href", "host"), [
    ("127.0.0.1", "http://127.0.0.1:8000/", "127.0.0.1"),
    ("[2001:db8::1]", "https://[2001:0db8::1]:443/", "2001:db8::1"),
    ("::1", "//[::1]/", "::1"),
    ("localhost", "http://localhost/", "localhost"),
])
def test_ip_and_local_hosts(domain: str, href: str, host: str) -> None:
    result = classify_link(href, SiteDomainPolicy((domain,), include_subdomains=True))
    assert result.kind == LinkKind.INTERNAL
    assert result.host == host


@pytest.mark.parametrize("domain", [
    "", " example.com", "https://example.com", "example.com/path",
    "*.example.com", "example.com:443", "user@example.com", "example.com?x",
    "example.com#x", "example..com", "bad_host", "[bad]", "127.1", "fe80::1%eth0",
    "faß.de", "ｅxample.com", "xn--",
])
def test_invalid_settings_are_rejected(domain: str) -> None:
    with pytest.raises(ValueError):
        SiteDomainPolicy((domain,))


def test_no_config_does_not_guess_an_own_domain() -> None:
    assert classify_link("https://example.com").kind == LinkKind.EXTERNAL
    assert classify_link("https://example.com", SiteDomainPolicy()).kind == LinkKind.EXTERNAL
    assert classify_link("//example.com").kind == LinkKind.EXTERNAL


def test_ip_domains_do_not_match_dns_suffixes() -> None:
    policy = SiteDomainPolicy(("127.0.0.1",), include_subdomains=True)
    assert classify_link("http://other.test", policy).kind == LinkKind.EXTERNAL
    assert classify_link("http://a.127.0.0.1", policy).kind == LinkKind.EXTERNAL


def test_results_and_configuration_are_immutable() -> None:
    policy = SiteDomainPolicy(("example.com",))
    result = classify_link("https://example.com", policy)
    with pytest.raises(FrozenInstanceError):
        policy.domains = ()  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(FrozenInstanceError):
        result.href = "changed"  # pyright: ignore[reportAttributeAccessIssue]
