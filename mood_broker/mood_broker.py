#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Riichi828
# SPDX-License-Identifier: BSD-3-Clause

import math

from geometry_msgs.msg import Twist
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32, String


def clamp(value, low, high):
    return max(low, min(high, value))


class MoodBroker(Node):

    def __init__(self):
        super().__init__('mood_broker')

        # 状態管理用の属性（0.0〜100.0）
        self.fatigue = 0.0
        self.caution = 0.0
        self.boredom = 0.0
        self.energy = 60.0
        self.exhausted = False

        # 指令・時刻の記録
        self.last_twist = Twist()
        self.last_cmd_time = None
        self.prev_speed = 0.0
        self.timer_period = 0.2
        self.cmd_timeout = 1.0
        self.last_update_time = self.get_clock().now()
        self.last_mode = None

        # パブリッシャ・サブスクライバ・タイマー
        self.pub_cmd = self.create_publisher(Twist, '/cmd_vel_out', 10)
        self.pub_state = self.create_publisher(String, '/mood/state', 10)
        self.pub_scale = self.create_publisher(Float32, '/mood/scale', 10)
        self.sub_cmd = self.create_subscription(
            Twist,
            '/cmd_vel_in',
            self.on_cmd_vel,
            10,
        )
        self.timer = self.create_timer(self.timer_period, self.on_timer)
        self.get_logger().info('mood_broker started.')

    def on_cmd_vel(self, msg):
        self.last_twist = msg
        self.last_cmd_time = self.get_clock().now()

    def update_scores(self, dt, speed):
        accel = abs(speed - self.prev_speed) / dt if dt > 0.0 else 0.0
        self.prev_speed = speed

        if speed > 0.01:
            self.fatigue += 12.0 * speed * dt
            self.boredom -= 20.0 * dt
            if accel > 0.8:
                self.caution += 35.0 * (accel - 0.8) * dt
            else:
                self.caution -= 10.0 * dt
            if self.fatigue < 60.0 and self.caution < 40.0:
                self.energy += 6.0 * dt
        else:
            self.fatigue -= 6.0 * dt
            self.caution -= 12.0 * dt
            self.boredom += 10.0 * dt

        if self.fatigue >= 60.0 or self.caution >= 65.0:
            self.energy -= 5.0 * dt

        self.fatigue = clamp(self.fatigue, 0.0, 100.0)
        self.caution = clamp(self.caution, 0.0, 100.0)
        self.boredom = clamp(self.boredom, 0.0, 100.0)
        self.energy = clamp(self.energy, 0.0, 100.0)

    def decide_mode(self):
        if self.exhausted:
            if self.fatigue <= 70.0:
                self.exhausted = False
        elif self.fatigue >= 95.0:
            self.exhausted = True

        if self.exhausted:
            return 'EXHAUSTED', 0.0, '限界です。少し休ませてください。'
        if self.caution >= 65.0:
            return 'CAUTIOUS', 0.4, '急な操作です。慎重に進みます。'
        if self.fatigue >= 60.0:
            ratio = (self.fatigue - 60.0) / 35.0
            scale = max(0.4, 0.7 - 0.3 * ratio)
            return 'TIRED', scale, '少し疲れてきました。速度を抑えます。'
        if self.boredom >= 70.0:
            return 'BORED', 1.0, 'しばらく動いていませんね。待機中です。'
        if self.energy >= 80.0:
            return 'ENERGETIC', 1.0, '絶好調です。'
        return 'NORMAL', 1.0, '順調です。'

    def scale_twist(self, src, scale):
        out = Twist()
        out.linear.x = float(src.linear.x) * scale
        out.linear.y = float(src.linear.y) * scale
        out.linear.z = float(src.linear.z) * scale
        out.angular.x = float(src.angular.x) * scale
        out.angular.y = float(src.angular.y) * scale
        out.angular.z = float(src.angular.z) * scale
        return out

    def on_timer(self):
        now = self.get_clock().now()
        dt = (now - self.last_update_time).nanoseconds / 1e9
        dt = clamp(dt, 0.0, 1.0)
        self.last_update_time = now

        # 一定時間入力がなければ停止扱い
        has_recent_cmd = (
            self.last_cmd_time is not None
            and (now - self.last_cmd_time).nanoseconds / 1e9 <= self.cmd_timeout
        )
        active_twist = self.last_twist if has_recent_cmd else Twist()
        speed = math.hypot(active_twist.linear.x, active_twist.linear.y) + abs(
            active_twist.angular.z
        )

        self.update_scores(dt, speed)
        mode, scale, text = self.decide_mode()

        if mode != self.last_mode:
            self.get_logger().info(f'mode -> {mode} (scale={scale:.2f}): {text}')
            self.last_mode = mode

        self.pub_cmd.publish(self.scale_twist(active_twist, scale))

        scale_msg = Float32()
        scale_msg.data = float(scale)
        self.pub_scale.publish(scale_msg)

        state_msg = String()
        state_msg.data = (
            f'mode={mode} scale={scale:.2f} '
            f'fatigue={self.fatigue:.1f} caution={self.caution:.1f} '
            f'boredom={self.boredom:.1f} energy={self.energy:.1f} '
            f'msg="{text}"'
        )
        self.pub_state.publish(state_msg)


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
