import unittest
from datetime import datetime
import emailclassifier as ec

class TestDateExtraction(unittest.TestCase):
    def test_extract_dates_standard_formats(self):
        text = "The webinar is on 15th August 2026 at 10 AM. Registration closes on 10/08/2026."
        dates = ec.extract_dates_from_text(text)
        self.assertGreaterEqual(len(dates), 2)
        years = [d.year for d in dates]
        months = [d.month for d in dates]
        self.assertIn(2026, years)
        self.assertIn(8, months)

    def test_extract_dates_iso_format(self):
        text = "Hackathon submission deadline: 2026-09-01."
        dates = ec.extract_dates_from_text(text)
        self.assertGreaterEqual(len(dates), 1)
        self.assertEqual(dates[0].year, 2026)
        self.assertEqual(dates[0].month, 9)
        self.assertEqual(dates[0].day, 1)

    def test_expired_event_detection_past_date(self):
        subject = "Register for National AI Summit 2020"
        body = "Event held on 15th March 2020. Register at link."
        sender = "events@example.com"
        is_expired, reason = ec.check_is_expired_event_or_registration(subject, sender, body)
        self.assertTrue(is_expired)
        self.assertIn("passed on", reason)

    def test_future_event_not_expired(self):
        future_year = datetime.now().year + 1
        subject = f"Register for Global Cyber Hackathon {future_year}"
        body = f"Registration deadline is 25th December {future_year}."
        sender = "hackathon@example.com"
        is_expired, reason = ec.check_is_expired_event_or_registration(subject, sender, body)
        self.assertFalse(is_expired)
        self.assertEqual(reason, "")

    def test_exam_timetable_never_expired(self):
        subject = "CAT-1 Examination Timetable for 1st Year Students"
        body = "CAT-1 exams scheduled on 10th January 2020."
        sender = "coe@rajalakshmi.edu.in"
        is_expired, reason = ec.check_is_expired_event_or_registration(subject, sender, body)
        self.assertFalse(is_expired)

if __name__ == "__main__":
    unittest.main()
