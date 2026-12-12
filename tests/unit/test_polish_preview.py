from unittest import TestCase
from unittest.mock import Mock
from doubao_input.polish_preview import PolishCoordinator


class PreviewTest(TestCase):
    def test_new_text_discards_cache_but_noise_does_not(self):
        preview = PolishCoordinator(Mock(), Mock())
        preview.begin("old")
        self.assertTrue(preview.invalidate("new"))
        preview.finish("new", "corrected")
        self.assertFalse(preview.invalidate("new"))
        self.assertEqual(preview.cached("new"), "corrected")
        preview.invalidate("more speech")
        self.assertIsNone(preview.cached("new"))

    def test_repeated_recordings_do_not_reuse_prior_result_or_timer(self):
        schedule, remove = Mock(return_value=7), Mock()
        preview = PolishCoordinator(schedule, remove)
        for _ in range(30):
            preview.arm(Mock())
            preview.begin("repeated sentence")
            preview.finish("repeated sentence", "corrected")
            preview.reset()
            self.assertIsNone(preview.cached("repeated sentence"))
            self.assertEqual(preview.inflight, "")
        self.assertEqual(remove.call_count, 30)

    def test_promotion_keeps_the_original_delivery_exactly_once(self):
        coordinator = PolishCoordinator(Mock(), Mock())
        coordinator.begin("draft")
        self.assertTrue(coordinator.prepare_final("draft", "window", True, True))
        self.assertTrue(coordinator.finalizing)
        self.assertFalse(coordinator.previewing)
        self.assertEqual(coordinator.take_final(), ("draft", "window", True))
        self.assertIsNone(coordinator.take_final())
        self.assertFalse(coordinator.finalizing)

    def test_changed_text_cannot_promote_an_older_request(self):
        coordinator = PolishCoordinator(Mock(), Mock())
        coordinator.begin("draft")
        self.assertFalse(coordinator.prepare_final("different", "window", False, True))
        self.assertEqual(coordinator.take_final(), ("different", "window", False))
