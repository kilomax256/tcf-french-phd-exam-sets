"""python3 test_teach.py"""
import json
import re
import unittest
from datetime import date, timedelta

import teach
import voice

D = date(2027, 1, 4)


def session(s, day, missed=()):
    s["pending"] = teach.plan(s, day)
    return teach.result(s, list(missed), "", day)


class Teach(unittest.TestCase):
    def test_lessons_are_small_and_complete(self):
        seen = set()
        for x in teach.COURSE:
            self.assertLessEqual(len(x["items"]), 8)
            self.assertFalse(seen & {i[0] for i in x["items"]})
            seen |= {i[0] for i in x["items"]}
            self.assertTrue(x["do"] and x["sound"]["how"] and all(len(d) == 3 for d in x["dialogue"]))

    def test_no_english_prompt_has_two_answers(self):
        english = [i[1] for x in teach.COURSE for i in x["items"]]
        self.assertEqual(len(english), len(set(english)))

    def test_every_unit_ends_with_a_listening_text(self):
        units = json.loads((teach.HERE / "assets" / "start_course.json").read_text(encoding="utf-8"))["units"]
        for u in range(2, len(units) + 1):
            last = [x for x in teach.COURSE if x["unit"] == u][-1]
            self.assertTrue(last["read"]["lines"] and all(len(q) == 2 for q in last["read"]["ask"]))

    def test_every_line_has_a_recording(self):
        audio = teach.HERE.parent / "course" / "audio"
        if audio.exists():
            self.assertEqual({f.stem for f in audio.glob("*.mp3")}, set(voice.lines()))

    def test_page_matches_the_course(self):
        page = teach.HERE.parent / "course" / "index.html"
        if page.exists():
            data = re.search(r'id="course">(.*?)</script>', page.read_text(encoding="utf-8"), re.S).group(1)
            self.assertEqual(json.loads(data)["lessons"], teach.COURSE)

    def test_words_come_back_later_each_time(self):
        s = session(teach.new("A", 5, "tef"), D)
        self.assertEqual(teach.due(s, D), [])
        self.assertEqual(len(teach.due(s, D + timedelta(1))), 7)
        session(s, D + timedelta(1))
        self.assertEqual(s["words"]["merci"]["due"], (D + timedelta(4)).isoformat())

    def test_low_recall_stops_new_lessons(self):
        s = session(teach.new("A", 5, "tef"), D)
        session(s, D + timedelta(1), ["merci", "oui"])
        self.assertIsNone(teach.plan(s, D + timedelta(2))["lesson"])
        self.assertEqual(s["words"]["merci"]["box"], 0)

    def test_one_lesson_a_day(self):
        self.assertIsNone(teach.plan(session(teach.new("A", 5, "tef"), D), D)["lesson"])

    def test_wrong_word_is_refused_before_anything_changes(self):
        s = teach.new("A", 5, "tef")
        s["pending"] = teach.plan(s, D)
        with self.assertRaises(ValueError):
            teach.result(s, ["chien"], "", D)
        self.assertEqual(s["done"], [])

    def test_learner_reaches_the_end(self):
        s = teach.new("A", 5, "tef")
        for n in range(len(teach.COURSE) + 1):
            session(s, D + timedelta(n))
        self.assertEqual(len(s["done"]), len(teach.COURSE))
        self.assertIn("stage 3", teach.brief(s, teach.plan(s, D + timedelta(60))))


if __name__ == "__main__":
    unittest.main()
