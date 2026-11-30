"""Run without ROS: PYTHONPATH=src/rover_localization python -m unittest discover -s src/rover_localization/test."""
import unittest
import numpy as np
from rover_localization.filter import EKF


class FilterTests(unittest.TestCase):
    def test_measurement_jacobians(self):
        f = EKF()
        f.x = np.array([1., 2., .7, .4, -.2, .3, .15, -.1])
        for kind in ['wheel', 'imu']:
            h, H = f.measurement(kind)
            numerical = np.zeros_like(H)
            for i in range(8):
                f.x[i] += 1e-6
                plus = f.measurement(kind)[0]
                f.x[i] -= 2e-6
                minus = f.measurement(kind)[0]
                f.x[i] += 1e-6
                numerical[:, i] = (plus - minus) / 2e-6
            np.testing.assert_allclose(H, numerical, atol=1e-8)

    def test_motion_propagates_velocity_and_acceleration(self):
        f = EKF()
        f.x[3], f.x[6], f.x[5] = 2., 1., .2
        f.predict(.5)
        np.testing.assert_allclose(f.x[[0, 3, 2]], [1.125, 2.5, .1])

    def test_noiseless_circular_motion(self):
        f = EKF()
        dt, v, w = .01, .3, .2
        # Ground truth constant speed on a circle: body acceleration is lateral v*w.
        for _ in range(2000):
            f.predict(dt)
            f.update('wheel', [v], np.diag([.01**2]))
            f.update('imu', [w, 0, v*w], np.diag([.005**2, .02**2, .02**2]))
        expected = np.array([v/w*np.sin(w*20), v/w*(1-np.cos(w*20))])
        np.testing.assert_allclose(f.x[:2], expected, atol=.15)
        self.assertGreaterEqual(np.linalg.eigvalsh(f.P).min(), -1e-10)
        np.testing.assert_allclose(f.P, f.P.T, atol=1e-12)

    def test_reverse_and_stationary(self):
        for speed in [0., -.3]:
            f = EKF()
            for _ in range(500):
                f.predict(.01)
                f.update('wheel', [speed], np.diag([.01**2]))
                f.update('imu', [0, 0, 0], np.diag([.01**2, .1**2, .1**2]))
            self.assertAlmostEqual(f.x[0], speed*5, delta=.03)
            self.assertAlmostEqual(f.x[1], 0, delta=.01)


if __name__ == '__main__':
    unittest.main()
