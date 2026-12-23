# SPDX-FileCopyrightText: 2026 Riichi828
# SPDX-License-Identifier: BSD-3-Clause

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    personality_arg = DeclareLaunchArgument(
        'personality',
        default_value='balanced',
        description='Robot personality (balanced, energetic, or lazy).',
    )
    fatigue_gain_arg = DeclareLaunchArgument(
        'fatigue_gain',
        default_value='12.0',
        description='Rate at which fatigue increases while moving.',
    )
    caution_gain_arg = DeclareLaunchArgument(
        'caution_gain',
        default_value='35.0',
        description='Sensitivity to sudden speed changes.',
    )
    boredom_gain_arg = DeclareLaunchArgument(
        'boredom_gain',
        default_value='10.0',
        description='Rate at which boredom increases while idle.',
    )
    cmd_timeout_arg = DeclareLaunchArgument(
        'cmd_timeout_sec',
        default_value='1.0',
        description='Seconds before stopping when /cmd_vel_in stops.',
    )

    mood_broker_node = Node(
        package='mood_broker',
        executable='mood_broker',
        name='mood_broker',
        output='screen',
        parameters=[{
            'personality': ParameterValue(
                LaunchConfiguration('personality'), value_type=str
            ),
            'fatigue_gain': ParameterValue(
                LaunchConfiguration('fatigue_gain'), value_type=float
            ),
            'caution_gain': ParameterValue(
                LaunchConfiguration('caution_gain'), value_type=float
            ),
            'boredom_gain': ParameterValue(
                LaunchConfiguration('boredom_gain'), value_type=float
            ),
            'cmd_timeout_sec': ParameterValue(
                LaunchConfiguration('cmd_timeout_sec'), value_type=float
            ),
        }],
    )

    return LaunchDescription([
        personality_arg,
        fatigue_gain_arg,
        caution_gain_arg,
        boredom_gain_arg,
        cmd_timeout_arg,
        mood_broker_node,
    ])
