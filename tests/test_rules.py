import unittest
import emailclassifier as ec

class TestRules(unittest.TestCase):
    def test_priority_senders_matching(self):
        self.assertTrue(ec.is_priority_sender("COE REC <coe@rajalakshmi.edu.in>"))
        self.assertTrue(ec.is_priority_sender("Training Team <training@rajalakshmi.edu.in>"))
        self.assertFalse(ec.is_priority_sender("Spammer <spammer@junkmail.com>"))

    def test_hard_rules_important(self):
        res = ec.apply_hard_rules("ESE Timetable Released for AI-DS", "coe@rajalakshmi.edu.in", "Exam instructions")
        self.assertEqual(res, "IMPORTANT")

        res2 = ec.apply_hard_rules("Inter-College CTF Cybersecurity Challenge", "club@rec.edu", "Register for capture the flag")
        self.assertEqual(res2, "IMPORTANT")

    def test_hard_rules_spam(self):
        res = ec.apply_hard_rules("You won 1,000,000 prize claim free gift", "promo@ad.com", "Click unsubscribe")
        self.assertEqual(res, "SPAM")

    def test_extract_sender_email(self):
        self.assertEqual(ec.extract_sender_email("John Doe <john@example.com>"), "john@example.com")
        self.assertEqual(ec.extract_sender_email("alice@example.com"), "alice@example.com")

if __name__ == "__main__":
    unittest.main()
