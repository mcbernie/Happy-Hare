# Shift register (extras/shift_register.py) initial-state tests.
#
# The Prusa MMU3 drives its stepper ENABLE lines through inverted virtual
# pins (!mmu_sr:1/3/5 -- TMC2130 EN is active-low). Real Klipper's
# stepper_enable.setup_enable_pin claims the pin and sets max_duration but
# never calls setup_start_value, so the bit's initial physical state must
# already be the pin's logical default (0 = disabled). Otherwise the first
# (deferred) SR write drives EN low and energizes all drivers while Klipper
# believes they are off -- and M84 then skips them as "already disabled".

import unittest

from test.hh import session


class TestShiftRegisterInitialState(unittest.TestCase):

    def setUp(self):
        # Fresh session per test: each test claims SR bits, so a shared
        # session would make the tests order-dependent.
        self.hh = session('prusa_mmu3')
        self.hh.boot()
        self.ppins = self.hh.printer.lookup_object('pins')
        self.sr = self.hh.printer.lookup_object('shift_register mmu_sr')

    def tearDown(self):
        self.hh.close()

    def _bit(self, bit_num):
        """Physical state of one SR bit as the next write would emit it."""
        return (self.sr.state >> bit_num) & 1

    def _claim_like_stepper_enable(self, desc):
        """Claim a pin the way Klipper's stepper_enable.setup_enable_pin does."""
        pin = self.ppins.setup_pin('digital_out', desc)
        pin.setup_max_duration(0.)
        return pin

    def test_inverted_enable_pins_start_physically_high(self):
        # Bits 1/3/5 are not claimed by the harness (its fake stepper_enable
        # creates no pins), so claim them here exactly as Klipper would.
        for bit in (1, 3, 5):
            with self.subTest(bit=bit):
                self._claim_like_stepper_enable('!mmu_sr:%d' % bit)
                self.assertEqual(self._bit(bit), 1,
                                 'EN bit %d starts low -> driver energized at first SR write' % bit)

    def test_explicit_start_value_is_respected(self):
        pin = self.ppins.setup_pin('digital_out', '!mmu_sr:7')
        pin.setup_start_value(1, 0)
        self.assertEqual(self._bit(7), 0)   # logical 1, inverted -> physical 0
        pin = self.ppins.setup_pin('digital_out', 'mmu_sr:6')
        pin.setup_start_value(1, 0)
        self.assertEqual(self._bit(6), 1)

    def test_unclaimed_led_bits_stay_low(self):
        led_mask = self.sr.led_mask
        self.assertEqual(led_mask, 0xFF00)
        self.assertEqual(self.sr.state & led_mask, 0)


if __name__ == '__main__':
    unittest.main()
