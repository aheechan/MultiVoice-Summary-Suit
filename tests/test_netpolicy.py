import unittest

from multivoice.llm import _is_direct_host
from multivoice.providers import _is_direct_host as provider_direct_host


class DirectHostTests(unittest.TestCase):
    def test_loopback_and_lan_bypass_proxy(self):
        for host in ("127.0.0.1", "localhost", "::1", "192.168.0.109",
                     "10.1.2.3", "172.20.1.1", "nas", "models.local"):
            self.assertTrue(_is_direct_host(host), host)
            self.assertTrue(provider_direct_host(host), host)

    def test_public_hosts_keep_proxy(self):
        for host in ("example.com", "8.8.8.8", "api.deepseek.com"):
            self.assertFalse(_is_direct_host(host), host)


if __name__ == "__main__":
    unittest.main()
