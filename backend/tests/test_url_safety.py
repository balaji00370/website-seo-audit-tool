import pytest

from app.crawler.url_safety import HostGuard, UnsafeURLError, is_blocked_ip, validate_url_syntax


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
    "100.64.0.1", "224.0.0.1", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1",
])
def test_blocked_ips(ip):
    assert is_blocked_ip(ip)


@pytest.mark.parametrize("ip", ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"])
def test_public_ips_allowed(ip):
    assert not is_blocked_ip(ip)


@pytest.mark.parametrize("url", [
    "ftp://example.com", "file:///etc/passwd", "javascript:alert(1)", "http://", "https://user:pw@example.com",
    "http://example.com:99999",
])
def test_bad_syntax(url):
    with pytest.raises(UnsafeURLError):
        validate_url_syntax(url)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost:8000/", "http://2130706433/", "http://169.254.169.254/latest",
    "http://[::1]/", "http://0x7f.0.0.1/", "http://app.localhost/",
])
async def test_guard_blocks_local_targets(url):
    with pytest.raises(UnsafeURLError):
        await HostGuard(allow_private=False).check(url)


async def test_guard_allows_public_ip_literal():
    await HostGuard(allow_private=False).check("https://8.8.8.8/")


async def test_guard_allow_private_flag():
    await HostGuard(allow_private=True).check("http://127.0.0.1/")
