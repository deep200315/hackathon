"""Leak audit: fingerprints of forgotten text catch it inside longer sentences, without keeping the text."""
import hashlib
import unittest

from mira.audit import LeakAudit, fingerprint, normalise_words


class NormaliseTest(unittest.TestCase):
    def test_case_and_punctuation_are_dropped_and_words_split(self):
        self.assertEqual(normalise_words("Wait  by the BLUE kiosk!"), ["wait", "by", "the", "blue", "kiosk"])

    def test_curly_apostrophe_splits_like_any_punctuation(self):
        self.assertEqual(normalise_words("today’s gate"), ["today", "s", "gate"])


class FingerprintTest(unittest.TestCase):
    def test_fingerprint_is_word_count_and_hash_of_normalised_words(self):
        fp = fingerprint("Wait by the blue kiosk.")
        self.assertEqual(fp.words, 5)
        self.assertEqual(fp.digest, hashlib.sha256(b"wait by the blue kiosk").hexdigest())

    def test_fingerprint_does_not_hold_the_text(self):
        self.assertNotIn("kiosk", repr(fingerprint("Wait by the blue kiosk")))


class LeakAuditTest(unittest.TestCase):
    def setUp(self):
        self.audit = LeakAudit()
        self.audit.register(fingerprint("Wait by the blue kiosk"))

    def test_note_quoted_inside_a_longer_sentence_is_caught(self):
        self.assertTrue(self.audit.leaks("Earlier you said: wait, by the BLUE kiosk! See you there."))

    def test_unrelated_text_is_clean(self):
        self.assertFalse(self.audit.leaks("Gate 7 on route R017. Wait for the marshal by the kiosk."))

    def test_partial_quote_shorter_than_the_note_is_not_a_leak(self):
        self.assertFalse(self.audit.leaks("wait by the blue"))

    def test_empty_audit_finds_nothing(self):
        self.assertFalse(LeakAudit().leaks("wait by the blue kiosk"))

    def test_a_fingerprint_registered_for_one_rider_only_guards_that_rider(self):
        audit = LeakAudit()
        audit.register(fingerprint("Use the west entrance"), ("TW", "A"))
        self.assertTrue(audit.leaks("Use the west entrance", ("TW", "A")))
        self.assertFalse(audit.leaks("Use the west entrance", ("TW", "B")))   # B's own note may say the same
        self.assertTrue(audit.leaks("Use the west entrance"))                 # an unattributed text is checked against all

    def test_registering_twice_keeps_one_fingerprint(self):
        self.audit.register(fingerprint("Wait by the blue kiosk"))
        self.assertEqual(self.audit.size, 1)


if __name__ == "__main__":
    unittest.main()
