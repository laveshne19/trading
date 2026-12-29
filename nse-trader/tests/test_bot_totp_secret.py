import unittest

from nse_trader.bot.creds import normalize_totp_secret, totp


class TotpSecretTests(unittest.TestCase):
    def test_accepts_lowercase_spaces_and_dashes(self):
        self.assertEqual(normalize_totp_secret("jbsw y3dp-ehpk 3pxp"), "JBSWY3DPEHPK3PXP")

    def test_accepts_full_otpauth_link(self):
        link = "otpauth://totp/Groww:me?secret=JBSWY3DPEHPK3PXP&issuer=Groww"
        self.assertEqual(normalize_totp_secret(link), "JBSWY3DPEHPK3PXP")

    def test_rejects_token_with_hint_and_no_value(self):
        token = "eyJhbGciOiJIUzI1.NiJ9" * 30
        with self.assertRaises(ValueError) as ctx:
            normalize_totp_secret(token)
        msg = str(ctx.exception)
        self.assertIn("long TOTP token", msg)
        self.assertNotIn("eyJ", msg)

    def test_strips_bracketed_paste_codes(self):
        self.assertEqual(normalize_totp_secret("\x1b[200~JBSWY3DPEHPK3PXP\x1b[201~"), "JBSWY3DPEHPK3PXP")

    def test_known_rfc_vector(self):
        # RFC 6238 SHA1 secret "12345678901234567890" in base32, t=59 -> 94287082 (8 digits)
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(totp(secret, at=59, digits=8), "94287082")


if __name__ == "__main__":
    unittest.main()
