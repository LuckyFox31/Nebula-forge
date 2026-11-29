"""Tests of the keys of WireGuard computed by the Forge (forge/nebula_forge/wgkeys.py, #247): X25519 proved by the
vectors of RFC 7748, sections 5.2 and 6.1, then by the form of the keys WireGuard writes.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "forge"))

from nebula_forge import wgkeys  # noqa: E402

h = bytes.fromhex


class Rfc7748(unittest.TestCase):
    def test_the_two_vectors_of_section_5_2(self):
        vectors = (
            ("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4",
             "e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c",
             "c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552"),
            ("4b66e9d4d1b4673c5ad22691957d6af5c11b6421e0ea01d42ca4169e7918ba0d",
             "e5210f12786811d3f4b7959d0538ae2c31dbe7106fc03c3efc4cd549c715a493",
             "95cbde9476e8907d7aade45cb4b873f88b595a68799fa152e6f8f7647aac7957"),
        )
        for scalar, u, output in vectors:
            with self.subTest(scalar):
                self.assertEqual(wgkeys.x25519(h(scalar), h(u)).hex(), output)

    def test_the_iterations_of_section_5_2(self):
        k = u = (9).to_bytes(32, "little")
        expected = {1: "422c8e7a6227d7bca1350b3e2bb7279f7897b87bb6854b783c60e80311ae3079",
                    1000: "684cf59ba83309552800ef566f2f4d3c1c3887c49360e3875f2eb94d99532c51"}
        for iteration in range(1, 1001):
            k, u = wgkeys.x25519(k, u), k
            if iteration in expected:
                self.assertEqual(k.hex(), expected[iteration], iteration)

    def test_the_diffie_hellman_of_section_6_1(self):
        alice = h("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
        bob = h("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
        alice_public = wgkeys.x25519(alice)
        bob_public = wgkeys.x25519(bob)
        self.assertEqual(alice_public.hex(), "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")
        self.assertEqual(bob_public.hex(), "de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f")
        shared = "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"
        self.assertEqual(wgkeys.x25519(alice, bob_public).hex(), shared)
        self.assertEqual(wgkeys.x25519(bob, alice_public).hex(), shared)
        # As wg pubkey gives it, from the key in base64.
        self.assertEqual(wgkeys.public_key(base64.b64encode(alice).decode()),
                         base64.b64encode(alice_public).decode())


class Keys(unittest.TestCase):
    def test_a_new_private_key_is_clamped_and_written_as_wireguard_writes_it(self):
        for _ in range(20):
            key = wgkeys.private_key()
            raw = wgkeys.decode(key)
            self.assertEqual((len(key), key[-1]), (44, "="))
            self.assertEqual((raw[0] & 7, raw[31] & 128, raw[31] & 64), (0, 0, 64))
            self.assertTrue(wgkeys.is_key(wgkeys.public_key(key)))

    def test_refuses_what_is_not_a_key(self):
        for text in ("", "not base64!", base64.b64encode(b"x" * 31).decode(), base64.b64encode(b"x" * 33).decode()):
            with self.subTest(text):
                self.assertFalse(wgkeys.is_key(text))
                with self.assertRaises(ValueError):
                    wgkeys.decode(text)


if __name__ == "__main__":
    unittest.main()
