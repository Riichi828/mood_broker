#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Riichi828
# SPDX-License-Identifier: BSD-3-Clause

from geometry_msgs.msg import Twist
import rclpy
from rclpy.node import Node


class MoodBroker(Node):

    def __init__(self):
        super().__init__('mood_broker')
        self.pub_cmd = self.create_publisher(Twist, '/cmd_vel_out', 10)
        self.sub_cmd = self.create_subscription(
            Twist,
            '/cmd_vel_in',
            self.on_cmd_vel,
            10,
        )
        self.get_logger().info('mood_broker started.')

    def on_cmd_vel(self, msg):
        self.pub_cmd.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = MoodBroker()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
