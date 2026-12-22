"""
Homing to the extruder endstop confirms the trigger against the debounced sensor.

The endstop of a homing move fires on the raw pin, so a single glitch of the extruder
sensor (EMI, a bouncing lever) ends the homing move early and the load continues from the
wrong reference. When the sensor has a debounce_delay configured, Happy Hare waits that
long after the trigger and asks the debounced sensor whether filament really is there; if
not, the trigger was a glitch and homing continues with the distance that is left.
Without a debounce_delay the trigger is trusted, exactly as before.
"""

import unittest
from unittest import mock

from test.hh import cfg as cfg_mod
from test.hh import session


def qidi_session(debounce_delay):
    """A calibrated QIDI session (homes to its 'extruder' sensor) with the given debounce."""
    real_assemble = cfg_mod.assemble

    def assemble(*args, **kwargs):
        fileconfig = real_assemble(*args, **kwargs)
        fileconfig.set('mmu_toolhead default', 'debounce_delay', str(debounce_delay))
        return fileconfig

    hh = session('qidi')
    with mock.patch.object(cfg_mod, 'assemble', assemble):
        hh.boot(calibrate=True)
    return hh


class TestExtruderHomingConfirmation(unittest.TestCase):

    GLITCH_AT = 2.0     # mm into each homing move; 3 of them stay short of the sensor
    GLITCH_LENGTH = 0.01  # s the glitching pin stays triggered
    # The bowden move leaves the tip at 1022mm in model coordinates (gate sensor = 0), past
    # the default sensor position (900mm). Moving the sensor out by this much puts it 8mm
    # ahead of the tip, so the homing move has real travel
    SENSOR_SHIFT = 130.0
    SENSOR_DISTANCE = 8.0   # mm from the end of the bowden move to the moved sensor

    def tearDown(self):
        self.hh.close()

    def boot(self, debounce_delay):
        self.hh = qidi_session(debounce_delay)
        self.assertEqual(self.hh.errors, [], 'bootup was not clean')
        unit = self.hh.mmu.mmu_unit(0)
        self.assertEqual(unit.p.extruder_homing_endstop, 'extruder')
        self.model = self.hh.filament()
        self.model.layout['extruder'] += self.SENSOR_SHIFT
        self.hh.place_filament(0)
        self.hh.run_gcode('MMU_PRELOAD GATE=0')
        self.assertEqual(self.hh.errors, [], 'preload was not clean')
        self.hh.heat_extruder(220)

    def glitch_extruder_sensor(self, times):
        """
        Make the next `times` homing moves towards the extruder sensor trip after GLITCH_AT
        mm, as a glitching pin would, while the filament has not reached the sensor. The
        pulse ends GLITCH_LENGTH later: the sensor is released through its real callback.
        """
        real_trip = self.model.trip_distance
        reactor = self.hh.reactor
        remaining = [times]

        def release(eventtime):
            self.hh.sensor('extruder').set(False)

        def trip_distance(gate, delta, names, sought=True):
            extruder = [name for name in names if name.split(':')[-1] == 'extruder']
            if remaining[0] > 0 and delta > 0 and sought and extruder:
                remaining[0] -= 1
                reactor.register_callback(release, reactor.monotonic() + self.GLITCH_LENGTH)
                return (extruder[0], self.GLITCH_AT)   # the name exactly as the move asked
            return real_trip(gate, delta, names, sought)

        # The fake toolhead's dwell() only records the delay; on a printer time passes, and
        # the pulse has to be able to end while Happy Hare waits for the debounced state
        toolhead = self.hh.printer.lookup_object('toolhead')
        real_dwell = toolhead.dwell

        def dwell(delay):
            real_dwell(delay)
            reactor.advance(delay)

        self.addCleanup(mock.patch.stopall)
        mock.patch.object(self.model, 'trip_distance', trip_distance).start()
        mock.patch.object(toolhead, 'dwell', dwell).start()
        return remaining

    def console(self):
        return "\n".join(self.hh.console)

    def test_a_glitch_the_debounced_sensor_does_not_confirm_is_ignored(self):
        self.boot(debounce_delay=0.2)
        from extras.mmu.mmu_constants import FILAMENT_POS_LOADED    # only once the fake tree exists
        remaining = self.glitch_extruder_sensor(1)
        self.hh.mmu.p.log_level = 2     # debug, to see the homing result
        self.hh.run_gcode('MMU_LOAD')
        self.assertEqual(remaining[0], 0, 'the glitch was never injected')
        self.assertEqual(self.hh.errors, [])
        self.assertEqual(self.hh.mmu.filament_pos, FILAMENT_POS_LOADED)
        self.assertIn('not confirmed by the debounced sensor', self.console())
        # The reference is the real sensor, not the glitch
        self.assertIn("Extruder endstop 'extruder' reached after %.1fmm" % self.SENSOR_DISTANCE,
                      self.console())

    def test_repeated_glitches_fail_the_load_instead_of_homing_short(self):
        self.boot(debounce_delay=0.2)
        self.glitch_extruder_sensor(10)
        self.hh.run_gcode('MMU_LOAD')
        self.assertIn("Failed to reach extruder 'extruder' endstop", "\n".join(self.hh.errors))
        self.assertLess(self.model.tip[0], self.model.layout['extruder'])

    def test_without_debounce_the_trigger_is_trusted_as_before(self):
        self.boot(debounce_delay=0)
        self.glitch_extruder_sensor(1)
        self.hh.mmu.p.log_level = 2     # debug, to see the homing result
        self.hh.run_gcode('MMU_LOAD')
        self.assertIn("Extruder endstop 'extruder' reached after %.1fmm" % self.GLITCH_AT, self.console())
        self.assertNotIn('not confirmed by the debounced sensor', self.console())


if __name__ == '__main__':
    unittest.main()
