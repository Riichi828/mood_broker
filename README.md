# mood_broker

![test](https://github.com/Riichi828/mood_broker/actions/workflows/test.yml/badge.svg)

ロボットの「気分・疲労・警戒度・退屈度」に応じて速度指令を調整する ROS 2 ミドルウェアノードです。

ROS 2 middleware node that regulates robot velocity based on mood and fatigue.

## 動作環境・テスト環境

* OS: Ubuntu 24.04
* ROS 2: Jazzy Jalisco (`ament_python`)
* Python: 3.12

## 機能概要

入力速度 `/cmd_vel_in` の変化や放置時間に応じて内部状態を更新し、モード（`NORMAL` / `BORED` / `ENERGETIC` / `TIRED` / `EXHAUSTED` / `CAUTIOUS`）に応じたスケール係数で `/cmd_vel_out` を出力します。

* 放置が続くと `BORED`、急な速度変化が続くと `CAUTIOUS`、走行を続けると `TIRED` → `EXHAUSTED` へ遷移します。
* `NaN` や `inf` などの非有限値を含む速度指令を受信した場合は警告を出し、安全に停止します。
* パラメータに不正な値や範囲外の値が指定された場合は警告を出し、デフォルト値へフォールバックします。

## トピック

| トピック名 | 方向 | 型 | 内容 |
| :--- | :--- | :--- | :--- |
| `/cmd_vel_in` | Subscribe | `geometry_msgs/msg/Twist` | 入力速度指令 |
| `/cmd_vel_out` | Publish | `geometry_msgs/msg/Twist` | 状態に応じて調整された出力速度指令 |
| `/mood/state` | Publish | `std_msgs/msg/String` | 現在のモード・各種状態値（`mode=... scale=... fatigue=... caution=... boredom=... energy=... personality=... msg="..."`） |
| `/mood/scale` | Publish | `std_msgs/msg/Float32` | 出力速度に適用されるスケール係数 |

## サービス

| サービス名 | 型 | 内容 |
| :--- | :--- | :--- |
| `/mood/praise` | `std_srvs/srv/Trigger` | 褒める操作を行い、状態を活性化させる（`ENERGETIC` への遷移など） |
| `/mood/rest` | `std_srvs/srv/Trigger` | 休憩操作を行い、状態を回復させる |
| `/mood/reset` | `std_srvs/srv/Trigger` | 内部状態を初期状態へリセットする |

## パラメータ

### launch 引数（`launch/mood_broker.launch.py`）

| パラメータ名 | デフォルト値 | 説明 |
| :--- | :--- | :--- |
| `personality` | `balanced` | 性格設定（`balanced` / `energetic` / `lazy`） |
| `fatigue_gain` | `12.0` | 移動中の疲労の増加係数 |
| `caution_gain` | `35.0` | 急な速度変化に対する警戒度の感度 |
| `boredom_gain` | `10.0` | 待機中の退屈度の増加係数 |
| `cmd_timeout_sec` | `1.0` | `/cmd_vel_in` 停止後に安全停止するまでの時間（秒） |

ノード単体起動時には、`timer_period_sec`（`0.2`）、`exhaust_threshold`（`95.0`）、`recover_threshold`（`85.0`）も指定できます。

## インストールとビルド

```bash
cd ~/ros2_ws/src
git clone [https://github.com/Riichi828/mood_broker.git](https://github.com/Riichi828/mood_broker.git)
cd ~/ros2_ws
rosdep update
rosdep install --from-paths src --ignore-src -r -y
colcon build --packages-select mood_broker
source install/setup.bash
```

## 使い方

### ノードの起動

```bash
# デフォルト設定で起動
ros2 launch mood_broker mood_broker.launch.py

# パラメータを指定して起動する例
ros2 launch mood_broker mood_broker.launch.py personality:=energetic fatigue_gain:=20.0
```

### 動作確認の例（別ターミナル）

```bash
source /opt/ros/jazzy/setup.bash
source ~/ros2_ws/install/setup.bash

# 状態の確認
ros2 topic echo --full-length /mood/state std_msgs/msg/String

# 出力速度の確認
ros2 topic echo /cmd_vel_out

# 速度指令の送信
ros2 topic pub -r 10 /cmd_vel_in geometry_msgs/msg/Twist "{linear: {x: 0.5}}"

# サービス呼び出し
ros2 service call /mood/praise std_srvs/srv/Trigger "{}"
ros2 service call /mood/rest std_srvs/srv/Trigger "{}"
ros2 service call /mood/reset std_srvs/srv/Trigger "{}"
```

## テスト

ワークスペースがビルドされた状態で、以下を実行します。

```bash
cd ~/ros2_ws/src/mood_broker
bash ./test/test.bash
```

## ライセンス

* このソフトウェアパッケージは、3条項BSDライセンス（BSD-3-Clause）の下、再頒布および使用が許可されます。
* 詳細は `LICENSE` を参照してください。
* Copyright 2026 Riichi828
