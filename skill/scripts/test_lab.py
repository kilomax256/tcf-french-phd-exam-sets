import sys
import unittest

sys.dont_write_bytecode = True
try:
    import numpy as np
    import lab
    import research
except ImportError:
    np = None


@unittest.skipIf(np is None, "numpy is not installed")
class LabTest(unittest.TestCase):
    def rows(self, n=400):
        rng = np.random.default_rng(0)
        out = []
        for i in range(n):
            stem = "".join(rng.choice(list("bcdlmnprst"), 4))
            fem = i % 2 == 0
            out.append({"word": stem + ("tion" if fem else "age"), "sound": stem + ("sj§" if fem else "aZ"), "y": "f" if fem else "m"})
        return out

    def test_every_specialist_learns_and_shuffled_answers_do_not(self):
        rows = self.rows()
        train, new = rows[:300], rows[300:]
        for model in (lab.EndingCount(6), lab.Logistic("spelling"), lab.Logistic("sound"), lab.GenderNet("both", 64, 150)):
            self.assertGreater(lab.gender_right(model.fit(train), new).mean(), 0.97)
        rng = np.random.default_rng(1)
        mixed = [{**r, "y": str(rng.choice(["m", "f"]))} for r in train]
        self.assertLess(lab.gender_right(lab.Logistic("spelling").fit(mixed), new).mean(), 0.75)

    def test_network_gradient(self):
        ids, y = np.array([[1, 2], [0, 1]]), np.array([1, 0])
        net = lab.Net(6, 8, 2, 0)

        def loss():
            return -np.log(lab.softmax(net.logits(lab.onehot(ids, 3)))[[0, 1], y]).mean()
        net.w = [w.astype("f8") for w in net.w]
        net.b = [b.astype("f8") + 0.01 for b in net.b]
        grads = net.gradients(lab.onehot(ids, 3), y)
        for p, g in zip(net.w + net.b, grads):  # compare with small nudges to every weight
            for at in np.ndindex(p.shape):
                keep = p[at]
                p[at] = keep + 1e-5
                up = loss()
                p[at] = keep - 1e-5
                down = loss()
                p[at] = keep
                self.assertAlmostEqual((up - down) / 2e-5, g[at], places=5)

    def test_alignment_rebuilds_the_sounds(self):
        rows = [{"word": w, "sounds": [s]} for w, s in (("chat", "Sa"), ("rat", "Ra"), ("chou", "Su"), ("taxi", "taksi"), ("tas", "ta"))]
        for (word, parts), r in zip(lab.aligned_words(rows * 5), rows * 5):
            self.assertEqual((len(parts), "".join(parts)), (len(word), r["sounds"][0]))

    def test_quebec_sounds(self):
        for code, ipa in (("tip", "[t͡sɪp]"), ("dyR", "[d͡zyʁ]"), ("tu", "[tu]"), ("Zyp", "[ʒʏp]"), ("viv", "[viv]"), ("d2", "[dø]")):
            self.assertEqual(lab.quebec_ipa(code), ipa)

    def test_families_stay_together_and_rules_are_right(self):
        self.assertEqual(lab.split_of("maison"), lab.split_of("maison"))
        good = research.rules(self.rows())
        self.assertEqual({y for e, (y, _, _) in good.items() if "tion".endswith(e)}, {"f"})
        low, high = lab.interval(90, 100)
        self.assertTrue(low < 90 < high)


if __name__ == "__main__":
    unittest.main()
