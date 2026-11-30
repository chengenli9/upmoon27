import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
import xacro


def robot_publisher(context):
    description = xacro.process_file(
        os.path.join(get_package_share_directory('rover_description'),
                     'description', 'robot.urdf.xacro'),
        mappings={'use_ekf': LaunchConfiguration('use_ekf').perform(context)})
    return [Node(package='robot_state_publisher', executable='robot_state_publisher',
                 output='screen', parameters=[{
                     'robot_description': description.toxml(),
                     'use_sim_time': LaunchConfiguration('use_sim_time')}])]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('use_ekf', default_value='false'),
        OpaqueFunction(function=robot_publisher),
    ])
