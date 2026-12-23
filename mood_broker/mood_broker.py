#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Riichi828
# SPDX-License-Identifier: BSD-3-Clause

import math

from geometry_msgs.msg import Twist
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32, String
from std_srvs.srv import Trigger


def clamp(value, low, high):
    if math.isnan(value):
        return low
    return max(low, min(high, value))


def is_valid_twist(msg):
    values = (
        msg.linear.x,
        msg.linear.y,
        msg.linear.z,
        msg.angular.x,
        msg.angular.y,
        msg.angular.z,
    )
    return all(math.isfinite(float(v)) for v in values)


def copy_twist(src):
    out = Twist()
    out.linear.x = float(src.linear.x)
    out.linear.y = float(src.linear.y)
    out.linear.z = float(src.linear.z)
    out.angular.x = float(src.angular.x)
    out.angular.y = float(src.angular.y)
    out.angular.z = float(src.angular.z)
    return out


PERSONALITY_PROFILES = {
    'balanced': {
        'fatigue_mult': 1.0,
        'caution_mult': 1.0,
        'boredom_mult': 1.0,
        'energy_mult': 1.0,
        'messages': {
            'EXHAUSTED': '限界です。少し休ませてください。',
            'CAUTIOUS': '急な操作です。慎重に進みます。',
            'TIRED': '少し疲れてきました。速度を抑えます。',
            'BORED': 'しばらく動いていませんね。待機中です。',
            'ENERGETIC': '絶好調です。',
            'NORMAL': '順調です。',
        },
    },
    'energetic': {
        'fatigue_mult': 0.7,
        'caution_mult': 0.8,
        'boredom_mult': 1.4,
        'energy_mult': 1.3,
        'messages': {
            'EXHAUSTED': 'さすがにもう動けません！休憩させてください！',
            'CAUTIOUS': 'おっと急操作！いったん落ち着いて進みます！',
            'TIRED': 'まだいけますが少しペースを落とします！',
            'BORED': 'ひまです！そろそろ走り出しましょう！',
            'ENERGETIC': '元気いっぱいです！いつでもどうぞ！',
            'NORMAL': 'いい感じです！どんどん行きましょう！',
        },
    },
    'lazy': {
        'fatigue_mult': 1.5,
        'caution_mult': 1.2,
        'boredom_mult': 0.8,
        'energy_mult': 0.8,
        'messages': {
            'EXHAUSTED': 'もうむりです……。おやすみします。',
            'CAUTIOUS': 'びっくりしました。ゆっくり行きますね。',
            'TIRED': 'つかれました……。少しゆっくり動きます。',
            'BORED': '静かでいいですが、少し退屈ですね。',
            'ENERGETIC': '珍しく調子がいいです。',
            'NORMAL': 'まあまあです。省エネでいきます。',
        },
    },
}

class MoodBroker(Node):

    def __init__(self):
        super().__init__('mood_broker')

        # パラメータの宣言
        self.declare_parameter('personality', 'balanced')
        self.declare_parameter('timer_period_sec', 0.2)
        self.declare_parameter('cmd_timeout_sec', 1.0)
        self.declare_parameter('fatigue_gain', 12.0)
        self.declare_parameter('fatigue_recovery', 6.0)
        self.declare_parameter('caution_gain', 35.0)
        self.declare_parameter('caution_recovery', 10.0)
        self.declare_parameter('accel_threshold', 0.8)
        self.declare_parameter('boredom_gain', 10.0)
        self.declare_parameter('boredom_recovery', 20.0)
        self.declare_parameter('exhaust_threshold', 95.0)
        self.declare_parameter('recover_threshold', 70.0)

        # パラメータの読み込みと妥当性チェック
        requested_personality = str(self.get_parameter('personality').value)
        if requested_personality in PERSONALITY_PROFILES:
            self.personality = requested_personality
        else:
            self.get_logger().warning(
                f'Unknown personality "{requested_personality}". '
                'Falling back to "balanced".'
            )
            self.personality = 'balanced'
        self.profile = PERSONALITY_PROFILES[self.personality]

        self.timer_period = self.get_validated_float(
            'timer_period_sec', 0.2, min_value=0.0, strict_min=True
        )
        self.cmd_timeout = self.get_validated_float(
            'cmd_timeout_sec', 1.0, min_value=0.0, strict_min=True
        )
        self.fatigue_gain = self.get_validated_float(
            'fatigue_gain', 12.0, min_value=0.0
        )
        self.fatigue_recovery = self.get_validated_float(
            'fatigue_recovery', 6.0, min_value=0.0
        )
        self.caution_gain = self.get_validated_float(
            'caution_gain', 35.0, min_value=0.0
        )
        self.caution_recovery = self.get_validated_float(
            'caution_recovery', 10.0, min_value=0.0
        )
        self.accel_threshold = self.get_validated_float(
            'accel_threshold', 0.8, min_value=0.0
        )
        self.boredom_gain = self.get_validated_float(
            'boredom_gain', 10.0, min_value=0.0
        )
        self.boredom_recovery = self.get_validated_float(
            'boredom_recovery', 20.0, min_value=0.0
        )
        self.exhaust_threshold = self.get_validated_float(
            'exhaust_threshold',
            95.0,
            min_value=0.0,
            strict_min=True,
            max_value=100.0,
        )
        self.recover_threshold = self.get_validated_float(
            'recover_threshold', 70.0, min_value=0.0, max_value=100.0
        )
        if self.recover_threshold >= self.exhaust_threshold:
            fallback = max(0.0, self.exhaust_threshold - 10.0)
            self.get_logger().warning(
                f'recover_threshold ({self.recover_threshold}) must be smaller '
                f'than exhaust_threshold ({self.exhaust_threshold}). '
                f'Using {fallback}.'
            )
            self.recover_threshold = fallback

        # 状態管理用の属性（0.0〜100.0）
        self.fatigue = 0.0
        self.caution = 0.0
        self.boredom = 0.0
        self.energy = 60.0
        self.exhausted = False

        # 指令・時刻の記録
        self.last_twist = Twist()
        self.last_cmd_time = None
        self.invalid_cmd_active = False
        self.prev_speed = 0.0
        self.last_update_time = self.get_clock().now()
        self.last_mode = None

        # パブリッシャ・サブスクライバ
        self.pub_cmd = self.create_publisher(Twist, '/cmd_vel_out', 10)
        self.pub_state = self.create_publisher(String, '/mood/state', 10)
        self.pub_scale = self.create_publisher(Float32, '/mood/scale', 10)
        self.sub_cmd = self.create_subscription(
            Twist,
            '/cmd_vel_in',
            self.on_cmd_vel,
            10,
        )

        # サービスサーバ
        self.srv_praise = self.create_service(
            Trigger, '/mood/praise', self.on_praise
        )
        self.srv_rest = self.create_service(
            Trigger, '/mood/rest', self.on_rest
        )
        self.srv_reset = self.create_service(
            Trigger, '/mood/reset', self.on_reset
        )

        self.timer = self.create_timer(self.timer_period, self.on_timer)
        self.get_logger().info(
            f'mood_broker started (personality={self.personality}).'
        )

    def get_validated_float(
        self, name, default, min_value=0.0, strict_min=False, max_value=None
    ):
        raw = self.get_parameter(name).value
        try:
            value = float(raw)
        except (TypeError, ValueError):
            self.get_logger().warning(
                f'Invalid parameter "{name}"={raw!r}. Using default {default}.'
            )
            return float(default)

        too_small = (value <= min_value) if strict_min else (value < min_value)
        too_large = (max_value is not None) and (value > max_value)
        if not math.isfinite(value) or too_small or too_large:
            self.get_logger().warning(
                f'Out-of-range parameter "{name}"={value}. '
                f'Using default {default}.'
            )
            return float(default)
        return value

    def on_cmd_vel(self, msg):
        if not is_valid_twist(msg):
            if not self.invalid_cmd_active:
                self.get_logger().warning(
                    'Received non-finite cmd_vel (NaN/inf). Stopping safely.'
                )
                self.invalid_cmd_active = True
            self.last_twist = Twist()
            self.last_cmd_time = None
            return

        self.invalid_cmd_active = False
        self.last_twist = copy_twist(msg)
        self.last_cmd_time = self.get_clock().now()

    def on_praise(self, request, response):
        del request
        self.energy = clamp(self.energy + 25.0, 0.0, 100.0)
        self.boredom = clamp(self.boredom - 30.0, 0.0, 100.0)
        response.success = True
        response.message = (
            f'Praised. energy={self.energy:.1f}, boredom={self.boredom:.1f}'
        )
        self.get_logger().info(response.message)
        return response

    def on_rest(self, request, response):
        del request
        self.fatigue = clamp(self.fatigue - 40.0, 0.0, 100.0)
        self.caution = clamp(self.caution - 40.0, 0.0, 100.0)
        if self.fatigue <= self.recover_threshold:
            self.exhausted = False
        response.success = True
        response.message = (
            f'Rested. fatigue={self.fatigue:.1f}, '
            f'caution={self.caution:.1f}, exhausted={self.exhausted}'
        )
        self.get_logger().info(response.message)
        return response

    def on_reset(self, request, response):
        del request
        self.fatigue = 0.0
        self.caution = 0.0
        self.boredom = 0.0
        self.energy = 60.0
        self.exhausted = False
        self.invalid_cmd_active = False
        self.prev_speed = 0.0
        self.last_twist = Twist()
        self.last_cmd_time = None
        self.last_update_time = self.get_clock().now()
        self.last_mode = None
        response.success = True
        response.message = 'All mood scores reset.'
        self.get_logger().info(response.message)
        return response

    def update_scores(self, dt, speed):
        accel = abs(speed - self.prev_speed) / dt if dt > 0.0 else 0.0
        self.prev_speed = speed

        if speed > 0.01:
            self.fatigue += (
                self.fatigue_gain * self.profile['fatigue_mult'] * speed * dt
            )
            self.boredom -= self.boredom_recovery * dt
            if accel > self.accel_threshold:
                self.caution += (
                    self.caution_gain
                    * self.profile['caution_mult']
                    * (accel - self.accel_threshold)
                    * dt
                )
            else:
                self.caution -= self.caution_recovery * dt
            if self.fatigue < 60.0 and self.caution < 40.0:
                self.energy += 6.0 * self.profile['energy_mult'] * dt
        else:
            self.fatigue -= self.fatigue_recovery * dt
            self.caution -= self.caution_recovery * 1.2 * dt
            self.boredom += (
                self.boredom_gain * self.profile['boredom_mult'] * dt
            )

        if self.fatigue >= 60.0 or self.caution >= 65.0:
            self.energy -= 5.0 * dt

        self.fatigue = clamp(self.fatigue, 0.0, 100.0)
        self.caution = clamp(self.caution, 0.0, 100.0)
        self.boredom = clamp(self.boredom, 0.0, 100.0)
        self.energy = clamp(self.energy, 0.0, 100.0)

    def decide_mode(self):
        if self.exhausted:
            if self.fatigue <= self.recover_threshold:
                self.exhausted = False
        elif self.fatigue >= self.exhaust_threshold:
            self.exhausted = True

        messages = self.profile['messages']
        if self.exhausted:
            return 'EXHAUSTED', 0.0, messages['EXHAUSTED']
        if self.caution >= 65.0:
            return 'CAUTIOUS', 0.4, messages['CAUTIOUS']
        if self.fatigue >= 60.0:
            span = max(1.0, self.exhaust_threshold - 60.0)
            ratio = (self.fatigue - 60.0) / span
            scale = max(0.4, 0.7 - 0.3 * ratio)
            return 'TIRED', scale, messages['TIRED']
        if self.boredom >= 70.0:
            return 'BORED', 1.0, messages['BORED']
        if self.energy >= 80.0:
            return 'ENERGETIC', 1.0, messages['ENERGETIC']
        return 'NORMAL', 1.0, messages['NORMAL']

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

        has_recent_cmd = False
        if self.last_cmd_time is not None:
            elapsed = (now - self.last_cmd_time).nanoseconds / 1e9
            has_recent_cmd = 0.0 <= elapsed <= self.cmd_timeout

        active_twist = self.last_twist if has_recent_cmd else Twist()
        speed = math.hypot(active_twist.linear.x, active_twist.linear.y) + abs(
            active_twist.angular.z
        )
        if not math.isfinite(speed):
            self.get_logger().warning(
                'Computed speed overflowed (non-finite). Stopping safely.'
            )
            active_twist = Twist()
            speed = 0.0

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
            f'personality={self.personality} msg="{text}"'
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
