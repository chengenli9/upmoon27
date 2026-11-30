# Experimental 8-State Localization

This checkout adds a custom eight-state EKF, not a robot_localization YAML configuration.
State: [x, y, yaw, vx, vy, yaw_rate, ax, ay]. Position, velocity and acceleration
use the local odom frame. IMU measurements use a chassis-aligned body frame.
Initial position and yaw define the local origin; this is not absolute localization.

## Install on your laptop

Copy the files from the accompanying ZIP into your repository root, preserving paths.
These changes were prepared from gazebo_testing_wes; review differences if your
laptop checkout has newer changes. The archive contains only changed/new files.
No changes have been pushed to GitHub.

Stop existing simulation, SLAM and navigation processes before relaunching.
In the host WSL terminal at your repository root:

```bash
sed -i 's/\r$//' ./*.sh
bash start_docker.sh
```

Inside the container:

```bash
cd /workspace
source /opt/ros/humble/setup.bash
colcon build --symlink-install
source install/setup.bash
ros2 launch rover_description sim.launch.py use_ekf:=true
```

This starts Gazebo, the robot, joint feedback, the placeholder IMU and the EKF.
Do not separately start another EKF or another simulation.

In a second container terminal:

```bash
cd /workspace
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run teleop_twist_keyboard teleop_twist_keyboard
```

## Verify sensors before SLAM

Use another sourced container terminal:

```bash
ros2 topic echo /joint_states --once
ros2 topic echo /imu/data --once
ros2 topic echo /odom/wheel --once
ros2 topic echo /odom --once
ros2 topic info /odom --verbose
ros2 run tf2_ros tf2_echo odom base_link
```

Expected: four wheel joint velocities, IMU frame imu_link, one /odom publisher
(ekf_8d), and an odom->base_link transform from the EKF. With Gazebo unpaused,
/imu/data is configured for 100 Hz and /joint_states for 50 Hz. /odom begins
only after both sensors arrive and stops if either is stale. Out-of-order
measurements are discarded rather than applied at the wrong timestamp.
A simulation clock rewind or measurement gap restarts the estimator; restart
SLAM too if the local odometry origin resets. Do not reset Gazebo mid-mapping.

Drive forward, reverse and turn slowly. Wheel odometry should move backward
when reversing; IMU angular_velocity.z should change sign between left/right
turns. /odom should remain finite. Raw and filtered odometry need not coincide.

Then start SLAM in a separate sourced container terminal:

```bash
ros2 launch rover_slam online_async_launch.py use_sim_time:=true
```

Open RViz in another terminal:

```bash
bash start_rviz.sh
```

Use map as Fixed Frame and display /map, /scan, TF, and optionally both odometry
topics. SLAM owns map->odom; EKF owns odom->base_link. Nav2's existing /odom
configuration is preserved. Once manual mapping works, launch navigation:

```bash
ros2 launch rover_navigation navigation.launch.py use_sim_time:=true
```

The existing combined bringup also forwards use_ekf:=true, but was already
marked unfinished upstream; validate the separate launches first.

## Baseline and sensor details

With use_ekf:=false (default), the drive plugin retains its original world-pose
/odom behavior. This is NOT an encoder-only baseline. To compare encoder-only
and filtered paths, use /odom/wheel and /odom within the SAME EKF-enabled run.
The raw topic's integrated pose covariance is deliberately a large placeholder;
it is for visualization, not another input to the EKF.

The EKF uses signed wheel speed averaged across all four joints. This avoids
an upstream Classic diff-drive encoder implementation that uses one wheel pair
and computes speed magnitude, losing the reverse sign. Joint feedback is idealized:
there is no encoder tick quantization, missed pulses, or injected encoder noise.
The assumed wheel-speed uncertainty is a tuning parameter, not calibrated data.

The IMU has Gaussian gyro/acceleration noise; the EKF ignores orientation,
vertical acceleration, roll and pitch. The placeholder is at the base origin,
level and aligned; it is NOT a camera model. Tilt, gravity leakage, IMU biases,
lever-arm acceleration and realistic sensor timing require more work before
hardware use. It is intended for flat-ground simulation, not crater traversal.
No GPS, compass, simulated absolute yaw, /cmd_vel or world pose enters the EKF.

The motion model propagates previous vx/vy and acceleration (unlike the pasted
article). Measurement Jacobians include heading dependence for body-frame IMU
acceleration and forward wheel speed. Joseph covariance updates are used.
There is no forced zero lateral speed, so side slip is not artificially ruled out;
lateral velocity and inertial drift can remain weakly constrained. Eight states
do not guarantee better accuracy. SLAM supplies the map-frame correction;
wheel/IMU fusion alone cannot prevent long-term drift.

Default noise values are starting assumptions. Node parameters include
wheel_speed_std, gyro_std_floor, accel_std_floor, jerk_variance,
turn_accel_variance, wheel_radius and wheel_separation. Set them via the
launch Node parameters or change defaults before rebuilding.

## Validation performed here

- Four numerical unit tests: measurement Jacobians, constant acceleration,
  circular motion, and stationary/reverse motion.
- Xacro expansion in both modes and checks on odometry ownership/joint wiring.
- Python/shell syntax and whitespace checks.
- ROS2/Gazebo/SLAM/Nav2 runtime NOT tested here: those runtimes are unavailable.
- No measured accuracy improvement is claimed; next step is runtime verification,
  followed by trajectory comparisons against a separate Gazebo ground-truth topic.

Run numerical tests without ROS (NumPy required):

```bash
PYTHONPATH=src/rover_localization python3 -m unittest discover -s src/rover_localization/test -v
```
