"""Planar EKF: [x, y, yaw, vx, vy, yaw_rate, ax, ay].

Positions, velocities and accelerations use the local odom frame. IMU
accelerations and wheel speed are observed in the aligned body frame.
Acceleration is constant between samples, driven by white jerk noise.
"""
import numpy as np


def wrap(angle):
    return (angle + np.pi) % (2 * np.pi) - np.pi


class EKF:
    def __init__(self, jerk_variance=0.5, turn_accel_variance=0.1):
        self.x = np.zeros(8)
        # The origin and initial heading DEFINE the local odom frame.
        self.P = np.diag([1e-6, 1e-6, 1e-6, .25, .25, .1, .25, .25])
        self.jerk_variance = jerk_variance
        self.turn_accel_variance = turn_accel_variance

    def predict(self, dt):
        F = np.eye(8)
        Q = np.zeros((8, 8))
        # Exact integrated white-jerk covariance for each position/velocity/acceleration.
        block = np.array([[dt**5/20, dt**4/8, dt**3/6],
                          [dt**4/8, dt**3/3, dt**2/2],
                          [dt**3/6, dt**2/2, dt]]) * self.jerk_variance
        for pos, vel, acc in [(0, 3, 6), (1, 4, 7)]:
            F[pos, vel], F[pos, acc], F[vel, acc] = dt, .5*dt*dt, dt
            Q[np.ix_([pos, vel, acc], [pos, vel, acc])] = block
        F[2, 5] = dt
        Q[np.ix_([2, 5], [2, 5])] = self.turn_accel_variance * np.array(
            [[dt**3/3, dt**2/2], [dt**2/2, dt]])
        self.x = F @ self.x
        self.x[2] = wrap(self.x[2])
        self.P = F @ self.P @ F.T + Q

    def measurement(self, kind):
        _, _, yaw, vx, vy, w, ax, ay = self.x
        c, s = np.cos(yaw), np.sin(yaw)
        if kind == 'wheel':
            # Forward wheel speed only: no duplicate integrated wheel pose/yaw.
            h = np.array([c*vx + s*vy])
            H = np.zeros((1, 8))
            H[0, 2:5] = [-s*vx + c*vy, c, s]
        else:
            h = np.array([w, c*ax + s*ay, -s*ax + c*ay])
            H = np.zeros((3, 8))
            H[0, 5] = 1
            H[1, [2, 6, 7]] = [-s*ax + c*ay, c, s]
            H[2, [2, 6, 7]] = [-c*ax - s*ay, -s, c]
        return h, H

    def update(self, kind, z, R):
        h, H = self.measurement(kind)
        S = H @ self.P @ H.T + R
        K = np.linalg.solve(S, H @ self.P).T
        self.x += K @ (np.asarray(z) - h)
        self.x[2] = wrap(self.x[2])
        # Joseph form preserves covariance symmetry/positive semidefiniteness.
        A = np.eye(8) - K @ H
        self.P = A @ self.P @ A.T + K @ R @ K.T
        self.P = (self.P + self.P.T) / 2
