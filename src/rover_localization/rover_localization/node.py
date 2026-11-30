"""Simulation-first adapter. IMU must be level, aligned, and at base_link origin."""
import math
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Imu, JointState
from geometry_msgs.msg import TransformStamped
from tf2_ros import TransformBroadcaster
from .filter import EKF, wrap


class Localization(Node):
    def __init__(self):
        super().__init__('ekf_8d')
        defaults = {'wheel_radius': .05, 'wheel_separation': .35,
                    'wheel_speed_std': .05, 'gyro_std_floor': .01,
                    'accel_std_floor': .10, 'jerk_variance': .5,
                    'turn_accel_variance': .1, 'sensor_timeout': .5}
        for key, value in defaults.items():
            self.declare_parameter(key, value)
        self.cfg = {key: float(self.get_parameter(key).value) for key in defaults}
        if any(value <= 0 for value in self.cfg.values()):
            raise ValueError('All filter parameters must be positive.')
        self.reset()
        self.clock_previous = None
        self.pub = self.create_publisher(Odometry, '/odom', 10)
        self.raw_pub = self.create_publisher(Odometry, '/odom/wheel', 10)
        self.tf = TransformBroadcaster(self)
        self.create_subscription(JointState, '/joint_states', self.wheels, qos_profile_sensor_data)
        self.create_subscription(Imu, '/imu/data', self.imu, qos_profile_sensor_data)
        self.create_timer(.02, self.publish)

    def reset(self):
        self.ekf = EKF(self.cfg['jerk_variance'], self.cfg['turn_accel_variance'])
        self.stamp = None
        self.wheel_stamp = None
        self.last_wheel = self.last_imu = None
        self.wheel_pose = np.zeros(3)
        self.last_raw_w = 0.

    @staticmethod
    def seconds(stamp):
        return stamp.sec + stamp.nanosec * 1e-9

    def advance(self, stamp):
        t = self.seconds(stamp)
        if t <= 0:
            return False
        if self.stamp is not None:
            dt = t - self.seconds(self.stamp)
            if dt < -1e-8:
                # Never apply delayed samples as if they were current measurements.
                return False
            if dt > self.cfg['sensor_timeout']:
                self.reset()
                self.get_logger().warning('Measurement gap: restarted local odometry.')
            elif dt > 0:
                self.ekf.predict(dt)
        self.stamp = stamp
        return True

    def wheels(self, msg):
        names = ['left_front_wheel_joint', 'left_back_wheel_joint',
                 'right_front_wheel_joint', 'right_back_wheel_joint']
        lookup = dict(zip(msg.name, msg.velocity))
        if any(name not in lookup for name in names):
            return
        values = np.array([lookup[name] for name in names])
        if not np.all(np.isfinite(values)):
            return
        # Current URDF gives all four positive joint axes the same forward sense.
        left, right = self.cfg['wheel_radius'] * np.array([values[:2].mean(), values[2:].mean()])
        v = (left + right) / 2
        w = (right - left) / self.cfg['wheel_separation']
        if not self.advance(msg.header.stamp):
            return
        t = self.seconds(msg.header.stamp)
        if self.wheel_stamp is not None:
            dt = t - self.wheel_stamp
            yaw = self.wheel_pose[2] + w * dt / 2
            self.wheel_pose[:2] += v * dt * np.array([math.cos(yaw), math.sin(yaw)])
            self.wheel_pose[2] = wrap(self.wheel_pose[2] + w * dt)
        self.wheel_stamp = self.last_wheel = t
        self.ekf.update('wheel', [v], np.diag([self.cfg['wheel_speed_std']**2]))
        raw = self.make_message(msg.header.stamp, self.wheel_pose, [v, 0, w])
        # Raw integrated pose covariance is not modeled: raw topic is for comparison only.
        raw.pose.covariance = np.diag([1e3] * 6).ravel().tolist()
        raw.twist.covariance = np.diag([self.cfg['wheel_speed_std']**2, 1e3, 1e3, 1e3, 1e3, 1.]).ravel().tolist()
        self.raw_pub.publish(raw)

    def imu(self, msg):
        if msg.header.frame_id != 'imu_link':
            self.get_logger().warning('Expected aligned imu_link; ignoring other IMU frames.', throttle_duration_sec=5)
            return
        if msg.angular_velocity_covariance[0] < 0 or msg.linear_acceleration_covariance[0] < 0:
            return
        z = [msg.angular_velocity.z, msg.linear_acceleration.x, msg.linear_acceleration.y]
        if not np.all(np.isfinite(z)):
            return
        # No yaw from orientation; no magnetometer or simulator truth is fused.
        # Level-only model: gravity is vertical, so horizontal channels need no subtraction.
        if not self.advance(msg.header.stamp):
            return
        variances = [max(msg.angular_velocity_covariance[8], self.cfg['gyro_std_floor']**2),
                     max(msg.linear_acceleration_covariance[0], self.cfg['accel_std_floor']**2),
                     max(msg.linear_acceleration_covariance[4], self.cfg['accel_std_floor']**2)]
        self.ekf.update('imu', z, np.diag(variances))
        self.last_imu = self.seconds(msg.header.stamp)

    @staticmethod
    def make_message(stamp, pose, twist):
        msg = Odometry()
        msg.header.stamp, msg.header.frame_id, msg.child_frame_id = stamp, 'odom', 'base_link'
        msg.pose.pose.position.x, msg.pose.pose.position.y = map(float, pose[:2])
        msg.pose.pose.orientation.z = math.sin(float(pose[2])/2)
        msg.pose.pose.orientation.w = math.cos(float(pose[2])/2)
        msg.twist.twist.linear.x, msg.twist.twist.linear.y = map(float, twist[:2])
        msg.twist.twist.angular.z = float(twist[2])
        return msg

    def publish(self):
        now = self.get_clock().now().nanoseconds * 1e-9
        if self.clock_previous is not None and now < self.clock_previous:
            self.reset()
        self.clock_previous = now
        if self.stamp is None or self.last_wheel is None or self.last_imu is None:
            return
        if now - min(self.last_wheel, self.last_imu) > self.cfg['sensor_timeout']:
            self.get_logger().warning('Waiting for fresh wheel and IMU data.', throttle_duration_sec=5)
            return
        x, y, yaw, vx, vy, w, _, _ = self.ekf.x
        c, s = math.cos(yaw), math.sin(yaw)
        msg = self.make_message(self.stamp, [x, y, yaw], [c*vx+s*vy, -s*vx+c*vy, w])
        pose_cov = np.diag([1e-6, 1e-6, 1e6, 1e6, 1e6, 1e-6])
        pose_cov[np.ix_([0, 1, 5], [0, 1, 5])] = self.ekf.P[np.ix_([0, 1, 2], [0, 1, 2])]
        # Twist is in child/body coordinates. Include yaw uncertainty in the rotation.
        J = np.zeros((3, 8))
        J[0, [2, 3, 4]] = [-s*vx+c*vy, c, s]
        J[1, [2, 3, 4]] = [-c*vx-s*vy, -s, c]
        J[2, 5] = 1
        twist_cov = np.diag([1e-6, 1e-6, 1e6, 1e6, 1e6, 1e-6])
        twist_cov[np.ix_([0, 1, 5], [0, 1, 5])] = J @ self.ekf.P @ J.T
        msg.pose.covariance = pose_cov.ravel().tolist()
        msg.twist.covariance = twist_cov.ravel().tolist()
        self.pub.publish(msg)
        tf = TransformStamped()
        tf.header, tf.child_frame_id = msg.header, msg.child_frame_id
        tf.transform.translation.x, tf.transform.translation.y = float(x), float(y)
        tf.transform.rotation = msg.pose.pose.orientation
        self.tf.sendTransform(tf)


def main(args=None):
    rclpy.init(args=args)
    node = Localization()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
